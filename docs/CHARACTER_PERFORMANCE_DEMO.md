# Character performance diagnostic scene

Purffle includes an offline diagnostic scene that exercises several reusable 2D
animation capabilities together. It is a technical test fixture, not a production
anime asset or a claim of professional animation quality.

## Generate locally

From the repository root:

```bash
.venv/bin/python scripts/create_character_performance_demo.py \
  --output-dir /tmp/purffle-character-performance
```

The package contains the layered character artwork, `rig.json`,
`performance-motion.json`, a sampled contact sheet, a human-review report and,
unless `--no-render` is passed, an MP4 review.

## Performance beats

- Walk with coordinated arm and leg cycles.
- Decelerate and stop.
- Turn with a change in torso orientation and camera framing.
- React with a flinch and facial expression change.
- Gesture, settle and hold a final pose.

The scene combines the existing reusable action library, staggered action windows,
facial state timelines, hair follow-through, root translation and camera motion.
All motion is deterministic and rendered locally through the existing Pillow/FFmpeg
pipeline. It does not use generative AI, cloud services, motion capture or publishing.

## Review criteria

Inspect the MP4 and contact sheet for foot sliding, joint detachment, limb overlap,
body balance, action timing, facial readability, hair lag and camera coordination.
The JSON report deliberately marks quality as `requires_human_review`: automated
frame-difference detection only proves that sampled images differ; it cannot judge
anatomy, acting quality, style or naturalness. The procedural art remains schematic.
