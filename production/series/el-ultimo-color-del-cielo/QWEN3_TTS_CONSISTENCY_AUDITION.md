# Audición de continuidad vocal Qwen3-TTS

## Estado

Las primeras audiciones de Mara, Teo, Inés y Madre han sido aprobadas por el usuario. Esta fase comprueba si el timbre de cada personaje se mantiene al cambiar el texto.

La dirección de interpretación acordada es **español natural con actuación expresiva de anime**. No se debe forzar ni exagerar un acento japonés.

## Perfiles fijados

Los prompts, seeds y hashes del modelo/codec están en `qwen3-tts-voice-profiles.json`.

| Personaje | Seed | Identidad |
|---|---:|---|
| Mara | 42 | Joven, curiosa, luminosa y expresiva |
| Teo | 73 | Adolescente, masculino juvenil, ágil y pícaro |
| Inés | 91 | Adulta, registro medio-grave, serena y misteriosa |
| Madre | 117 | Adulta, cálida, íntima y protectora |

Los seeds y prompts son una receta reproducible, no una garantía matemática de identidad idéntica entre frases. La aprobación de continuidad requiere escuchar las muestras.

## Ejecutar en Debian/Android

Desde la raíz del checkout de Purffle:

```bash
python3 scripts/audition_qwen3_series_voices.py \
  --engine /root/purffle-tools/qwentts.cpp/build/qwen-tts \
  --model /root/purffle-models/qwen3-tts-q4/qwen-talker-1.7b-voicedesign-Q4_K_M.gguf \
  --codec /root/purffle-models/qwen3-tts-q4/qwen-tokenizer-12hz-Q4_K_M.gguf \
  --output /tmp/purffle-qwen3-consistency-20261216
```

El directorio de salida debe ser nuevo. El script comprueba SHA-256 de los dos GGUF antes de sintetizar y crea doce WAV: una frase común y dos frases adicionales por personaje. Usa CPU, español, WAV mono 24 kHz y dos hilos por defecto.

Después de completar, escucha los tres archivos de cada personaje en la carpeta indicada. El informe `audition-report.json` incluye duración, tamaño, SHA-256 y métricas del motor.

## Salvaguardas

- Sin conexión de red, API, cuotas ni descargas.
- No instala paquetes ni recompila el motor.
- No sobrescribe la carpeta de salida si ya existe.
- No modifica guiones, manifiestos, timing ni audio aprobado de E001 V2.
- No genera imágenes, no renderiza episodios, no sube ni publica.
- No integra todavía Qwen3 en el renderizador de producción: primero se valida la continuidad auditiva. La integración posterior debe generar audio y timing compatibles con el montaje actual.
