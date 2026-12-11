"""Modelos, cifrado, señales, comandos de gestión y acciones del admin."""
import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import RequestFactory

from apps.lockers.admin import ActivityLogAdmin, DeviceCommandAdmin, LockerAdmin
from apps.lockers.crypto import (
    decrypt_code,
    encrypt_code,
    generate_code,
    has_code,
    verify_code,
)
from apps.lockers.models import ActivityLog, DeviceCommand, Locker
from apps.lockers.services import (
    serialize_activity,
    serialize_command,
    serialize_locker,
    serialize_locker_admin,
    visible_state,
)

User = get_user_model()


@pytest.mark.django_db
def test_locker_str_and_flags(make_locker, user):
    free = make_locker(1)
    assert str(free) == 'Casillero 01'
    assert free.is_free is True
    assert free.is_claimed is False

    assigned = make_locker(2, owner=user, claimed=False)
    assert assigned.is_free is False
    assert assigned.is_claimed is False

    assigned.claimed = True
    assert assigned.is_claimed is True


@pytest.mark.django_db
def test_locker_number_is_unique(make_locker):
    make_locker(1)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            make_locker(1)


@pytest.mark.django_db
def test_one_locker_per_owner(make_locker, user):
    make_locker(1, owner=user)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            make_locker(2, owner=user)

    # Varios casilleros sin dueño sí están permitidos.
    make_locker(3)
    make_locker(4)
    assert Locker.objects.filter(owner__isnull=True).count() == 2


@pytest.mark.django_db
def test_visible_state(make_locker, user, other_user):
    free = make_locker(1)
    mine = make_locker(2, owner=user)
    other = make_locker(3, owner=other_user)

    assert visible_state(free, user) == 'libre'
    assert visible_state(mine, user) == 'tuyo'
    assert visible_state(other, user) == 'ocupado'


@pytest.mark.django_db
def test_serialize_locker_hides_owner_and_code(make_locker, user, other_user):
    mine = make_locker(1, owner=user, claimed=False)
    other = make_locker(2, owner=other_user, claimed=True)

    own = serialize_locker(mine, user)
    assert own['state'] == 'tuyo'
    assert own['mine'] is True
    assert own['claimed'] is False
    assert 'owner' not in own and 'code_enc' not in own

    foreign = serialize_locker(other, user)
    assert foreign['state'] == 'ocupado'
    assert foreign['mine'] is False
    assert 'claimed' not in foreign


@pytest.mark.django_db
def test_serialize_admin_and_command(make_locker, user):
    locker = make_locker(1, owner=user, claimed=True, door_state='open', online=True)
    payload = serialize_locker_admin(locker)
    assert payload['owner'] == 'usuario'
    assert payload['owner_id'] == user.id
    assert payload['claimed'] is True
    assert payload['door_state'] == 'open'
    assert payload['online'] is True
    assert 'code_enc' not in payload

    command = DeviceCommand.objects.create(
        locker=locker, action=DeviceCommand.Action.OPEN, requested_by=user
    )
    data = serialize_command(command)
    assert data['request_id'] == str(command.request_id)
    assert data['locker'] == 1
    assert data['action'] == 'open'
    assert data['status'] == 'pending'
    assert data['acked_at'] is None
    assert str(command) == 'open 1 [pending]'


@pytest.mark.django_db
def test_serialize_activity_includes_user(make_locker, user):
    locker = make_locker(1)
    entry = ActivityLog.objects.create(
        user=user,
        role=ActivityLog.Role.USER,
        action='reserve',
        locker=locker,
        detail={'number': 1},
    )
    basic = serialize_activity(entry)
    assert basic['action'] == 'reserve'
    assert basic['locker'] == 1
    assert 'user' not in basic
    assert 'reserve' in str(entry)

    full = serialize_activity(entry, include_user=True)
    assert full['user'] == 'usuario'


def test_generate_and_encrypt_codes(settings):
    settings.LOCKER_CODE_KEY = 'MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY='
    code = generate_code()
    assert len(code) == 4 and code.isdigit()
    assert len(generate_code(6)) == 6

    token = encrypt_code(code)
    assert token != code
    assert decrypt_code(token) == code
    assert decrypt_code('') is None
    assert decrypt_code('no-es-un-token') is None


@pytest.mark.django_db
def test_verify_code_constant_comparison(make_locker):
    locker = make_locker(1, code_enc=encrypt_code('1234'))
    assert has_code(locker) is True
    assert verify_code(locker, '1234') is True
    assert verify_code(locker, ' 1234 ') is True
    assert verify_code(locker, '4321') is False
    assert verify_code(locker, None) is False

    locker.code_enc = ''
    assert has_code(locker) is False
    assert verify_code(locker, '1234') is False


def test_missing_or_invalid_key_raises(settings):
    settings.LOCKER_CODE_KEY = ''
    with pytest.raises(ImproperlyConfigured):
        encrypt_code('1234')

    settings.LOCKER_CODE_KEY = 'no-es-una-clave-fernet'
    with pytest.raises(ImproperlyConfigured):
        encrypt_code('1234')


@pytest.mark.django_db
def test_deleting_user_releases_locker(make_locker, user):
    locker = make_locker(1, owner=user, claimed=True, code_enc=encrypt_code('1234'))
    user.delete()
    locker.refresh_from_db()
    assert locker.owner_id is None
    assert locker.claimed is False
    assert locker.code_enc == ''
    assert locker.door_state == Locker.DoorState.UNKNOWN


@pytest.mark.django_db
def test_seed_lockers_is_idempotent():
    call_command('seed_lockers', count=3, verbosity=0)
    call_command('seed_lockers', count=3, verbosity=0)
    assert list(Locker.objects.values_list('number', flat=True)) == [1, 2, 3]
    assert Locker.objects.filter(owner__isnull=True).count() == 3


def _admin_request():
    request = RequestFactory().post('/admin/')
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


@pytest.mark.django_db
def test_admin_actions_regenerate_and_release(make_locker, user):
    locker = make_locker(1, owner=user, claimed=True, code_enc=encrypt_code('1234'))
    model_admin = LockerAdmin(Locker, admin.site)
    request = _admin_request()

    model_admin.regenerar_codigo(request, Locker.objects.filter(pk=locker.pk))
    locker.refresh_from_db()
    assert locker.claimed is False
    assert decrypt_code(locker.code_enc) != '1234'

    model_admin.liberar_casillero(request, Locker.objects.filter(pk=locker.pk))
    locker.refresh_from_db()
    assert locker.owner_id is None
    assert locker.code_enc == ''


def test_admin_add_permissions():
    assert DeviceCommandAdmin(DeviceCommand, admin.site).has_add_permission(
        _admin_request()
    ) is False
    assert ActivityLogAdmin(ActivityLog, admin.site).has_add_permission(
        _admin_request()
    ) is False
