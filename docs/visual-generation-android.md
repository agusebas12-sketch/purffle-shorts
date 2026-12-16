# Android-first visual generation: repository audit

## Audited baseline

This audit was performed against `feature/animated-series-studio` after the Qwen3-TTS integration.

- `purffle_shorts/series_studio.py` exports original anime style guidance, character reference/sprite prompts, scene background prompts, asset manifests and motion manifests. These are production instructions and file slots; they are not generated artwork.
- `purffle_shorts/visuals.py` currently contains two image-generation adapters:
  - ComfyUI HTTP API. It can target a local endpoint, but it requires a separately installed ComfyUI server and a compatible workflow. It is not an Android-native inference runtime and its model/runtime footprint depends on the chosen workflow.
  - Cloudflare Workers AI FLUX.1 Schnell. This is hosted inference, not offline/local generation. An advertised free allowance is not a guarantee of zero cost for every account or every use.
- `purffle_shorts/motion.py` renders real frame-by-frame 2D cut-out layer movement from supplied PNGs, with keyframed position/scale/rotation and expression-state swaps. It does not generate character artwork, full-body motion, skeletal animation or phoneme-accurate lip-sync.
- `purffle_shorts/series_production.py` connects the asset, motion, audio and render stages. The final episode renderer is an assembly pipeline, not a generative video model.

## Safety corrections in this change

- Calling `series visuals` without `--provider` now performs offline preflight only. It never silently chooses Cloudflare.
- Actual generation requires an explicit provider selection. Cloudflare remains a hosted adapter and is not the default.
- Both image adapters preflight all pending output paths and refuse to overwrite any existing PNG, even if a stale manifest still labels that asset as pending.
- The overwrite check runs before the first provider request; Cloudflare also checks before reserving its local usage allowance.
- Tests use mocked providers and temporary directories. CI does not generate real artwork, download models, call hosted inference, or render an episode.

## Android feasibility gate (not yet passed)

The repository does not currently contain a verified Android-native image or generative-video runtime for the creator's Redmi Note 15 Pro+ 5G. The Qwen3-TTS Base model working locally proves the audio path only; it does not establish that diffusion or video-generation models will fit the phone's RAM, storage, accelerator drivers, thermal envelope or available Android/proot runtimes.

Do not select or download multi-gigabyte visual model weights until the actual device/runtime has been checked. The next implementation gate is to identify the exact chipset/GPU and usable accelerator APIs, available internal storage, Android/Termux ABI support, and candidate model licences/weight sizes. Then benchmark a small image-only inference path before considering video generation.

## Planned implementation sequence

1. **Provider contract and hardware gate:** formalize provider capabilities (local/hosted, image/video, reference-image and seed support, licence, model size, RAM/storage/runtime requirements, cost class) and reject unsupported device/model combinations before download.
2. **First local image path:** choose a model/runtime only after the Redmi compatibility check; implement resumable jobs, immutable output paths, SHA-256 provenance, prompt/model/seed metadata and explicit human approval.
3. **Character consistency:** build reusable model sheets and approved references for Mara, Teo, Inés and Madre from original project assets only. Preserve clothing, silhouette, proportions, palette and facial identity. Never train on third-party or unconsented likenesses.
4. **Motion/video path:** distinguish generated video from the existing deterministic 2D layer renderer. Evaluate actual video models separately; do not describe Ken Burns or cut-out movement as AI-generated video.
5. **Episode integration:** connect only approved assets to the existing manifests and renderer. Resume only missing/rejected jobs; never replace approved assets automatically.

## Defaults and prohibitions

- Local/offline and zero-cost remain the default.
- Hosted adapters remain opt-in and must clearly disclose their provider and possible account-level usage/cost.
- No Cloudflare Workers AI, ComfyUI installation, model download, visual generation, full episode render, upload or publishing is performed by this audit or its tests.
- E001 V2 audio, E001–E005 scripts, approved voice assets, model files and local backups remain outside this change.
