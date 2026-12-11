"""Modelos de casilleros, comandos y actividad."""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Locker(models.Model):
    """Casillero físico. El código se guarda cifrado con Fernet."""

    class DoorState(models.TextChoices):
        OPEN = 'open', 'Abierta'
        CLOSED = 'closed', 'Cerrada'
        UNKNOWN = 'unknown', 'Desconocida'

    number = models.PositiveIntegerField(unique=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='lockers',
    )
    code_enc = models.TextField(blank=True, default='')
    claimed = models.BooleanField(default=False)
    door_state = models.CharField(
        max_length=8,
        choices=DoorState.choices,
        default=DoorState.UNKNOWN,
    )
    online = models.BooleanField(default=False)
    last_seen = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Bloqueo de PIN persistente (5 intentos / 5 minutos por casillero).
    pin_fail_count = models.PositiveSmallIntegerField(default=0)
    pin_locked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['number']
        constraints = [
            models.UniqueConstraint(
                fields=['owner'],
                condition=Q(owner__isnull=False),
                name='unique_locker_per_owner',
            ),
        ]

    def __str__(self):
        return f'Casillero {self.number:02d}'

    @property
    def is_free(self):
        return self.owner_id is None

    @property
    def is_claimed(self):
        return self.owner_id is not None and self.claimed


class DeviceCommand(models.Model):
    """Comando enviado a un dispositivo vía MQTT."""

    class Action(models.TextChoices):
        OPEN = 'open', 'Abrir'
        CLOSE = 'close', 'Cerrar'

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pendiente'
        ACKED = 'acked', 'Confirmado'
        FAILED = 'failed', 'Fallido'
        TIMEOUT = 'timeout', 'Sin respuesta'

    locker = models.ForeignKey(
        Locker,
        on_delete=models.CASCADE,
        related_name='commands',
    )
    action = models.CharField(max_length=8, choices=Action.choices)
    request_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(
        max_length=8,
        choices=Status.choices,
        default=Status.PENDING,
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='device_commands',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    acked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
            models.Index(fields=['request_id']),
        ]

    def __str__(self):
        return f'{self.action} {self.locker.number} [{self.status}]'


class ActivityLog(models.Model):
    """Registro de auditoría visible para el usuario y el administrador."""

    class Role(models.TextChoices):
        USER = 'user', 'Usuario'
        ADMIN = 'admin', 'Administrador'
        DEVICE = 'device', 'Dispositivo'
        SYSTEM = 'system', 'Sistema'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='activity',
    )
    role = models.CharField(max_length=8, choices=Role.choices, default=Role.USER)
    action = models.CharField(max_length=40)
    locker = models.ForeignKey(
        Locker,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='activity',
    )
    detail = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['created_at']),
            models.Index(fields=['action']),
            models.Index(fields=['user', 'created_at']),
        ]

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} {self.action}'
