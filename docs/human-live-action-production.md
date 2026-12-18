# Producción automática de capítulos con IA externa

## Objetivo de producto

Purffle debe producir y preparar de forma automática **2 o 3 capítulos diarios**, cada uno de **45 o 60 segundos**, en vídeo vertical 9:16. La IA externa de vídeo genera el material audiovisual; Purffle coordina la historia, continuidad, generación, audio, montaje, control de calidad y distribución. No se debe sustituir esta función por un editor manual, sprites movidos localmente ni un motor de animación casero.

El objetivo de calidad visual actual es una novela audiovisual con personas de apariencia realista y actuación creíble: movimiento corporal natural, miradas, expresiones sutiles, interacción con objetos, escucha y reacciones silenciosas, continuidad entre planos y episodios.

## Qué debe hacer Purffle

1. **Planificación narrativa:** crear la premisa, biblia de mundo/personajes, arco de temporada y guion de cada capítulo.
2. **Plan de generación:** convertir el guion en una instrucción audiovisual compacta, con acciones, personajes, localización, cámara, tono y continuidad.
3. **Generación externa:** solicitar a un proveedor de vídeo IA el capítulo completo de 45 o 60 segundos en 9:16, con referencias de personajes y continuidad cuando el modelo lo permita.
4. **Audio:** preservar las voces Qwen3 aprobadas por personaje. La música, ambientes y efectos pueden generarse o mezclarse aparte. El audio nativo del proveedor no debe reemplazar las voces aprobadas sin autorización.
5. **Montaje y validación:** normalizar a MP4 vertical, comprobar duración, resolución, pistas, sincronía, niveles de audio y reproducibilidad.
6. **Control narrativo/visual:** detectar cambios graves de identidad, vestuario, localización, contradicciones del guion, artefactos y tomas defectuosas. Un MP4 técnicamente válido no equivale a calidad artística aprobada.
7. **Planificación diaria:** encolar y gestionar 2–3 capítulos por día, respetando la cuota y el presupuesto diario; reintentos limitados y registrados, sin bucles que consuman cuota.
8. **Distribución:** preparar metadatos y publicación solo después de superar controles y autorización explícita. Durante desarrollo, publicación permanece desactivada.

## Arquitectura reutilizable

- series.py: biblia, personajes, continuidad, temporada, episodios y escenas.
- audio.py + Qwen3-TTS: voces aprobadas, diálogo, timing y mezcla. No regenerar ni sobrescribir audios aprobados.
- Adaptador externo de vídeo: contrato común para prompt, referencias, duración, relación de aspecto, resolución, tarea, resultado, cuota/coste y errores.
- media.py / FFmpeg: validación, normalización, montaje y mux de audio.
- pipeline.py y workflows: orquestación, reanudación, registro de estado y lotes.
- Distribución: conectores actuales detrás de controles de aprobación; no publicar durante pruebas.

El renderizador 2D motion.py queda como herramienta auxiliar/prototipo, no como solución de generación de los capítulos finales.

## Proveedor candidato investigado (no habilitado)

**PixVerse V7 mediante Runway Dev API** encaja técnicamente con el formato objetivo: generación de 3–60 segundos, 9:16, 480p/720p/1080p/2K, audio nativo opcional y referencias de imagen, vídeo y audio. El proveedor cobra por segundo y requiere saldo de créditos; por tanto, no es una opción gratuita y Purffle no debe llamarlo ni comprar créditos sin autorización.

Estimación publicada, sin referencias de vídeo ni reintentos (1 crédito = USD 0,01):

| Salida | 45 segundos | 60 segundos |
|---|---:|---:|
| 480p | USD 1,60 | USD 2,14 |
| 720p | USD 3,20 | USD 4,27 |

A 2–3 capítulos diarios durante 30 días, el coste bruto estimado sería aproximadamente USD 96–192/mes a 480p o USD 192–384/mes a 720p. No incluye reintentos, impuestos ni otros servicios. Las referencias de imagen/audio no añaden coste en la tarifa publicada; los vídeos de referencia sí se facturan por segundo. Revisar la tarifa oficial antes de cada habilitación porque puede cambiar.

Documentación oficial:
- Modelos y capacidades: https://docs.dev.runwayml.com/guides/models/
- Tarifas: https://docs.dev.runwayml.com/guides/pricing/
- API: https://docs.dev.runwayml.com/api/

## Ruta gratuita experimental

La integración experimental purffle_shorts.action_editor usa Action Editor Studio sobre Hugging Face ZeroGPU. Hugging Face documenta 5 minutos de GPU diarios para una cuenta gratuita, con cola compartida. Eso no equivale a cinco minutos de vídeo generado ni garantiza 2–3 capítulos diarios: el consumo real depende del modelo y debe medirse con una prueba autorizada. La integración permanece deshabilitada hasta validar una llamada real y revisar visualmente el MP4. No activar créditos ni facturación automática.

## Reglas económicas y de seguridad

- No comprar créditos, activar planes, añadir tarjetas ni habilitar cargos automáticos.
- No ejecutar una generación de pago sin una aprobación explícita para ese proveedor, modelo, resolución y presupuesto máximo.
- Estimar y mostrar el coste máximo antes de enviar cada trabajo; rechazarlo si excede el presupuesto autorizado.
- Guardar claves en variables de entorno/secretos, nunca en el repositorio, manifiestos o logs.
- Las reservas de cuota local son conservadoras y no sustituyen el control de uso real del proveedor.
- Limitar reintentos, conservar IDs de tarea y no repetir automáticamente trabajos de resultado incierto.
- No enviar referencias privadas ni voces aprobadas a proveedores sin revisar sus condiciones de tratamiento y retención.
- No publicar episodios automáticamente durante el desarrollo.

## Criterios de aceptación para dar Purffle por operativo

1. Generar un capítulo real de 45 segundos y otro de 60 segundos mediante IA externa, en 9:16.
2. Demostrar continuidad reconocible de protagonistas y escenarios en la misma serie.
3. Integrar las voces aprobadas sin reemplazarlas ni regenerarlas.
4. Exportar MP4 con duración, resolución, audio y sincronía comprobados.
5. Revisar la calidad visual y narrativa del piloto; no aceptar solo por pasar FFprobe.
6. Ejecutar un lote de 2–3 capítulos, medir coste, tiempo, tasa de éxito y reintentos.
7. Confirmar que el presupuesto y la cuota permiten sostener la cadencia antes de activarla.
8. Mantener publicación desactivada hasta aprobación explícita.

## Estado actual verificado

- La base narrativa y los manifiestos de series ya existen.
- La voz y el audio local Qwen3 tienen material aprobado que debe preservarse.
- PR #89 conecta diálogo, timing y render local, pero no genera por sí misma el vídeo final.
- PR #90 incorpora un adaptador experimental de Action Editor/ZeroGPU, todavía sin prueba real aprobada.
- No se ha generado ni aprobado todavía un capítulo final de 45/60 segundos con un proveedor externo.
- La generación de 2–3 capítulos diarios aún no está demostrada ni en cuota gratuita ni en coste/tiempo.

No declarar el proyecto terminado hasta cumplir los criterios de aceptación anteriores.
