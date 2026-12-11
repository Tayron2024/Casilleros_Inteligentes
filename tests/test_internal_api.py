"""Endpoint interno que consume el microservicio de dispositivos."""
import json

import pytest

from apps.lockers import metrics
from apps.lockers.models import DeviceCommand, Locker

pytestmark = pytest.mark.django_db

URL = '/internal/mqtt/events/'


def _post(client, payload, token=None):
    headers = {}
    if token is not None:
        headers['HTTP_X_INTERNAL_TOKEN'] = token
    return client.post(
        URL,
        data=json.dumps(payload),
        content_type='application/json',
        **headers,
    )


def test_internal_endpoint_closed_by_default(settings, client):
    settings.INTERNAL_EVENTS_TOKEN = ''
    response = _post(
        client,
        {'number': 1, 'kind': 'status', 'payload': {'online': True}},
    )
    assert response.status_code == 403


def test_internal_endpoint_rejects_bad_token(settings, client):
    settings.INTERNAL_EVENTS_TOKEN = 'secreto'
    response = _post(
        client,
        {'number': 1, 'kind': 'status', 'payload': {'online': True}},
        token='otro',
    )
    assert response.status_code == 403


def test_internal_state_updates_locker(settings, client, make_locker):
    locker = make_locker(1, online=False)
    settings.INTERNAL_EVENTS_TOKEN = 'secreto'

    response = _post(
        client,
        {
            'number': 1,
            'kind': 'state',
            'payload': {'door': 'open', 'online': True},
        },
        token='secreto',
    )

    assert response.status_code == 200
    assert response.json() == {'ok': True}
    locker.refresh_from_db()
    assert locker.door_state == Locker.DoorState.OPEN
    assert locker.online is True


def test_internal_ack_updates_command(settings, client, make_locker):
    locker = make_locker(1)
    command = DeviceCommand.objects.create(
        locker=locker, action=DeviceCommand.Action.OPEN
    )
    settings.INTERNAL_EVENTS_TOKEN = 'secreto'

    response = _post(
        client,
        {
            'number': 1,
            'kind': 'ack',
            'payload': {
                'request_id': str(command.request_id),
                'ok': True,
                'door': 'open',
            },
        },
        token='secreto',
    )

    assert response.status_code == 200
    command.refresh_from_db()
    assert command.status == DeviceCommand.Status.ACKED


def test_internal_duplicate_ack_counts_once(settings, client, make_locker):
    locker = make_locker(1)
    command = DeviceCommand.objects.create(
        locker=locker, action=DeviceCommand.Action.OPEN
    )
    settings.INTERNAL_EVENTS_TOKEN = 'secreto'
    body = {
        'number': 1,
        'kind': 'ack',
        'payload': {
            'request_id': str(command.request_id),
            'ok': True,
            'door': 'open',
        },
    }
    counter = metrics.device_command_results_total.labels(
        action=DeviceCommand.Action.OPEN,
        status=DeviceCommand.Status.ACKED,
    )
    before = counter._value.get()

    assert _post(client, body, token='secreto').status_code == 200
    assert _post(client, body, token='secreto').status_code == 200

    assert counter._value.get() == before + 1


def test_internal_bad_json(settings, client):
    settings.INTERNAL_EVENTS_TOKEN = 'secreto'
    response = client.post(
        URL,
        data='no-json',
        content_type='application/json',
        HTTP_X_INTERNAL_TOKEN='secreto',
    )
    assert response.status_code == 400


def test_internal_unknown_event_returns_ok_false(settings, client):
    settings.INTERNAL_EVENTS_TOKEN = 'secreto'
    response = _post(
        client,
        {'number': 1, 'kind': 'desconocido', 'payload': {}},
        token='secreto',
    )
    assert response.status_code == 200
    assert response.json() == {'ok': False}
