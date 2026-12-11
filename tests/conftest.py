"""Fixtures compartidas de la suite de pruebas de SmartLock."""
import json

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from apps.lockers.models import Locker

User = get_user_model()

PASSWORD = 'ClaveSegura123'


@pytest.fixture
def user(db):
    return User.objects.create_user(
        username='usuario',
        email='usuario@example.com',
        password=PASSWORD,
    )


@pytest.fixture
def other_user(db):
    return User.objects.create_user(
        username='otro',
        email='otro@example.com',
        password=PASSWORD,
    )


@pytest.fixture
def staff_user(db):
    return User.objects.create_user(
        username='admin',
        email='admin@example.com',
        password=PASSWORD,
        is_staff=True,
    )


@pytest.fixture
def make_locker(db):
    def factory(number=1, **kwargs):
        return Locker.objects.create(number=number, **kwargs)

    return factory


@pytest.fixture
def locker(make_locker):
    return make_locker(1)


@pytest.fixture
def user_client(user):
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def staff_client(staff_user):
    client = Client()
    client.force_login(staff_user)
    return client


@pytest.fixture
def published(monkeypatch):
    """Evita hablar con el broker: la publicación siempre tiene éxito."""

    def fake_publish(locker_number, action, request_id, wait=False, timeout=None):
        if wait:
            return {'request_id': str(request_id), 'door': 'open', 'ok': True}
        return True

    monkeypatch.setattr(
        'apps.mqtt_bridge.publisher.publish_command', fake_publish
    )
    return fake_publish


@pytest.fixture
def post_json():
    def post(client, url, payload=None, **extra):
        return client.post(
            url,
            data=json.dumps(payload if payload is not None else {}),
            content_type='application/json',
            **extra,
        )

    return post


@pytest.fixture
def patch_json():
    def patch(client, url, payload=None, **extra):
        return client.patch(
            url,
            data=json.dumps(payload if payload is not None else {}),
            content_type='application/json',
            **extra,
        )

    return patch
