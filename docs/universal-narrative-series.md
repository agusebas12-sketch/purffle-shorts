# Universal narrative-series direction

Purffle's series model is intended to support stories with human characters across multiple visual media. The project visual style may be `realistic`, `photorealistic`, `semi-realistic`, `cinematic`, `stylized-3d`, `3d`, `2d`, `illustrated`, `storybook`, `comic`, `manhwa`, `anime`, or `mixed`. The chosen style is a production constraint, not a hard-coded product identity.

## Scene direction contract

A scene may include a `performance` map keyed by character ID. Each character can receive:

- `emotion`: the emotional state and its change during the beat.
- `facial_expression`: visible expression cues.
- `body_language`: posture and physical tension.
- `gaze`: eyeline and gaze changes.
- `gesture`: meaningful hand or body gestures.
- `vocal_delivery`: pace, intensity, hesitation, breath and emotional delivery.

The shot planner carries these cues alongside visual identity, dialogue, camera direction and sound notes. Dialogue marks a shot as requiring lip sync, but the plan explicitly does not claim that lip sync has been rendered.

## Two-person dramatic-scene validation

The test suite includes a photorealistic two-person conversation with distinct character descriptions and voice identities, separate acting cues, dialogue attribution, camera coverage and a music/ambience brief. It verifies the direction data and the lip-sync requirement flag without generating media or consuming a remote provider quota.

## Capability boundaries

- Screenplay and acting direction: structured in the series model.
- Character voice identity: retained in the character bible.
- Voice synthesis and music mix: handled by the separate audio pipeline and its configured local assets.
- Lip sync: identified as a required downstream capability; this shot plan does not create mouth animation.
- Photorealistic image/video generation: depends on a compatible generation provider and reviewed assets. A prompt or JSON plan is not evidence of realistic output.
- Remote generation, publishing and paid services remain disabled unless explicitly configured.

The next production milestone is a real two-person render using reviewed human-character references, separate approved voice tracks, timed dialogue, facial animation/lip sync, room tone and a restrained music bed. That render must be inspected for identity consistency, natural acting, mouth timing, sound balance and visual quality before the capability can be marked complete.
