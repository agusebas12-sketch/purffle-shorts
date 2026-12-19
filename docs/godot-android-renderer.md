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
- reusable `Cinematic Mobile v1` profile: 2x MSAA + SMAA, full-resolution 3D scale, filmic SDR tonemapping, restrained color grading, ambient/key/fill/rim lighting, and a neutral shadow-catching studio floor;
- package identifier `com.purffle.godotrenderer` when exported as an APK.

The Android export must include the INTERNET permission because the worker uses a loopback TCP socket.

## Cinematic Mobile v1 profile

The worker applies a general-purpose portrait character look to each imported GLB without changing its source materials or animation:

- 2x MSAA plus SMAA for cleaner geometry edges without temporal ghosting; 3D render scale remains 1.0 so the image is not internally downscaled.
- Filmic tonemapping configured for Mobile SDR, with subtle contrast/saturation adjustments.
- Soft ambient fill plus directional key, fill, and cool rim lights; only the key light casts real-time shadows to limit GPU cost.
- A matte neutral studio floor is placed at the character bounds' feet so the subject is grounded and can receive the key shadow.
- Camera framing is still derived from the imported mesh bounds and remains portrait 9:16.

This is a rendering/presentation profile, not a model-quality generator: it cannot add missing facial detail, hair geometry, textures, rigging, or better animation to a low-detail GLB. The profile must be visually checked on the target Adreno device before being enabled for production. Mobile antialiasing and renderer trade-offs follow the [Godot 4.8 documentation](https://docs.godotengine.org/en/4.8/tutorials/3d/3d_antialiasing.html) and [renderer overview](https://docs.godotengine.org/en/4.8/tutorials/rendering/renderers.html). Keep the worker app open while Purffle submits a render job. The Python bridge first tries to connect to an already-running worker; it can also request Android to launch the exported package when `am` is available.

## Purffle command

```bash
purffle-shorts series render-godot \
  --model /path/to/character.glb \
  --animation Walk \
  --duration 8 \
  --fps 24 \
  --width 1080 \
  --height 1920 \
  --output output/scene.mp4
```

Optional `--audio path/to/scene.wav` muxes a soundtrack after video rendering. The first implementation renders at most 30 seconds per job (900 frames), up to 1080x1920, 30 FPS, and 48 MiB per GLB. Longer episodes should be rendered as independently validated shots and assembled by Purffle's existing FFmpeg pipeline.

If the worker is already running inside the Godot Android Editor, use `--no-launch` to skip the APK launch attempt:

```bash
purffle-shorts series render-godot --model /path/to/character.glb --animation Walk --duration 4 --fps 12 --width 360 --height 640 --output output/test.mp4 --no-launch
```

## Facial morph / viseme timeline (first implementation)

The Android worker now discovers imported GLTF blend shapes on every `MeshInstance3D` and can drive them from an optional, time-coded `facial_timeline` in the render job. It includes conservative ARKit-style presets for A/E/I/O/U, closed-lip M/B/P, F/V, L, S/CH, N and R. Unsupported blend-shape names are skipped safely, so a model without facial morphs still renders normally.

The Python bridge accepts `facial_timeline=[{"start":0.0,"end":0.12,"viseme":"M"},{"start":0.12,"end":0.28,"viseme":"A","weight":0.8}]` in `render_android_scene(...)`. Cues must be ordered, non-overlapping is recommended, bounded by the shot duration, and use weights from 0 to 1. The renderer applies short eased transitions at cue edges.

The CLI accepts the same cues from a JSON file:
```json
[
  {"start": 0.00, "end": 0.12, "viseme": "M"},
  {"start": 0.12, "end": 0.28, "viseme": "A", "weight": 0.8},
  {"start": 0.28, "end": 0.44, "viseme": "O"}
]
```

Pass it with `--facial-timeline visemes.json` alongside `--audio dialogue.wav`. These example timings are illustrative only; they are not aligned to a real recording.

### Spanish dialogue audio → visemes (offline)

For a known Spanish transcript, Purffle can build a first-pass mouth timeline against the **measured duration of the local audio file**. No speech or transcript is sent to a remote service:

```bash
purffle-shorts series render-godot \\
  --model /path/to/character.glb \\
  --duration 8 --audio dialogue.wav \\
  --dialogue-text dialogue.txt \\
  --output scene-with-dialogue.mp4
```

This maps Spanish spelling to broad mouth shapes (vowels, closed lips, F/V, L, S/CH, N/R), distributes them across the audio duration, and leaves rests around punctuation. It is an approximate grapheme-based alignment, **not phoneme recognition**; coarticulation, speaking rate and pauses inside words are not measured. For better timing, provide a JSON array with one measured word interval per transcript word:

```json
[
  {"word": "Hola", "start": 0.32, "end": 0.78},
  {"word": "mundo", "start": 0.91, "end": 1.55}
]
```

Add `--word-timings word-times.json` to use those timestamps. Times are seconds relative to the beginning of the audio; words must match the transcript in order and intervals must not overlap. These timestamps can come from a local forced aligner or be authored/reviewed. Without them, the deterministic estimate is suitable for a first visual test, not a claim of accurate phoneme-level lip sync. `--dialogue-text` requires `--audio` and cannot be combined with `--facial-timeline`.

**Important boundary:** this is a viseme playback controller, not a speech recognizer or phoneme aligner. Purffle must still produce accurate cue timestamps from the final synthesized dialogue audio (or accept authored timestamps). The current preset weights are generic starting values and require visual calibration on Sophia on the Realme before being considered production-ready. Facial expressions, gaze, blink scheduling, body-action blending and multi-shot 40/60-second assembly remain separate follow-up work. The original GLB is read-only and never rewritten.

## Current validation boundary

The Python bridge is covered by a local TCP/FFmpeg integration test using synthetic PNG frames. This validates framing, transport, encoding, and MP4 checks; it does **not** prove that the Android GPU rendered a real character. That requires running this project on the Realme and submitting a real GLB such as the Elena test model. The first on-device benchmark must record the GPU adapter reported by Godot, actual render time, output dimensions, and thermal/memory behaviour.

This is an optional backend. It does not replace the current 2D renderer, the existing dialogue/audio pipeline, or any open scene-rendering work. It does not automatically create human-quality models, rigs, acting, or animation; the GLB must already contain a usable rig and animation.
