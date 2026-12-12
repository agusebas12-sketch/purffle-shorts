# Purffle Shorts: Roblox-inspired mini-series

The `series` command creates one original Spanish mini-novela season and renders one episode per run.

## Defaults

- Five episodes per season (minimum three, maximum ten).
- About 55 seconds per episode.
- Two to four recurring original blocky-avatar characters.
- A saved character bible keeps each avatar's skin, hair, clothes and accessory colours fixed.
- Seven to ten scenes per episode, with dialogue, captions, Edge TTS voice and a cliffhanger.
- One episode is published per scheduled workflow run to YouTube and, when its Meta credentials are configured, Instagram Reels.

## Visuals and cost

Episode illustrations are drawn locally with Pillow as original blocky sandbox-game avatars. The same saved character profiles are reused across every scene and episode. This avoids paid image-generation calls and does not download Roblox assets or use Roblox logos. The first version uses illustrated scenes with Purffle's normal camera movement and editing; it is not a full 3D Roblox animation.

Text generation uses the LLM provider already configured for Purffle Shorts. Edge TTS and the procedural avatar artwork do not require paid image or voice services. Provider/API quotas and terms still apply.

## Run locally

Preview the next episode without uploading it:

```bash
purffle-shorts series --episodes 5 --duration 55 --no-upload
```

Publish the next episode:

```bash
purffle-shorts series --episodes 5 --duration 55 --publish-to youtube,instagram
```

The state file is stored at `DATA_DIR/roblox_series/current.json` (normally `data/roblox_series/current.json`). It contains the season plan, fixed character profiles, next episode number and confirmed YouTube/Instagram status. The next episode advances only after YouTube confirms an upload or scheduled publication.

## GitHub Actions

`.github/workflows/daily-roblox-series.yml` runs once daily and can also be started manually. It restores and saves the season state using the Actions cache. Required secrets:

- `GEMINI_API_KEY` for the configured text model.
- `YOUTUBE_TOKEN_JSON_B64` for the existing YouTube OAuth token file.
- `INSTAGRAM_ACCESS_TOKEN` for direct Instagram Reels publishing.

The Instagram account ID is the same one already used by the existing Instagram workflow. Missing or invalid Instagram credentials are reported by the cross-post stage; they are not silently treated as a successful Reel publication. TikTok is not included in this workflow.


### Configuración de publicación de Instagram

El workflow diario lee el ID de la cuenta profesional desde la variable de repositorio de GitHub Actions `INSTAGRAM_USER_ID` (Settings → Secrets and variables → Actions → Variables). Debe contener el ID numérico de la cuenta de Instagram conectada a la app Meta. El token permanece en el secreto `INSTAGRAM_ACCESS_TOKEN`; no se almacena en el repositorio.

El avance al siguiente capítulo exige confirmación de todos los destinos configurados. Para Instagram solo cuentan los estados `posted` o `scheduled` con ID de publicación; `submitted`, `draft`, `failed` y `skipped` no avanzan la temporada.
