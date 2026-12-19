extends RefCounted
class_name PurffleFacialAnimation

# ARKit-compatible viseme presets. Values are deliberately conservative; the
# final mapping must be visually calibrated against the imported character.
const VISEMES := {
    "REST": {},
    "SIL": {},
    "A": {"jawOpen": 0.68, "mouthLowerDownLeft": 0.16, "mouthLowerDownRight": 0.16},
    "E": {"jawOpen": 0.28, "mouthStretchLeft": 0.32, "mouthStretchRight": 0.32, "mouthSmileLeft": 0.12, "mouthSmileRight": 0.12},
    "I": {"jawOpen": 0.14, "mouthStretchLeft": 0.25, "mouthStretchRight": 0.25, "mouthSmileLeft": 0.2, "mouthSmileRight": 0.2},
    "O": {"jawOpen": 0.38, "mouthFunnel": 0.68, "mouthPucker": 0.22},
    "U": {"jawOpen": 0.16, "mouthPucker": 0.72, "mouthFunnel": 0.35},
    "M": {"mouthClose": 0.82},
    "B": {"mouthClose": 0.78},
    "P": {"mouthClose": 0.82},
    "F": {"mouthLowerDownLeft": 0.28, "mouthLowerDownRight": 0.28, "mouthUpperUpLeft": 0.16, "mouthUpperUpRight": 0.16},
    "V": {"mouthLowerDownLeft": 0.24, "mouthLowerDownRight": 0.24, "mouthUpperUpLeft": 0.14, "mouthUpperUpRight": 0.14},
    "L": {"jawOpen": 0.24, "mouthUpperUpLeft": 0.12, "mouthUpperUpRight": 0.12},
    "S": {"jawOpen": 0.12, "mouthStretchLeft": 0.16, "mouthStretchRight": 0.16},
    "CH": {"jawOpen": 0.2, "mouthFunnel": 0.18, "mouthStretchLeft": 0.12, "mouthStretchRight": 0.12},
    "N": {"jawOpen": 0.12, "mouthClose": 0.18},
    "R": {"jawOpen": 0.2, "mouthPucker": 0.12}
}


static func collect_targets(root: Node) -> Array[Dictionary]:
    var result: Array[Dictionary] = []
    _collect_recursive(root, result)
    return result


static func _collect_recursive(node: Node, output: Array[Dictionary]) -> void:
    if node is MeshInstance3D:
        var mesh_instance := node as MeshInstance3D
        if mesh_instance.mesh != null:
            var indices: Dictionary = {}
            for index in range(mesh_instance.mesh.get_blend_shape_count()):
                indices[String(mesh_instance.mesh.get_blend_shape_name(index))] = index
            if not indices.is_empty():
                output.append({"mesh": mesh_instance, "indices": indices})
    for child in node.get_children():
        _collect_recursive(child, output)


static func apply_timeline(targets: Array[Dictionary], timeline: Array, time_seconds: float) -> void:
    for target in targets:
        var mesh_instance: MeshInstance3D = target["mesh"]
        var indices: Dictionary = target["indices"]
        for blend_name in indices:
            mesh_instance.set_blend_shape_value(int(indices[blend_name]), 0.0)

    var selected_weights: Dictionary = {}
    var selected_strength := 0.0
    for cue in timeline:
        if typeof(cue) != TYPE_DICTIONARY:
            continue
        var start := float(cue.get("start", -1.0))
        var finish := float(cue.get("end", -1.0))
        if finish <= start or time_seconds < start or time_seconds > finish:
            continue
        var duration := finish - start
        var fade := minf(0.035, duration * 0.25)
        var envelope := 1.0
        if fade > 0.0:
            envelope = minf(clampf((time_seconds - start) / fade, 0.0, 1.0), clampf((finish - time_seconds) / fade, 0.0, 1.0))
            envelope = envelope * envelope * (3.0 - 2.0 * envelope)
        var strength := envelope * clampf(float(cue.get("weight", 1.0)), 0.0, 1.0)
        if strength > selected_strength:
            selected_strength = strength
            var viseme := str(cue.get("viseme", "REST")).to_upper()
            selected_weights = VISEMES.get(viseme, {})

    if selected_strength <= 0.0:
        return
    for target in targets:
        var mesh_instance: MeshInstance3D = target["mesh"]
        var indices: Dictionary = target["indices"]
        for blend_name in selected_weights:
            if indices.has(blend_name):
                mesh_instance.set_blend_shape_value(int(indices[blend_name]), float(selected_weights[blend_name]) * selected_strength)
