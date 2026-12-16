# Purffle Animated Series Studio — architecture

## Product contract

Purffle is an original short-form animated-series studio. Every story is serialized into seasons of at least five short vertical episodes (9:16), each designed for roughly 30–60 seconds. It supports every story genre and a visual direction selected per story. A series may use anime, 2D, stylized 3D, manhwa/comic, cinematic or mixed art direction. No fruit characters, no Roblox-specific art direction, and no imitation of protected franchises or existing characters.

## Production pipeline

1. **Series brief** — title, premise, genre mix, language and audience. Every deliverable is a short vertical episode (9:16).
2. **World bible** — setting, timeline, rules, geography, factions, terminology and canon constraints.
3. **Character bible** — stable IDs, names, roles, personality, visual description, voice direction, relationships and continuity notes.
4. **Season planner** — season objective, episode arcs, reveals, pacing and a canon timeline.
5. **Episode writer** — scene-by-scene screenplay with dialogue, action, shot intent, duration and references to existing character/world IDs.
6. **Continuity review** — validate facts against prior episodes and flag contradictions before production.
7. **Art direction** — per-series style guide, palette, model sheets, environment references and prompt templates.
8. **Scene production** — create/reuse backgrounds, character poses, shot assets and motion instructions through pluggable providers.
9. **Audio** — character voice assignment, dialogue timing, narration, music and sound effects.
10. **Assembly** — render each short vertical episode (initial target 30–60 seconds) as one chapter in a continuing story.
11. **Quality gate** — inspect continuity, subtitles, audio levels, aspect ratio, rights/safety and render integrity.
12. **Distribution preparation** — export metadata and assets. Existing YouTube/Instagram/TikTok integrations remain isolated from creative generation.

## Target architecture

- `SeriesProject`: durable project metadata and selected formats.
- `WorldBible`: canon rules, places, timeline, factions and glossary.
- `Character`: stable character identity and appearance/voice references.
- `SeasonPlan`: episode order, arcs, cliffhangers and planned reveals.
- `Episode`: screenplay, scene list, continuity references and deliverable state.
- `StyleProfile`: medium, palette, line/render treatment, camera language and negative constraints.
- `AssetRegistry`: immutable asset IDs, hashes, provenance, licenses and character/style references.
- `SceneEngine`: provider-neutral scene/shot descriptions and asset selection.
- `VoiceEngine`: voice casting, dialogue synthesis and timing.
- `RenderEngine`: 9:16 vertical short episodes only.
- `ContinuityEngine`: canon retrieval and contradiction checks.
- `DistributionAdapter`: platform-specific packaging, not story authoring.

The implemented foundations in `purffle_shorts/series.py` provide validated, serializable series, world bible, character, season, episode and scene records; atomic JSON persistence; season/episode management; and screenplay-manifest export. The dashboard now links to a standalone browser-based Series Lab (`/static/series-studio.html`) for editing a series bible, cast, seasons, episodes and scenes, saving locally in the browser, importing/exporting JSON and downloading storyboard/production manifests. `purffle_shorts/series_studio.py` adds per-style art-direction guides, canon/continuity reports, production quality checks and offline production-pack export (storyboard, scene/character asset prompts, voice plan and handoff manifests). The CLI exposes `series init`, `list`, `season-add`, `episode-add`, `episode-list`, `outline`, `screenplay`, `quality-check`, `production-pack` and `render`. The offline `story_engine.py` creates editable, genre-aware beat sheets with timed scene slots for vertical shorts, plus prior-episode canon context. The Series Lab UI includes the same offline outline workflow and downloads a JSON beat sheet. It is an outline engine, not a finished dialogue writer, and makes no external AI/API calls. The render command uses the existing FFmpeg/voice pipeline and supplied scene PNGs. It uses the free Edge/system fallback unless a series voice registry selects a configured local engine such as Qwen3-TTS Base ICL; Qwen3 requires locally installed model files and approved per-character synthetic references. It always forces upload off. It applies Ken Burns camera movement to supplied stills, so this is animated editing rather than full character-motion synthesis. It does not generate final images or full character-motion footage.

## Storage layout

```text
data/series/<series-slug>/
  series.json
  world-bible.json
  style-profile.json
  characters/<character-id>.json
  seasons/season-01.json
  episodes/episode-001/
    screenplay.json
    continuity-report.json
    assets/
    audio/
    renders/
      short-9x16.mp4
```

