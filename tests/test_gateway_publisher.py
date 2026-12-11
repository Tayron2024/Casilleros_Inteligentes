"""Cliente HTTP que usa Django cuando el gateway está habilitado."""
import json

from apps.mqtt_bridge import publisher


class FakeResponse:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode('utf-8')

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._payload


def test_gateway_publish_without_wait(monkeypatch, settings):
    settings.DEVICE_GATEWAY_URL = 'http://gateway:9101'
    settings.DEVICE_GATEWAY_TOKEN = 'secreto'
    captured = {}

    def fake_urlopen(request, timeout=None):
        captured['url'] = request.full_url
        captured['body'] = json.loads(request.data)
        captured['headers'] = {
            key.lower(): value for key, value in request.header_items()
        }
        captured['timeout'] = timeout
        return FakeResponse({'published': True, 'ack': None})

    monkeypatch.setattr(publisher.urllib.request, 'urlopen', fake_urlopen)

    assert publisher.publish_command(3, 'open', 'req-1') is True
    assert captured['url'] == 'http://gateway:9101/v1/commands'
    assert captured['body'] == {
        'locker': 3,
        'action': 'open',
        'request_id': 'req-1',
        'wait': False,
    }
    assert captured['headers']['x-internal-token'] == 'secreto'
    assert captured['timeout'] == settings.MQTT_COMMAND_TIMEOUT + 5


def test_gateway_publish_returns_ack(monkeypatch, settings):
    settings.DEVICE_GATEWAY_URL = 'http://gateway:9101'
    settings.DEVICE_GATEWAY_TOKEN = 'secreto'

    monkeypatch.setattr(
        publisher.urllib.request,
        'urlopen',
        lambda request, timeout=None: FakeResponse(
            {
                'published': True,
                'ack': {'door': 'open', 'ok': True},
            }
        ),
    )

    result = publisher.publish_command(3, 'open', 'req-2', wait=True)
    assert result == {'door': 'open', 'ok': True}


def test_gateway_unavailable_returns_none(monkeypatch, settings):
    settings.DEVICE_GATEWAY_URL = 'http://gateway:9101'
    settings.DEVICE_GATEWAY_TOKEN = 'secreto'

    def boom(request, timeout=None):
        raise OSError('sin conexión')

    monkeypatch.setattr(publisher.urllib.request, 'urlopen', boom)
    assert publisher.publish_command(3, 'open', 'req-3') is None


def test_gateway_disabled_uses_local_publisher(monkeypatch, settings):
    settings.DEVICE_GATEWAY_URL = ''
    called = {}

    def fake_publish(topic_name, payload, qos=1):
        called['topic'] = topic_name
        called['payload'] = payload
        return True

    monkeypatch.setattr(publisher, 'publish', fake_publish)
    assert publisher.publish_command(3, 'open', 'req-4') is True
    assert called['topic'] == 'smartlock/3/cmd'
    assert called['payload']['action'] == 'open'
