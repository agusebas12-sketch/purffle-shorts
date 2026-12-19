# 40/60-second character video pipeline: verified gaps

This note separates implemented paths from the experimental Android 3D renderer.
It does not claim that a real character can already speak with synchronized facial
performance merely because an MP4 can contain an audio stream.

## What already exists

### Dialogue and soundtrack (local)

- `series audio` synthesizes each dialogue line using its character's configured
  voice. The production path supports local Qwen3-TTS Base ICL; Chatterbox and
  Edge TTS remain optional configured engines.
- The audio renderer measures each encoded speech clip with FFprobe, schedules
  lines with pauses, writes absolute start/end times to an audio-timing JSON,
  and mixes configured music and sound effects.
- Character voice IDs must be unique. Qwen3 reference audio is validated per
  character; the pipeline rejects reusing one reference for multiple speakers.
- Audio manifests allow up to 15 minutes total. A 40- or 60-second soundtrack
  is within this limit; this does not prove that the visual pipeline can render
  the same duration in one job.

### Existing 2D dialogue scene path

- `series render-scene` synthesizes dialogue, measures timing, applies timing
  to a motion manifest, renders a scene, and muxes audio into an MP4.
- The scene pipeline requires each speaking character to have its own authored
  mouth node. It prevents one speaker's dialogue from driving another
  character's mouth.
- Spanish mouth cues are estimated from written graphemes and line timing.
  These are approximate text-timed visemes, **not** phoneme-aligned mouth
  motion. They can look plausible in some lines but cannot guarantee precise
  articulation for fast speech, coarticulation, or unusual pronunciation.
- This is an authored 2D cut-out rig path. It does not automatically create
  character artwork, facial rigs, or natural full-body acting.

## What the Android Godot 3D renderer currently does

PR #92 adds a real-device GLB renderer and has already produced portrait
renders on the Realme with the Adreno 650. Its current worker:

- imports one GLB and discovers an AnimationPlayer;
- selects one animation clip and loops it to fill the requested render;
- renders a portrait SubViewport and streams PNG frames to local FFmpeg;
- accepts at most 30 seconds per render job (900 frames);
- can mux a supplied audio file after the silent video is rendered.

It currently does **not**:

- inspect or control facial blendshapes, visemes, or a jaw bone;
- schedule dialogue lines against facial animation;
- generate phoneme/viseme alignment from the actual synthesized voice;
- coordinate multiple body actions, facial expressions, gaze, blinks and camera
  beats in one authored performance timeline;
- prove that the imported model has a usable speaking face or convincing
  natural acting.

Audio muxing is not lip-sync. Repeating an idle/walk clip for 40 or 60 seconds
is not a directed performance. A 60-second 3D episode must currently be split
into validated shots of at most 30 seconds and assembled; the renderer itself
does not yet offer a multi-shot timeline.

## First required test: inspect Elena's actual GLB

Run the new read-only command against the existing local model:

```bash
.venv/bin/purffle-shorts series inspect-gltf \
  --model /mnt/sdcard/Documents/purffle-3d-gpu-test/elena-pack.glb \
  --json
```

The report lists skeleton joints, mesh morph-target names, animation clips,
animation channels targeting facial nodes or morph weights, and jaw/face name
candidates. It does not modify the GLB and does not prove visual deformation.
The report must be reviewed before mapping any control to mouth shapes.

## Work required for a real 40/60-second 3D talking-character render

1. **Model capability audit:** identify Elena's jaw/face bones, blendshapes,
   eyes, facial materials and available body clips. If there are no usable
   mouth controls, author or add a compatible face rig before claiming
   lip-sync support.
2. **Measured speech alignment:** retain per-line audio start/end from Qwen3,
   then align the generated waveform to phonemes or a practical viseme set.
   Text-only grapheme timing remains a labelled fallback, not the quality
   target.
3. **Facial animation driver:** map measured visemes to the model's real
   blendshape weights or jaw controls, with smoothing, coarticulation,
   silence closure and per-character mapping.
4. **Performance timeline:** combine body animation/action clips with
   transitions, gaze, blinks, expressions, breathing and camera framing.
   Actions must be selected by scene intent and must not blindly loop a single
   clip through dialogue.
5. **Episode/shot scheduler:** plan a 40- or 60-second 9:16 episode as
   independently renderable shots, each with a bounded duration, exact audio
   offsets and explicit continuity. The current 30-second Godot job limit
   should remain until sustained 60-second thermal/memory tests pass.
6. **Final assembly and QC:** concatenate shots in timeline order, mux the
   complete dialogue/music/SFX mix, validate exact duration, frame rate,
   resolution, audio stream and A/V offset, then review the actual MP4 on the
   phone before approval.

## Acceptance criteria

A 40-second and a 60-second test must each demonstrate: distinct speaker
voices; dialogue timing measured from the final generated audio; visible mouth
movement on the correct speaker during speech and closed/rest mouth during
silence; facial expression and gaze changes; body actions with coherent
transitions rather than a single repeated idle; stable 9:16 output; no missing
frames or audio; and successful playback review on the target Android device.

Synthetic transport tests and metadata inspection are useful gates, but they
are not substitutes for these two real-character, real-audio device tests.