Project files are durable source-of-truth data. Generated media is stored separately and can be rebuilt from its manifests. Existing SQLite video history remains intact; series data should not be mixed into upload history.

## Implementation milestones

- **M1 — project model:** series/character/episode schema, validation, persistence and tests. (Implemented.)
- **M2 — creative planning:** world bible, season planner, scene/dialogue schema, episode CLI and screenplay-manifest export. (Implemented in this PR.)
- **M2b — Studio UI and assisted writing:** visual project editor and season/episode planner UI (implemented); offline genre-aware timed beat-sheet engine (implemented); optional full screenplay writer with scene/dialogue validation (implemented in this PR; local Ollama by default, remote providers require an explicit flag).
- **M3 — visual production:** style profiles, character reference sheets, asset registry and pluggable image/animation backends.
- **M4 — audio and editing:** stable voice casting, dialogue timing, music/SFX, chapter assembly and bespoke short edits.
- **M5 — continuity and quality:** canon checks, episode state machine, resumable production and human approval.
- **M6 — distribution:** reuse current integrations behind explicit approval gates; TikTok remains inbox/drafts only.

## Operational safeguards

- No changes to GitHub secrets, OAuth credentials, Supabase or Render configuration.
- No workflow dispatches or real uploads as part of creative development.
- The legacy Daily Spanish Short workflow is disabled on this branch: its schedule and publishing steps are removed, and manual invocation exits safely. This change must be merged before the default-branch schedule is actually disabled.
- Do not merge the existing Roblox-style PR as-is. Reuse concepts only after replacing its art direction and validating the new project model.
- Provider adapters must declare cost and local/offline capability. Free/local is the default; paid APIs require explicit opt-in.
- Never publish an episode that has not passed the quality gate and explicit release approval.


## Render an episode from supplied artwork

1. Export a package:
   `purffle-shorts series production-pack --series <slug> --number 1`
2. Create one original scene image for every scene at the exact `suggested_path` listed in `asset-manifest.json` (PNG).
3. Render a vertical episode:
   `purffle-shorts series render --series <slug> --number 1 --format short`
4. No horizontal chapter is produced: Purffle delivers vertical 9:16 Shorts only.

The renderer does not call an LLM or paid image API, and it never uploads. Each scene still is given a Ken Burns camera move, captions and narration. Full character animation and generated art are separate future engines; the renderer will not pretend still images are character animation.

## Full screenplay writing (local-first)

Create the series and episode using the existing `series init` and `episode-add` commands, then run:

```bash
purffle-shorts series write --series <slug> --number 1 --format short
```

The writer uses Ollama locally (`llama3.1` by default), with no paid API call or automatic remote fallback. Install/run Ollama and pull a compatible model first. To deliberately use the remote provider configured in the environment, add `--allow-remote`; that provider may incur costs. The generated screenplay includes scene action, character dialogue, shot/camera direction, visual prompts, sound notes, timing, cliffhanger and new canon facts. It validates scene numbering, character references and duration before saving.

This is a full text screenplay and production handoff, not generated visual media. It does not create character model sheets or PNGs, animate bodies/faces, or publish. Dialogue synthesis is handled separately by the audio renderer and its configured voice engine; local Qwen3-TTS Base ICL is available when the series registry and local model paths are configured. The old daily content workflow now exits without publishing, pending merge of this PR.


## Offline 2D character-layer animation

The new `series animate` command adds a practical, free motion stage between artwork preparation and final editing. It composites transparent PNG character cut-outs over supplied scene backgrounds and interpolates per-character position, scale and rotation with eased keyframes. This produces actual frame-by-frame movement of character layers; it is not AI-generated full-body animation, skeletal rigging or lip-sync. Character art and scene backgrounds must be supplied by the creator.

Example `motion.json` (paths are relative to the manifest file):

```json
{
  "schema_version": 1,
  "width": 720,
  "height": 1280,
  "fps": 24,
  "scenes": [
    {
      "duration": 4,
      "background": "art/station.png",
      "layers": [
        {
          "sprite": "characters/lira.png",
          "keyframes": [
            {"at": 0, "x": 0.2, "y": 0.72, "scale": 1,
             "path": {"type": "quadratic", "control": [0.48, 0.28]}},
            {"at": 1, "x": 0.72, "y": 0.72, "scale": 1.08, "rotation": 3}
          ]
        }
      ]
    }
  ]
}
```

