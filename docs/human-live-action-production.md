# Producción de novelas audiovisuales con personas humanas

## Objetivo

Convertir Purffle en una línea automatizada de producción de novelas audiovisuales verticales (9:16), protagonizadas por personas de apariencia realista. La prioridad es la actuación humana convincente: movimiento corporal articulado, miradas, expresiones sutiles, interacción con objetos, escucha y reacciones silenciosas, continuidad física y emocional entre planos y episodios.

No es un proyecto anime, no es un generador de vídeos de datos y no es una aplicación de edición manual.

## Reutilizar la línea de producción existente

La arquitectura existente de Purffle Shorts sigue siendo la base para las partes que ya resuelve:

1. LLM: desarrollo de premisa, biblia de mundo/personajes, escaleta, guion dialogado, planificación de escenas y metadatos.
2. Biblia y manifiestos de serie (`series.py`): identidad persistente de personajes, relaciones, canon, continuidad y planificación de episodios.
3. Audio (`audio.py` y Qwen3-TTS): voces aprobadas por personaje, diálogo, pausas, música, ambientes y efectos. Las referencias y mezclas aprobadas no se regeneran ni sobrescriben.
4. Recursos y montaje (`media.py`, `render.py`, FFmpeg): ingestión de planos, montaje, mezcla, subtítulos cuando aporten valor, portada y exportación MP4.
5. Distribución (`youtube.py`, `crosspost.py` y workflows): metadatos, preparación y publicación, siempre desactivada durante desarrollo y pruebas.
6. GitHub Actions: orquestación de trabajos reproducibles y conservación del estado de temporada, sin asumir que Actions ofrece GPU gratuita.

El antiguo material de stock (Pixabay/Pexels u otras fuentes autorizadas) puede servir como planos de establecimiento, escenarios, transiciones y B-roll. No debe fingir que un protagonista recurrente es la misma persona cuando la identidad visual no coincide.

## Cambio necesario: motor de interpretación visual

El renderizador 2D cut-out actual (`motion.py`) solo anima capas y rigs suministrados. No genera actuación humana realista por sí mismo. Debe conservarse como herramienta auxiliar/prototipo, pero no presentarse como solución final para la novela.

La nueva etapa visual debe ser un adaptador de proveedores de vídeo alojados en la nube. El dispositivo Android solo administra Purffle; los modelos pesados se ejecutan en infraestructura externa.

### Contrato del adaptador de vídeo

Cada proveedor futuro debe poder recibir, como mínimo:

- imagen/referencia aprobada del personaje y referencias de vestuario/escenario;
- descripción del plano, acción física y actuación emocional;
- vídeo de referencia de movimiento cuando el proveedor lo admita;
- duración y relación de aspecto;
- restricciones negativas para anatomía, identidad, vestuario, cámara y artefactos.

Debe devolver:

- archivo de vídeo descargable;
- duración, resolución, relación de aspecto y códec detectados;
- identificador de tarea/proveedor y estado;
- coste/créditos consumidos, si el proveedor los expone;
- errores recuperables y no recuperables.

El adaptador no puede asumir que todos los proveedores aceptan las mismas entradas. Las capacidades deben declararse explícitamente (texto-a-vídeo, imagen-a-vídeo, referencia de personaje, transferencia de movimiento, audio, duración, resolución, límites, coste y política de retención).

### Política económica y de seguridad

- Por defecto, solo proveedores gratuitos o cuotas gratuitas explícitamente disponibles.
- No introducir claves, suscripciones, tarjetas, compras de créditos ni cargos automáticos.
- No ejecutar una generación remota si el coste no se puede determinar o supera el presupuesto autorizado.
- Cuotas, colas, límites y disponibilidad deben consultarse antes de lanzar lotes.
- Guardar claves únicamente en GitHub Secrets/entorno seguro; nunca en código, manifiestos, logs o artefactos.
- No enviar voces, imágenes privadas ni referencias de personajes a un proveedor sin una decisión explícita sobre sus términos y retención.
- Ningún flujo de desarrollo publica automáticamente.

## Continuidad de personaje y escena

