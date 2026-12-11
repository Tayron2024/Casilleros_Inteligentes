"""API de administración: casilleros, usuarios y actividad."""
import json

import pytest
from django.contrib.auth import get_user_model

from apps.lockers.crypto import decrypt_code, verify_code
from apps.lockers.models import ActivityLog, Locker

User = get_user_model()


def _json(response):
    return json.loads(response.content.decode())


@pytest.mark.django_db
def test_admin_requires_staff(client, user_client):
    assert client.get('/api/admin/lockers/').status_code == 401
    response = user_client.get('/api/admin/lockers/')
    assert response.status_code == 403
    assert _json(response)['code'] == 'forbidden'
    assert user_client.get('/api/admin/users/').status_code == 403
    assert user_client.get('/api/admin/activity/').status_code == 403


@pytest.mark.django_db
def test_admin_list_lockers_includes_owner_and_state(staff_client, make_locker, user):
    make_locker(1, owner=user, claimed=True, door_state='open', online=True)
    make_locker(2)

    payload = _json(staff_client.get('/api/admin/lockers/'))
    assert payload['ok'] is True
    by_number = {item['number']: item for item in payload['lockers']}
    assert by_number[1]['owner'] == 'usuario'
    assert by_number[1]['claimed'] is True
    assert by_number[1]['door_state'] == 'open'
    assert by_number[1]['online'] is True
    assert by_number[1]['pin_locked'] is False
    assert by_number[2]['owner'] is None
    assert 'code_enc' not in by_number[1]


@pytest.mark.django_db
def test_admin_creates_locker(staff_client, post_json):
    response = post_json(staff_client, '/api/admin/lockers/', {'number': 9})
    assert response.status_code == 200
    assert _json(response)['locker']['number'] == 9
    assert Locker.objects.filter(number=9).exists()
    assert ActivityLog.objects.filter(action='create_locker').exists()

    response = post_json(staff_client, '/api/admin/lockers/', {'number': 9})
    assert response.status_code == 409

    response = post_json(staff_client, '/api/admin/lockers/', {'number': 'x'})
    assert response.status_code == 400

    assert staff_client.put('/api/admin/lockers/').status_code == 405


@pytest.mark.django_db
def test_admin_assigns_locker_with_code(
    staff_client, make_locker, user, patch_json
):
    make_locker(1)
    response = patch_json(
        staff_client, '/api/admin/lockers/1/', {'owner': user.username}
    )
    assert response.status_code == 200
    payload = _json(response)
    assert payload['locker']['owner'] == 'usuario'
    assert payload['locker']['claimed'] is False
    assert len(payload['code']) == 4

    locker = Locker.objects.get(number=1)
    assert verify_code(locker, payload['code']) is True
    assert ActivityLog.objects.filter(action='assign').exists()

    # Reasignar sin regenerar no vuelve a entregar el código.
    response = patch_json(
        staff_client, '/api/admin/lockers/1/', {'owner': user.username}
    )
    assert response.status_code == 200
    assert 'code' not in _json(response)