Run:

```bash
purffle-shorts series animate --manifest path/to/motion.json --output renders/scene-motion.mp4
```

A starting keyframe may optionally define `path: {"type": "quadratic", "control": [x, y]}`. The control point uses normalized canvas coordinates and bends only that segment's position along a quadratic Bézier arc; scale and rotation keep their normal eased interpolation. The last keyframe cannot define a path because it has no following segment. Omit `path` for the original straight-line movement. This is useful for jumps, leaps, dodges, falls, entrances and camera-like character blocking without adding genre-specific logic.

The renderer uses Pillow and the local FFmpeg binary. It supports 12–30 FPS, 160–1920 px dimensions and up to 15 minutes per manifest. It validates assets, durations and keyframe coverage before rendering. Every body-part, character-layer and camera keyframe can optionally set an `easing` value that controls the segment leading to the next pose: `smooth` (default, backward compatible), `linear`, `ease_in`, `ease_out`, `ease_in_out` or `hold`. `hold` keeps the current pose until the next keyframe; `ease_in` accelerates, `ease_out` decelerates, and `ease_in_out` eases both ends. The setting is shared by flat sprites, hierarchical rigs and camera tracks so character and camera timing can be authored consistently. It does not call any network service, generate artwork, add dialogue audio, upload or publish. For polished character animation, later work still needs generated/hand-authored model sheets, rigging, facial animation and dialogue synchronization.


### Integrated production handoff

Every new production pack now also includes `motion-manifest.json`. It is pre-populated with each scene background path, transparent sprite paths for the characters present in that scene, duration, and editable start/end motion keyframes. The asset manifest now requests both a character model reference and a separate transparent full-body sprite. These are prompts and file slots only; the pack does not claim that artwork has been generated.

After placing the PNG backgrounds and transparent character sprites at the exact paths listed in `asset-manifest.json`, review the motion keyframes in `motion-manifest.json` and render from the production directory:

```bash
purffle-shorts series animate --manifest motion-manifest.json --audio-timing audio-timing.json --output renders/episode-motion.mp4
```

When a Qwen3 timing JSON is available, pass it with `--audio-timing audio-timing.json`; Purffle aligns measured scene durations and character dialogue intervals before rendering, then builds approximate Spanish mouth-viseme states for the explicitly assigned speaker. This does not claim phoneme-level alignment; the final result still depends on approved facial variants and a real character rig.

The renderer rejects asset paths that escape the production directory. It is configured for short vertical episodes; each season must contain at least five planned chapters. The animation remains cut-out/layer motion; the manifest is an editable starting point, not a fully rigged character animation.


## Character dialogue soundtrack (new)

The `series audio` stage synthesizes each dialogue line using its assigned Edge TTS, optional Chatterbox or local Qwen3-TTS Base ICL voice, places lines on the episode timeline, then mixes optional local music and timed sound effects. Stable character IDs map to persistent voice identities in the series-level registry. Edge TTS requires network access to its free service; Chatterbox and Qwen3-TTS run locally. Qwen3-TTS requires the Base GGUF, matching codec/tokenizer GGUF, executable and one approved synthetic WAV reference plus its exact transcript per character. It does not download models or call a remote service. None of these backends uploads audio. Music and effects must be files the creator is entitled to use.

Create an `audio-manifest.json` beside the episode assets:

```json
{
  "schema_version": 1,
  "characters": {
    "lira": "es-ES-ElviraNeural",
    "daren": "es-ES-AlvaroNeural"
  },
  "scenes": [
    {
      "duration": 12,
      "dialogue": [
        {"character_id": "lira", "text": "No deberías haber vuelto."},
        {"character_id": "daren", "text": "No tenía otra opción."}
      ]
    },
    {
      "duration": 8,
      "dialogue": [
        {"character_id": "lira", "text": "Entonces dime la verdad."}
      ]
    }
  ],
  "music": "audio/atmosphere.mp3",
  "effects": [
    {"file": "audio/door-hit.wav", "at": 12.5, "volume": 0.65}
  ]
}
```

Run:

```bash
purffle-shorts series audio --manifest audio-manifest.json --output renders/episode-audio.mp3
```

The renderer applies per-line delays, mixes tracks, normalises the final level and trims/pads to the exact episode duration. Omit `music` and `effects` for dialogue-only output. Voice names are Edge TTS voice IDs for the default backend; a series registry can instead select a local reference-based engine. The renderer never publishes or touches platform credentials.


