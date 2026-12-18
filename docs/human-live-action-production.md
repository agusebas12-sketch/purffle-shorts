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

## Investigación de proyectos open source y alternativas gratuitas (18-12-2026)

La búsqueda en GitHub encontró proyectos y modelos útiles, pero **no un repositorio que incluya simultáneamente generación de vídeo potente, GPU gratuita garantizada y capacidad demostrada de producir 2–3 capítulos de 45/60 segundos cada día**. GitHub aloja código y workflows; no proporciona por sí mismo la GPU de inferencia. Las demos públicas usan recursos compartidos, colas y cuotas que pueden cambiar o agotarse.

### Candidato open-weight más interesante: LTX-2.5

- Repositorio oficial: https://github.com/Lightricks/LTX-2
- Pesos: https://huggingface.co/Lightricks/LTX-2.5
- La versión 2.5 incorpora generación multi-shot nativa, continuidad de identidad/entorno/iluminación/voz entre planos y audio-vídeo sincronizados. Es la coincidencia técnica más cercana a una producción episódica por escenas.
- El código está bajo Apache 2.0; los pesos tienen licencia LTX-2.x Community License. La página del modelo indica uso comercial/producción sin coste para entidades por debajo de USD 10M de ingresos anuales, sujeto a los términos completos de esa licencia.
- Requisito práctico: los componentes listados suman alrededor de 66 GiB de descargas de modelo. No es ejecutable en el Redmi ni en el hardware local conocido de Purffle. Necesita GPU de nube o estación de trabajo potente.
- Conclusión: **candidato prioritario para probar en una GPU cloud gratuita/compartida si se encuentra un endpoint realmente accesible**, pero el modelo abierto no implica inferencia gratuita ni disponibilidad diaria.

### Wan 2.2

- Repositorio oficial: https://github.com/Wan-Video/Wan2.2
- Dispone de text-to-video, image-to-video, modelos de 5B y 14B, 720p/24fps en la variante TI2V-5B y variantes de animación/reemplazo de personaje.
- La documentación oficial indica que el modelo 14B requiere GPU de gama alta (la inferencia T2V de referencia indica 80 GB VRAM); la variante 5B está orientada a hardware potente de consumo, como RTX 4090.
- Hay demos públicas y notebooks comunitarios, pero una demo gratuita compartida no es un servicio de producción con SLA ni cuota garantizada.
- Conclusión: alternativa open-weight útil para pruebas de planos o clips, pero no se ha demostrado una ruta gratuita sostenible de capítulos completos.

### Demos y herramientas de comunidad

- NiftyVid: https://github.com/IgorCSIS/nifty-vid — proyecto MIT que anima una imagen con Wan 2.2 I2V a través de un Space público de Hugging Face; declara no requerir cuenta ni API key. Es una herramienta de imagen-a-clip corto, no un generador de capítulos narrativos completos, no resuelve continuidad entre escenas y depende de una GPU pública compartida.
- Wan Video Studio: https://github.com/kyuz0/wan-video-studio — interfaz/workflows de Wan; aporta organización y controles para generación, pero no incluye GPU gratuita garantizada.
- CogVideo: https://github.com/zai-org/CogVideo — modelos abiertos de texto/imagen a vídeo; opción de investigación, no se ha verificado un endpoint gratis con duración/cadencia adecuada para Purffle.
- ComfyUI: https://github.com/comfyanonymous/ComfyUI — orquestador visual extensible con workflows de Wan/LTX; es infraestructura de ejecución, no un modelo ni un servicio gratuito de GPU.
- Catálogos de referencia: https://github.com/backblaze-labs/awesome-video-generation y https://github.com/augstai/awesome-ai-video-generation. Son listas de proyectos, no proveedores de inferencia.

### Límite real de Hugging Face ZeroGPU

La documentación oficial vigente: https://huggingface.co/docs/hub/spaces-zerogpu
- Cuenta Free: 5 minutos de GPU diarios; usuario no autenticado: 2 minutos.
- La cola es compartida y la cuota es tiempo de GPU, **no duración de vídeo**.
- La cuota puede variar según la cuenta y la configuración; al agotarla, no debe suponerse que se puede seguir gratis.
- Esto no permite prometer 2–3 capítulos diarios sin medir primero el consumo real y la disponibilidad.
- No se debe permitir que un saldo o créditos de pago activen facturación automática.

### Decisión técnica provisional

