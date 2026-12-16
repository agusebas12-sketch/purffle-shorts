# Purffle series audio production

This guide covers the character-dialogue and soundtrack pipeline for original episodic animation.

## Voice engine

Production dialogue uses only the locally installed Qwen3-TTS Base ICL engine
(`qwen3_tts_cpp`) with the creator-approved character registry and reference WAVs.
Edge TTS and Chatterbox manifests are historical inputs for inspection only; they
are not production fallbacks. Voice reference WAVs and generated episode media stay
on the creator's device and are not uploaded by CI.

## Soundtrack manifest

An episode audio manifest may declare:

- `music`: a path to an original, licensed, or public-domain score, relative to the
  manifest directory (or an explicitly permitted series-root reference).
- `music_volume`: linear gain from `0.0` to `1.0`; default `0.16`.
- `music_ducking`: boolean; default `true`. When dialogue is present, the renderer
  attenuates the score to 25% of its configured level (about -12 dB) only during
  measured dialogue intervals. The score returns to its configured level between
  lines. This uses timestamp-gated volume automation rather than FFmpeg
  side-chain compression, avoiding filter-graph framesync stalls.
- `effects`: timed sound-effect assets with an `at` offset in seconds and a
  linear `volume` from `0.0` to `2.0`.

Keep dialogue intelligible: music should support suspense and emotion without
competing with consonants or character performances. Place effects at authored
story beats, not on top of every line. All asset paths are constrained to the
manifest's permitted asset root.

## Original offline score

`purffle_shorts.original_score` creates a deterministic, original 45-second
stereo score and five effects using only Python's standard library. It does not
use samples, network access, pretrained models or external music packages.

To create and mix the first E001 soundtrack on the creator's device:

```bash
.venv/bin/python scripts/create_e001_original_soundtrack.py
```

The script writes new files under `original-soundtrack-e001-v1/`, creates a
separate `audio-manifest-qwen3-soundtrack-v1.json`, and renders
`audio-qwen3-e001-fullmix-v1.mp3`. It reuses the already-approved Qwen3 dialogue
master and timing file. It does not call Qwen3-TTS, modify either approved dialogue
file, or overwrite any existing output. If an output already exists, stop and
choose a new versioned name rather than deleting or replacing it.

The score is an initial authored sound-design pass: low harmonic drones and a
restrained pulse evolve across the three scenes. Radio tuning/lock, photo reveal,
coordinate pulse and threshold whoosh are separate timed effects. Review the
result by listening; procedural synthesis is not a substitute for creator approval.

## Mixing an approved dialogue master

Use `mix_approved_dialogue(dialogue, timing, manifest, output)` when the spoken
master has already been approved. It validates the timing and assets, ducks music
under the existing voice track, mixes timed effects, normalizes to -16 LUFS / -1.5
dBTP, and verifies that the output duration matches the approved timing. It never
re-synthesizes or edits the source dialogue.

## Safe rendering

Renderers refuse to overwrite existing media. Choose a new output stem for every
intentional re-render. Run technical QA with FFprobe and listen to the complete
mix on phone speakers and headphones before marking an episode approved.

Loudness normalization is a technical target, not a substitute for subjective
listening and mix review.
