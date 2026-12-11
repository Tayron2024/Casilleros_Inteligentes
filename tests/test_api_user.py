"""API del usuario: listado, reserva, liberación, PIN y comandos."""
import json
import re
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.lockers.crypto import encrypt_code
from apps.lockers.models import ActivityLog, DeviceCommand, Locker


def _json(response):
    return json.loads(response.content.decode())


@pytest.mark.django_db
@pytest.mark.parametrize(
    'method,url',
    [
        ('get', '/api/lockers/'),
        ('get', '/api/me/'),
        ('get', '/api/activity/'),
        ('post', '/api/lockers/1/reserve/'),
        ('post', '/api/sync/'),
        ('get', '/api/commands/00000000-0000-0000-0000-000000000000/'),
    ],
)
def test_api_requires_login(client, method, url):
    response = getattr(client, method)(url)
    assert response.status_code == 401
    assert _json(response)['code'] == 'auth_required'


@pytest.mark.django_db
def test_list_lockers_hides_private_data(user_client, user, other_user, make_locker):
    make_locker(1)
    make_locker(2, owner=user, claimed=True)
    make_locker(3, owner=other_user, claimed=True)

    response = user_client.get('/api/lockers/')
    assert response.status_code == 200
    payload = _json(response)
    assert payload['ok'] is True
    assert payload['my_locker'] == 2
    assert payload['user']['username'] == 'usuario'
    assert 'password' not in payload['user']

    by_number = {item['number']: item for item in payload['lockers']}
    assert by_number[1]['state'] == 'libre'
    assert by_number[2]['state'] == 'tuyo'
    assert by_number[2]['claimed'] is True
    assert by_number[3]['state'] == 'ocupado'
    assert 'claimed' not in by_number[3]
    for item in payload['lockers']:
        assert 'owner' not in item and 'code_enc' not in item


@pytest.mark.django_db
def test_me_and_activity(user_client, user, locker):
    response = user_client.get('/api/me/')
    assert response.status_code == 200
    assert _json(response)['locker'] is None

    locker.owner = user
    locker.claimed = True
    locker.save(update_fields=['owner', 'claimed'])
    ActivityLog.objects.create(user=user, action='reserve', locker=locker)

    payload = _json(user_client.get('/api/me/'))
    assert payload['locker']['number'] == 1
    assert payload['locker']['state'] == 'tuyo'

    payload = _json(user_client.get('/api/activity/?limit=10'))
    assert payload['ok'] is True
    assert payload['activity'][0]['action'] == 'reserve'

    # Un límite inválido cae al valor por defecto en vez de fallar.
    assert user_client.get('/api/activity/?limit=abc').status_code == 200


@pytest.mark.django_db
def test_reserve_locker(user_client, user, locker, post_json):
    response = post_json(user_client, f'/api/lockers/{locker.number}/reserve/')
    assert response.status_code == 200
    payload = _json(response)
    assert payload['ok'] is True
    assert re.fullmatch(r'\d{4}', payload['code'])
    assert payload['locker']['state'] == 'tuyo'
    assert payload['locker']['claimed'] is True

    locker.refresh_from_db()
    assert locker.owner == user
    assert locker.claimed is True
    assert locker.code_enc
    assert ActivityLog.objects.filter(action='reserve', locker=locker).exists()


@pytest.mark.django_db
def test_reserve_rejects_occupied_and_second_locker(
    user_client, user, other_user, make_locker, post_json
):
    make_locker(1, owner=other_user)
    response = post_json(user_client, '/api/lockers/1/reserve/')
    assert response.status_code == 409
    assert _json(response)['code'] == 'occupied'

    make_locker(2)
    make_locker(3, owner=user)
    response = post_json(user_client, '/api/lockers/2/reserve/')
    assert response.status_code == 409
    assert _json(response)['code'] == 'already_has_locker'


@pytest.mark.django_db
def test_reserve_missing_locker_and_method(user_client, post_json):
    response = post_json(user_client, '/api/lockers/99/reserve/')
    assert response.status_code == 404
    assert user_client.get('/api/lockers/1/reserve/').status_code == 405


