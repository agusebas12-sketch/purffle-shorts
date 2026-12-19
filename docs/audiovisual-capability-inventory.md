# Audiovisual capability inventory

Run:

    purffle-shorts series capabilities
    purffle-shorts series capabilities --json
    purffle-shorts series plan-shot --manifest shot-plan.json

The inventory command is read-only. It checks only local executable/module availability (FFmpeg, FFprobe and Pillow). It does not open Android apps, probe loopback services, call hosted APIs, reserve provider quota, generate media, download models or publish.

## Capability states

- **Ready** means the local code path and its basic runtime dependencies are present. It does not certify output quality.
- **Implemented, assets required** means the code exists but needs authored manifests, artwork, rigs, voices or other inputs before a job can run.
- **Optional, not probed** means an external local app/server may provide the capability, but this command deliberately does not test whether it is running or whether a model is loaded.
- **Experimental, separate PR** means the implementation is not part of the current base branch and must not be selected by the default planner.
- **Experimental, disabled** means the path is remote and cannot be treated as a free or production-ready default.

The report distinguishes available=true, false and null:
- true: the required local runtime is present for that method.
- false: the method is not enabled/integrated in this branch, or required local tools are missing.
- null: availability depends on authored episode assets or a separately running service that was not probed.

## Current methods and limits

| Method | Execution | Current boundary |
|---|---|---|
| Existing source media + FFmpeg assembly | Local/offline | Assembles supplied media; does not create missing footage. |
| Still image + camera motion | Local/offline | Moves image/camera, not a human body. |
| Authored layered 2D rig | Local/offline | Basic articulation; needs prepared body-part artwork, pivots, attachments and keyframes. |
| Dialogue scene render | Local/offline | Requires voice/audio and per-speaker mouth rigs; visemes are approximate, not phoneme-aligned. |
| Local Dream image generation | Android local | Requires app/model/runtime; quality and performance are not inferred by this inventory. |
| ComfyUI image generation | Local by default | Requires a user-provided workflow and already-installed model. |
| Godot Android rigged 3D | Android GPU | Experimental separate PR #92; consumes existing GLB/animation and is not yet approved for production. |
| Hosted video generation | Remote | Experimental, disabled by default, may be paid or quota-limited. |

## Safety and quality

Local/offline is the default. Remote generation requires explicit per-run approval and a verified cost/quota limit. Model downloads are never automatic. Asset approval, visual/audio review and explicit publication approval remain separate gates. A passing inventory or unit test is not a quality benchmark; representative output must be rendered and reviewed on the actual device.


## Deterministic shot planning

The plan-shot command reads a JSON manifest and returns a plan; it does not render or generate anything. Example:

    {
      "preferred_methods": [
        "layered_2d_rig_animation",
        "still_image_camera_motion",
        "source_media_assembly"
      ],
      "assets": {
        "approved_2d_rig": true,
        "approved_still": true,
        "source_media": false
      }
    }

Asset flags must be explicit booleans. A missing flag is treated as unconfirmed. The planner respects the preference order but selects a method only when its capability is positively available and all method-specific assets are confirmed. Unknown/unprobed and disabled methods are rejected, not attempted. A blocked plan exits with status 1; malformed input exits with status 2. A successful plan exits with status 0. No provider is started and no media is created.

The low-level planner above accepts an explicit shot JSON. For real series work, use the episode-aware command:

    purffle-shorts series plan-episode --series-file /path/to/series.json --number 1
    purffle-shorts series plan-episode --series-file /path/to/series.json --number 1 --production-dir /path/to/episode/production

This command reads the validated series/episode model and connects it to the production pack's `asset-manifest.json`, `motion-manifest.json`, `audio-plan.json` and the series-level `qwen3-voice-registry.json`. For every scene it follows the actual background, character sprite and facial-variant paths referenced by the motion manifest, then requires each image to be declared in the asset manifest, explicitly approved, present, decodable and contained in the production directory. Local Dream assets additionally require `approval_status=approved`, `generated_path` and an intact SHA-256. It checks dialogue scene numbers and speaker IDs against the motion/audio manifests, verifies each used speaker's Qwen3 identity and reference WAV (mono, 24 kHz, PCM 16-bit), and checks any declared music/effect files. It reports per-scene render inputs, visual readiness, audio readiness and the combined `inputs_ready` result. The command does not synthesize voices or inspect Qwen3 model/binary configuration; that runtime remains explicitly unprobed. It never treats a still keyframe alone as proof that the full scene package is renderable.

The command is read-only, does not load environment credentials or initialize logging, and never generates media, changes manifests, or publishes. Exit status is 0 only when all referenced visual assets and audio inputs are ready; 1 when any required input is blocked; and 2 for invalid input or missing project/production data. Human review remains mandatory.


## Reproducible local render benchmark

Run a short, deterministic portrait render on the device that will actually produce videos:

    purffle-shorts series benchmark --output-dir /tmp/purffle-benchmark

Defaults are 360×640 at 12 FPS for 3 seconds. The command creates a fresh synthetic 2D rig package, renders `preview.mp4` locally, validates it with FFprobe, extracts three sample frames, checks that visible pixel differences exist, and writes `benchmark-report.json`. The report records codec, dimensions, FPS, duration, frame count, file size, SHA-256, FFmpeg version, end-to-end wall time and frame-difference measurements. Use a new output directory for each run; existing assets and reports are never overwritten.

This benchmark deliberately uses schematic generated artwork. It verifies the local rig/render/encode path and produces comparable measurements; it does **not** certify character-art quality, natural acting, audio quality, sustained device performance, peak memory or thermal behavior. Those require a representative creator-approved scene and review on the actual device. CI tests only the report logic with mocked FFmpeg/FFprobe; they never render media or call providers. No network service, hosted inference, model download, quota, upload or publication is used.
