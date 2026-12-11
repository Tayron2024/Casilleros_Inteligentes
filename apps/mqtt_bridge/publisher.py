"""Publicación de comandos hacia los dispositivos por MQTT.

Cuando `DEVICE_GATEWAY_URL` está configurado, el comando se envía por HTTP al
microservicio de dispositivos. Si no, se usa paho directamente (desarrollo,
tests y modo monolito).
"""
import json
import logging
import threading
import urllib.error
import urllib.request
import uuid

import paho.mqtt.client as mqtt
from django.conf import settings

logger = logging.getLogger(__name__)


def topic(number, kind):
    """Construye `smartlock/<n>/<kind>` con el prefijo configurado."""
    return f'{settings.MQTT_TOPIC_PREFIX}/{number}/{kind}'


def build_client(client_id=None, clean_session=True):
    """Cliente paho 2.x configurado con las credenciales de Django."""
    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id=client_id or f'django-{uuid.uuid4().hex[:10]}',
        clean_session=clean_session,
        protocol=mqtt.MQTTv311,
    )
    if settings.MQTT_USER:
        client.username_pw_set(settings.MQTT_USER, settings.MQTT_PASSWORD)
    return client


def publish(topic_name, payload, qos=1, timeout=5):
    """Publica un JSON y confirma la entrega al broker. Nunca lanza."""
    client = build_client()
    try:
        client.connect(
            settings.MQTT_HOST,
            settings.MQTT_PORT,
            keepalive=settings.MQTT_KEEPALIVE,
        )
    except Exception:
        logger.exception('No se pudo conectar al broker MQTT')
        return False

    try:
        client.loop_start()
        info = client.publish(topic_name, json.dumps(payload), qos=qos)
        info.wait_for_publish(timeout=timeout)
        return info.is_published()
    except Exception:
        logger.exception('Fallo al publicar en %s', topic_name)
        return False
    finally:
        client.loop_stop()
        try:
            client.disconnect()
        except Exception:
            pass


def send_and_wait(locker_number, action, request_id, timeout=None):
    """Publica un comando y espera su ack en la misma conexión.

    Devuelve el payload del ack o None si no llega dentro del tiempo límite.
    """
    if timeout is None:
        timeout = settings.MQTT_COMMAND_TIMEOUT

    client = build_client(client_id=f'django-ack-{uuid.uuid4().hex[:8]}')
    acked = threading.Event()
    result = {}

    def on_connect(client_, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            logger.error('Conexión MQTT rechazada: %s', reason_code)
            return
        client_.subscribe(topic(locker_number, 'ack'), qos=1)

    def on_message(client_, userdata, message):
        try:
            data = json.loads(message.payload.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return
        if str(data.get('request_id')) == str(request_id):
            result.update(data)
            acked.set()

    client.on_connect = on_connect
    client.on_message = on_message

    try:
        client.connect(
            settings.MQTT_HOST,
            settings.MQTT_PORT,
            keepalive=settings.MQTT_KEEPALIVE,
        )
    except Exception:
        logger.exception('No se pudo conectar al broker MQTT')
        return None

    try:
        client.loop_start()
        info = client.publish(
            topic(locker_number, 'cmd'),
            json.dumps({'action': action, 'request_id': str(request_id)}),
            qos=1,
        )
        info.wait_for_publish(timeout=5)
        if not info.is_published():
            return None
        if not acked.wait(timeout):
            return None
        return result
    except Exception:
        logger.exception('Fallo enviando comando al casillero %s', locker_number)
        return None
    finally:
        client.loop_stop()
        try:
            client.disconnect()
        except Exception:
            pass


def gateway_enabled():
    """Indica si los comandos deben salir por el microservicio de dispositivos."""
    return bool(getattr(settings, 'DEVICE_GATEWAY_URL', ''))


def _publish_via_gateway(locker_number, action, request_id, wait=False, timeout=None):
    """Llama al contrato HTTP del gateway y normaliza la respuesta."""
    base = settings.DEVICE_GATEWAY_URL.rstrip('/')
    payload = {
        'locker': int(locker_number),
        'action': action,
        'request_id': str(request_id),
        'wait': bool(wait),
    }
    if timeout is not None:
        payload['timeout'] = timeout

    request = urllib.request.Request(
        f'{base}/v1/commands',
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Content-Type': 'application/json',
            'X-Internal-Token': settings.DEVICE_GATEWAY_TOKEN,
        },
        method='POST',
    )
    http_timeout = (timeout or settings.MQTT_COMMAND_TIMEOUT) + 5

    try:
        with urllib.request.urlopen(request, timeout=http_timeout) as response:
            data = json.loads(response.read().decode('utf-8'))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        logger.warning('Fallo llamando al servicio de dispositivos: %s', exc)
        return None

    if not isinstance(data, dict):
        logger.warning('Respuesta inválida del servicio de dispositivos')
        return None
    if wait:
        return data.get('ack')
    return bool(data.get('published'))


def publish_command(locker_number, action, request_id, wait=False, timeout=None):
    """Envía una orden open/close al casillero indicado."""
    if gateway_enabled():
        return _publish_via_gateway(
            locker_number, action, request_id, wait=wait, timeout=timeout
        )
    if wait:
        return send_and_wait(locker_number, action, request_id, timeout=timeout)
    payload = {'action': action, 'request_id': str(request_id)}
    return publish(topic(locker_number, 'cmd'), payload, qos=1)
