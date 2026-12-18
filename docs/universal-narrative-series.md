# Universal narrative-series direction

Purffle is an automated studio for scripted narrative series starring human characters. Its core genres are adventure, drama, romance, love, heartbreak, mystery, fantasy and science fiction. The creative focus is character relationships, emotional change, secrets, journeys, difficult choices and consequences—not combat or fight choreography. Purffle does not need a dedicated fighting-effects subsystem. Scenes should prioritize believable conversations, facial expressions, gaze, subtle gestures, everyday movement, emotional pauses and cinematic staging. The series model supports human characters across multiple visual media. The project visual style may be `realistic`, `photorealistic`, `semi-realistic`, `cinematic`, `stylized-3d`, `3d`, `2d`, `illustrated`, `storybook`, `comic`, `manhwa`, `anime`, or `mixed`. The chosen style is a production constraint, not a hard-coded product identity.

## Scene direction contract

A scene may include a `performance` map keyed by character ID. Each character can receive:

- `emotion`: the emotional state and its change during the beat.
- `facial_expression`: visible expression cues.
- `body_language`: posture and physical tension.
- `gaze`: eyeline and gaze changes.
- `gesture`: meaningful hand or body gestures.
- `vocal_delivery`: pace, intensity, hesitation, breath and emotional delivery.

The shot planner carries these cues alongside visual identity, dialogue, camera direction and sound notes. The existing 2D rig renderer can consume speaker-attributed dialogue timings and generate approximate text-timed Spanish viseme states for an authored mouth node.

## In-scene character dialogue (default)

Dialogue is diegetic: every spoken line belongs to the visible character identified by `character_id`. That ID selects the character's persistent voice identity and voice-reference configuration; characters must not silently share the same voice assignment or Qwen3 reference recording. Lines are synthesized as individual speaker clips, measured, placed on the episode timeline and mixed while retaining `character_id`, text, start and end times. This supports distinct voices and speaker-attributed timing.

External narration and voice-over are disabled by default. Descriptions of action, thoughts and transitions are conveyed through visible acting, dialogue, ambience and editing—not an unrequested narrator. A narrator is allowed only when explicitly requested as a creative mode. During a spoken turn, only its assigned character is the mouth-motion actor; other visible characters are directed as silent listeners with resting mouths and natural reactions.

**Important implementation boundary:** an approximate text-timed viseme path already exists in the 2D rig renderer: timed dialogue lines are mapped from Spanish graphemes to authored mouth-state variants for the matching `lip_sync_speaker`. This is not phoneme recognition, forced alignment against the generated waveform, or a guarantee of natural lip articulation. It requires correctly authored mouth variants, accurate line timings, a rigged mouth node and a rendered visual review. Do not describe this approximation as full-quality lip sync.

## Two-person dramatic-scene validation

The test suite includes a photorealistic two-person conversation with distinct character descriptions and voice identities, separate acting cues, dialogue attribution, camera coverage and a music/ambience brief. It verifies the direction data and the lip-sync requirement flag without generating media or consuming a remote provider quota.

## Capability boundaries

- Screenplay and acting direction: structured in the series model.
- Character voice identity: retained in the character bible.
- Voice synthesis and music mix: handled by the separate audio pipeline and its configured local assets.
- Lip sync: approximate text-timed Spanish visemes are supported by the 2D rig renderer when speaker timings and mouth variants are supplied; phoneme-level alignment and quality validation remain outstanding.
- Photorealistic image/video generation: depends on a compatible generation provider and reviewed assets. A prompt or JSON plan is not evidence of realistic output.
- Remote generation, publishing and paid services remain disabled unless explicitly configured.

The next production milestone is a real two-person relationship/drama scene render using reviewed human-character references, separate approved voice tracks, accurate timed dialogue, authored mouth variants and the existing approximate viseme path, plus room tone and a restrained music bed. Inspect identity consistency, natural acting, mouth timing, sound balance and visual quality; then assess whether phoneme-level alignment is needed.


## Natural human movement

Purffle's narrative direction treats everyday body mechanics as a first-class requirement:
- grounded balance and believable weight shifts;
- restrained breathing, blinking, gaze changes and listening reactions;
- soft preparation, execution and settling phases for actions;
- continuous hand/object contact and consistent foot placement;
- spatial and body-orientation continuity between adjacent shots;
- no mechanical idle loops, abrupt pose snaps or exaggerated default gestures.

The deterministic 2D rig renderer includes low-amplitude action profiles for natural idle, breathing, conversation, walking, turning and reaching. Rig action entries can opt into `"motion_quality": "natural"` to use C1-continuous cubic Hermite spline interpolation across generated transform keyframes. Existing rigs retain their standard easing unless they explicitly opt in. Sprite-layer keyframes may also use `"easing": "spline"`.

These primitives improve temporal continuity and provide reusable movement building blocks; they do not infer correct human biomechanics from arbitrary artwork, generate realistic 3D bodies, or guarantee lifelike results. The visual quality gate remains a rendered scene using production-quality character assets, inspected for foot sliding, joint deformation, hand/object contact, balance and continuity. The current action profiles are intentionally subtle and should be assigned to appropriate rig parts rather than applied indiscriminately to an entire character.
