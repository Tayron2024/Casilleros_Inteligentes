"""Comando simulate_devices: emula los ESP32 de cada casillero."""
import json
import logging
import threading
import time

import paho.mqtt.client as mqtt
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.mqtt_bridge.publisher import build_client, topic

logger = logging.getLogger(__name__)

AUTO_CLOSE_SECONDS = 4
HEARTBEAT_SECONDS = 20


class SimulatedDevice:
    """Dispositivo simulado: responde a comandos y publica su estado."""

    def __init__(self, number):
        self.number = number
        self.door = 'closed'
        self.client = build_client(
            client_id=f'sim-device-{number}',
            clean_session=True,
        )
        self.client.username_pw_set(
            f'device-{number}', settings.MQTT_DEVICE_PASSWORD
        )
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def _publish(self, kind, payload, retain=False):
        self.client.publish(
            topic(self.number, kind),
            json.dumps(payload),
            qos=1,
            retain=retain,
        )

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            logger.error('device-%s rechazado: %s', self.number, reason_code)
            return
        client.subscribe(topic(self.number, 'cmd'), qos=1)
        self._publish('status', {'online': True, 'door': self.door}, retain=True)

    def _on_message(self, client, userdata, message):
        try:
            data = json.loads(message.payload.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return

        action = data.get('action')
        request_id = data.get('request_id')

        if action == 'open':
            self.door = 'open'
            self._publish(
                'ack',
                {
                    'request_id': request_id,
                    'action': 'open',
                    'ok': True,
                    'door': 'open',
                },
            )
            self._publish(
                'state', {'door': 'open', 'online': True}, retain=True
            )
            self._publish('event', {'event': 'opened', 'by': 'remote'})
            threading.Timer(AUTO_CLOSE_SECONDS, self._auto_close).start()
        elif action == 'close':
            self.door = 'closed'
            self._publish(
                'ack',
                {
                    'request_id': request_id,
                    'action': 'close',
                    'ok': True,
                    'door': 'closed',
                },
            )
            self._publish(
                'state', {'door': 'closed', 'online': True}, retain=True
            )
            self._publish('event', {'event': 'closed', 'by': 'remote'})
        else:
            self._publish(
                'ack',
                {
                    'request_id': request_id,
                    'ok': False,
                    'error': 'unknown_action',
                },
            )

    def _auto_close(self):
        self.door = 'closed'
        self._publish('state', {'door': 'closed', 'online': True}, retain=True)
        self._publish('event', {'event': 'closed', 'by': 'auto'})

    def heartbeat(self):
        self._publish('status', {'online': True, 'door': self.door}, retain=True)

    def start(self):
        self.client.connect(
            settings.MQTT_HOST,
            settings.MQTT_PORT,
            keepalive=settings.MQTT_KEEPALIVE,
        )
        self.client.loop_start()


class Command(BaseCommand):
    help = 'Simula los dispositivos de los casilleros (1..MQTT_DEVICE_COUNT).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--count',
            type=int,
            default=settings.MQTT_DEVICE_COUNT,
            help='Cantidad de dispositivos a simular.',
        )

    def handle(self, *args, **options):
        count = options['count']
        devices = [SimulatedDevice(number) for number in range(1, count + 1)]
        for device in devices:
            device.start()
            self.stdout.write(f'device-{device.number} en línea')

        self.stdout.write(
            self.style.SUCCESS(f'Simulando {count} dispositivos. Ctrl+C para salir.')
        )

        try:
            while True:
                time.sleep(HEARTBEAT_SECONDS)
                for device in devices:
                    device.heartbeat()
        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING('Simulador detenido.'))
        finally:
            for device in devices:
                device.client.loop_stop()
                device.client.disconnect()
