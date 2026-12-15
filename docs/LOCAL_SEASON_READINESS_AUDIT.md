# Auditoría local de preparación de temporada

El workflow **Season production readiness report** se ejecuta en un runner limpio de GitHub Actions. Solo puede ver los archivos incluidos en el commit; no puede inspeccionar los archivos generados que permanecen en tu móvil/Termux/proot Debian. Por eso, un recurso ausente en ese informe significa «no está en el checkout de GitHub», no necesariamente «no existe en tu dispositivo».

## Ejecutar la auditoría en el dispositivo

Desde la raíz del repositorio, en proot Debian:

```bash
cd /root/purffle-shorts
.venv/bin/purffle-shorts --help >/dev/null 2>&1 || true
.venv/bin/python scripts/preflight_series_production.py production/series/el-ultimo-color-del-cielo --json
```

El comando es de solo lectura. No genera imágenes ni audio, no contacta Cloudflare/ComfyUI, no consume cuota, no sube ni publica contenido. La salida JSON permite comprobar los archivos que realmente existen en ese dispositivo.

Si quieres guardar el informe para compartirlo:

```bash
.venv/bin/python scripts/preflight_series_production.py production/series/el-ultimo-color-del-cielo --json > /tmp/purffle-season-readiness.json
```

Después puedes mostrarlo con:

```bash
cat /tmp/purffle-season-readiness.json
```

## Qué no certifica

La auditoría comprueba estructura, rutas y presencia de archivos. La presencia de un MP4 no certifica que sea reproducible, que tenga duración/resolución/audio correctos ni que el montaje sea visualmente coherente. Eso requiere FFprobe y revisión audiovisual real. Las voces configuradas tampoco se consideran aprobadas hasta una audición humana.
