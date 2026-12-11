"""Procesamiento de mensajes MQTT, expiración de comandos y worker."""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.lockers.models import ActivityLog, DeviceCommand, Locker
from apps.mqtt_bridge import handlers
from apps.mqtt_bridge.publisher import build_client, topic
from apps.mqtt_bridge.worker import MqttWorker


@pytest.mark.django_db
def test_parse_payload_variants():
    assert handlers.parse_payload(b'{"a": 1}') == {'a': 1}
    assert handlers.parse_payload('{"a": 1}') == {'a': 1}
    assert handlers.parse_payload({'a': 1}) == {'a': 1}
    assert handlers.parse_payload(b'\xff') is None
    assert handlers.parse_payload('no-json') is None
    assert handlers.parse_payload('[1, 2]') is None


@pytest.mark.django_db
def test_handle_ack_updates_command_and_locker(make_locker, user):
    locker = make_locker(1, online=False)
    command = DeviceCommand.objects.create(
        locker=locker, action=DeviceCommand.Action.OPEN, requested_by=user
    )

    assert handlers.handle_ack(
        1,
        json.dumps(
            {
                'request_id': str(command.request_id),
                'ok': True,
                'door': 'open',
            }
        ),
    )

    command.refresh_from_db()
    locker.refresh_from_db()
    assert command.status == DeviceCommand.Status.ACKED
    assert command.acked_at is not None
    assert locker.door_state == Locker.DoorState.OPEN
    assert locker.online is True
    assert locker.last_seen is not None
    assert ActivityLog.objects.filter(action='device_ack').exists()


@pytest.mark.django_db
def test_handle_ack_failure_and_invalid(make_locker):
    locker = make_locker(1)
    command = DeviceCommand.objects.create(
        locker=locker, action=DeviceCommand.Action.CLOSE
    )
    assert handlers.handle_ack(
        1, {'request_id': str(command.request_id), 'ok': False}
    )
    command.refresh_from_db()
    assert command.status == DeviceCommand.Status.FAILED

    assert handlers.handle_ack(1, {'request_id': 'no-uuid'}) is False
    assert handlers.handle_ack(1, {}) is False
    assert handlers.handle_ack(1, 'no-json') is False
    assert (
        handlers.handle_ack(
            1, {'request_id': '00000000-0000-0000-0000-000000000000'}
        )
        is False
    )


@pytest.mark.django_db
def test_handle_state_and_status(make_locker):
    locker = make_locker(1, online=False, door_state=Locker.DoorState.UNKNOWN)

    assert handlers.handle_state(1, {'door': 'open', 'online': True})
    locker.refresh_from_db()
    assert locker.door_state == Locker.DoorState.OPEN
    assert locker.online is True

    assert handlers.handle_status(1, {'door': 'closed', 'online': False})
    locker.refresh_from_db()
    assert locker.door_state == Locker.DoorState.CLOSED
    assert locker.online is False

    # Un estado de puerta inválido no cambia el valor anterior.
    assert handlers.handle_status(1, {'door': 'rota'})
    locker.refresh_from_db()
    assert locker.door_state == Locker.DoorState.CLOSED

    assert handlers.handle_state(99, {'door': 'open'}) is False
    assert handlers.handle_state(1, 'no-json') is False
    assert handlers.handle_status(99, {'door': 'open'}) is False
    assert handlers.handle_status(1, 'no-json') is False


@pytest.mark.django_db
def test_handle_event_logs_activity(make_locker):
    make_locker(1)
    assert handlers.handle_event(1, {'event': 'door_opened', 'by': 'rfid'})
    entry = ActivityLog.objects.get()
    assert entry.action == 'device_door_opened'
    assert entry.role == ActivityLog.Role.DEVICE
    assert entry.detail['by'] == 'rfid'

    assert handlers.handle_event(1, {})
    assert ActivityLog.objects.filter(action='device_event').exists()
    assert handlers.handle_event(99, {'event': 'x'}) is False
    assert handlers.handle_event(1, 'no-json') is False


