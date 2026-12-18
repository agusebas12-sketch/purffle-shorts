# Adaptador cloud de vídeo: contrato y límites

El módulo `purffle_shorts.cloud_video` añade una integración genérica y protegida para Spaces de Gradio elegidos explícitamente. No selecciona automáticamente un proveedor ni afirma que un Space concreto sea gratuito.

## Uso desde código

El llamador debe conocer el Space ID, el nombre exacto de endpoint y los argumentos que publica su API. Debe revisar sus condiciones, cuota y privacidad antes de aprobar la llamada.

```python
from purffle_shorts.cloud_video import render_gradio_space

result = render_gradio_space(
    space_id="owner/space-id",
    api_name="/generate",
    inputs=[...],  # argumentos exactos publicados por el Space
    output_root="production/series/my-series",
    output_relative="generated/shot-001.mp4",
    ledger_path=".purffle/cloud-video-usage.json",
    daily_gpu_budget_seconds=300,
    estimated_gpu_seconds=45,  # reserva conservadora; no es una cotización del proveedor
    approve_this_call=True,    # aprobación explícita para esta generación
)
```

Instalación opcional: `pip install gradio_client`.

## Protecciones

- No hay llamadas remotas sin `approve_this_call=True`.
- El presupuesto diario y las reservas se registran localmente antes de la llamada.
- Un fallo de red conserva la reserva: el proveedor podría haber iniciado el trabajo.
- No se permite sobreescribir un archivo existente ni escribir fuera del paquete.
- El resultado debe ser un archivo de vídeo local verificable por FFprobe.
- No descarga URLs arbitrarias, no publica y no activa facturación.
- La reserva GPU es una estimación del llamador. No equivale al coste real ni garantiza que el proveedor la mida igual.

## Limitación pendiente

Cada Space tiene entradas, endpoint, salida, autenticación, cuota y licencia propios. Antes de declarar operativo un proveedor, hay que probar su API real, verificar una salida MP4 y confirmar su política de cuota y datos. Hugging Face ZeroGPU publica cuotas gratuitas de cinco minutos GPU al día para cuentas Free, con colas compartidas; no es capacidad de producción garantizada. Véase https://huggingface.co/docs/hub/spaces-zerogpu.

Este adaptador es infraestructura de integración con guardas, no un motor de generación de vídeo ni una garantía de realismo humano.
