"""Worker MQTT que escucha a los dispositivos y actualiza la base de datos."""
import logging
import threading
import time

from django.conf import settings
from django.db import close_old_connections

from . import handlers
from .publisher import build_client

logger = logging.getLogger(__name__)

TOPIC_KINDS = ('ack', 'state', 'status', 'event')


class MqttWorker:
    """Suscriptor persistente de `smartlock/<n>/{ack,state,status,event}`."""

    def __init__(self):
        self.client = build_client(
            client_id='smartlock-django-worker',
            clean_session=False,
        )
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.on_disconnect = self._on_disconnect
        self._stop = threading.Event()

    def topics(self):
        prefix = settings.MQTT_TOPIC_PREFIX
        return [(f'{prefix}/+/{kind}', 1) for kind in TOPIC_KINDS]

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            logger.error('Conexión MQTT rechazada: %s', reason_code)
            return
        client.subscribe(self.topics())
        logger.info('Worker MQTT conectado; suscrito a %s', self.topics())

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        logger.warning('Worker MQTT desconectado (%s); reintentando', reason_code)

    def _on_message(self, client, userdata, message):
        parts = message.topic.split('/')
        if len(parts) < 3:
            return
        number, kind = parts[-2], parts[-1]

        close_old_connections()
        try:
            handlers.dispatch(number, kind, message.payload)
        except Exception:
            logger.exception('Error procesando %s', message.topic)
        finally:
            close_old_connections()

    def _expiry_loop(self):
        while not self._stop.wait(2):
            close_old_connections()
            try:
                expired = handlers.expire_pending_commands()
                if expired:
                    logger.info('Comandos expirados: %s', expired)
            except Exception:
                logger.exception('Error expirando comandos')
            finally:
                close_old_connections()

    def run(self):
        threading.Thread(target=self._expiry_loop, daemon=True).start()

        while True:
            try:
                self.client.connect(
                    settings.MQTT_HOST,
                    settings.MQTT_PORT,
                    keepalive=settings.MQTT_KEEPALIVE,
                )
                break
            except Exception:
                logger.exception('No se pudo conectar al broker; reintento en 5 s')
                time.sleep(5)

        try:
            self.client.loop_forever(retry_first_connection=True)
        finally:
            self._stop.set()
            self.client.disconnect()
