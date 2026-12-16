# Producción vocal local con Qwen3-TTS Base

## Estado

Las identidades sintéticas de Mara, Teo, Inés y Madre han sido aprobadas por el creador mediante audición. La producción utiliza Qwen3-TTS Base en modo ICL, con una referencia sintética original distinta por personaje. No utiliza grabaciones de terceros ni servicios TTS remotos.

## Archivos de referencia

El registro permanente está en `production/series/el-ultimo-color-del-cielo/qwen3-voice-registry.json`. Las cuatro referencias WAV se conservan en:

`production/series/el-ultimo-color-del-cielo/voices/qwen3-tts/references/`

Cada entrada incluye el texto exacto que corresponde a su WAV y una semilla fija. No sustituir las referencias por las audiciones de consistencia rechazadas ni por las salidas de prueba.

## Requisitos locales

No se descargan ni instalan dependencias automáticamente. En el entorno local deben existir:
- El ejecutable `qwen-tts` compilado con soporte Base/ICL.
- El modelo Talker Qwen3-TTS Base GGUF.
- El codec/tokenizer GGUF compatible con esa compilación.
- FFmpeg y FFprobe.

Configurar las rutas locales mediante variables de entorno antes de ejecutar la producción:

```bash
export PURFFLE_QWEN3_TTS_BIN="/ruta/local/qwen-tts"
export PURFFLE_QWEN3_TTS_MODEL="/ruta/local/qwen-talker-1.7b-base-Q4_K_M.gguf"
export PURFFLE_QWEN3_TTS_CODEC="/ruta/local/codec-tokenizer.gguf"
```

El binario puede resolverse desde PATH como `qwen-tts`; modelo y codec deben declararse explícitamente. Las rutas de los modelos no se guardan en Git ni en el registro vocal.

## Funcionamiento

El renderizador:
1. Resuelve la identidad estable desde `qwen3-voice-registry.json`.
2. Valida la referencia WAV como PCM mono, 24 kHz y 16-bit, además del texto y semilla.
3. Ejecuta Qwen3-TTS Base con `--ref-wav`, `--ref-text`, `--lang Spanish` y `--seed`. No usa `--instruct`, porque Base no admite VoiceDesign.
4. Comprueba el WAV generado y lo convierte a MP3 para la mezcla de episodio.
5. Mide la duración real y conserva la planificación temporal del renderizador.

El proceso no genera imágenes, no llama a proveedores remotos, no descarga modelos, no sube ni publica contenido. Las rutas de los modelos son configuración local y las referencias se resuelven bajo la carpeta de la serie.

## Protección de episodios

E001 y su audio V2 aprobado quedan fuera de esta integración. La configuración de voces se aplica al construir manifiestos nuevos para E002 en adelante. La integración no reescribe guiones ni manifiestos existentes por sí sola; la generación y el render siguen siendo pasos explícitos.
