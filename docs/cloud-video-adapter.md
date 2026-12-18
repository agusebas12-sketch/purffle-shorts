# Adaptador cloud de vídeo: contrato y límites

El módulo `purffle_shorts.cloud_video` añade una integración protegida para Spaces de Gradio elegidos explícitamente. No selecciona automáticamente un proveedor ni afirma que un Space concreto sea gratuito.

## Estado de proveedores gratuitos verificados

La lista `VERIFIED_FREE_SPACES` de `purffle_shorts.cloud_video` está deliberadamente vacía. **Por tanto, todas las llamadas están bloqueadas por defecto.** No se debe añadir un Space a esa lista hasta verificar manualmente, con evidencia vigente:

- que el Space utiliza ZeroGPU gratuito y no hardware o servicios de pago;
- los límites y condiciones aplicables a una cuenta Free;
- la API real, endpoint, autenticación, cola y estructura de respuesta;
- que el resultado descargado es un MP4 válido;
- que el uso no activa facturación, suscripciones ni cargos.

El límite local de segundos es solo una reserva conservadora. No consulta la facturación de Hugging Face ni garantiza que el proveedor no cobre. El allowlist del repositorio es una barrera de configuración, no un sistema de medición de cargos.

## Uso desde código

El llamador debe conocer el Space ID, el nombre exacto de endpoint y los argumentos que publica su API. Para Spaces privados/gated se admite un token Hugging Face mediante `hf_token` o la variable de entorno `HF_TOKEN`; el adaptador detecta si la versión instalada de `gradio_client` espera `token` (Gradio 6) o `hf_token` (versiones anteriores). Nunca incluyas el token en el repositorio, argumentos de workflow visibles ni logs. `token` autentica al usuario ante Hugging Face; no equivale a `oauth_token` para endpoints que exigen OAuth de la aplicación. La llamada solo se habilitará después de incorporar ese ID exacto a `VERIFIED_FREE_SPACES` tras la verificación anterior.

```python
from purffle_shorts.cloud_video import render_gradio_space

result = render_gradio_space(
    space_id="owner/verified-free-space",
    api_name="/generate",
    inputs=[...],  # argumentos exactos publicados por el Space
    output_root="production/series/my-series",
    output_relative="generated/shot-001.mp4",
    ledger_path=".purffle/cloud-video-usage.json",
    daily_gpu_budget_seconds=300,
    estimated_gpu_seconds=45,  # reserva local; no es una cotización del proveedor
    approve_this_call=True,    # aprobación explícita para esta generación
    max_output_bytes=250 * 1024 * 1024,
    provider_timeout_seconds=900,
    client_initialization_timeout_seconds=30,
)
```

Instalación: `pip install "purffle-shorts[cloud-video]"`.

También se requiere **FFmpeg con el ejecutable `ffprobe` disponible en PATH**. Instala el paquete FFmpeg de tu sistema (por ejemplo, `ffmpeg` en Debian/Ubuntu, `brew install ffmpeg` en macOS o una distribución oficial de FFmpeg en Windows). El adaptador comprueba `ffprobe` antes de reservar cuota o llamar al proveedor. No basta con instalar `gradio_client`.

## Protecciones

- No hay llamadas remotas sin `approve_this_call=True` y un Space incluido en el allowlist de proveedores gratuitos verificados.
- El allowlist está vacío hasta completar una prueba real y revisar condiciones de coste/cuota.
- El presupuesto diario y las reservas se registran localmente antes de la llamada, usando fecha UTC.
- Un fallo de red conserva la reserva: el proveedor podría haber iniciado el trabajo.
- La escritura de salida usa descriptores de directorio POSIX, `O_NOFOLLOW` y creación exclusiva para impedir que una sustitución concurrente de directorios por symlinks redirija el archivo.
- Se rechazan archivos existentes y resultados mayores que `max_output_bytes` (250 MiB por defecto); el límite se aplica durante la copia, no solo mediante una comprobación previa.
- El resultado debe ser un MP4 local con pista de vídeo, dimensiones y duración verificadas por FFprobe.
- La inicialización del cliente tiene un límite de 30s por defecto y las peticiones HTTP de conexión usan ese timeout.
- La espera del trabajo en cola/generación tiene un límite configurable (`provider_timeout_seconds`, 900s por defecto); al vencer, Purffle solicita cancelar el trabajo. La cancelación depende de que el Space/endpoint la soporte y no garantiza que el proveedor detenga el consumo ya iniciado.
- Se usa `Client.submit()` y `Job.result(timeout=...)`, no una llamada `predict()` sin límite. La inicialización se ejecuta en un hilo daemon con deadline; si se atasca, Purffle falla sin enviar el trabajo.
- No descarga URLs arbitrarias, no publica y no activa facturación.
- La salida cloud requiere Linux con `/proc/self/fd` y operaciones POSIX `dir_fd`/`O_NOFOLLOW`; en plataformas que no ofrecen esas garantías, falla de forma cerrada.

## Limitaciones pendientes

Cada Space tiene entradas, endpoint, salida, autenticación, cuota y licencia propios. La autenticación OAuth de la aplicación (`oauth_token`) no se pasa automáticamente: solo debe añadirse tras revisar el contrato del endpoint y su tratamiento de datos. Aún no se ha verificado un Space real ni se ha producido un MP4 real con este adaptador. No se debe declarar operativo ningún proveedor hasta completar esa prueba.

Hugging Face ZeroGPU publica cuotas gratuitas limitadas para cuentas Free, con colas compartidas; no es capacidad de producción garantizada. Las condiciones pueden cambiar. Consulta https://huggingface.co/docs/hub/spaces-zerogpu.

Este adaptador es infraestructura de integración con guardas, no un motor de generación de vídeo ni una garantía de realismo humano.