## Visual generation: Cloudflare free allowance or local ComfyUI

For Android-first production, Purffle supports Cloudflare Workers AI with **FLUX.1 Schnell** as an optional hosted image generator. Cloudflare documents an included allowance of 10,000 Neurons per day; usage from all projects in the same Cloudflare account shares that allowance. The adapter restricts itself to FLUX.1 Schnell, four steps, and a local safety ledger of at most 10 generated images per UTC day. The ledger is a conservative guard, not an account-wide meter: check the Cloudflare AI usage dashboard before generating, especially if other Workers AI projects use the same account. No credits are purchased automatically and no paid provider is enabled.

Set these variables in the local `.env` file (never commit real values):

```dotenv
CLOUDFLARE_ACCOUNT_ID=your-account-id
CLOUDFLARE_API_TOKEN=your-workers-ai-run-token
```

Create a Cloudflare API token with Workers AI `Run` permission. Generate artwork for an episode:

```bash
purffle-shorts series visuals --provider cloudflare --manifest path/to/asset-manifest.json
```

Or generate missing artwork as part of the full episode workflow:

```bash
purffle-shorts series produce --production-dir path/to/episode/production --cloudflare
```

The adapter reads only the image paths referenced by `motion-manifest.json`, converts scene images to 720×1280 portrait PNGs, and asks for magenta chroma-key character backgrounds before converting sprites to transparent PNGs. Review the generated art and sprite edges before treating the episode as release-ready; model output and chroma-key cleanup are not guaranteed to be perfect. Usage is tracked locally in `~/.purffle/cloudflare-ai-usage.json`.

Local ComfyUI remains available as an alternative when a compatible computer/server is available. Export its workflow using **Save (API Format)**; it must include positive and negative text nodes (defaults `6` and `7`). Run:

```bash
purffle-shorts series visuals --provider comfyui --manifest path/to/asset-manifest.json --workflow path/to/workflow_api.json
```

The default server is `http://127.0.0.1:8188`; remote hosts are rejected unless the operator explicitly passes `--allow-remote`. Override node IDs with `--positive-node` and `--negative-node`. Neither provider uploads or publishes. The 2D renderer still uses cut-out/keyframe animation; facial rigging, phoneme-accurate lip-sync and automatic motion planning remain future work.


### Expression and mouth-state animation

The 2D renderer also supports per-layer PNG variants (for example `neutral`, `blink`, `talk`, `smile`, `sad`) and normalized `state_keyframes`. At render time it switches the visible transparent sprite at the specified points while the same layer continues its body position/scale/rotation animation. This enables manually authored facial-expression and mouth-flap sequences without a paid service. The variants must be aligned PNG exports from the same character model; the renderer does not invent facial art or claim phoneme-accurate lip-sync. Independent layers can be used for torso, head, arms and face parts to form a cut-out puppet rig.

Example layer:

```json
{
  "sprite": "assets/characters/hero-neutral.png",
  "variants": {
    "neutral": "assets/characters/hero-neutral.png",
    "talk": "assets/characters/hero-mouth-open.png",
    "blink": "assets/characters/hero-blink.png"
  },
  "state_keyframes": [
    {"at": 0, "state": "neutral"},
    {"at": 0.2, "state": "talk"},
    {"at": 0.45, "state": "neutral"},
    {"at": 0.7, "state": "blink"},
    {"at": 1, "state": "neutral"}
  ]
}
```


### Timed actions across a character rig

A rig part can combine up to eight reusable actions with additive transforms. Each action accepts optional normalized `start` and `end` values (both from 0 to 1; defaults are 0 and 1). The action is retimed into that interval: before its start it contributes no movement, and after its end its final pose is held. This lets a performance stagger anticipation, torso movement, head turns and arm follow-through without hand-authoring every keyframe. Use separate rig nodes for the body parts so their actions can overlap independently.

For example, the torso can begin a turn first, the head can follow slightly later, and an arm can gesture last:

```json
{
  "id": "head",
  "parent": "torso",
  "image": "head.png",
  "pivot": [48, 52],
  "attach": [50, 20],
  "actions": [
    {"name": "look_right", "start": 0.18, "end": 0.62},
    {"name": "head_nod", "start": 0.68, "end": 0.96, "amplitude": 0.55}
  ]
}
```

