extends Control

const FacialAnimation = preload("res://facial_animation.gd")

const PORT := 43171
const MAX_REQUEST_BYTES := 70 * 1024 * 1024
const MAX_ASSET_BYTES := 48 * 1024 * 1024
const MAX_FRAMES := 900

var _server := TCPServer.new()
var _peer: StreamPeerTCP
var _receive_buffer := PackedByteArray()
var _busy := false
var _viewport: SubViewport
var _viewport_container: SubViewportContainer
var _world_root: Node3D
var _status: Label


func _ready() -> void:
    _build_render_target()
    var error := _server.listen(PORT, "127.0.0.1")
    if error != OK:
        _status.text = "No se pudo abrir el puerto local: %s" % error_string(error)
        push_error(_status.text)
        return
    _status.text = "Purffle Android Renderer listo · 127.0.0.1:%d" % PORT
    print("PURFFLE_RENDERER_READY port=%d" % PORT)
    print("Godot: ", Engine.get_version_info())
    print("GPU: ", RenderingServer.get_video_adapter_vendor(), " / ", RenderingServer.get_video_adapter_name())


func _build_render_target() -> void:
    _viewport_container = SubViewportContainer.new()
    _viewport_container.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    # Keep the SubViewport at the requested render resolution; stretching it to
    # the phone's display size makes the returned PNG dimensions incorrect.
    _viewport_container.stretch = false
    add_child(_viewport_container)

    _viewport = SubViewport.new()
    _viewport.size = Vector2i(720, 1280)
    _viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
    # Cinematic Mobile profile: crisp geometry edges without temporal ghosting.
    _viewport.msaa_3d = Viewport.MSAA_2X
    _viewport.screen_space_aa = Viewport.SCREEN_SPACE_AA_SMAA
    _viewport.scaling_3d_scale = 1.0
    _viewport_container.add_child(_viewport)

    _world_root = Node3D.new()
    _world_root.name = "RenderWorld"
    _viewport.add_child(_world_root)

    _status = Label.new()
    _status.set_anchors_and_offsets_preset(Control.PRESET_TOP_WIDE)
    _status.offset_left = 16
    _status.offset_top = 18
    _status.offset_right = -16
    _status.offset_bottom = 58
    _status.add_theme_color_override("font_color", Color.WHITE)
    _status.add_theme_color_override("font_shadow_color", Color.BLACK)
    _status.add_theme_constant_override("shadow_offset_x", 2)
    _status.add_theme_constant_override("shadow_offset_y", 2)
    add_child(_status)


func _process(_delta: float) -> void:
    if _busy:
        return

    if _peer == null:
        if _server.is_connection_available():
            _peer = _server.take_connection()
            _peer.set_no_delay(true)
            _peer.big_endian = true
            _receive_buffer.clear()
            _status.text = "Purffle conectado · esperando manifiesto"
        return

    _peer.poll()
    if _peer.get_status() != StreamPeerTCP.STATUS_CONNECTED:
        _reset_peer()
        return

    var available := _peer.get_available_bytes()
    if available <= 0:
        return

    var result: Array = _peer.get_partial_data(mini(available, 4 * 1024 * 1024))
    if result[0] != OK:
        _send_error("Error recibiendo el trabajo: %s" % error_string(result[0]))
        return

    _receive_buffer.append_array(result[1])
    if _receive_buffer.size() > MAX_REQUEST_BYTES:
        _send_error("El manifiesto supera el límite de tamaño permitido.")
        return

    var newline := _receive_buffer.find(10)
    if newline < 0:
        return

    var line := _receive_buffer.slice(0, newline).get_string_from_utf8()
    _receive_buffer.clear()
    var parsed: Variant = JSON.parse_string(line)
    if typeof(parsed) != TYPE_DICTIONARY:
        _send_error("El trabajo recibido no es un objeto JSON válido.")
        return

    _busy = true
    call_deferred("_handle_job", parsed)


