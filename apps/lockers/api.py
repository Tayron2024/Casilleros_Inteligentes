"""API JSON de casilleros para usuarios y administradores."""
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from apps.core.api import (
    api_login_required,
    api_methods,
    api_staff_required,
    json_error,
    json_ok,
    parse_payload,
)

from . import selectors, services
from .models import ActivityLog, DeviceCommand, Locker

User = get_user_model()


def _user_payload(user):
    return {
        'id': user.id,
        'username': user.get_username(),
        'email': user.email,
        'is_staff': user.is_staff,
    }


def _service_error(exc):
    return json_error(exc.message, status=exc.status, code=exc.code)


# ---------------------------------------------------------------------------
# Usuario
# ---------------------------------------------------------------------------
@api_login_required
@api_methods('GET')
def locker_list(request):
    """Lista todos los casilleros con estado visible para el usuario."""
    lockers = list(selectors.lockers_with_owner())
    mine = next((locker for locker in lockers if locker.owner_id == request.user.id), None)
    return json_ok(
        lockers=[services.serialize_locker(locker, request.user) for locker in lockers],
        my_locker=mine.number if mine else None,
        user=_user_payload(request.user),
    )


@api_login_required
@api_methods('POST')
def reserve(request, number):
    try:
        locker, code = services.reserve_locker(request.user, number)
    except services.ServiceError as exc:
        return _service_error(exc)
    except IntegrityError:
        return json_error(
            'Ya tienes un casillero asignado.',
            status=409,
            code='already_has_locker',
        )
    return json_ok(
        locker=services.serialize_locker(locker, request.user),
        code=code,
    )


@api_login_required
@api_methods('POST')
def release(request, number):
    try:
        locker = services.release_locker(request.user, number)
    except services.ServiceError as exc:
        return _service_error(exc)
    return json_ok(locker=services.serialize_locker(locker, request.user))


@api_login_required
@api_methods('POST')
def sync(request):
    payload = parse_payload(request)
    if payload is None:
        return json_error('Cuerpo JSON inválido.', status=400, code='bad_json')

    try:
        number = int(payload.get('number', ''))
    except (TypeError, ValueError):
        return json_error(
            'Indica el número de casillero.', status=400, code='invalid_number'
        )

    code = str(payload.get('code', '')).strip()
    if not code:
        return json_error('Escribe el código.', status=400, code='missing_code')

    try:
        locker = services.sync_locker(request.user, number, code)
    except services.ServiceError as exc:
        return _service_error(exc)
    return json_ok(locker=services.serialize_locker(locker, request.user))


@api_login_required
@api_methods('POST')
def open_locker(request, number):
    return _command(request, number, DeviceCommand.Action.OPEN)


@api_login_required
@api_methods('POST')
def close_locker(request, number):
    return _command(request, number, DeviceCommand.Action.CLOSE)


def _command(request, number, action):
    wait = request.GET.get('wait') == '1'
    try:
        command, locker = services.send_command(
            request.user, number, action, wait=wait
        )
    except services.ServiceError as exc:
        return _service_error(exc)
    return json_ok(
        command=services.serialize_command(command),
        locker=services.serialize_locker(locker, request.user),
    )


@api_login_required
@api_methods('GET')
def command_detail(request, request_id):
    from apps.mqtt_bridge.handlers import expire_pending_commands

    expire_pending_commands()

    query = DeviceCommand.objects.select_related('locker')
    if not request.user.is_staff:
        query = query.filter(requested_by=request.user)
    try:
        command = query.get(request_id=request_id)
    except DeviceCommand.DoesNotExist:
        return json_error(
            'Comando no encontrado.', status=404, code='not_found'
        )
    return json_ok(command=services.serialize_command(command))


@api_login_required
@api_methods('GET')
def me(request):
    locker = selectors.locker_for_user(request.user)
    return json_ok(
        user=_user_payload(request.user),
        locker=services.serialize_locker(locker, request.user) if locker else None,
    )


@api_login_required
@api_methods('GET')
def activity(request):
    try:
        limit = min(int(request.GET.get('limit', 50)), 200)
    except (TypeError, ValueError):
        limit = 50
    entries = selectors.user_activity(request.user, limit)
    return json_ok(
        activity=[
            services.serialize_activity(entry) for entry in entries
        ]
    )


