# Ruta de producción vocal sin degradar la calidad

Este documento complementa `VOICE_BIBLE.md`. Es una decisión de producción, no una autorización para grabar, clonar o publicar voces.

## Conclusión

Para conseguir cuatro voces realmente propias sin pagar un proveedor de TTS, la ruta de mayor calidad y menor riesgo es **interpretación humana original grabada directamente para la serie**. Los archivos de los intérpretes se convierten en el audio de producción; no hace falta clonar sus voces con IA.

No hay una solución que garantice simultáneamente cuatro identidades vocales originales, calidad alta, continuidad profesional, cero presupuesto y cero colaboración humana. Si no se dispone de voces autorizadas, el reparto definitivo debe seguir pendiente.

## Evaluación técnica de TTS local

La primera opción que merece una prueba de viabilidad local es **Pocket TTS**, no Chatterbox: el proyecto oficial declara 100 millones de parámetros, ejecución CPU, uso de dos núcleos, soporte de español y clonación a partir de un WAV. Es una opción prometedora para evitar cuotas de API, pero sus cifras de rendimiento publicadas en un Mac de escritorio no prueban que funcione en Android/proot ni que dé calidad suficiente para la serie. La calidad y licencia de cada voz de referencia deben revisarse por separado.

Antes de descargar pesos o instalar dependencias, ejecutar el preflight de solo lectura:

```bash
python scripts/check_local_tts_readiness.py --path .
```

El preflight no instala, descarga ni sintetiza nada. Exige como umbral conservador 4 GiB de RAM disponible y 8 GiB de espacio libre. Superarlo solo habilita diseñar una prueba aislada; no garantiza compatibilidad ni autoriza la instalación. Si no supera el umbral, detenerse y no intentar cargar el modelo en el teléfono.

**Chatterbox Multilingual V3 queda como alternativa secundaria, no como primera instalación.** Su repositorio oficial indica que el proyecto fue retirado como investigación en agosto de 2026 y quedó archivado sin mantenimiento. Aunque el código mantiene licencia MIT y el modelo admite español/japonés y referencias de voz, su tamaño aproximado de 500 millones de parámetros lo hace menos apropiado para el hardware móvil disponible. No debe confundirse la licencia del código/modelo con los derechos sobre las grabaciones de referencia.

## Qué se ha descartado

- **Azure/Edge y otros catálogos estándar:** sirven para pruebas, pero siguen siendo voces de catálogo y no satisfacen el objetivo de originalidad.
- **F5-TTS / XTTS:** necesitan grabaciones de referencia y tienen condiciones de licencia que deben revisarse modelo por modelo. No se instalarán en el teléfono ni se usarán para producción comercial sin confirmar derechos y licencia del modelo.
- **Cambios de pitch, velocidad, ecualización o reverberación:** pueden ayudar a diferenciar interpretaciones, pero no convierten una voz de catálogo en una identidad original.
- **Una sola referencia reutilizada para los cuatro personajes:** descartada; no produce cuatro identidades independientes.

## Límite ético y de colaboración

La comunidad Voice Acting Club clasifica como no remuneradas las colaboraciones sin pago monetario y reserva esa vía para proyectos de afición que no estén destinados a uso comercial ni monetización significativa. También prohíbe pedir grabaciones para entrenar modelos de voz sin autorización y compensación adecuadas. Por tanto:

- No publicar una convocatoria de voluntariado mientras Purffle se plantee monetizar episodios, publicidad o contenido.
- No ofrecer solo «exposición», créditos o pagos futuros hipotéticos como sustituto de remuneración.
- Si se abre casting para una producción monetizada, ofrecer pago claro y acordado antes de pedir trabajo.
- Si no hay presupuesto, no pedir trabajo gratuito a intérpretes externos. Mantener el reparto pendiente o usar únicamente una interpretación propia del creador como pista temporal, si decide grabarla.
- No usar audios de audición para entrenar/clonar voces. La autorización para actuar en la serie no implica permiso para generar una réplica sintética.

## Ruta A — prueba interna sin coste

Solo si el creador decide hacerlo:
1. Grabar una prueba propia de 15–30 segundos por personaje con el móvil, en una habitación silenciosa.
2. Interpretar las líneas de prueba incluidas abajo sin imitar a actores reales ni personajes existentes.
3. Mantener los archivos como **scratch / referencia interna**, no como voces definitivas ni como material para clonar.
4. Escuchar el diálogo alternado y evaluar inteligibilidad, diferenciación y naturalidad con la biblia vocal.
5. No tocar el audio aprobado E001 V2 ni sustituir ningún archivo de producción.

Esta prueba sirve para comprobar si las direcciones de personaje funcionan en voz humana. No presupone que el creador vaya a interpretar el reparto ni que las pistas deban publicarse.

## Ruta B — casting humano para publicación monetizada

Cuando exista presupuesto:
1. Publicar una convocatoria remunerada con tarifa, número aproximado de líneas/minutos, calendario, revisiones y uso previsto.
2. Seleccionar intérpretes que acepten continuidad de temporada y grabación remota.
3. Acordar por escrito el pago y una licencia de uso concreta para los episodios, trailers y plataformas indicadas.
4. Mantener los derechos de la interpretación del actor; no exigir cesión ilimitada por defecto.
5. Tratar entrenamiento de IA, clonación, síntesis futura y sublicencia como permisos separados, opcionales y expresos; no incluirlos en la licencia de actuación ordinaria.
6. Grabar una muestra común y una escena compartida antes de cerrar el reparto.
7. Aprobar solo si cada voz supera los criterios de `VOICE_BIBLE.md`.

## Material de prueba de interpretación

Usar una frase común para comparar la actuación, no para comparar modelos:

**Frase común:** «La ciudad recuerda lo que nosotros olvidamos.»

**Mara:** «¿Por eso aparecen símbolos cuando llueve?»

**Teo:** «Entonces, ¿quién está recordando algo que aún no ha ocurrido?»

**Inés:** «Son fragmentos de recuerdos. Seguid las marcas, pero no las toquéis.»

**Madre:** «No confíes en la primera luz.»

Cada intérprete debe grabar la frase común y su línea de personaje. No solicitar una escena larga ni trabajo de producción en la audición inicial.

## Especificación de entrega cuando haya intérpretes

- Preferido: WAV PCM mono, 48 kHz, 24-bit; si el equipo no lo permite, WAV PCM mono 44.1/48 kHz y conservar la toma original.
- Habitación silenciosa, móvil/micrófono fijo, distancia constante, sin música, filtros, reverberación ni reducción de ruido agresiva.
- Grabar cada línea por separado con unos segundos de silencio al inicio y al final.
- Nombre de archivo estable: `personaje_episodio_escena_linea_take.wav`.
- Entregar toma limpia y, si se solicita, una segunda toma interpretativa; no normalizar ni comprimir en origen.
- Purffle hará edición, limpieza moderada, sincronización y mezcla después de la aprobación interpretativa.

## Estado y protección de la producción existente

- No se ha contactado ni contratado a intérpretes.
- No se ha publicado una convocatoria.
- No se han generado ni clonado voces.
- No se ha instalado ningún modelo.
- No se han consumido cuotas ni servicios de pago.
- Los planes de audio, guiones E001–E005, manifiestos, timing y audio V2 aprobado de E001 no se modifican.
