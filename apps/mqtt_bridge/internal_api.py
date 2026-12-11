"""Endpoints internos consumidos por el microservicio de dispositivos.

El gateway MQTT ya no escribe en la base de datos: reenvía cada mensaje del
broker a este endpoint y el dominio de casilleros sigue siendo el único dueño
de sus tablas.
"""
import hmac
import json
import logging

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import handlers

logger = logging.getLogger(__name__)


def _authorized(request):
    expected = settings.INTERNAL_EVENTS_TOKEN
    provided = request.headers.get('X-Internal-Token', '')
    # Sin token configurado el endpoint queda cerrado por defecto.
    return bool(expected) and hmac.compare_digest(expected, provided)


@csrf_exempt
@require_POST
def mqtt_events(request):
    """Recibe `{number, kind, payload}` desde el gateway y lo despacha."""
    if not _authorized(request):
        return JsonResponse(
            {'ok': False, 'error': 'forbidden'}, status=403
        )

    try:
        body = json.loads(request.body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'error': 'bad_json'}, status=400)

    if not isinstance(body, dict):
        return JsonResponse({'ok': False, 'error': 'bad_json'}, status=400)

    number = body.get('number')
    kind = str(body.get('kind', ''))
    payload = body.get('payload')

    try:
        processed = handlers.dispatch(number, kind, payload)
    except Exception:
        logger.exception('Error procesando evento interno %s/%s', number, kind)
        return JsonResponse(
            {'ok': False, 'error': 'handler_error'}, status=500
        )

    return JsonResponse({'ok': bool(processed)})
