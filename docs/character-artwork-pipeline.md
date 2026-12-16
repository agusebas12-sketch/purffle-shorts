# Preparar arte de personajes 2D para Purffle

Purffle puede importar ilustraciones por capas en formato **OpenRaster (.ora)**, un formato abierto que exportan editores de dibujo compatibles. Esto permite conservar cabello, cabeza, torso, brazos, ojos y boca como PNG transparentes independientes, en vez de intentar cortar una ilustración plana mediante heurísticas que pueden destruir contornos.

## Flujo de trabajo

1. Crear o abrir el personaje en un editor que exporte OpenRaster.
2. Mantener cada pieza articulable en una capa independiente y nombrarla de forma clara (por ejemplo, `Torso`, `Head`, `Hair-front`, `Arm-upper-left`, `Mouth`, `Eyes`).
3. Exportar una copia como `.ora`. Mantener el original editable.
4. Importar a una carpeta de salida nueva:

```bash
python scripts/import_openraster_character.py \
  /ruta/al/personaje.ora \
  production/series/mi-serie/assets/characters/mara-artwork
```

El importador escribe PNG RGBA recortados al contenido visible de cada capa y un `artwork-inventory.json` con dimensiones del lienzo, posición original de cada recorte, jerarquía de grupos, orden, visibilidad, opacidad propia de la capa, opacidad heredada del grupo, opacidad efectiva, modo de composición y nombre original. No modifica el ORA ni sobrescribe carpetas existentes.

## De inventario a rig validado

El conversor siguiente transforma el inventario en el formato que ya consume el renderer Pillow de Purffle. **No adivina anatomía, padres, pivotes, puntos de unión, profundidad ni movimientos**: todos esos datos deben estar escritos en un JSON de autoría. Esto evita que un personaje cambie de proporciones o que las articulaciones queden mal conectadas.

Crea `rig-authoring.json` junto al inventario. Ejemplo mínimo (las coordenadas de `pivot` son locales al PNG; `attach` son locales a la imagen del padre):

```json
{
  "schema_version": 1,
  "width": 360,
  "height": 640,
  "root_position": [0.5, 0.72],
  "nodes": [
    {
      "id": "torso",
      "layer_id": "torso",
      "parent": null,
      "pivot": [90, 150],
      "z": 0,
      "keyframes": [{"at": 0}, {"at": 1}]
    },
    {
      "id": "head",
      "layer_id": "head",
      "parent": "torso",
      "pivot": [60, 60],
      "attach": [90, 12],
      "z": 2,
      "keyframes": [{"at": 0}, {"at": 1}]
    }
  ]
}
```

Después ejecuta:

```bash
python scripts/build_rig_from_inventory.py \
  production/series/mi-serie/assets/characters/mara-artwork/artwork-inventory.json \
  production/series/mi-serie/assets/characters/mara-artwork/rig-authoring.json \
  production/series/mi-serie/assets/characters/mara-artwork/rig.json
```

El conversor reutiliza el validador de producción `prepare_rig`; por tanto, comprueba jerarquía, raíz única, ciclos, PNG, pivotes, uniones, keyframes, variantes y límites de memoria antes de escribir. El archivo de salida debe ser nuevo y nunca se sobrescribe. Las rutas de imágenes permanecen relativas al paquete de arte.

**Límites explícitos:** por ahora se rechazan capas ocultas, con opacidad distinta de 100% o con modos de composición distintos de normal (`svg:src-over`), porque el renderer todavía no reproduce esas propiedades. No se descartan ni se aplanan silenciosamente. Corrige esas propiedades en el documento ORA o no incluyas esas capas en el mapeo.

## Límites de seguridad

- Entrada ORA comprimida: 128 MiB máximo.
- Contenido ZIP descomprimido: 256 MiB máximo.
- Lienzo: hasta 4096 px por lado y 32 MP.
- Máximo 64 capas; cada PNG hasta 16 MP; suma de píxeles de capas hasta 32 MP.
- Se rechazan rutas ZIP inseguras, capas sin alpha visible, formatos inesperados y destinos existentes.
- La importación, conversión, rigging y render son locales/offline; no llaman a servicios cloud ni APIs de pago.


## Revisión visual reproducible del rig

Después de importar el ORA y crear un `rig.json` con movimientos explícitos, genera un paquete de revisión:

```bash
python scripts/render_character_rig_review.py \
  --rig production/series/mi-serie/assets/characters/mara-artwork/rig.json \
  --background background.png \
  --output-dir production/series/mi-serie/assets/characters/mara-artwork/review
```

El comando exporta tres archivos dentro de una carpeta nueva o vacía:

- `character-review.mp4`: render real del rig mediante el renderer local y FFmpeg.
- `contact-sheet.png`: cinco muestras de la escena (0%, 25%, 50%, 75% y 100%).
- `review-report.json`: resolución, FPS, duración y detección básica de cambios entre fotogramas.

El fondo y las imágenes del rig deben permanecer dentro del paquete de arte. La carpeta de revisión también debe estar dentro de ese paquete. No se sobrescriben resultados existentes; el manifiesto temporal se elimina al terminar. No se toca ningún episodio ni se realiza ninguna llamada de red.

**Importante:** `motion_detected` solo indica si las cinco muestras son distintas. No evalúa anatomía, uniones, consistencia del personaje, estilo anime ni calidad artística. Esas comprobaciones requieren revisar el MP4 y la hoja de poses visualmente. Un resultado estático no se considera prueba de animación.


## Personaje anime de diagnóstico por capas

Para probar el renderer sin esperar a recibir un ORA de producción, existe un generador local de un personaje original anime-inspirado. Dibuja piezas transparentes independientes (torso, piernas, brazos articulados, manos, cabeza, cabello, ojos y boca), con variantes faciales y movimiento secundario. No utiliza APIs ni modelos remotos y no modifica las series existentes.

```bash
python scripts/create_anime_character_sample.py \
  --output-dir /tmp/purffle-anime-character-sample
```

El comando genera `rig.json`, las piezas PNG y una carpeta `review/` con MP4, hoja de poses e informe, usando el renderer 2D real. Para generar solo los recursos y validar el manifiesto sin FFmpeg:

```bash
python scripts/create_anime_character_sample.py \
  --output-dir /tmp/purffle-anime-character-sample \
  --no-render
```

Este recurso es un **prototipo técnico de arte original**, no un personaje de la serie ni una demostración de acabado comercial anime. Sirve para comprobar que las partes, jerarquía, expresiones, movimiento y exportación funcionan de extremo a extremo. La calidad artística y la deformación visual deben revisarse a ojo; el informe no las certifica. La carpeta de salida debe estar vacía y no se sobrescriben archivos.