@pytest.mark.django_db
def test_release_locker(user_client, user, make_locker, post_json):
    locker = make_locker(1, owner=user, claimed=True, code_enc=encrypt_code('1234'))
    response = post_json(user_client, '/api/lockers/1/release/')
    assert response.status_code == 200
    assert _json(response)['locker']['state'] == 'libre'

    locker.refresh_from_db()
    assert locker.owner_id is None
    assert locker.code_enc == ''
    assert ActivityLog.objects.filter(action='release', locker=locker).exists()


@pytest.mark.django_db
def test_release_foreign_or_free_locker(
    user_client, user, other_user, make_locker, post_json
):
    make_locker(1, owner=other_user)
    assert post_json(user_client, '/api/lockers/1/release/').status_code == 403

    make_locker(2)
    assert post_json(user_client, '/api/lockers/2/release/').status_code == 403

    assert post_json(user_client, '/api/lockers/99/release/').status_code == 404


@pytest.mark.django_db
def test_sync_with_correct_pin(user_client, user, make_locker, post_json):
    locker = make_locker(
        1, owner=user, claimed=False, code_enc=encrypt_code('1234')
    )
    response = post_json(user_client, '/api/sync/', {'number': 1, 'code': '1234'})
    assert response.status_code == 200
    assert _json(response)['locker']['claimed'] is True

    locker.refresh_from_db()
    assert locker.claimed is True
    assert ActivityLog.objects.filter(action='sync', locker=locker).exists()

    # Ya reclamado: es idempotente aunque el código ya no importe.
    response = post_json(user_client, '/api/sync/', {'number': 1, 'code': '0000'})
    assert response.status_code == 200


@pytest.mark.django_db
def test_sync_wrong_pin_and_lockout(user_client, user, make_locker, post_json):
    locker = make_locker(
        1, owner=user, claimed=False, code_enc=encrypt_code('1234')
    )
    response = post_json(user_client, '/api/sync/', {'number': 1, 'code': '0000'})
    assert response.status_code == 403
    assert 'Intentos restantes: 4' in _json(response)['error']

    for _ in range(4):
        response = post_json(
            user_client, '/api/sync/', {'number': 1, 'code': '0000'}
        )
    assert response.status_code == 429
    assert _json(response)['code'] == 'pin_locked'

    locker.refresh_from_db()
    assert locker.pin_locked_until is not None

    response = post_json(user_client, '/api/sync/', {'number': 1, 'code': '1234'})
    assert response.status_code == 429

    # Al expirar el bloqueo el PIN correcto vuelve a funcionar.
    Locker.objects.filter(pk=locker.pk).update(
        pin_locked_until=timezone.now() - timedelta(seconds=1)
    )
    response = post_json(user_client, '/api/sync/', {'number': 1, 'code': '1234'})
    assert response.status_code == 200


@pytest.mark.django_db
def test_sync_validation_and_foreign_locker(
    user_client, user, other_user, make_locker, post_json
):
    make_locker(1, owner=other_user, claimed=False, code_enc=encrypt_code('1234'))
    response = post_json(user_client, '/api/sync/', {'number': 1, 'code': '1234'})
    assert response.status_code == 403

    assert (
        post_json(user_client, '/api/sync/', {'number': 'x', 'code': '1234'}).status_code
        == 400
    )
    assert post_json(user_client, '/api/sync/', {'number': 1}).status_code == 400
    assert (
        user_client.post(
            '/api/sync/', data='{', content_type='application/json'
        ).status_code
        == 400
    )
    assert user_client.get('/api/sync/').status_code == 405


@pytest.mark.django_db
def test_open_requires_ownership_claim_and_online(
    user_client, user, other_user, make_locker, post_json
):
    make_locker(1)
    assert post_json(user_client, '/api/lockers/1/open/').status_code == 403

    make_locker(2, owner=other_user, claimed=True, online=True)
    assert post_json(user_client, '/api/lockers/2/open/').status_code == 403

    mine = make_locker(3, owner=user, claimed=False, online=True)
    response = post_json(user_client, '/api/lockers/3/open/')
    assert response.status_code == 409
    assert _json(response)['code'] == 'not_claimed'

    mine.claimed = True
    mine.online = False
    mine.save(update_fields=['claimed', 'online'])
    response = post_json(user_client, '/api/lockers/3/open/')
    assert response.status_code == 409
    assert _json(response)['code'] == 'offline'

    assert post_json(user_client, '/api/lockers/99/open/').status_code == 404
    assert user_client.get('/api/lockers/1/open/').status_code == 405


