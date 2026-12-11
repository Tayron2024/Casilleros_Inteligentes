"""Configuración del gateway leída desde variables de entorno."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    mqtt_host: str
    mqtt_port: int
    mqtt_user: str
    mqtt_password: str
    mqtt_topic_prefix: str
    mqtt_keepalive: int
    mqtt_command_timeout: float
    django_events_url: str
    internal_api_token: str
    event_timeout: float
    event_max_retries: int

    @classmethod
    def from_env(cls):
        return cls(
            mqtt_host=os.getenv('MQTT_HOST', 'localhost'),
            mqtt_port=int(os.getenv('MQTT_PORT', '1883')),
            mqtt_user=os.getenv('MQTT_USER', 'django'),
            mqtt_password=os.getenv('MQTT_PASSWORD', ''),
            mqtt_topic_prefix=os.getenv('MQTT_TOPIC_PREFIX', 'smartlock'),
            mqtt_keepalive=int(os.getenv('MQTT_KEEPALIVE', '30')),
            mqtt_command_timeout=float(
                os.getenv('MQTT_COMMAND_TIMEOUT', '8')
            ),
            django_events_url=os.getenv(
                'DJANGO_EVENTS_URL',
                'http://web:8000/internal/mqtt/events/',
            ),
            internal_api_token=os.getenv('INTERNAL_API_TOKEN', ''),
            event_timeout=float(os.getenv('EVENT_FORWARD_TIMEOUT', '3')),
            event_max_retries=int(os.getenv('EVENT_FORWARD_RETRIES', '5')),
        )
