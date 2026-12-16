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

El importador escribe PNG RGBA recortados al contenido visible de cada capa y un `artwork-inventory.json` con dimensiones del lienzo, posición original de cada recorte, jerarquía de grupos, orden, visibilidad, opacidad propia de la capa, opacidad heredada del grupo, opacidad efectiva, modo de composición y nombre original. No modifica el ORA ni sobrescribe carpetas existentes. La visibilidad, opacidad y modo de composición se conservan como metadatos: no se aplican destructivamente a los píxeles exportados. El rig/render debe interpretarlos explícitamente antes de reproducir el aspecto compuesto del documento original.

## De inventario a rig

La importación **no inventa** articulaciones ni posiciones anatómicas. El inventario conserva la ubicación de cada pieza en el lienzo, pero el rig aún requiere definir explícitamente:
- una única parte raíz (normalmente torso o cuerpo);
- `parent` para cada parte;
- `pivot` local de rotación y `attach` en la parte padre;
- acciones/keyframes y variantes faciales alineadas.

Después se valida y renderiza con el formato jerárquico documentado en [local-visual-engine.md](local-visual-engine.md). Este límite es intencional: inferir pivotes y uniones desde nombres o coordenadas sin revisión produciría articulaciones rotas y cambios de identidad.

## Límites de seguridad

- Entrada ORA comprimida: 128 MiB máximo.
- Contenido ZIP descomprimido: 256 MiB máximo.
- Lienzo: hasta 4096 px por lado y 32 MP.
- Máximo 64 capas; cada PNG hasta 16 MP; suma de píxeles de capas hasta 32 MP.
- Se rechazan rutas ZIP inseguras, capas sin alpha visible, formatos inesperados y destinos existentes.
- La herramienta es local/offline; no llama a Local Dream, servicios cloud ni APIs de pago.
