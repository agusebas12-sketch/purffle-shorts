# Purffle series audio production

This guide covers the character-dialogue soundtrack pipeline for original episodic animation.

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
- `music_ducking`: boolean; default `true`. When dialogue is present, FFmpeg
  side-chain compression automatically lowers the music under speech and lets it
  recover between lines.
- `effects`: timed sound-effect assets with an `at` offset in seconds and a
  linear `volume` from `0.0` to `2.0`.

Keep dialogue intelligible: the music should support suspense and emotion without
competing with consonants or character performances. Place effects at authored
story beats, not on top of every line. All asset paths are constrained to the
manifest's permitted asset root.

## Safe rendering

The renderer refuses to overwrite an existing MP3, timing JSON, or work directory.
Choose a new output stem for every intentional re-render. Run technical QA with
FFprobe and listen to the complete mix before marking an episode approved.

The renderer targets -16 LUFS integrated loudness and -1.5 dB true peak through
FFmpeg loudness normalization. This is a technical target, not a substitute for
subjective listening on phone speakers and headphones.