func _handle_job(job: Dictionary) -> void:
    var protocol_version := int(job.get("protocol_version", 0))
    if protocol_version != 1:
        await _fail_job("Versión de protocolo no compatible.")
        return

    var encoded_asset: Variant = job.get("asset_base64", "")
    if typeof(encoded_asset) != TYPE_STRING or encoded_asset.is_empty():
        await _fail_job("Falta el modelo GLB en asset_base64.")
        return
    if encoded_asset.length() > int(ceil(float(MAX_ASSET_BYTES) * 4.0 / 3.0)) + 8:
        await _fail_job("El modelo supera el límite de 48 MiB.")
        return

    var glb_bytes := Marshalls.base64_to_raw(encoded_asset)
    if glb_bytes.size() < 12 or glb_bytes.size() > MAX_ASSET_BYTES:
        await _fail_job("El archivo GLB está vacío o supera el límite permitido.")
        return
    if glb_bytes.slice(0, 4).get_string_from_ascii() != "glTF" or glb_bytes.decode_u32(4) != 2:
        await _fail_job("El archivo debe ser un GLB binario versión 2.")
        return
    if glb_bytes.decode_u32(8) != glb_bytes.size():
        await _fail_job("La cabecera GLB declara un tamaño distinto al archivo recibido.")
        return

    var width := int(job.get("width", 720))
    var height := int(job.get("height", 1280))
    var fps := int(job.get("fps", 24))
    var duration := float(job.get("duration", 8.0))
    if width < 180 or width > 1080 or height < 320 or height > 1920:
        await _fail_job("La resolución permitida es de 180x320 a 1080x1920.")
        return
    if absf(float(width) / float(height) - 9.0 / 16.0) > 0.002:
        await _fail_job("La salida debe mantener el formato vertical 9:16.")
        return
    if fps < 1 or fps > 30 or duration < 0.5 or duration > 30.0:
        await _fail_job("FPS o duración fuera de los límites permitidos (1–30 FPS, 0,5–30 s).")
        return

    var frame_count := int(round(duration * fps))
    if frame_count < 1 or frame_count > MAX_FRAMES:
        await _fail_job("La secuencia supera el máximo de 900 fotogramas.")
        return

    _status.text = "Cargando personaje 3D…"
    _clear_world()
    _viewport.size = Vector2i(width, height)

    var gltf_document := GLTFDocument.new()
    var gltf_state := GLTFState.new()
    var import_error := gltf_document.append_from_buffer(glb_bytes, "", gltf_state)
    if import_error != OK:
        await _fail_job("Godot no pudo importar el GLB: %s" % error_string(import_error))
        return

    var character := gltf_document.generate_scene(gltf_state)
    if character == null:
        await _fail_job("Godot no pudo crear la escena del personaje.")
        return
    _world_root.add_child(character)

    var facial_targets := FacialAnimation.collect_targets(character)
    var facial_timeline: Array = job.get("facial_timeline", [])
    if typeof(job.get("facial_timeline", [])) != TYPE_ARRAY:
        await _fail_job("La línea temporal facial debe ser una lista de cues.")
        return
    for cue in facial_timeline:
        if typeof(cue) != TYPE_DICTIONARY or not cue.has("start") or not cue.has("end") or not cue.has("viseme"):
            await _fail_job("Cada cue facial debe incluir start, end y viseme.")
            return
        if float(cue["start"]) < 0.0 or float(cue["end"]) <= float(cue["start"]):
            await _fail_job("Los tiempos de los cues faciales no son válidos.")
            return

    var animation_player := _find_animation_player(character)
    var animation_names := PackedStringArray()
    if animation_player != null:
        animation_names = animation_player.get_animation_list()

    var requested_animation := str(job.get("animation", "")).strip_edges()
    var selected_animation := ""
    if not requested_animation.is_empty():
        if animation_player == null or not animation_names.has(requested_animation):
            await _fail_job("No existe la animación solicitada. Disponibles: %s" % ", ".join(animation_names))
            return
        selected_animation = requested_animation
    elif not animation_names.is_empty():
        selected_animation = animation_names[0]

    _create_lighting_and_camera(character)
    await get_tree().process_frame

    var ready_message := {
        "type": "ready",
        "protocol_version": 1,
        "engine_version": Engine.get_version_info(),
        "gpu_vendor": RenderingServer.get_video_adapter_vendor(),
        "gpu_name": RenderingServer.get_video_adapter_name(),
        "renderer": str(ProjectSettings.get_setting("rendering/renderer/rendering_method.mobile", "mobile")),
        "animation_names": animation_names,
        "selected_animation": selected_animation,
        "facial_mesh_count": facial_targets.size(),
        "facial_cue_count": facial_timeline.size(),
        "frame_count": frame_count,
        "width": width,
        "height": height
    }
    if not _send_line(ready_message):
        _reset_peer()
        _busy = false
        return

    _status.text = "Renderizando %d fotogramas · %s" % [frame_count, selected_animation if not selected_animation.is_empty() else "estático"]
    var animation_length := 0.0
    if animation_player != null and not selected_animation.is_empty():
        animation_player.play(selected_animation)
        animation_length = maxf(animation_player.get_animation(selected_animation).length, 0.001)

    for frame_index in range(frame_count):
        if animation_player != null and not selected_animation.is_empty():
            var animation_time := fposmod(float(frame_index) / float(fps), animation_length)
            animation_player.seek(animation_time, true)
        FacialAnimation.apply_timeline(facial_targets, facial_timeline, float(frame_index) / float(fps))
        await RenderingServer.frame_post_draw

        var image := _viewport.get_texture().get_image()
        if image == null or image.is_empty():
            await _fail_job("Godot devolvió un fotograma vacío.", true)
            return
        var png := image.save_png_to_buffer()
        if png.is_empty():
            await _fail_job("No se pudo codificar un fotograma PNG.", true)
            return

        _peer.put_32(png.size())
        var send_error := _peer.put_data(png)
        if send_error != OK:
            _reset_peer()
            _busy = false
            return
        if frame_index % maxi(1, fps) == 0:
            _status.text = "Renderizando · %d/%d" % [frame_index + 1, frame_count]

    _peer.put_32(0)
    _send_line({"type": "complete", "frames_rendered": frame_count})
    _status.text = "Trabajo terminado · %d fotogramas" % frame_count
    _clear_world()
    await get_tree().process_frame
    _reset_peer()
    _busy = false


