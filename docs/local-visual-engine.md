# Motor visual local de Purffle — Local Dream + animación 2D

## Estado y alcance

Purffle sigue siendo la automatización que produce capítulos de anime verticales; Local Dream es solo un proveedor local de imágenes. Esta integración no convierte Local Dream en el producto ni añade una interfaz manual de producción.

El primer proveedor operativo para Android es **Local Dream**, mediante su API HTTP de loopback. La integración sigue la [referencia HTTP oficial de Local Dream](https://ld.chino.icu/features/http-api). La aplicación debe estar abierta y el modelo seleccionado/cargado. El backend escucha en `127.0.0.1:8081`; la integración no permite hosts remotos y no descarga modelos, usa créditos ni contacta servicios cloud.

El renderer `motion.py` incluye composición por capas y rigs 2D jerárquicos: interpola transformaciones, articula partes conectadas por pivotes, cambia variantes faciales y produce fotogramas reales. Incluye acciones reutilizables (respiración, balanceo, asentir, mirar, saludar, gesticular, caminar y correr) y pistas aproximadas de visemas. No debe describirse como animación generativa completa ni como actuación humana automática. El vídeo generativo será un adaptador opcional separado, no el camino predeterminado.

## Requisitos en Android

1. Abrir Local Dream.
2. Seleccionar el modelo SD1.5 ya descargado y esperar a que termine de cargar.
3. Mantener Local Dream abierto mientras Purffle genera.
4. Ejecutar el comando desde Termux/Debian en el mismo teléfono. No se necesita ADB ni un servidor externo.

La API solo arranca después de cargar un modelo. Si Purffle recibe conexión rechazada, comprobar primero que Local Dream sigue abierto y el modelo está cargado. No descargar otro modelo para resolverlo.

## Preflight sin generar

```bash
purffle-shorts series visuals --manifest path/to/asset-manifest.json --dry-run
```

## Generación local explícita

```bash
purffle-shorts series visuals \
  --manifest path/to/asset-manifest.json \
  --provider localdream
```

Valores predeterminados conservadores para SD1.5:
- 384 × 672 (ambos múltiplos de 8; aproximadamente la misma cantidad de píxeles que 512 × 512).
- 20 pasos.
- CFG 7.0.
- DPM++ 2M + Karras (`dpm_karras`).
- OpenCL desactivado por defecto. Solo activar `--use-opencl` después de comprobar estabilidad y temperatura en el teléfono.

Se pueden ajustar con `--width`, `--height`, `--steps`, `--cfg` y `--scheduler`. El tamaño solicitado es para SD1.5 CPU/OpenCL; no se debe cambiar a NPU sin seleccionar primero en Local Dream la resolución exacta que exige ese modo.

Antes de contar tokens, Purffle elimina boilerplate repetido del manifiesto y conserva la descripción específica del personaje o plano; no recorta el texto arbitrariamente. La integración cuenta tokens antes de cada generación y rechaza prompts que superen el límite CLIP informado por el backend. El flujo SSE se interpreta y el resultado RGB crudo se decodifica según las dimensiones devueltas por Local Dream. Los fondos se adaptan al lienzo 720×1280. Los sprites transparentes usan la clave magenta ya prevista por los prompts del proyecto; se debe revisar el recorte de bordes.

## Trazabilidad y aprobación

Cada imagen nueva se guarda en una ruta que debe estar libre. No se sobrescriben imágenes existentes. El manifiesto registra proveedor, modelo seleccionado en la app (el nombre exacto aún no se expone por el endpoint), prompt positivo/negativo, seed determinista, pasos, CFG, scheduler, resolución, tiempo informado, fecha, dimensiones y SHA-256.

Las imágenes nuevas quedan con approval_status: pending_review. Que el archivo se haya generado no significa que el creador haya aprobado su diseño o continuidad. Abre los PNG y revísalos antes de aprobarlos:

```bash
purffle-shorts series visuals --manifest path/to/asset-manifest.json --approve-asset-id mara-sprite
```

Repite --approve-asset-id para cada recurso revisado. La aprobación comprueba que el PNG existe y que su SHA-256 no ha cambiado desde la generación. El renderer de episodios bloquea cualquier recurso Local Dream que siga pendiente. Después de aprobarlos, ejecuta series produce sin volver a activar generación visual. Las pruebas usan un servidor simulado: CI nunca llama Local Dream ni genera imágenes reales.

## Límites conocidos

- La API del modelo no garantiza identidad consistente entre vistas, expresiones o episodios. La estrategia de consistencia requiere referencias aprobadas, prompts canónicos, seeds y revisión; no se afirma que esto equivalga a entrenar un LoRA.
- Una imagen de personaje no es automáticamente un sprite con transparencia limpia. El chroma key puede necesitar revisión.
- El proveedor produce imágenes, no movimiento. El motor 2D compone capas y anima transformaciones; no inventa por sí solo caminatas, actuación corporal compleja o movimiento de cámara generativo.
- La compatibilidad de GPU/NPU depende del backend real de Local Dream. La integración usa CPU/OpenCL según configuración explícita; no asume acceso a Adreno ni a Hexagon.
- No se genera ningún recurso de E001–E005 durante tests o CI. No se renderiza un episodio completo ni se publica nada.

## Trabajo pendiente antes de considerar terminado el motor visual/animación

1. Validar en el Redmi la conexión real de Local Dream y generar un único recurso de prueba con aprobación explícita. CI solo usa un servidor simulado.
2. Crear y revisar las capas PNG transparentes, pivotes, uniones y variantes faciales reales de Mara; todavía no hay un rig de personaje aprobado ni una prueba visual con arte real.
3. Usar y validar el puente de timing integrado: `series animate --audio-timing audio-timing.json` convierte las escenas y líneas temporizadas de Qwen3 al manifiesto de movimiento antes de renderizar. La integración tiene pruebas unitarias, pero la sincronía visual final todavía debe validarse con un rig y arte real.
4. Sustituir o complementar las pistas ortográficas de visemas con alineación fonética real si se necesita sincronía precisa. Las pistas actuales son aproximadas.
5. Evaluar movimiento de cámara/parallax y, solo después de comprobar compatibilidad y coste, un proveedor opcional de vídeo generativo. No descargar modelos grandes ni habilitar inferencia remota por defecto.

La implementación de esta PR es una base determinista de rigging 2D, no un motor de animación de anime terminado. No debe cerrarse la fase de animación ni iniciarse la prueba integral de producción hasta validar un personaje real de principio a fin.


## Rig 2D jerárquico (primera implementación)

El renderer ahora admite una capa `rig` dentro de `motion-manifest.json`, además de los sprites planos existentes. Un rig se compone de PNG transparentes independientes (por ejemplo, torso, cabeza, brazo superior, antebrazo y mano). Cada parte define su pivote; las partes hijas se conectan a un punto `attach` del padre. Las rotaciones y pequeños desplazamientos locales se interpolan con smoothstep a lo largo de la escena. El árbol se valida antes de renderizar: una sola raíz, padres existentes, sin ciclos, rutas confinadas al paquete y keyframes completos.

Ejemplo esquemático de una capa:

```json
{
  "rig": {
    "schema_version": 1,
    "width": 720,
    "height": 1280,
    "root_position": [0.5, 0.72],
    "nodes": [
      {
        "id": "torso",
        "parent": null,
        "image": "assets/characters/mara/torso.png",
        "pivot": [180, 260],
        "z": 0,
        "keyframes": [
          {"at": 0, "rotation": 0},
          {"at": 1, "rotation": 0}
        ]
      },
      {
        "id": "arm-upper",
        "parent": "torso",
        "image": "assets/characters/mara/arm-upper.png",
        "pivot": [35, 18],
        "attach": [145, 105],
        "z": 2,
        "keyframes": [
          {"at": 0, "rotation": -18},
          {"at": 1, "rotation": 22}
        ]
      }
    ]
  },
  "keyframes": [
    {"at": 0, "x": 0.5, "y": 0.72},
    {"at": 1, "x": 0.5, "y": 0.72}
  ]
}
```

Los valores de pivote y attach se expresan en píxeles de los PNG de cada parte. La posición raíz y sus desplazamientos de keyframes se expresan como fracciones del lienzo; los desplazamientos de las partes hijas se expresan en píxeles del sistema local del padre. Las rotaciones se expresan en grados. El orden de composición usa `z`. El rig se renderiza como una capa RGBA y el renderer de escenas aplica después posición, escala y rotación globales.

Esta primera versión proporciona jerarquía y movimiento articulado básico; no genera automáticamente recortes corporales ni crea actuaciones complejas. Los PNG por partes, pivotes, puntos de unión y curvas de movimiento deben estar preparados en el paquete. Las acciones se asignan a partes concretas: `walk`/`run` a piernas, `wave`/`gesture` a brazos, `head_nod`/`look_left`/`look_right` a cabeza y `breathing` al torso. El parpadeo usa estados faciales independientes. La sincronización actual es aproximada y las pruebas visuales con personajes reales siguen pendientes. No se han creado ni aprobado sprites de Mara ni de ningún otro personaje.


## Acciones reutilizables y sincronización labial aproximada

Los nodos de un rig pueden usar una acción predefinida en lugar de keyframes escritos a mano:

```json
{
  "id": "head",
  "parent": "torso",
  "image": "assets/characters/mara/head.png",
  "pivot": [180, 210],
  "attach": [180, 90],
  "action": {"name": "head_nod", "cycles": 1, "amplitude": 0.8}
}
```

Acciones disponibles: `breathing`, `head_nod`, `look_left`, `look_right`, `wave`, `idle_sway`, `walk`, `run` y `gesture`. Se pueden repetir entre 1 y 20 ciclos. Son pistas deterministas de movimiento, no una interpretación automática de la escena. La acción se asigna a la parte adecuada (por ejemplo, `wave` a un brazo y `head_nod` a la cabeza). Para caminar o correr en el sitio, asigna la misma acción a cada pierna con amplitudes opuestas (`1` y `-1`); el desplazamiento global del personaje se anima con los keyframes de la capa.

Los nodos faciales pueden declarar PNG alternativos con el mismo tamaño y estados temporizados. Para una boca, los estados sugeridos son `closed`, `open`, `wide`, `round` y `teeth`; para los ojos, `open` y `closed`. El helper `build_blink_keyframes` crea parpadeos y `build_spanish_viseme_keyframes` transforma intervenciones con `text`, `start` y `end` (segundos absolutos) en cambios de visema relativos a una escena.

Ejemplo de uso en Python, sin red ni servicios externos:

```python
from purffle_shorts.animation_actions import (
    build_blink_keyframes,
    build_spanish_viseme_keyframes,
)

mouth_states = build_spanish_viseme_keyframes(
    [{"text": "Esa frecuencia llevaba diez años muerta.",
      "start": 0.311, "end": 3.815}],
    scene_start=0.0,
    scene_duration=15.0,
)
eye_states = build_blink_keyframes([0.22, 0.64])
```

**Límite de precisión:** el generador de visemas actual estima la duración de sonidos a partir de la ortografía española y de los límites temporales de cada frase. No conoce el instante real de cada fonema, por lo que la boca se mueve de forma aproximada y no debe anunciarse como lip-sync fonético exacto. Para sincronización precisa se necesita un alineador fonético/forzado que produzca timestamps por fonema; ese componente aún no está integrado ni se ha descargado ningún modelo para ello.


### Conexión automática al manifiesto de movimiento

El renderer puede generar los estados de boca durante `validate_manifest` a partir de las intervenciones temporizadas de cada escena. Para evitar entradas descontroladas, limita cada escena a 500 intervenciones y cada texto a 2000 caracteres. Cada escena puede incluir `dialogue` con intervenciones y tiempos absolutos en segundos. La capa del personaje indica el nodo facial con `lip_sync_node` y, opcionalmente, filtra por `lip_sync_speaker`:

```json
{
  "duration": 15,
  "dialogue": [
    {"speaker": "mara", "text": "Esa frecuencia llevaba diez años muerta.",
     "start": 0.311, "end": 3.815},
    {"speaker": "teo", "text": "Entonces, ¿por qué ha pronunciado tu nombre?",
     "start": 11.353, "end": 14.689}
  ],
  "layers": [
    {
      "lip_sync_node": "mouth",
      "lip_sync_speaker": "mara",
      "rig": {"schema_version": 1, "nodes": ["..."]},
      "keyframes": [
        {"at": 0, "x": 0.5, "y": 0.72},
        {"at": 1, "x": 0.5, "y": 0.72}
      ]
    }
  ]
}
```

El ejemplo de `nodes` es esquemático: el rig real debe contener el nodo `mouth` y sus cinco variantes PNG alineadas. Las intervenciones se filtran por personaje y se convierten al tiempo relativo de cada escena. Las escenas sin diálogo mantienen la boca cerrada.



### Presupuesto de memoria del rig

La preparación del rig limita cada PNG a 16 megapíxeles y cada rig a 32 megapíxeles decodificados. Además, el manifiesto completo tiene un presupuesto compartido de 64 megapíxeles de arte de rig (aproximadamente 256 MiB de píxeles RGBA, sin contar lienzos ni estructuras auxiliares); las rutas de imagen repetidas entre escenas reutilizan el mismo PNG decodificado y no vuelven a consumir ese presupuesto. El caché de rotaciones de partes tiene un presupuesto aproximado de 64 MiB y no conserva una copia RGBA del personaje completo para cada fotograma. Las capas planas mantienen un caché acotado de transformaciones reutilizables. Estos límites reducen el riesgo de agotar la memoria, pero no garantizan que cualquier rig funcione en todos los móviles: el tamaño de salida, la cantidad de escenas y la memoria disponible siguen importando.

### Protección de vídeos existentes

El renderizador de movimiento rechaza cualquier destino MP4 que ya exista (incluidos enlaces simbólicos) y FFmpeg se ejecuta en modo de no sobrescritura. Si un vídeo anterior ya está en la ruta elegida, se debe seleccionar una ruta nueva; el render no reemplaza ni modifica el archivo existente.


## Sincronización con el timing real de Qwen3

La producción de audio exporta un informe JSON con duración y comienzo medidos de cada escena, además de cada intervención (`scene_index`, `character_id`, `text`, `start`, `end`). El renderer puede consumir ese informe directamente para ajustar la duración de las escenas y crear las pistas aproximadas de boca del personaje correcto.

Genera primero el audio con la versión actual de Purffle y conserva el archivo de timing nuevo. Después ejecuta:

```bash
python scripts/render_motion_with_audio_timing.py \
  production/series/el-ultimo-color-del-cielo/episodes/episode-001/production/motion-manifest.json \
  /ruta/al/audio-timing-qwen3.json \
  /ruta/nueva/episode-001-timed.mp4
```

El adaptador no modifica el manifiesto original ni el informe de audio. Rechaza informes antiguos sin intervenciones de diálogo, escenas que no coinciden, índices duplicados, tiempos fuera de escena y solapamientos del mismo personaje. Los tiempos se toman de las duraciones reales medidas por FFprobe, no se estiman a partir de la duración nominal del guion.

Los informes `audio-timing-v2.json` antiguos que solo contienen duraciones de escena no incluyen el texto ni los intervalos por personaje; deben regenerarse con `render_dialogue_audio(..., timing_output=...)`. La sincronización de boca continúa siendo aproximada por grafemas, no alineación fonética exacta.


## Cámara cinematográfica e impactos (local/offline)

Cada escena puede declarar una pista `camera` opcional. Si se omite, el plano permanece estático y los manifiestos anteriores siguen siendo válidos. Las poses usan coordenadas normalizadas respecto al lienzo: `x` y `y` desplazan el encuadre, `zoom` acerca (1–3) y `rotation` inclina ligeramente la cámara (-15° a 15°). Los keyframes deben cubrir de 0 a 1 y se interpolan con smoothstep.

```json
{
  "camera": {
    "keyframes": [
      {"at": 0, "x": 0, "y": 0, "zoom": 1, "rotation": 0},
      {"at": 0.5, "x": 0.04, "y": -0.02, "zoom": 1.12, "rotation": 0},
      {"at": 1, "x": 0.08, "y": 0, "zoom": 1.2, "rotation": 0}
    ],
    "shake_events": [
      {"at": 0.42, "duration": 0.12, "amplitude": 12, "frequency": 14}
    ]
  }
}
```

Los impactos son eventos deterministas: el temblor se desvanece dentro de la duración indicada y no depende de aleatoriedad ni servicios externos. Límites: 128 poses, 64 impactos, amplitud máxima 40 px y duración normalizada máxima 0.5; ningún impacto puede terminar después de la escena. El encuadre debe diseñarse con margen visual suficiente: los desplazamientos/rotaciones extremos pueden revelar bordes negros.

Esto añade movimiento de cámara y énfasis visual al golpe, pero **no crea por sí solo una pelea**. La coreografía real requiere pistas coordinadas para ambos personajes (anticipación, desplazamiento, ataque, esquiva, reacción, recuperación), poses/arte específicos y efectos de impacto. Esas acciones de combate y los efectos ambientales se desarrollarán y validarán como componentes separados; no se debe confundir un temblor de cámara con una animación de lucha terminada.


## Efectos visuales y ambientales reutilizables (local/offline)

Cada escena admite una lista opcional `effects`. Los mismos emisores se pueden combinar en cualquier género: lluvia, nieve, humo, polvo, fuego, agua, electricidad, magia, energía, explosión, líneas de velocidad, énfasis de impacto y destello. No hay un motor separado por género ni una lógica exclusiva de combate. Los efectos se dibujan como partículas deterministas sobre la composición de personajes y fondo; después reciben el movimiento de cámara de la escena.

Ejemplo de manifiesto:

```json
{
  "effects": [
    {
      "type": "rain", "at": 0, "duration": 1, "count": 90, "seed": 73,
      "opacity": 0.65, "size": 2, "speed": 1.2, "direction": 8,
      "region": {"x": 0, "y": 0, "width": 1, "height": 1}
    },
    {
      "type": "magic", "at": 0.25, "duration": 0.5, "count": 36,
      "seed": 91, "color": "#C59BFF",
      "region": {"x": 0.25, "y": 0.25, "width": 0.5, "height": 0.5}
    }
  ]
}
```

`at` y `duration` son fracciones de la duración de la escena. `seed` hace reproducible la distribución; `count`, `opacity`, `size`, `speed`, `direction` y `region` permiten ajustar densidad, apariencia y zona. Los valores omitidos usan valores predeterminados por tipo. El color opcional usa `#RRGGBB`.

Los límites por escena son 16 emisores, 256 partículas por emisor y 512 partículas en total. Se rechazan tipos desconocidos, regiones fuera del lienzo, duraciones fuera de escena, valores no finitos y parámetros fuera de rango. Los efectos no descargan modelos, no hacen llamadas de red y no alteran recursos de episodios. La implementación dibuja partículas 2D estilizadas; no es simulación física ni generación de efectos de calidad cinematográfica automática. La calidad y el rendimiento en el Redmi aún requieren una prueba real con arte y escenas aprobadas.


## Biblioteca ampliada de acciones de personaje

La biblioteca determinista incluye ahora pistas reutilizables para beats de actuación y movimiento: crouch, jump, land, recoil, flinch, reach, point, shrug, turn, stumble, fall y cheer, además de las acciones de base (breathing, head_nod, look_left, look_right, wave, idle_sway, walk, run y gesture).

Cada acción genera keyframes normalizados con rotación y desplazamientos locales X/Y. Asigna cada pista a la parte adecuada del rig: por ejemplo, jump/land al torso o raíz, reach/point a un brazo, turn a cabeza o torso, y walk/run a las piernas con amplitudes opuestas. Los desplazamientos de una parte hija se expresan en píxeles locales; los de la raíz se convierten a fracciones del lienzo. amplitude negativo permite invertir una pista y cycles repetirla.

Estas pistas son bloques de movimiento editables, no comprensión automática del guion, física simulada ni una coreografía completa. La actuación final requiere combinar acciones de varias partes, ajustar tiempos y revisar el resultado con arte real. Las acciones no están asociadas a ningún género: pueden servir para drama, comedia, aventura, fantasía o acción.


## Composición de actuación por capas

Una parte del rig puede combinar hasta ocho acciones reutilizables con la propiedad `actions`. Purffle alinea los instantes de todas las pistas e interpola cada una antes de sumar rotación y desplazamientos locales. Esto permite superponer respiración y balanceo, o combinar un gesto con un movimiento secundario, sin escribir manualmente todos los keyframes. La forma anterior `action` sigue siendo compatible; no se deben declarar ambas propiedades en la misma parte ni mezclarlas con `keyframes`.

```json
{
  "id": "torso",
  "parent": null,
  "image": "torso.png",
  "pivot": [120, 180],
  "actions": [
    {"name": "breathing", "cycles": 2, "amplitude": 0.7},
    {"name": "idle_sway", "cycles": 1, "amplitude": 0.35}
  ]
}
```

Cada pista conserva su ciclo y amplitud; las traslaciones de partes raíz se normalizan al lienzo y las de partes hijas permanecen en píxeles locales. El límite es de ocho acciones y 512 instantes compuestos por parte para mantener acotado el coste. La composición es determinista y local: no añade llamadas de red, generación de recursos ni publicación.


## Consistencia de personaje mediante img2img local

El manifiesto puede declarar en un recurso una imagen de referencia ya generada dentro del mismo paquete:

```json
{
  "asset_id": "character-mara-sprite",
  "kind": "transparent_character_sprite",
  "prompt": "Mara, short black hair with one blue streak, amber eyes, dark blue work jacket, full-body standing pose.",
  "suggested_path": "assets/characters/mara-sprite.png",
  "reference_image": "assets/characters/mara-reference.png",
  "denoise_strength": 0.58
}
```

Local Dream envía la imagen como PNG base64 en el campo `image` del endpoint `/generate`, lo que activa img2img. `denoise_strength` controla cuánto se transforma la referencia (0.1–1.0); valores menores conservan más la composición y el diseño, mientras que valores mayores permiten más cambios. La imagen debe existir dentro del paquete, ser PNG/JPEG y no superar 12 MiB. El archivo de referencia nunca se modifica.

El exportador de paquetes ahora enlaza cada sprite al model sheet del mismo personaje y solicita una transformación img2img moderada. En manifiestos anteriores que no incluyan el campo explícito, el adaptador deduce la ruta buscando el recurso `character_reference` con el mismo `character_id`. Los model sheets deben generarse antes que sus sprites (el orden del manifiesto ya lo garantiza). Esto ofrece una señal visual real de identidad en vez de pedir al modelo que reinvente el personaje desde texto en cada recurso. No garantiza identidad perfecta: el resultado sigue pendiente de aprobación humana y depende del modelo cargado en Local Dream. Si el model sheet aún no existe, la generación se detiene antes de enviar la petición de ese recurso.


## Secuencias de actuación mediante poses dibujadas

Los paquetes de episodios generan ahora, para cada personaje presente en cada escena, dos recursos opcionales de actuación: una pose de anticipación y una pose de acción. Local Dream genera ambos mediante img2img usando como referencia el sprite neutral del mismo personaje, no una descripción de texto aislada. El posado conserva el lienzo y el tamaño del sprite base, aplica transparencia por chroma key y registra el hash y la aprobación pendiente igual que los demás recursos.

El manifiesto de movimiento declara las variantes `base`, `anticipation` y `action` y las cambia como cortes temporizados durante la escena. Esto permite pasar de una pose neutral a anticipación y acción sin desplazar un muñeco rígido por el fondo. Son dibujos completos independientes: **no** son interpolación de anatomía, animación generativa continua ni garantía de actuación de calidad televisiva. Las imágenes generadas siguen requiriendo revisión y aprobación humana. Si el modelo no conserva la identidad o la anatomía, no se debe aprobar la pose; se puede corregir manualmente o regenerar con una referencia adecuada.

La generación de poses aumenta el número de imágenes por escena y el tiempo de inferencia local. No descarga modelos, no contacta proveedores remotos y no altera los audios ni recursos ya aprobados de episodios existentes.
