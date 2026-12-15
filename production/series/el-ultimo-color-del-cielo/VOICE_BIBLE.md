# Biblia vocal original — El último color del cielo

**Estado:** dirección creativa propuesta; ninguna voz está aprobada como definitiva.  
**Idioma objetivo:** español latino mexicano (es-MX).  
**Alcance:** define el sonido que debe buscarse al seleccionar, dirigir o producir voces. No cambia el registro vocal, los planes de episodio ni los audios existentes.

## Decisión de producción

Las voces estándar de Azure/Edge son referencias de prueba, no el reparto final. Cambiar velocidad, tono o estilo SSML no convierte una voz de catálogo en una identidad original. No se debe aprobar una voz solo porque tenga un ID distinto.

La identidad definitiva debe proceder de una interpretación original grabada con consentimiento y derechos de uso para la serie, o de un sistema de voz personalizada entrenado con material autorizado. No se clonará la voz de una persona sin permiso explícito. Si no hay muestras autorizadas ni presupuesto, el personaje permanece **pendiente de casting**; no se simulará que ya existe una voz original.

## Identidades de personaje

### Mara — curiosidad bajo presión
- **Centro vocal:** femenino joven, registro medio; claridad cercana y natural, con un poco de textura y sin brillo sintético excesivo.
- **Ritmo:** ágil al investigar; se frena y deja silencios breves cuando algo la inquieta.
- **Articulación:** precisa, conversacional; no locución publicitaria ni voz infantil.
- **Emoción base:** curiosidad contenida. Cuando teme algo, intenta mantener el control y se le escapa una pequeña tensión.
- **Firma interpretativa:** suele empezar segura y terminar una frase con una duda que no quiere admitir.
- **Evitar:** tono chillón, entusiasmo constante, dramatización de anime exagerada.

### Teo — ingenio que tapa el miedo
- **Centro vocal:** masculino adolescente, registro medio a medio-alto, ligero y flexible; debe sonar juvenil sin impostar una voz de niño.
- **Ritmo:** más rápido que Mara, con ataques espontáneos y pausas cortas cuando descubre que la situación es seria.
- **Articulación:** relajada y viva; consonantes claras, sin atropellar el texto.
- **Emoción base:** ingenio, complicidad y sensibilidad.
- **Firma interpretativa:** usa una observación rápida o una pregunta para aliviar la tensión; cuando deja de bromear, la voz se vuelve más directa.
- **Evitar:** voz de presentador, sarcasmo permanente, nasalidad caricaturesca.

### Inés — conocimiento que pesa
- **Centro vocal:** femenino adulto, registro medio-grave; resonancia estable, algo seca y con cuerpo, sin sonar anciana.
- **Ritmo:** pausado, deliberado; las pausas tienen intención y no deben cortar la comprensión.
- **Articulación:** consonantes limpias y finales firmes; autoridad sin dureza.
- **Emoción base:** serenidad, cautela y misterio.
- **Firma interpretativa:** parece medir cuánto revelar; enfatiza una palabra clave y deja que el silencio complete el sentido.
- **Evitar:** voz de villana, susurro constante, reverberación que oculte el diálogo.

### Madre — calidez con una ausencia
- **Centro vocal:** femenino adulto, registro medio-grave cálido; proximidad íntima y aire natural, distinta de la resonancia más seca de Inés.
- **Ritmo:** tranquilo y protector; frases sencillas, sin solemnidad excesiva.
- **Articulación:** suave pero inteligible; finales de frase ligeramente descendentes.
- **Emoción base:** ternura, protección y una preocupación que intenta ocultar.
- **Firma interpretativa:** transmite cariño incluso al advertir de un peligro.
- **Tratamiento narrativo:** cualquier sensación de recuerdo o grabación antigua se añade de forma sutil en la mezcla, no se confunde con la identidad vocal.
- **Evitar:** voz fantasmal genérica, filtro telefónico fuerte, eco permanente o tono maternal estereotipado.

## Reglas para que se reconozcan sin ver la imagen

1. La interpretación y el fraseo son la primera diferencia; el procesamiento de audio es secundario.
2. No depender solo de subir o bajar el pitch para separar personajes.
3. Mantener el mismo timbre y la misma intención base entre episodios; la emoción cambia por escena, no la identidad.
4. Cada actor/modelo debe leer el mismo texto de comparación y una línea propia antes de evaluarse.
5. Evaluar las voces en diálogo alternado, no solo en clips aislados.
6. Si dos voces se confunden en una prueba a ciegas, no se aprueba el reparto aunque los nombres de sus archivos sean distintos.

## Prueba de casting y aceptación

Para cada candidato se necesita:
- autorización verificable para grabar, sintetizar y usar la voz en la serie y sus publicaciones;
- una muestra común: «La ciudad recuerda lo que nosotros olvidamos.»;
- una muestra interpretada con la línea del personaje;
- una escena de diálogo alternado con otro personaje;
- confirmación de que la voz puede mantenerse consistente en futuras sesiones/episodios.

Puntuación interna de 1 a 5:
- naturalidad y ausencia de artefactos;
- diferenciación frente a los otros tres personajes;
- ajuste a la identidad descrita;
- inteligibilidad en móvil;
- consistencia entre líneas y sesiones;
- rango emocional sin perder el timbre.

**Criterio de aprobación:** ninguna dimensión puede quedar por debajo de 4/5; además, un oyente que no vea los nombres debe distinguir correctamente a los cuatro personajes en una prueba de diálogo. Si no se cumple, se rechaza el candidato.

## Requisitos técnicos de entrega

- WAV PCM mono, 48 kHz, 24-bit como máster preferido; conservar también la toma original sin procesar.
- Grabar en habitación silenciosa, micrófono estable y distancia constante; evitar reducción de ruido agresiva.
- Entregar tomas separadas por personaje y línea, con nombres estables y sin música ni efectos.
- Conservar respiraciones naturales útiles; editar solo ruidos, golpes y silencios no intencionales.
- Mezcla final uniforme e inteligible; no usar reverberación para disfrazar una voz inadecuada.
- Guardar permisos/licencias y procedencia junto a los recursos de producción.

## Estado actual y límites

- Azure Speech F0 produjo ocho muestras de catálogo para evaluación; no demuestra que esas voces sean originales ni que deban adoptarse.
- Edge TTS no ofreció Beatriz y Carlota cuando se comprobó su disponibilidad; no se deben dar por utilizables en ese motor.
- No hay muestras de referencia autorizadas para crear cuatro voces clonadas.
- No se ha aprobado proveedor, actor, modelo personalizado ni coste.
- El audio V2 aprobado de E001, los guiones E001–E005, los tiempos y los manifiestos existentes quedan fuera del alcance de este documento.

## Próximo paso seguro

Conseguir candidatos originales con derechos claros o muestras propias autorizadas y aplicar la prueba de casting anterior. Hasta entonces, mantener las voces definitivas en estado pendiente y no regenerar el audio aprobado.
