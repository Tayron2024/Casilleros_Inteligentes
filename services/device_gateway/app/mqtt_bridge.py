"""Cliente MQTT del microservicio: publica comandos y reenvía eventos."""
import json
import logging
import threading
import time
import uuid

import paho.mqtt.client as mqtt

from . import metrics

logger = logging.getLogger(__name__)

TOPIC_KINDS = ('ack', 'state', 'status', 'event')


class MqttBridge:
    """Mantiene la sesión MQTT y expone una API síncrona de comandos."""

    def __init__(self, settings, forwarder):
        self.settings = settings
        self.forwarder = forwarder
        self.client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f'smartlock-gateway-{uuid.uuid4().hex[:8]}',
            # Sesión limpia: el gateway se suscribe de nuevo en cada conexión
            # y no necesita conservar mensajes QoS 1 entre reinicios.
            clean_session=True,
            protocol=mqtt.MQTTv311,
        )
        if settings.mqtt_user:
            self.client.username_pw_set(
                settings.mqtt_user, settings.mqtt_password
            )
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

        self._connected = threading.Event()
        self._waiters = {}
        self._waiters_lock = threading.Lock()

    @property
    def connected(self):
        return self._connected.is_set()

    def start(self):
        self.client.connect_async(
            self.settings.mqtt_host,
            self.settings.mqtt_port,
            keepalive=self.settings.mqtt_keepalive,
        )
        self.client.loop_start()
        logger.info(
            'Gateway MQTT iniciado hacia %s:%s',
            self.settings.mqtt_host,
            self.settings.mqtt_port,
        )

    def stop(self):
        self.client.loop_stop()
        try:
            self.client.disconnect()
        except Exception:  # noqa: BLE001 - el cierre no debe romper el apagado
            pass

    def _topic(self, number, kind):
        return f'{self.settings.mqtt_topic_prefix}/{number}/{kind}'

    def _on_connect(
        self, client, userdata, flags, reason_code, properties=None
    ):
        if reason_code.is_failure:
            self._connected.clear()
            metrics.mqtt_connected.set(0)
            logger.error('Conexión MQTT rechazada: %s', reason_code)
            return

        prefix = self.settings.mqtt_topic_prefix
        client.subscribe(
            [(f'{prefix}/+/{kind}', 1) for kind in TOPIC_KINDS]
        )
        self._connected.set()
        metrics.mqtt_connected.set(1)
        logger.info('Gateway conectado; suscrito a %s/+/%s', prefix, TOPIC_KINDS)

    def _on_disconnect(
        self, client, userdata, flags, reason_code, properties=None
    ):
        self._connected.clear()
        metrics.mqtt_connected.set(0)
        logger.warning('Gateway desconectado: %s', reason_code)

    def _on_message(self, client, userdata, message):
        parts = message.topic.split('/')
        if len(parts) < 3:
            return
        number, kind = parts[-2], parts[-1]
        payload = self._parse(message.payload)
        if payload is None:
            metrics.events_forwarded_total.labels(
                kind=kind, result='bad_payload'
            ).inc()
            return

        if kind == 'ack':
            self._resolve_waiter(payload)
        self.forwarder.submit(number, kind, payload)

    @staticmethod
    def _parse(payload):
        try:
            data = json.loads(payload.decode('utf-8'))
        except (ValueError, UnicodeDecodeError, AttributeError):
            return None
        return data if isinstance(data, dict) else None

    def _resolve_waiter(self, payload):
        request_id = str(payload.get('request_id', ''))
        with self._waiters_lock:
            waiter = self._waiters.get(request_id)
            if waiter:
                waiter['ack'] = payload
                waiter['event'].set()

    def publish_command(
        self, locker, action, request_id, wait=False, timeout=None
    ):
        started = time.monotonic()
        if not self.connected:
            metrics.commands_total.labels(
                action=action, result='offline'
            ).inc()
            return {'published': False, 'ack': None}

        request_id = str(request_id)
        payload = json.dumps(
            {'action': action, 'request_id': request_id}
        )
        waiter = None
        if wait:
            waiter = {'event': threading.Event(), 'ack': None}
            with self._waiters_lock:
                self._waiters[request_id] = waiter

        try:
            info = self.client.publish(
                self._topic(locker, 'cmd'), payload, qos=1
            )
            info.wait_for_publish(timeout=5)
            if not info.is_published():
                metrics.commands_total.labels(
                    action=action, result='publish_failed'
                ).inc()
                return {'published': False, 'ack': None}

            if waiter is None:
                metrics.commands_total.labels(
                    action=action, result='published'
                ).inc()
                return {'published': True, 'ack': None}

            wait_seconds = timeout or self.settings.mqtt_command_timeout
            if not waiter['event'].wait(wait_seconds):
                metrics.commands_total.labels(
                    action=action, result='timeout'
                ).inc()
                return {'published': True, 'ack': None}

            metrics.commands_total.labels(
                action=action, result='acked'
            ).inc()
            return {'published': True, 'ack': waiter['ack']}
        finally:
            if waiter is not None:
                with self._waiters_lock:
                    self._waiters.pop(request_id, None)
            metrics.command_latency_seconds.labels(
                action=action
            ).observe(time.monotonic() - started)