@pytest.mark.django_db
def test_admin_assigns_with_explicit_code(staff_client, make_locker, user, patch_json):
    make_locker(1)
    response = patch_json(
        staff_client,
        '/api/admin/lockers/1/',
        {'owner': user.username, 'code': '4321'},
    )
    assert response.status_code == 200
    assert _json(response)['code'] == '4321'

    locker = Locker.objects.get(number=1)
    assert decrypt_code(locker.code_enc) == '4321'

    response = patch_json(
        staff_client,
        '/api/admin/lockers/1/',
        {'owner': user.username, 'code': '12'},
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_admin_assignment_errors(staff_client, make_locker, user, other_user, patch_json):
    make_locker(1)
    make_locker(2, owner=other_user)

    response = patch_json(
        staff_client, '/api/admin/lockers/1/', {'owner': 'no_existe'}
    )
    assert response.status_code == 404

    response = patch_json(
        staff_client, '/api/admin/lockers/1/', {'owner': other_user.username}
    )
    assert response.status_code == 409

    response = patch_json(staff_client, '/api/admin/lockers/99/', {'owner': 'x'})
    assert response.status_code == 404

    response = staff_client.patch(
        '/api/admin/lockers/1/', data='{', content_type='application/json'
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_admin_regenerates_and_releases(staff_client, make_locker, user, patch_json):
    locker = make_locker(1, owner=user, claimed=True)
    old_code = locker.code_enc
    response = patch_json(
        staff_client, '/api/admin/lockers/1/', {'regenerate': True}
    )
    assert response.status_code == 200
    new_code = _json(response)['code']
    locker.refresh_from_db()
    assert locker.code_enc != old_code
    assert locker.claimed is False
    assert verify_code(locker, new_code) is True

    response = patch_json(staff_client, '/api/admin/lockers/1/', {'owner': None})
    assert response.status_code == 200
    locker.refresh_from_db()
    assert locker.owner_id is None
    assert locker.code_enc == ''

    # Regenerar un casillero sin dueño no entrega código.
    response = patch_json(
        staff_client, '/api/admin/lockers/1/', {'regenerate': True}
    )
    assert response.status_code == 200
    assert 'code' not in _json(response)


@pytest.mark.django_db
def test_admin_locker_detail_and_delete(staff_client, make_locker):
    make_locker(1)
    response = staff_client.get('/api/admin/lockers/1/')
    assert response.status_code == 200
    assert _json(response)['locker']['number'] == 1

    assert staff_client.get('/api/admin/lockers/99/').status_code == 404
    assert staff_client.post('/api/admin/lockers/1/').status_code == 405

    response = staff_client.delete('/api/admin/lockers/1/')
    assert response.status_code == 200
    assert not Locker.objects.filter(number=1).exists()
    assert ActivityLog.objects.filter(action='delete_locker').exists()

    assert staff_client.delete('/api/admin/lockers/1/').status_code == 404


@pytest.mark.django_db
def test_admin_lists_users_with_lockers(staff_client, make_locker, user):
    make_locker(1, owner=user)
    payload = _json(staff_client.get('/api/admin/users/'))
    assert payload['ok'] is True
    entry = next(item for item in payload['users'] if item['username'] == 'usuario')
    assert entry['id'] == user.id
    assert entry['locker'] == 1
    assert entry['is_active'] is True
    assert entry['is_staff'] is False


@pytest.mark.django_db
def test_admin_creates_user(staff_client, post_json):
    response = post_json(
        staff_client,
        '/api/admin/users/',
        {
            'username': 'nuevo_admin',
            'email': 'nuevo@example.com',
            'password': 'ClaveSegura123',
            'is_staff': True,
        },
    )
    assert response.status_code == 200
    payload = _json(response)
    assert payload['user']['username'] == 'nuevo_admin'
    created = User.objects.get(username='nuevo_admin')
    assert created.is_staff is True
    assert created.check_password('ClaveSegura123')
    assert ActivityLog.objects.filter(action='create_user').exists()


@pytest.mark.django_db
def test_admin_user_creation_validation(staff_client, user, post_json):
    response = post_json(
        staff_client, '/api/admin/users/', {'username': '', 'password': ''}
    )
    assert response.status_code == 400

    response = post_json(
        staff_client,
        '/api/admin/users/',
        {'username': user.username.upper(), 'password': 'ClaveSegura123'},
    )
    assert response.status_code == 409

    assert staff_client.put('/api/admin/users/').status_code == 405


@pytest.mark.django_db
def test_admin_deletes_user_and_releases_locker(
    staff_client, make_locker, other_user
):
    locker = make_locker(1, owner=other_user, claimed=True)
    response = staff_client.delete(f'/api/admin/users/{other_user.id}/')
    assert response.status_code == 200
    assert not User.objects.filter(pk=other_user.pk).exists()
    locker.refresh_from_db()
    assert locker.owner_id is None
    assert locker.claimed is False
    assert ActivityLog.objects.filter(action='delete_user').exists()

    assert staff_client.delete('/api/admin/users/9999/').status_code == 404


@pytest.mark.django_db
def test_admin_cannot_delete_self(staff_client, staff_user):
    response = staff_client.delete(f'/api/admin/users/{staff_user.id}/')
    assert response.status_code == 409
    assert _json(response)['code'] == 'self_delete'
    assert User.objects.filter(pk=staff_user.pk).exists()


@pytest.mark.django_db
def test_admin_activity_and_filters(staff_client, make_locker, user):
    locker = make_locker(1, owner=user)
    ActivityLog.objects.create(user=user, action='reserve', locker=locker)
    ActivityLog.objects.create(user=user, action='release', locker=locker)

    payload = _json(staff_client.get('/api/admin/activity/'))
    assert payload['ok'] is True
    assert payload['activity'][0]['user'] == 'usuario'

    filtered = _json(staff_client.get('/api/admin/activity/?action=reserve'))
    assert [entry['action'] for entry in filtered['activity']] == ['reserve']

    by_locker = _json(staff_client.get('/api/admin/activity/?locker=1'))
    assert len(by_locker['activity']) == 2

    assert staff_client.get('/api/admin/activity/?limit=abc').status_code == 200
