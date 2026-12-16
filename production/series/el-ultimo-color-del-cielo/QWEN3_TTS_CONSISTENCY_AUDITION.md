# Archivo histórico — prueba de continuidad Qwen3 VoiceDesign

**Estado: RECHAZADA — no usar en producción.**

Esta prueba queda archivada. El creador escuchó las doce salidas de continuidad generadas con VoiceDesign y las rechazó: no mantuvieron la identidad vocal deseada y la pronunciación/acento español tampoco fue aceptable.

- No volver a ejecutar esta audición como paso de producción.
- No usar ninguno de sus WAV como referencia de voz, muestra aprobada ni entrada para clonación.
- No reemplazar las primeras cuatro referencias sintéticas aprobadas por estas salidas.
- El script de audición se conserva únicamente como historial técnico; no forma parte del renderizador de episodios.

## Ruta de producción vigente

Las cuatro identidades definitivas se generan con Qwen3-TTS Base en modo ICL, usando las primeras referencias sintéticas VoiceDesign aprobadas y sus transcripciones exactas. El creador escuchó y aprobó las cuatro muestras Base.

La configuración activa está en `qwen3-voice-registry.json` y la integración del renderizador se documenta en [Qwen3-TTS production](../../../docs/qwen3-tts-production.md).

No modificar el audio V2 aprobado de E001.
