"""Métricas de negocio de SmartLock expuestas a Prometheus."""
from prometheus_client import Counter, Gauge

# --- Casilleros ------------------------------------------------------------
lockers_total = Gauge(
    'smartlock_lockers_total',
    'Casilleros registrados en el sistema.',
)
lockers_occupied = Gauge(
    'smartlock_lockers_occupied',
    'Casilleros con dueño asignado.',
)
lockers_online = Gauge(
    'smartlock_lockers_online',
    'Casilleros con conexión MQTT activa.',
)
locker_reservations_total = Counter(
    'smartlock_locker_reservations_total',
    'Reservas de casillero completadas por usuarios.',
)
locker_releases_total = Counter(
    'smartlock_locker_releases_total',
    'Casilleros liberados por sus dueños.',
)
pin_failures_total = Counter(
    'smartlock_pin_failures_total',
    'Intentos de PIN incorrectos.',
)
pin_lockouts_total = Counter(
    'smartlock_pin_lockouts_total',
    'Bloqueos temporales por demasiados PIN incorrectos.',
)

# --- Comandos MQTT ---------------------------------------------------------
device_commands_total = Counter(
    'smartlock_device_commands_total',
    'Comandos open/close creados.',
    ['action'],
)
device_command_results_total = Counter(
    'smartlock_device_command_results_total',
    'Resultado final de los comandos enviados al dispositivo.',
    ['action', 'status'],
)
mqtt_events_total = Counter(
    'smartlock_mqtt_events_total',
    'Mensajes MQTT procesados por tipo y resultado.',
    ['kind', 'result'],
)


def refresh_locker_gauges():
    """Recalcula los gauges de inventario a partir de la base de datos."""
    from django.db.models import Count, Q

    from .models import Locker

    aggregate = Locker.objects.aggregate(
        total=Count('id'),
        occupied=Count('id', filter=Q(owner__isnull=False)),
        online=Count('id', filter=Q(online=True)),
    )
    lockers_total.set(aggregate['total'] or 0)
    lockers_occupied.set(aggregate['occupied'] or 0)
    lockers_online.set(aggregate['online'] or 0)
