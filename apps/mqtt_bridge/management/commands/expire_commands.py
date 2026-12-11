"""Expira comandos pendientes sin depender del worker MQTT legado."""
import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.mqtt_bridge import handlers

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    """Bucle ligero que marca como `timeout` los comandos sin ack."""

    help = 'Expira comandos pendientes cada N segundos.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--interval',
            type=float,
            default=2.0,
            help='Segundos entre revisiones (por defecto: 2).',
        )
        parser.add_argument(
            '--once',
            action='store_true',
            help='Ejecuta una sola revisión y termina (útil en tests).',
        )

    def handle(self, *args, **options):
        interval = options['interval']
        while True:
            close_old_connections()
            try:
                expired = handlers.expire_pending_commands()
                if expired:
                    self.stdout.write(
                        self.style.WARNING(
                            f'Comandos expirados: {expired}'
                        )
                    )
            except Exception:
                logger.exception('Error expirando comandos pendientes')
            finally:
                close_old_connections()

            if options['once']:
                return
            time.sleep(interval)
