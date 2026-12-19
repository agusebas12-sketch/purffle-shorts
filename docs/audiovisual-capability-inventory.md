# Audiovisual capability inventory

Run:

    purffle-shorts series capabilities
    purffle-shorts series capabilities --json

This command is a read-only inventory. It checks only local executable/module availability (FFmpeg, FFprobe and Pillow). It does not open Android apps, probe loopback services, call hosted APIs, reserve provider quota, generate media, download models or publish.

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
