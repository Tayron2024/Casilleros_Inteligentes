"""Señales de casilleros."""
import logging

from django.contrib.auth import get_user_model
from django.core.signals import request_started
from django.db.models.signals import post_delete, post_save, pre_delete
from django.dispatch import receiver

from .metrics import refresh_locker_gauges
from .models import Locker

logger = logging.getLogger(__name__)

_gauges_initialized = False


@receiver(request_started)
def initialize_locker_gauges(sender, **kwargs):
    """Inicializa los gauges una vez por proceso (primer request)."""
    global _gauges_initialized
    if _gauges_initialized:
        return
    _gauges_initialized = True
    try:
        refresh_locker_gauges()
    except Exception:
        # No se debe romper la primera petición por un problema de métricas.
        _gauges_initialized = False
        logger.exception('No se pudieron inicializar los gauges de casilleros')


@receiver(pre_delete, sender=get_user_model())
def release_lockers_on_user_delete(sender, instance, **kwargs):
    """Al eliminar un usuario, sus casilleros quedan libres y sin código."""
    Locker.objects.filter(owner=instance).update(
        owner=None,
        claimed=False,
        code_enc='',
        door_state=Locker.DoorState.UNKNOWN,
        pin_fail_count=0,
        pin_locked_until=None,
    )
    refresh_locker_gauges()


@receiver(post_save, sender=Locker)
@receiver(post_delete, sender=Locker)
def update_locker_gauges(sender, instance, **kwargs):
    """Mantiene sincronizados los gauges de inventario con la base de datos."""
    refresh_locker_gauges()
