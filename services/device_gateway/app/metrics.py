"""Métricas Prometheus del gateway de dispositivos."""
from prometheus_client import Counter, Gauge, Histogram

mqtt_connected = Gauge(
    'smartlock_gateway_mqtt_connected',
    '1 si el gateway está conectado al broker MQTT.',
)
commands_total = Counter(
    'smartlock_gateway_commands_total',
    'Comandos publicados por el gateway.',
    ['action', 'result'],
)
command_latency_seconds = Histogram(
    'smartlock_gateway_command_latency_seconds',
    'Latencia de publicación/ack de comandos.',
    ['action'],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 8.0, 10.0, float('inf')),
)
events_forwarded_total = Counter(
    'smartlock_gateway_events_forwarded_total',
    'Eventos MQTT reenviados al dominio de casilleros.',
    ['kind', 'result'],
)
event_queue_depth = Gauge(
    'smartlock_gateway_event_queue_depth',
    'Eventos pendientes en la cola de reenvío.',
)