1. Mantener el adaptador de proveedor independiente del modelo, para que Purffle pueda probar LTX-2.5, Wan u otro motor sin rehacer narrativa, audio y montaje.
2. Priorizar una prueba real de LTX-2.5 multi-shot en una instancia gratuita/compartida solo si el proveedor publica claramente cuota, autenticación, límites y no exige pago ni tarjeta.
3. Mantener Wan 2.2 como segunda opción para generación por escenas/planos, con referencias visuales y continuidad gestionada por Purffle.
4. No confundir un clip I2V de 3–10 segundos con un capítulo de 45/60 segundos. Si el proveedor solo genera clips cortos, medir la continuidad al concatenarlos y no dar por cumplido el objetivo por duración agregada.
5. Antes de integrar un Space o API, verificar su estado actual, licencia del modelo, contrato de entrada/salida, tiempo GPU por clip, límites de duración, rate limits, almacenamiento y política de datos. No enviar voces ni referencias privadas hasta revisar retención y condiciones.
6. No automatizar el uso de demos públicas saltándose colas, límites o autenticación.

## Ruta gratuita experimental actual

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
- La CI de PR #90 falló en Python 3.11 por un único import `uuid` sin uso en `purffle_shorts/action_editor.py`; se eliminó ese import en el commit `c031da0` y se debe volver a ejecutar CI.
- No se ha generado ni aprobado todavía un capítulo final de 45/60 segundos con un proveedor externo.
- La generación de 2–3 capítulos diarios aún no está demostrada ni en cuota gratuita ni en coste/tiempo.

No declarar el proyecto terminado hasta cumplir los criterios de aceptación anteriores.


## Integración directa de proveedores cloud (18-12-2026)

### Kling 4.0 Omni — generación visual
- Adaptador: `purffle_shorts.kling_video.KlingVideoClient`.
- API oficial: https://kling.ai/document-api/api/video/4-0
- Kling 4.0 genera hasta 30 segundos por tarea, acepta referencias multimodales y hasta 3 perfiles de voz por solicitud. La API requiere una clave y recursos/créditos de generación; no es una ruta gratuita garantizada.
- Por tanto, los episodios de 45/60 segundos se deben planificar en clips de 30+15 o 30+30 segundos, con continuidad de referencias entre clips y montaje posterior. No declarar un episodio completo hasta validar la continuidad real.
- El adaptador solo crea una tarea cuando recibe aprobación explícita por llamada, cotización estimada y límite máximo de gasto. Conserva el ID para consultar estado; nunca reenvía automáticamente una generación incierta.
- Las voces Qwen3 aprobadas no se sustituyen. No subir voces privadas para clonar en Kling sin revisión y autorización independiente.

### Sync Labs — sincronización de labios con audio aprobado
- Adaptador: `purffle_shorts.lipsync.SyncLabsClient`.
- API oficial: https://sync.so/docs/api-reference/api/generate-api/create
- Recibe vídeo + pista de audio y devuelve un vídeo con movimientos de labios sincronizados. Es la etapa preferida para conservar las voces Qwen3 ya aprobadas.
- La prueba gratuita publicada ofrece 3 generaciones compartidas al mes, máximo 15 segundos por generación. No sirve para producir 2–3 capítulos completos diarios; el uso a escala es de pago.
- Para episodios largos se deben sincronizar planos/segmentos de diálogo por separado, con selección de hablante y posterior montaje. No aplicar el mismo audio a una escena con varios personajes hablando simultáneamente.
- La API usa `SYNC_API_KEY`, clave de idempotencia para evitar duplicados, y consulta de estado por ID. Los adaptadores no hacen reintentos de creación, descargas ni publicación.

### Estado y límites
- Se añadieron adaptadores REST y pruebas unitarias simuladas. Esto valida el contrato local y los bloqueos, no acredita una generación real.
- Ninguna clave de proveedor está configurada y no se ha enviado ninguna llamada remota ni gastado créditos.
- No se permite pagar, activar facturación, subir material privado ni publicar sin autorización específica.
- Kling/Sync Labs son integraciones técnicas preparadas para prueba controlada; la calidad de actuación, continuidad y sincronización debe validarse con un piloto real antes de habilitar producción.


## Distribución que debe preservarse

- El flujo anterior de Purffle ya tenía GitHub Actions ejecutando la publicación diaria en YouTube; la autorización de YouTube estaba guardada en GitHub Secrets.
- La distribución prevista/automatizada es YouTube e Instagram. TikTok se prepara y entrega como borrador para publicación manual; no habilitar publicación automática en TikTok.
- La PR no debe reemplazar ni romper esas integraciones existentes. Durante las pruebas de vídeo cloud, la publicación permanece desactivada; al habilitar producción, se reutiliza el flujo de publicación configurado y sus controles.
- No se ha identificado en el historial un proveedor de generación de vídeo externo que estuviera configurado anteriormente. El nuevo adaptador Kling es una integración nueva, no la recuperación de una API ya conectada.