func _find_animation_player(node: Node) -> AnimationPlayer:
    if node is AnimationPlayer:
        return node as AnimationPlayer
    for child in node.get_children():
        var found := _find_animation_player(child)
        if found != null:
            return found
    return null


func _create_lighting_and_camera(character: Node) -> void:
    var environment_node := WorldEnvironment.new()
    var environment := Environment.new()
    environment.background_mode = Environment.BG_COLOR
    environment.background_color = Color(0.025, 0.035, 0.055, 1.0)
    environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
    environment.ambient_light_color = Color(0.72, 0.76, 0.84)
    environment.ambient_light_energy = 0.72
    environment.ambient_light_sky_contribution = 0.0
    environment.tonemap_mode = Environment.TONE_MAPPER_FILMIC
    environment.tonemap_exposure = 1.0
    # Mobile SDR clamps this reference to 2.0 or lower.
    environment.tonemap_white = 2.0
    environment.adjustment_enabled = true
    environment.adjustment_brightness = 1.0
    environment.adjustment_contrast = 1.04
    environment.adjustment_saturation = 1.05
    environment_node.environment = environment
    _world_root.add_child(environment_node)

    var key_light := DirectionalLight3D.new()
    key_light.rotation_degrees = Vector3(-32.0, -24.0, 0.0)
    key_light.light_energy = 1.8
    key_light.shadow_enabled = true
    key_light.shadow_bias = 0.04
    key_light.shadow_normal_bias = 1.0
    _world_root.add_child(key_light)

    var fill_light := DirectionalLight3D.new()
    fill_light.rotation_degrees = Vector3(-12.0, 145.0, 0.0)
    fill_light.light_energy = 0.45
    fill_light.shadow_enabled = false
    _world_root.add_child(fill_light)

    var rim_light := DirectionalLight3D.new()
    rim_light.rotation_degrees = Vector3(-8.0, 205.0, 0.0)
    rim_light.light_color = Color(0.72, 0.82, 1.0)
    rim_light.light_energy = 0.8
    rim_light.shadow_enabled = false
    _world_root.add_child(rim_light)

    var camera := Camera3D.new()
    camera.fov = 35.0
    camera.near = 0.03
    camera.far = 1000.0
    _world_root.add_child(camera)

    var bounds: Array[AABB] = []
    _collect_mesh_bounds(character, bounds)
    var center := Vector3(0.0, 1.0, 0.0)
    var model_height := 1.8
    var floor_y := 0.0
    if not bounds.is_empty():
        var merged := bounds[0]
        for index in range(1, bounds.size()):
            merged = merged.merge(bounds[index])
        center = merged.get_center()
        model_height = maxf(merged.size.y, 0.5)
        floor_y = merged.position.y

    # Neutral studio floor gives the character a visual anchor and receives the key shadow.
    var floor_mesh := PlaneMesh.new()
    floor_mesh.size = Vector2(30.0, 30.0)
    var floor_material := StandardMaterial3D.new()
    floor_material.albedo_color = Color(0.055, 0.065, 0.085, 1.0)
    floor_material.roughness = 0.92
    floor_mesh.material = floor_material
    var floor_instance := MeshInstance3D.new()
    floor_instance.mesh = floor_mesh
    floor_instance.position = Vector3(center.x, floor_y - 0.015, center.z)
    _world_root.add_child(floor_instance)

    camera.position = center + Vector3(0.0, model_height * 0.10, model_height * 2.8)
    camera.look_at(center, Vector3.UP)
    camera.current = true


func _collect_mesh_bounds(node: Node, output: Array[AABB]) -> void:
    if node is MeshInstance3D:
        var mesh_instance := node as MeshInstance3D
        if mesh_instance.mesh != null:
            output.append(mesh_instance.global_transform * mesh_instance.get_aabb())
    for child in node.get_children():
        _collect_mesh_bounds(child, output)


func _clear_world() -> void:
    for child in _world_root.get_children():
        child.queue_free()


func _send_line(payload: Dictionary) -> bool:
    if _peer == null or _peer.get_status() != StreamPeerTCP.STATUS_CONNECTED:
        return false
    return _peer.put_data((JSON.stringify(payload) + "\n").to_utf8_buffer()) == OK


func _send_error(message: String) -> void:
    _send_line({"type": "error", "message": message})
    _reset_peer()


func _fail_job(message: String, frame_stream_started: bool = false) -> void:
    if _peer != null and _peer.get_status() == StreamPeerTCP.STATUS_CONNECTED:
        if frame_stream_started:
            _peer.put_32(0)
        _send_line({"type": "error", "message": message})
    _status.text = "Error: " + message
    _clear_world()
    await get_tree().process_frame
    _reset_peer()
    _busy = false


func _reset_peer() -> void:
    if _peer != null:
        _peer.disconnect_from_host()
    _peer = null
    _receive_buffer.clear()
