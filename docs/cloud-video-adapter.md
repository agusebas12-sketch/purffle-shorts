# Adaptador cloud de vídeo: contrato, capacidad y límites

Purffle necesita que una IA externa genere capítulos audiovisuales completos de 45 o 60 segundos, verticales 9:16, con un objetivo de 2–3 capítulos diarios. El adaptador de vídeo es una etapa central del producto, no una herramienta auxiliar de animación local.

## Integración experimental gratuita: Action Editor / Hugging Face

purffle_shorts.action_editor integra Action Editor Studio mediante Gradio/ZeroGPU. La integración permite solicitar un clip vertical de 5–60 segundos, pero permanece deshabilitada hasta una prueba real autorizada y una revisión visual del MP4. No se debe declarar proveedor operativo por tener el código integrado.

Hugging Face documenta para cuentas Free **5 minutos de GPU diarios** en ZeroGPU, con cola compartida. Esta cuota mide tiempo de GPU, no duración del vídeo resultante. No demuestra que se puedan producir 2–3 capítulos al día. El consumo real de una generación de 45/60 segundos debe medirse con una prueba autorizada; si la cuota no alcanza, el sistema debe detenerse sin cambiar a un proveedor de pago.

La reserva local de 300 GPU-segundos es un límite de protección, no una cotización ni un medidor de facturación del proveedor. El presupuesto de una llamada individual y el acumulado diario deben comprobarse antes de enviarla. No activar créditos prepagados ni cargos automáticos.

## Proveedor comercial técnicamente compatible: PixVerse V7 / Runway Dev

La documentación oficial actual describe pixverse_v7 con duración de 3–60 segundos, relación 9:16, resoluciones 480p/720p/1080p/2K, audio nativo opcional y referencias de imagen, vídeo y audio. Por formato, es un candidato adecuado para un capítulo completo en una sola generación. No es gratuito: Runway Dev vende créditos a USD 0,01 cada uno.

Tarifa publicada de PixVerse V7:
- 480p: 3,552 créditos por segundo (USD 0,03552/s).
- 720p: 7,104 créditos por segundo (USD 0,07104/s).
- 1080p: 14,208 créditos por segundo.
- 2K: 26,64 créditos por segundo.
- Las referencias de imagen/audio no añaden coste; el vídeo de referencia sí se factura por segundo.

Coste base estimado sin vídeo de referencia ni reintentos:
- 45 s: USD 1,60 a 480p o USD 3,20 a 720p.
- 60 s: USD 2,14 a 480p o USD 4,27 a 720p.
- 2–3 capítulos/día durante 30 días: aprox. USD 96–192 a 480p o USD 192–384 a 720p.

Estas cifras son estimaciones, no una autorización de gasto. No llamar a Runway Dev ni comprar créditos sin autorización expresa del usuario para un presupuesto concreto. Verificar siempre las tarifas vigentes.

## Contrato del adaptador

Cada proveedor debe declarar:
- modos disponibles: texto-a-vídeo, imagen-a-vídeo, referencias de personajes, vídeo-a-vídeo y audio;
- duración mínima/máxima, ratio, resoluciones y límites de entrada;
- estructura de prompt y formato de referencias;
- estado/ID de tarea, URL de salida, coste real y consumo de cuota;
- límites de concurrencia, timeout, cancelación, retención y política de datos.

Cada solicitud de episodio debe incluir:
- título/ID de serie y episodio;
- duración objetivo exacta: 45 o 60 segundos;
- prompt audiovisual derivado del guion y la biblia de personajes;
- referencias visuales autorizadas para personajes, vestuario y escenarios;
- ratio 9:16, resolución elegida y preferencias de audio;
- presupuesto máximo y número máximo de reintentos.

## Protecciones

- No hay llamadas remotas sin aprobación explícita por llamada.
- Ningún proveedor de pago se habilita por defecto.
- No hay fallback silencioso de gratuito a pago.
- No se publican vídeos.
- Los resultados deben ser MP4 reproducibles, con vídeo vertical y duración comprobada mediante FFprobe.
- Se rechazan archivos demasiado grandes, rutas inseguras, URLs fuera del host permitido y sobrescrituras.
- Se conserva el registro de uso y el ID de tarea incluso si falla la descarga.
- No se repiten trabajos de resultado incierto; se consulta su estado primero.
- El audio de las voces aprobadas se conserva; el audio nativo del proveedor no lo sustituye sin aprobación.
- No registrar tokens ni datos personales en logs.

## Criterio de capacidad diaria

El objetivo de 2–3 capítulos diarios solo se puede marcar como alcanzable tras medir, durante un lote de prueba:
- consumo real de GPU/créditos por capítulo;
- tiempo de cola y generación;
- porcentaje de resultados técnicamente válidos;
- calidad visual/narrativa y continuidad;
- número de reintentos;
- coste final diario y mensual.

La cuota gratuita de Hugging Face es compartida y limitada. Si no alcanza, Purffle debe parar y mostrar el bloqueo, nunca comprar créditos ni migrar a un servicio de pago automáticamente.

## Uso actual desde código

La función render_action_editor_video genera un único MP4 vertical de 5–60 segundos, usa HF_TOKEN, registra una reserva de GPU y deja la publicación desactivada. No debe usarse en producción hasta validar el endpoint real y revisar visualmente el resultado. La bandera ACTION_EDITOR_LIVE_VERIFIED permanece en False.
