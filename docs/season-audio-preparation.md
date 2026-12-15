# Preparar manifiestos de audio de una temporada

El preparador es local y conservador. Por defecto ejecuta un dry-run: valida los planes de diálogo, el manifiesto de movimiento y el registro vocal común, y muestra qué manifiestos ejecutables podría crear.

Desde la raíz del repositorio:

```bash
.venv/bin/python scripts/prepare_season_audio.py production/series/el-ultimo-color-del-cielo
```

Para crear únicamente los archivos `audio-manifest.json` que falten:

```bash
.venv/bin/python scripts/prepare_season_audio.py production/series/el-ultimo-color-del-cielo --write
```

Garantías:

- `episode-001` siempre se omite para proteger su audio V2 aprobado.
- Los manifiestos existentes nunca se sobrescriben.
- `--write` solo crea manifiestos de entrada; no sintetiza ni mezcla audio.
- No genera imágenes, no llama a proveedores, no consume cuota, no sube ni publica contenido.
- Las voces y la prosodia se resuelven desde `voice-registry.json`.

La síntesis de E002–E005 sigue siendo un paso separado y no se inicia con este comando.
