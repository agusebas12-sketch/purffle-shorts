# Native Android renderer (Godot 4.8)

Purffle can delegate a short 3D scene to a Godot application running **natively on Android**. The project is configured for the Mobile renderer and Vulkan on Android; it does not use Debian's VirGL/ANGLE layer.

## Architecture

1. Purffle's Python process reads a binary GLB and a small render request.
2. The Android Godot worker accepts one loopback TCP job on `127.0.0.1:43171`.
3. Godot imports the GLB at runtime with `GLTFDocument`, discovers its `AnimationPlayer`, and renders a portrait `SubViewport`.
4. Each PNG frame is streamed back over the same local connection.
5. Purffle pipes those frames into FFmpeg and validates the resulting MP4 with FFprobe. Optional audio is muxed locally.
6. No publishing, upload, hosted inference, or approved production asset replacement occurs.

The socket binds only to loopback, not the Wi-Fi/LAN interface. The protocol is versioned and limits GLB size, duration, resolution, frame rate, and frame count.

## Android project

Open `android/godot-renderer/project.godot` with Godot 4.8. Run the project on the Android device (not in Debian). The project uses:

- Godot 4.8;
- Mobile renderer;
- Vulkan Android rendering driver;
- portrait 9:16 viewport;
- package identifier `com.purffle.godotrenderer` when exported as an APK.

The Android export must include the INTERNET permission because the worker uses a loopback TCP socket. Keep the worker app open while Purffle submits a render job. The Python bridge first tries to connect to an already-running worker; it can also request Android to launch the exported package when `am` is available.

## Purffle command

```bash
purffle-shorts series render-godot \
  --model /path/to/character.glb \
  --animation Walk \
  --duration 8 \
  --fps 24 \
  --width 720 \
  --height 1280 \
  --output output/scene.mp4
```

Optional `--audio path/to/scene.wav` muxes a soundtrack after video rendering. The first implementation renders at most 30 seconds per job (900 frames), up to 720x1280, 30 FPS, and 48 MiB per GLB. Longer episodes should be rendered as independently validated shots and assembled by Purffle's existing FFmpeg pipeline.

If the worker is already running inside the Godot Android Editor, use `--no-launch` to skip the APK launch attempt:

```bash
purffle-shorts series render-godot --model /path/to/character.glb --animation Walk --duration 4 --fps 12 --width 360 --height 640 --output output/test.mp4 --no-launch
```

## Current validation boundary

The Python bridge is covered by a local TCP/FFmpeg integration test using synthetic PNG frames. This validates framing, transport, encoding, and MP4 checks; it does **not** prove that the Android GPU rendered a real character. That requires running this project on the Realme and submitting a real GLB such as the Elena test model. The first on-device benchmark must record the GPU adapter reported by Godot, actual render time, output dimensions, and thermal/memory behaviour.

This is an optional backend. It does not replace the current 2D renderer, the existing dialogue/audio pipeline, or any open scene-rendering work. It does not automatically create human-quality models, rigs, acting, or animation; the GLB must already contain a usable rig and animation.
