"""Comando mqtt_worker: escucha a los dispositivos y actualiza el estado."""
import logging

from django.core.management.base import BaseCommand

from apps.mqtt_bridge.worker import MqttWorker

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = 'Escucha MQTT (ack/state/status/event) y actualiza los casilleros.'

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS('Iniciando worker MQTT...'))
        worker = MqttWorker()
        try:
            worker.run()
        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING('Worker detenido.'))