@pytest.mark.django_db
def test_open_and_close_create_pending_commands(
    user_client, user, make_locker, post_json, published
):
    locker = make_locker(1, owner=user, claimed=True, online=True)

    response = post_json(user_client, '/api/lockers/1/open/')
    assert response.status_code == 200
    payload = _json(response)
    assert payload['command']['action'] == 'open'
    assert payload['command']['status'] == 'pending'
    request_id = payload['command']['request_id']

    command = DeviceCommand.objects.get(request_id=request_id)
    assert command.requested_by == user
    assert ActivityLog.objects.filter(
        action='command_open', locker=locker
    ).exists()

    detail = _json(user_client.get(f'/api/commands/{request_id}/'))
    assert detail['command']['request_id'] == request_id

    response = post_json(user_client, '/api/lockers/1/close/')
    assert response.status_code == 200
    assert _json(response)['command']['action'] == 'close'


@pytest.mark.django_db
def test_command_detail_visibility(
    user_client, user, other_user, staff_user, make_locker, post_json, published
):
    make_locker(1, owner=user, claimed=True, online=True)
    response = post_json(user_client, '/api/lockers/1/open/')
    request_id = _json(response)['command']['request_id']

    from django.test import Client

    other = Client()
    other.force_login(other_user)
    assert other.get(f'/api/commands/{request_id}/').status_code == 404

    staff = Client()
    staff.force_login(staff_user)
    assert staff.get(f'/api/commands/{request_id}/').status_code == 200

    assert (
        user_client.get(
            '/api/commands/00000000-0000-0000-0000-000000000000/'
        ).status_code
        == 404
    )
    assert user_client.post(f'/api/commands/{request_id}/').status_code == 405


@pytest.mark.django_db
def test_open_when_broker_fails(
    user_client, user, make_locker, post_json, monkeypatch
):
    make_locker(1, owner=user, claimed=True, online=True)
    monkeypatch.setattr(
        'apps.mqtt_bridge.publisher.publish_command', lambda *a, **k: False
    )
    response = post_json(user_client, '/api/lockers/1/open/')
    assert response.status_code == 503
    assert _json(response)['code'] == 'mqtt_unavailable'

    command = DeviceCommand.objects.get()
    assert command.status == DeviceCommand.Status.FAILED


@pytest.mark.django_db
def test_open_wait_for_ack(user_client, user, make_locker, post_json, published):
    locker = make_locker(
        1, owner=user, claimed=True, online=True, door_state=Locker.DoorState.CLOSED
    )
    response = post_json(user_client, '/api/lockers/1/open/?wait=1')
    assert response.status_code == 200
    payload = _json(response)
    assert payload['command']['status'] == 'acked'
    assert payload['locker']['door_state'] == 'open'

    locker.refresh_from_db()
    assert locker.door_state == Locker.DoorState.OPEN
    command = DeviceCommand.objects.get()
    assert command.acked_at is not None


@pytest.mark.django_db
def test_open_wait_device_rejects(
    user_client, user, make_locker, post_json, monkeypatch
):
    make_locker(1, owner=user, claimed=True, online=True)
    monkeypatch.setattr(
        'apps.mqtt_bridge.publisher.publish_command',
        lambda *a, **k: {'ok': False, 'door': 'closed'},
    )
    response = post_json(user_client, '/api/lockers/1/open/?wait=1')
    assert response.status_code == 502
    assert _json(response)['code'] == 'device_error'
    assert DeviceCommand.objects.get().status == DeviceCommand.Status.FAILED


@pytest.mark.django_db
def test_open_wait_timeout(user_client, user, make_locker, post_json, monkeypatch):
    make_locker(1, owner=user, claimed=True, online=True)
    monkeypatch.setattr(
        'apps.mqtt_bridge.publisher.publish_command', lambda *a, **k: None
    )
    response = post_json(user_client, '/api/lockers/1/open/?wait=1')
    assert response.status_code == 504
    assert _json(response)['code'] == 'timeout'
    assert DeviceCommand.objects.get().status == DeviceCommand.Status.TIMEOUT


@pytest.mark.django_db
def test_api_methods_are_restricted(user_client):
    assert user_client.post('/api/lockers/').status_code == 405
    assert user_client.post('/api/me/').status_code == 405
    assert user_client.post('/api/activity/').status_code == 405