# ---------------------------------------------------------------------------
# Administración
# ---------------------------------------------------------------------------
@api_staff_required
@api_methods('GET', 'POST')
def admin_lockers(request):
    if request.method == 'POST':
        payload = parse_payload(request) or {}
        try:
            number = int(payload.get('number', ''))
        except (TypeError, ValueError):
            return json_error(
                'Número de casillero inválido.',
                status=400,
                code='invalid_number',
            )
        if Locker.objects.filter(number=number).exists():
            return json_error(
                'Ese casillero ya existe.', status=409, code='already_exists'
            )
        locker = Locker.objects.create(number=number)
        ActivityLog.objects.create(
            user=request.user,
            role=ActivityLog.Role.ADMIN,
            action='create_locker',
            locker=locker,
            detail={'number': number},
        )
        return json_ok(locker=services.serialize_locker_admin(locker))

    lockers = selectors.lockers_with_owner()
    return json_ok(
        lockers=[services.serialize_locker_admin(locker) for locker in lockers]
    )


@api_staff_required
@api_methods('GET', 'PATCH', 'DELETE')
def admin_locker_detail(request, number):
    try:
        locker = Locker.objects.select_related('owner').get(number=number)
    except Locker.DoesNotExist:
        return json_error(
            'El casillero no existe.', status=404, code='not_found'
        )

    if request.method == 'GET':
        return json_ok(locker=services.serialize_locker_admin(locker))

    if request.method == 'DELETE':
        try:
            services.delete_locker(number)
        except services.ServiceError as exc:
            return _service_error(exc)
        return json_ok(deleted=number)

    payload = parse_payload(request)
    if payload is None:
        return json_error('Cuerpo JSON inválido.', status=400, code='bad_json')

    username = payload.get('owner', locker.owner.username if locker.owner_id else None)
    code = payload.get('code')
    if code is not None:
        code = str(code).strip()
        if code and (not code.isdigit() or len(code) != 4):
            return json_error(
                'El código debe tener 4 dígitos.',
                status=400,
                code='invalid_code',
            )

    try:
        locker, generated = services.assign_locker(
            number,
            username=username,
            code=code or None,
            regenerate=bool(payload.get('regenerate')),
        )
    except services.ServiceError as exc:
        return _service_error(exc)
    except IntegrityError:
        return json_error(
            'Ese usuario ya tiene un casillero asignado.',
            status=409,
            code='already_has_locker',
        )

    response = {'locker': services.serialize_locker_admin(locker)}
    if generated:
        response['code'] = generated
    return json_ok(**response)


@api_staff_required
@api_methods('GET', 'POST')
def admin_users(request):
    if request.method == 'POST':
        payload = parse_payload(request) or {}
        username = str(payload.get('username', '')).strip()
        password = str(payload.get('password', ''))
        email = str(payload.get('email', '')).strip()
        is_staff = bool(payload.get('is_staff'))

        if not username or not password:
            return json_error(
                'Usuario y contraseña son obligatorios.',
                status=400,
                code='missing_fields',
            )
        if User.objects.filter(username__iexact=username).exists():
            return json_error(
                'Ese usuario ya existe.', status=409, code='already_exists'
            )

        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                email=email,
                password=password,
                is_staff=is_staff,
            )
            ActivityLog.objects.create(
                user=request.user,
                role=ActivityLog.Role.ADMIN,
                action='create_user',
                detail={'username': user.username},
            )
        return json_ok(user=_user_payload(user))

    users = selectors.users_with_lockers()
    return json_ok(
        users=[
            {
                **_user_payload(user),
                'id': user.id,
                'locker': next(
                    (locker.number for locker in user.lockers.all()), None
                ),
                'is_active': user.is_active,
            }
            for user in users
        ]
    )


@api_staff_required
@api_methods('DELETE')
def admin_user_detail(request, user_id):
    try:
        user = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return json_error(
            'El usuario no existe.', status=404, code='not_found'
        )
    if user == request.user:
        return json_error(
            'No puedes eliminar tu propia cuenta.',
            status=409,
            code='self_delete',
        )
    username = user.username
    user.delete()  # la señal libera su casillero
    ActivityLog.objects.create(
        user=request.user,
        role=ActivityLog.Role.ADMIN,
        action='delete_user',
        detail={'username': username},
    )
    return json_ok(deleted=user_id, username=username)


@api_staff_required
@api_methods('GET')
def admin_activity(request):
    try:
        limit = min(int(request.GET.get('limit', 100)), 500)
    except (TypeError, ValueError):
        limit = 100

    entries = selectors.admin_activity(
        locker=request.GET.get('locker'),
        action=request.GET.get('action'),
        limit=limit,
    )

    return json_ok(
        activity=[
            services.serialize_activity(entry, include_user=True)
            for entry in entries
        ]
    )
