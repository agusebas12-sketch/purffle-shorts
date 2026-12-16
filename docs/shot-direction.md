# Anime shot direction

Purffle exports a provider-neutral `shot-plan.json` for each episode. Each shot keeps the intended framing, camera, location, time, action, visual composition, dialogue/audio intent, and the canonical visual description and reference paths for every character present in the scene.

This separates visual direction from rendering. The same plan can feed local illustration workflows, reference-conditioned video generation, motion-transfer workflows, or traditional 2D animation. No provider is called while exporting the plan. Remote generation remains disabled until explicitly configured, and generated media still requires human review.

A shot brief is a production instruction, not a quality guarantee: the selected image/video model, approved references, motion control, temporal consistency and final review determine whether the rendered result is usable.
