"""Procesamiento de mensajes MQTT: ack, state, status y event."""
import json
import logging
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.lockers import metrics
from apps.lockers.models import ActivityLog, DeviceCommand, Locker

logger = logging.getLogger(__name__)

VALID_DOOR_STATES = {Locker.DoorState.OPEN, Locker.DoorState.CLOSED}


def parse_payload(payload):
    """Convierte bytes/str/JSON en un diccionario, o None si es inválido."""
    if isinstance(payload, bytes):
        payload = payload.decode('utf-8', errors='replace')
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            return None
    return payload if isinstance(payload, dict) else None


def _locker(number):
    try:
        return Locker.objects.get(number=int(number))
    except (Locker.DoesNotExist, TypeError, ValueError):
        return None


def _door(value):
    return value if value in VALID_DOOR_STATES else None


def handle_ack(number, payload):
    """Confirma un comando pendiente y actualiza el casillero."""
    data = parse_payload(payload)
    if not data or not data.get('request_id'):
        return False

    try:
        command = DeviceCommand.objects.select_related('locker').get(
            request_id=data['request_id']
        )
    except (DeviceCommand.DoesNotExist, ValueError, ValidationError):
        return False

    now = timezone.now()
    ok = bool(data.get('ok', True))
    with transaction.atomic():
        # Un ack repetido (reintento del gateway) no debe inflar las métricas.
        previous_status = command.status
        command.status = (
            DeviceCommand.Status.ACKED if ok else DeviceCommand.Status.FAILED
        )
        command.acked_at = now
        command.save(update_fields=['status', 'acked_at'])
        if command.status != previous_status:
            metrics.device_command_results_total.labels(
                action=command.action, status=command.status
            ).inc()

        locker = command.locker
        door = _door(data.get('door'))
        if door:
            locker.door_state = door
        locker.online = True
        locker.last_seen = now
        locker.save(
            update_fields=['door_state', 'online', 'last_seen', 'updated_at']
        )

        ActivityLog.objects.create(
            role=ActivityLog.Role.DEVICE,
            action='device_ack',
            locker=locker,
            detail={
                'request_id': str(command.request_id),
                'action': command.action,
                'ok': ok,
            },
        )
    return True


def handle_state(number, payload):
    """Estado físico del casillero (puerta abierta/cerrada)."""
    locker = _locker(number)
    data = parse_payload(payload)
    if locker is None or data is None:
        return False

    now = timezone.now()
    door = _door(data.get('door'))
    with transaction.atomic():
        if door:
            locker.door_state = door
        locker.online = bool(data.get('online', True))
        locker.last_seen = now
        locker.save(
            update_fields=['door_state', 'online', 'last_seen', 'updated_at']
        )
    return True


def handle_status(number, payload):
    """Latido del dispositivo: conexión, puerta y marca de tiempo."""
    locker = _locker(number)
    data = parse_payload(payload)
    if locker is None or data is None:
        return False

    now = timezone.now()
    door = _door(data.get('door'))
    with transaction.atomic():
        if door:
            locker.door_state = door
        locker.online = bool(data.get('online', True))
        locker.last_seen = now
        locker.save(
            update_fields=['door_state', 'online', 'last_seen', 'updated_at']
        )
    return True


def handle_event(number, payload):
    """Evento físico reportado por el dispositivo."""
    locker = _locker(number)
    data = parse_payload(payload)
    if locker is None or data is None:
        return False

    event = str(data.get('event', 'event'))[:30]
    ActivityLog.objects.create(
        role=ActivityLog.Role.DEVICE,
        action=f'device_{event}',
        locker=locker,
        detail=data,
    )
    return True


def dispatch(number, kind, payload):
    """Enruta un mensaje según el último segmento del topic."""
    handler = {
        'ack': handle_ack,
        'state': handle_state,
        'status': handle_status,
        'event': handle_event,
    }.get(kind)
    if handler is None:
        logger.debug('Topic ignorado: %s', kind)
        metrics.mqtt_events_total.labels(kind=kind or 'unknown', result='ignored').inc()
        return False
    processed = handler(number, payload)
    metrics.mqtt_events_total.labels(
        kind=kind, result='ok' if processed else 'ignored'
    ).inc()
    return processed


def expire_pending_commands(timeout=None):
    """Marca como TIMEOUT los comandos sin ack tras el tiempo configurado."""
    if timeout is None:
        timeout = settings.MQTT_COMMAND_TIMEOUT
    cutoff = timezone.now() - timedelta(seconds=timeout)

    expired = 0
    with transaction.atomic():
        stale = list(
            DeviceCommand.objects.select_for_update()
            .select_related('locker')
            .filter(
                status=DeviceCommand.Status.PENDING,
                created_at__lt=cutoff,
            )[:200]
        )
        for command in stale:
            command.status = DeviceCommand.Status.TIMEOUT
            command.save(update_fields=['status'])
            metrics.device_command_results_total.labels(
                action=command.action, status=DeviceCommand.Status.TIMEOUT
            ).inc()
            ActivityLog.objects.create(
                role=ActivityLog.Role.SYSTEM,
                action='command_timeout',
                locker=command.locker,
                detail={'request_id': str(command.request_id)},
            )
            expired += 1
    return expired
