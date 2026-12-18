# Offline in-character scene rendering

Purffle can render a dialogue scene as one MP4 without a remote provider. The
pipeline synthesizes each line with the character's assigned local Qwen3-TTS
voice, measures the encoded speech clips, applies those measured timestamps to
each character's own rigged mouth, renders the motion, and muxes the soundtrack.

## Command

```bash
purffle-shorts series render-scene \
  --audio-manifest production/audio-manifest.json \
  --motion-manifest production/motion-manifest.json \
  --output output/scene.mp4
```

The command is local/offline apart from the already installed local Qwen3-TTS
binary and model. FFmpeg and FFprobe are required. It does not publish, upload,
or overwrite an existing output.

## Audio manifest

Use a distinct Qwen3 voice identity and a distinct approved reference WAV for
each character. The `voice_reference_root` path is resolved from the current working directory
and must point to the series folder or one of its parent folders. Reference WAV
paths are relative to that root.

```json
{
  "schema_version": 1,
  "voice_reference_root": "/absolute/path/to/your/series",
  "characters": {
    "elena": "purffle-elena-qwen3-v1",
    "daniel": "purffle-daniel-qwen3-v1"
  },
  "voice_configs": {
    "elena": {
      "engine": "qwen3_tts_cpp",
      "reference_audio": "voices/qwen3-tts/references/elena.wav",
      "reference_text": "Exact text spoken in Elena's approved reference WAV.",
      "seed": 4101
    },
    "daniel": {
      "engine": "qwen3_tts_cpp",
      "reference_audio": "voices/qwen3-tts/references/daniel.wav",
      "reference_text": "Exact text spoken in Daniel's approved reference WAV.",
      "seed": 4102
    }
  },
  "scenes": [
    {
      "duration": 12,
      "dialogue": [
        {"character_id": "elena", "text": "¿Cuánto tiempo pensabas ocultármelo?"},
        {"character_id": "daniel", "text": "Quería encontrar la forma de decírtelo."}
      ]
    }
  ]
}
```

Replace the example root, reference paths and reference text with the exact files and
transcripts belonging to each character. Do not copy one reference WAV between
characters. Purffle measures the generated MP3 clips; do not estimate the
dialogue start/end values by hand.

## Motion manifest requirements

The motion manifest must contain the same scene count and order as the audio
manifest. Every speaking character must have exactly one layer with:
- `character_id`: the stable character ID;
- `lip_sync_speaker`: the same character ID;
- `lip_sync_node`: the ID of the mouth node inside that character's rig;
- `rig`: the character's authored rig JSON, with mouth variants for
  `closed`, `open`, `wide`, `round`, and `teeth`;
- `keyframes`: at least two normalized scene-position keyframes.

The renderer maps measured line intervals to approximate Spanish grapheme-based
viseme states. This is not phoneme forced alignment and is not professional
lip-sync. Mouth variants must be drawn consistently for the character and
visually reviewed. A character who is listening has no dialogue interval, so
their mouth remains in its closed state; their eyes, brows, head, torso and
hands can still have independent authored rig actions for silent reactions.

## What this integration guarantees

- Distinct voice IDs and Qwen3 reference validation remain enforced by the
  audio renderer.
- The complete generated speech clips are measured with FFprobe.
- Each speaker is mapped to exactly one authored mouth rig per scene.
- Dialogue timing drives only the matching character's mouth.
- The video and soundtrack are combined into a final MP4 with both streams.
- Missing speaker rigs, malformed timing, render failures, and existing output
  files stop the operation instead of producing a misleading success.

## What still needs visual review

This pipeline connects the existing local audio, timing, rig and video renderers;
it does not generate human character artwork, facial rigs, or acting animation
from scratch. A production-quality scene still needs coherent character model
sheets, authored body/face parts, natural acting keyframes, appropriate
backgrounds and a human audiovisual review. The current text-timed visemes are
an approximation. A rendered MP4 passing technical checks does not by itself
prove realistic acting or convincing lip-sync.
