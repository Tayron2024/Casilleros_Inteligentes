"""Reglas de negocio de casilleros: reserva, sincronización y comandos."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from . import metrics
from .crypto import encrypt_code, generate_code, verify_code
from .models import ActivityLog, DeviceCommand, Locker

User = get_user_model()

PIN_MAX_ATTEMPTS = 5
PIN_LOCK_MINUTES = 5


class ServiceError(Exception):
    """Error de negocio con el estado HTTP y el código que debe devolverse."""

    def __init__(self, message, status=400, code=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def visible_state(locker, user):
    """Estado visible para un usuario: libre, ocupado o tuyo."""
    if locker.owner_id is None:
        return 'libre'
    if locker.owner_id == user.id:
        return 'tuyo'
    return 'ocupado'


def serialize_locker(locker, user):
    """Vista pública de un casillero (nunca expone dueño ni código ajenos)."""
    payload = {
        'number': locker.number,
        'state': visible_state(locker, user),
        'mine': locker.owner_id == user.id,
        'door_state': locker.door_state,
        'online': locker.online,
        'last_seen': locker.last_seen.isoformat() if locker.last_seen else None,
    }
    if locker.owner_id == user.id:
        # Solo el dueño necesita saber si ya vinculó su casillero con el PIN.
        payload['claimed'] = locker.claimed
    return payload


def serialize_locker_admin(locker):
    """Vista de administración: incluye dueño y bloqueo de PIN, nunca el código."""
    now = timezone.now()
    return {
        'number': locker.number,
        'owner': locker.owner.username if locker.owner_id else None,
        'owner_id': locker.owner_id,
        'claimed': locker.claimed,
        'door_state': locker.door_state,
        'online': locker.online,
        'last_seen': locker.last_seen.isoformat() if locker.last_seen else None,
        'pin_locked': bool(
            locker.pin_locked_until and locker.pin_locked_until > now
        ),
        'pin_locked_until': (
            locker.pin_locked_until.isoformat()
            if locker.pin_locked_until
            else None
        ),
    }


def serialize_command(command):
    return {
        'request_id': str(command.request_id),
        'locker': command.locker.number,
        'action': command.action,
        'status': command.status,
        'created_at': command.created_at.isoformat(),
        'acked_at': command.acked_at.isoformat() if command.acked_at else None,
    }


def serialize_activity(entry, include_user=False):
    payload = {
        'id': entry.id,
        'action': entry.action,
        'role': entry.role,
        'locker': entry.locker.number if entry.locker_id else None,
        'detail': entry.detail,
        'created_at': entry.created_at.isoformat(),
    }
    if include_user:
        payload['user'] = entry.user.username if entry.user_id else None
    return payload


def _get_locker_for_update(number):
    try:
        return Locker.objects.select_for_update().get(number=number)
    except Locker.DoesNotExist:
        raise ServiceError('El casillero no existe.', status=404, code='not_found')


def reserve_locker(user, number):
    """Reserva un casillero libre para el usuario y genera su código."""
    with transaction.atomic():
        locker = _get_locker_for_update(number)
        if locker.owner_id is not None:
            raise ServiceError(
                'Ese casillero ya está ocupado.', status=409, code='occupied'
            )
        if Locker.objects.filter(owner=user).exists():
            raise ServiceError(
                'Ya tienes un casillero asignado.',
                status=409,
                code='already_has_locker',
            )

        code = generate_code(4)
        locker.owner = user
        locker.claimed = True
        locker.code_enc = encrypt_code(code)
        locker.pin_fail_count = 0
        locker.pin_locked_until = None
        locker.save(
            update_fields=[
                'owner',
                'claimed',
                'code_enc',
                'pin_fail_count',
                'pin_locked_until',
                'updated_at',
            ]
        )
        ActivityLog.objects.create(
            user=user,
            role=ActivityLog.Role.USER,
            action='reserve',
            locker=locker,
            detail={'number': locker.number},
        )
        metrics.locker_reservations_total.inc()
    return locker, code


def release_locker(user, number):
    """Libera el casillero del propio usuario."""
    with transaction.atomic():
        locker = _get_locker_for_update(number)
        if locker.owner_id != user.id:
            raise ServiceError(
                'Ese casillero no es tuyo.', status=403, code='not_owner'
            )
        locker.owner = None
        locker.claimed = False
        locker.code_enc = ''
        locker.pin_fail_count = 0
        locker.pin_locked_until = None
        locker.save(
            update_fields=[
                'owner',
                'claimed',
                'code_enc',
                'pin_fail_count',
                'pin_locked_until',
                'updated_at',
            ]
        )
        ActivityLog.objects.create(
            user=user,
            role=ActivityLog.Role.USER,
            action='release',
            locker=locker,
            detail={'number': locker.number},
        )
        metrics.locker_releases_total.inc()
    return locker


def sync_locker(user, number, code):
    """Vincula (reclama) un casillero asignado por el administrador."""
    failure = None
    with transaction.atomic():
        locker = _get_locker_for_update(number)
        if locker.owner_id != user.id:
            raise ServiceError(
                'Ese casillero no está asignado a tu cuenta.',
                status=403,
                code='not_owner',
            )
        if locker.claimed:
            return locker

        now = timezone.now()
        if locker.pin_locked_until and locker.pin_locked_until > now:
            raise ServiceError(
                'Demasiados intentos fallidos. Inténtalo más tarde.',
                status=429,
                code='pin_locked',
            )

        if not verify_code(locker, code):
            locker.pin_fail_count += 1
            metrics.pin_failures_total.inc()
            if locker.pin_fail_count >= PIN_MAX_ATTEMPTS:
                locker.pin_fail_count = 0
                locker.pin_locked_until = now + timedelta(
                    minutes=PIN_LOCK_MINUTES
                )
                locker.save(
                    update_fields=[
                        'pin_fail_count',
                        'pin_locked_until',
                        'updated_at',
                    ]
                )
                ActivityLog.objects.create(
                    user=user,
                    role=ActivityLog.Role.SYSTEM,
                    action='pin_locked',
                    locker=locker,
                    detail={'number': locker.number},
                )
                metrics.pin_lockouts_total.inc()
                failure = ServiceError(
                    'Demasiados intentos fallidos. Bloqueado 5 minutos.',
                    status=429,
                    code='pin_locked',
                )
            else:
                locker.save(update_fields=['pin_fail_count', 'updated_at'])
                remaining = PIN_MAX_ATTEMPTS - locker.pin_fail_count
                failure = ServiceError(
                    f'Código incorrecto. Intentos restantes: {remaining}.',
                    status=403,
                    code='invalid_code',
                )
        else:
            locker.claimed = True
            locker.pin_fail_count = 0
            locker.pin_locked_until = None
            locker.save(
                update_fields=[
                    'claimed',
                    'pin_fail_count',
                    'pin_locked_until',
                    'updated_at',
                ]
            )
            ActivityLog.objects.create(
                user=user,
                role=ActivityLog.Role.USER,
                action='sync',
                locker=locker,
                detail={'number': locker.number},
            )

    if failure:
        raise failure
    return locker


def send_command(user, number, action, wait=False):
    """Envía open/close al dispositivo y registra el comando."""
    if action not in (DeviceCommand.Action.OPEN, DeviceCommand.Action.CLOSE):
        raise ServiceError(
            'Acción no válida.', status=400, code='invalid_action'
        )

    with transaction.atomic():
        locker = _get_locker_for_update(number)
        if locker.owner_id != user.id:
            raise ServiceError(
                'Ese casillero no es tuyo.', status=403, code='not_owner'
            )
        if not locker.claimed:
            raise ServiceError(
                'Primero sincroniza tu casillero con el código.',
                status=409,
                code='not_claimed',
            )
        if not locker.online:
            raise ServiceError(
                'El casillero está desconectado.', status=409, code='offline'
            )
        command = DeviceCommand.objects.create(
            locker=locker,
            action=action,
            requested_by=user,
        )
        metrics.device_commands_total.labels(action=action).inc()
        ActivityLog.objects.create(
            user=user,
            role=ActivityLog.Role.USER,
            action=f'command_{action}',
            locker=locker,
            detail={'request_id': str(command.request_id)},
        )

    from apps.mqtt_bridge.publisher import publish_command

    result = publish_command(
        locker.number, action, str(command.request_id), wait=wait
    )

    if wait:
        if not result:
            command.status = DeviceCommand.Status.TIMEOUT
            command.save(update_fields=['status'])
            metrics.device_command_results_total.labels(
                action=action, status=DeviceCommand.Status.TIMEOUT
            ).inc()
            raise ServiceError(
                'El dispositivo no respondió a tiempo.',
                status=504,
                code='timeout',
            )
        from django.utils import timezone

        from apps.mqtt_bridge.handlers import VALID_DOOR_STATES

        # El handler interno puede haber procesado el ack antes de que llegue
        # la respuesta HTTP. Se evita contar dos veces el mismo comando.
        command.refresh_from_db(fields=['status'])
        previous_status = command.status
        command.acked_at = timezone.now()

        if not bool(result.get('ok', True)):
            command.status = DeviceCommand.Status.FAILED
            command.save(update_fields=['status', 'acked_at'])
            if previous_status != DeviceCommand.Status.FAILED:
                metrics.device_command_results_total.labels(
                    action=action, status=DeviceCommand.Status.FAILED
                ).inc()
            raise ServiceError(
                'El dispositivo rechazó la orden.',
                status=502,
                code='device_error',
            )

        command.status = DeviceCommand.Status.ACKED
        command.save(update_fields=['status', 'acked_at'])
        if previous_status != DeviceCommand.Status.ACKED:
            metrics.device_command_results_total.labels(
                action=action, status=DeviceCommand.Status.ACKED
            ).inc()
        door = result.get('door')
        if door in VALID_DOOR_STATES:
            locker.door_state = door
        locker.online = True
        locker.last_seen = command.acked_at
        locker.save(
            update_fields=['door_state', 'online', 'last_seen', 'updated_at']
        )
        return command, locker

    if not result:
        command.status = DeviceCommand.Status.FAILED
        command.save(update_fields=['status'])
        metrics.device_command_results_total.labels(
            action=action, status=DeviceCommand.Status.FAILED
        ).inc()
        raise ServiceError(
            'No se pudo enviar el comando al dispositivo.',
            status=503,
            code='mqtt_unavailable',
        )
    metrics.device_command_results_total.labels(
        action=action, status='published'
    ).inc()
    return command, locker


# ---------------------------------------------------------------------------
# Administración
# ---------------------------------------------------------------------------
def assign_locker(number, username=None, code=None, regenerate=False):
    """Asigna un casillero a un usuario y entrega el código una sola vez."""
    with transaction.atomic():
        locker = _get_locker_for_update(number)

        if username in (None, ''):
            locker.owner = None
            locker.claimed = False
            locker.code_enc = ''
            locker.pin_fail_count = 0
            locker.pin_locked_until = None
            locker.save(
                update_fields=[
                    'owner',
                    'claimed',
                    'code_enc',
                    'pin_fail_count',
                    'pin_locked_until',
                    'updated_at',
                ]
            )
            return locker, None

        try:
            owner = User.objects.get(username=username)
        except User.DoesNotExist:
            raise ServiceError(
                'El usuario no existe.', status=404, code='user_not_found'
            )

        if Locker.objects.filter(owner=owner).exclude(pk=locker.pk).exists():
            raise ServiceError(
                'Ese usuario ya tiene un casillero asignado.',
                status=409,
                code='already_has_locker',
            )

        generated = None
        if regenerate or not locker.code_enc or code:
            generated = str(code) if code else generate_code(4)
            locker.code_enc = encrypt_code(generated)
            locker.claimed = False

        locker.owner = owner
        locker.pin_fail_count = 0
        locker.pin_locked_until = None
        locker.save(
            update_fields=[
                'owner',
                'claimed',
                'code_enc',
                'pin_fail_count',
                'pin_locked_until',
                'updated_at',
            ]
        )
        ActivityLog.objects.create(
            user=owner,
            role=ActivityLog.Role.ADMIN,
            action='assign',
            locker=locker,
            detail={'number': locker.number, 'username': owner.username},
        )
    return locker, generated


def delete_locker(number):
    """Elimina el casillero y deja constancia en la actividad."""
    with transaction.atomic():
        locker = _get_locker_for_update(number)
        ActivityLog.objects.create(
            role=ActivityLog.Role.ADMIN,
            action='delete_locker',
            detail={'number': locker.number},
        )
        locker.delete()