@pytest.mark.django_db
def test_dispatch_routes_and_ignores_unknown(make_locker):
    make_locker(1)
    assert handlers.dispatch(1, 'status', {'door': 'open'}) is True
    assert handlers.dispatch(1, 'desconocido', {}) is False
    assert handlers.dispatch(99, 'status', {}) is False


@pytest.mark.django_db
def test_expire_pending_commands(make_locker):
    locker = make_locker(1)
    stale = DeviceCommand.objects.create(
        locker=locker, action=DeviceCommand.Action.OPEN
    )
    fresh = DeviceCommand.objects.create(
        locker=locker, action=DeviceCommand.Action.CLOSE
    )
    DeviceCommand.objects.filter(pk=stale.pk).update(
        created_at=timezone.now() - timedelta(seconds=30)
    )

    assert handlers.expire_pending_commands(timeout=8) == 1
    stale.refresh_from_db()
    fresh.refresh_from_db()
    assert stale.status == DeviceCommand.Status.TIMEOUT
    assert fresh.status == DeviceCommand.Status.PENDING
    assert ActivityLog.objects.filter(action='command_timeout').exists()

    # Nada pendiente que expirar.
    assert handlers.expire_pending_commands(timeout=8) == 0


def test_publisher_topic_and_client(settings):
    settings.MQTT_TOPIC_PREFIX = 'smartlock'
    assert topic(3, 'cmd') == 'smartlock/3/cmd'
    client = build_client(client_id='prueba')
    assert client is not None


@pytest.mark.django_db
def test_worker_topics_and_message(monkeypatch, make_locker):
    class FakeClient:
        def __init__(self):
            self.subscriptions = []

        def subscribe(self, topics):
            self.subscriptions.append(topics)

    fake = FakeClient()
    monkeypatch.setattr(
        'apps.mqtt_bridge.worker.build_client', lambda **kwargs: fake
    )
    # En pruebas con SQLite en memoria, cerrar conexiones destruiría la BD.
    monkeypatch.setattr(
        'apps.mqtt_bridge.worker.close_old_connections', lambda: None
    )
    worker = MqttWorker()
    assert ('smartlock/+/ack', 1) in worker.topics()
    assert ('smartlock/+/event', 1) in worker.topics()

    reason_ok = SimpleNamespace(is_failure=False)
    worker._on_connect(fake, None, None, reason_ok)
    assert fake.subscriptions

    reason_bad = SimpleNamespace(is_failure=True)
    worker._on_connect(fake, None, None, reason_bad)
    worker._on_disconnect(fake, None, None, SimpleNamespace())

    make_locker(1)
    worker._on_message(
        fake,
        None,
        SimpleNamespace(
            topic='smartlock/1/status',
            payload=b'{"door": "open", "online": true}',
        ),
    )
    locker = Locker.objects.get(number=1)
    assert locker.door_state == Locker.DoorState.OPEN
    assert locker.online is True

    # Topics incompletos se ignoran sin lanzar.
    worker._on_message(fake, None, SimpleNamespace(topic='x', payload=b'{}'))

    # Un error del handler no propaga la excepción.
    def boom(*args, **kwargs):
        raise RuntimeError('fallo')

    monkeypatch.setattr('apps.mqtt_bridge.worker.handlers.dispatch', boom)
    worker._on_message(
        fake,
        None,
        SimpleNamespace(topic='smartlock/1/status', payload=b'{}'),
    )

    worker._stop.set()
    worker._expiry_loop()


@pytest.mark.django_db
def test_expire_commands_management_command(make_locker):
    locker = make_locker(1)
    command = DeviceCommand.objects.create(
        locker=locker, action=DeviceCommand.Action.OPEN
    )
    DeviceCommand.objects.filter(pk=command.pk).update(
        created_at=timezone.now() - timedelta(seconds=60)
    )

    call_command('expire_commands', once=True)

    command.refresh_from_db()
    assert command.status == DeviceCommand.Status.TIMEOUT