La unidad de generación es el plano o toma, no el episodio completo. Cada toma debe estar asociada a:

- ID estable de personaje y versión de su referencia visual;
- vestuario, peinado, edad aparente y rasgos que deben permanecer;
- ubicación, hora, iluminación y posición inicial/final;
- acción física observable, intención emocional y reacción del otro personaje;
- encuadre, lente/cámara y continuidad con el plano anterior;
- diálogo y hablante, sincronizados después con la pista de voz aprobada;
- procedencia/licencia de cada recurso.

La biblia de personajes y el canon de la serie son la fuente de verdad. Si una toma cambia identidad, ropa, escenario o continuidad, debe marcarse para regeneración/revisión y no pasar silenciosamente al montaje.

## Flujo de producción objetivo

1. Planificar episodio y dividirlo en escenas y planos.
2. Validar guion, reparto presente, diálogo y continuidad.
3. Resolver qué planos pueden ser B-roll autorizado y cuáles necesitan protagonistas.
4. Generar cada toma con el adaptador cloud seleccionado y registrar cuota/coste.
5. Validar técnicamente los archivos y revisar identidad, anatomía, movimiento, actuación y continuidad.
6. Sincronizar las voces Qwen3 aprobadas; no regenerar referencias ni mezclas ya aprobadas.
7. Montar con FFmpeg: ritmo de novela, planos de reacción, pausas, música, ambientes y mezcla.
8. Exportar MP4 vertical y un informe de calidad/procedencia.
9. Mantener publicación desactivada hasta aprobación humana explícita.

## Hitos y criterios de aceptación

### Hito 1 — Recuperación y protección de la línea anterior

- Identificar las capacidades reales de guion, stock, audio, render, metadatos y publicación.
- No restaurar el workflow antiguo de publicación de Shorts sin revisar sus secretos, cuotas y estado OAuth.
- No incorporar la PR histórica de avatares cúbicos/Roblox: su estética no cumple el objetivo humano realista.
- No fusionar la PR de render dialogado hasta contar con revisión independiente y CI verde.

### Hito 2 — Primer plano humano en nube

- Usar un proveedor externo con cuota gratuita confirmada, sin pagos.
- Obtener un clip real descargable de una persona con movimiento corporal observable.
- Registrar proveedor, modelo, resolución, duración, limitaciones y coste real.
- Si no hay proveedor gratuito utilizable, detenerse y reportar el bloqueo; no simular el resultado con sprites.

### Hito 3 — Escena dialogada de dos personajes

- Ambos personajes mantienen identidad y vestuario.
- Hay turnos de diálogo, escucha, reacciones silenciosas y movimiento natural.
- Voces Qwen3 aprobadas y sincronizadas.
- Escena MP4 completa, reproducible y revisada por el creador.

### Hito 4 — Episodio piloto

- Varias escenas con continuidad narrativa y visual.
- Montaje, sonido y exportación 9:16.
- Ninguna publicación automática hasta aprobación expresa.

### Hito 5 — Producción por lotes

Solo después de aprobar el piloto, medir rendimiento y cuotas para fijar una cadencia realista. No prometer 3–4 episodios diarios hasta medir el coste, tiempo de cola, tasa de tomas válidas y trabajo de revisión.

## Estado actual verificado

- `series.py` ya modela biblias de personajes/mundo, episodios, escenas, diálogo y claves de actuación.
- `pipeline.py` contiene la línea anterior de guion, voz, recursos, render y publicación para vídeos cortos.
- `motion.py` es un renderizador local 2D de capas/rigs; no es generación de vídeo humano realista.
- La PR #89 conecta diálogo Qwen3, timing medido, rigs de boca y mux MP4, pero declara explícitamente que no crea arte humano ni actuación corporal natural. Está abierta y aún no tiene aprobación independiente.
- La PR #8 histórica genera avatares cúbicos y no es apta para la dirección visual actual.
- No se ha verificado todavía un proveedor cloud gratuito que permita producir episodios completos ni un MP4 de novela humana realista.

Este documento define el trabajo de adaptación; no afirma que el motor cloud o la calidad final estén implementados.