All timing is deterministic and offline. Existing `action` and `actions` manifests remain compatible; timing fields are optional.

## Persistent character voice identities

Each series can keep a legacy `voice-registry.json` at its series root (the same directory that contains `episodes/`). For Purffle's approved Qwen3 cast, use `qwen3-voice-registry.json`; the resolver checks this Qwen3-specific file first and falls back to the legacy name. This keeps older local registry files intact during migration. The registry is independent of episode audio plans, so a character's casting and prosody can be reused across every episode and season. The episode audio builder discovers the registry automatically and applies matching stable character IDs; characters not listed keep their episode-level assignment.

Start from `docs/voice-registry.example.json`, copy it to the series root as `voice-registry.json`, then edit each character's `voice_id`, `locale`, `style` and `prosody`. The example contains the previous Edge TTS assignments only as compatibility placeholders, not as approved final casting. Existing MP3s are never regenerated or overwritten by editing the registry.

The registry also records the engine, model, locale, style, relative reference-audio path and per-character expressive settings. The audio renderer now supports both the default `edge_tts` backend and an optional `chatterbox` backend. Chatterbox uses the official multilingual V3 Python API (`ChatterboxMultilingualTTS`) with Spanish language ID, a separate reference recording for each character, and adjustable `exaggeration` / `cfg_weight` values. It loads the model once per process, writes temporary WAV output and converts it to MP3 with local FFmpeg. It never uploads reference recordings.

For Chatterbox, install the optional extra in a compatible Python environment with `pip install -e ".[chatterbox]"`. This downloads a large PyTorch/model dependency stack and model weights on first use; it is not part of the default install and is not guaranteed to fit or run on Android/Termux/proot. Do not install it on the phone until the hardware and wheel compatibility have been checked. The current Android workflow should continue using Edge TTS while the Chatterbox backend is validated on a capable computer or hosted inference environment. Chatterbox is an archived, unmaintained research project; pin and test the exact dependency set before production use.

For Chatterbox, place an authorized clean WAV reference under `voice-references/` and use its example registry. For Purffle's Qwen3-TTS production cast, the active registry is `production/series/el-ultimo-color-del-cielo/qwen3-voice-registry.json`, with the production profile in `qwen3-tts-production-voice-profiles.json`. The four approved synthetic references and their exact transcripts live under `voices/qwen3-tts/references/` at the series root. The registry validates that references remain within the series tree. Each character keeps its own reference, seed and casting across episodes. The Qwen3-specific registry takes precedence over any older `voice-registry.json` so the legacy file is not overwritten. Existing MP3s are not touched unless a new render is explicitly requested.


### Coordinated facial acting timelines

The offline helper `build_facial_expression_tracks` turns timed expression beats into synchronized state tracks for separate rig parts such as eyes, brows and mouth. Supply the actual variant names exported with the character artwork; the helper does not assume a universal expression vocabulary or generate face images.

```python
from purffle_shorts.animation_actions import build_facial_expression_tracks

tracks = build_facial_expression_tracks(
    [
        {"at": 0.18, "states": {"eyes": "wide", "brows": "raised"}},
        {"at": 0.42, "states": {"mouth": "open", "eyes": "focused"}},
        {"at": 0.76, "states": {"brows": "furrowed", "mouth": "closed"}},
    ],
    neutral_states={"eyes": "neutral", "brows": "relaxed", "mouth": "closed"},
)
# Assign tracks["eyes"], tracks["brows"] and tracks["mouth"] to the
# corresponding rig nodes' state_keyframes.
```

Every generated track covers 0..1, keeps its previous state when a beat omits that part, and holds its final state to the end of the scene. The resulting tracks can be combined with independent blinking and dialogue mouth-viseme timing. Variant names must exist in each node's `variants` map; rig validation checks that contract before rendering. This is deterministic timeline authoring, not emotion recognition or automatic acting direction.


### Profundidad y parallax por capa

Cada capa de personaje (sprite plano o rig 2D) puede declarar un factor opcional `parallax` entre 0 y 2. El valor controla cuánto responde esa capa al desplazamiento horizontal y vertical de la cámara:

- `0`: plano de fondo estable; compensa el paneo de cámara.
- `1` (predeterminado): movimiento normal, idéntico al comportamiento anterior.
- `2`: plano cercano con desplazamiento relativo exagerado.

