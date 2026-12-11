"""Consultas de lectura con sus uniones (JOIN) explícitas.

Concentrar aquí los `select_related` / `prefetch_related` evita el problema
N+1 y deja documentado qué tablas se unen en cada caso de uso.
"""
from django.contrib.auth import get_user_model
from django.db.models import Q

from .models import ActivityLog, Locker

User = get_user_model()


def lockers_with_owner():
    """Casilleros + usuario dueño (JOIN lockers_locker -> auth_user)."""
    return Locker.objects.select_related('owner').order_by('number')


def locker_for_user(user):
    """Casillero propio del usuario, con su dueño precargado."""
    return Locker.objects.select_related('owner').filter(owner=user).first()


def user_activity(user, limit=50):
    """Actividad propia o de los casilleros del usuario.

    Une activity_log con locker y, a través de locker, con auth_user para
    incluir también los eventos del dispositivo sobre el casillero propio.
    """
    return (
        ActivityLog.objects.filter(
            Q(user=user) | Q(locker__owner=user)
        )
        .select_related('locker')
        .order_by('-created_at')[:limit]
    )


def admin_activity(locker=None, action=None, limit=100):
    """Actividad global con usuario y casillero ya unidos."""
    entries = ActivityLog.objects.select_related('user', 'locker').order_by(
        '-created_at'
    )
    if locker:
        entries = entries.filter(locker__number=locker)
    if action:
        entries = entries.filter(action=action)
    return entries[:limit]


def users_with_lockers():
    """Usuarios con sus casilleros precargados (una consulta extra, no N+1)."""
    return User.objects.order_by('username').prefetch_related('lockers')