Los valores intermedios permiten graduar la profundidad. El factor también responde al desplazamiento de cámara producido por los eventos de vibración. En las capas de personajes y rigs, el mismo factor modula el zoom y el giro de cámara: `0` compensa esos cambios, `1` conserva el movimiento global y `2` los acentúa. El fondo principal sigue modulando únicamente el paneo en esta versión; el zoom y el giro del fondo permanecen globales. Esto crea profundidad 2D por planos, no simula geometría 3D ni genera capas de fondo automáticamente.

Ejemplo para una escena con un personaje cercano y otro elemento más lejano:

```json
{
  "layers": [
    {
      "sprite": "assets/characters/hero.png",
      "parallax": 2,
      "keyframes": [
        {"at": 0, "x": 0.62, "y": 0.72},
        {"at": 1, "x": 0.62, "y": 0.72}
      ]
    },
    {
      "sprite": "assets/props/sign.png",
      "parallax": 0.5,
      "keyframes": [
        {"at": 0, "x": 0.28, "y": 0.48},
        {"at": 1, "x": 0.28, "y": 0.48}
      ]
    }
  ]
}
```

La propiedad es opcional, se valida antes del render y no cambia los manifiestos existentes. La composición sigue siendo determinista y offline.

La imagen de fondo principal también admite `background_parallax` a nivel de escena (mismo rango 0–2 y valor predeterminado 1). Por ejemplo, usa `background_parallax: 0` para mantener el plano lejano estable mientras una capa de personaje con `parallax: 2` acentúa el desplazamiento del primer plano. Así se obtiene profundidad relativa real entre el fondo de la escena y sus capas móviles sin alterar la duración ni el encuadre base.



### Secondary motion and follow-through

A child rig part can optionally use `follow_through` to lag behind its parent's rotation while remaining attached at the current joint. This adds controlled overlap to hair, loose clothing, accessories and other secondary parts without changing the main body pose or requiring frame-by-frame keyframes.

```json
{
  "id": "hair_back",
  "parent": "head",
  "image": "hair-back.png",
  "pivot": [24, 18],
  "attach": [24, 12],
  "follow_through": {
    "delay": 0.08,
    "strength": 0.55
  },
  "keyframes": [
    {"at": 0, "rotation": 0},
    {"at": 1, "rotation": 0}
  ]
}
```

`delay` is a normalized scene-time offset from 0 to 0.25 (default 0.06); `strength` ranges from 0 to 1 (default 0.5). The renderer samples the parent's earlier orientation and applies a bounded angular lag to the child part, while keeping its joint position attached to the parent's current pose. The calculation is deterministic, stateless and offline, so frames can be rendered independently or in sequence with identical results. Omit the property for the original rigid hierarchy. This is a lightweight follow-through approximation, not a full cloth or hair physics simulation.


### Zoom y giro con profundidad en el fondo

La propiedad `background_parallax` también modula ahora el zoom y el giro de cámara, además del paneo. El valor predeterminado `1` conserva la respuesta global anterior; `0` mantiene el fondo estable frente al zoom y al giro, y `2` acentúa ambos movimientos como un plano cercano. Los factores intermedios producen respuestas graduales. La compensación diferencial se aplica antes de la transformación global de cámara, por lo que se combina con el movimiento de personajes y mantiene el encuadre final. El cambio es determinista y no modifica manifiestos existentes.


## Reproducible diagnostic scene for the 2D rig engine

Purffle includes a small offline diagnostic scene generator. It creates a schematic
character from separate transparent PNG body parts, a background and a motion
manifest, then validates and samples three poses. By default it also exports an
MP4 through the existing local FFmpeg renderer:

```bash
python -m purffle_shorts.animation_demo --output-dir /tmp/purffle-animation-demo
```

To validate and inspect the PNGs/manifest without FFmpeg:

```bash
python -m purffle_shorts.animation_demo --output-dir /tmp/purffle-animation-demo --no-render
```

Use a new or empty output directory: existing generated files are never overwritten.
The demo is synthetic diagnostic artwork, not an anime character, production asset,
or evidence of finished visual quality. It exercises hierarchical part attachment,
arm/leg/head motion, hair follow-through, camera zoom, frame composition and (when
FFmpeg is available) MP4 export. Real character artwork still needs to be authored
or generated, split into coherent layers, rigged, and reviewed on the target device.
The generator is offline and does not upload, publish, or modify episode assets.
