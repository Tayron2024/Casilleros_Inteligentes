"""Configuración de desarrollo local (DEBUG, correo de consola, estáticos)."""
from .base import *  # noqa: F401,F403
from .base import env

DEBUG = env.bool('DEBUG', default=True)

ALLOWED_HOSTS = env.list(
    'ALLOWED_HOSTS',
    default=['localhost', '127.0.0.1', '0.0.0.0', 'web'],
)
CSRF_TRUSTED_ORIGINS = env.list(
    'CSRF_TRUSTED_ORIGINS',
    default=['http://localhost:8000', 'http://127.0.0.1:8000'],
)

EMAIL_BACKEND = env.str(
    'EMAIL_BACKEND',
    default='django.core.mail.backends.console.EmailBackend',
)

# Clave Fernet solo para desarrollo. En producción es obligatoria en .env.
if not LOCKER_CODE_KEY:  # noqa: F405
    LOCKER_CODE_KEY = 'MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY='  # noqa: F405

# WhiteNoise sirve los estáticos desde static/ sin collectstatic en dev.
WHITENOISE_USE_FINDERS = True

AXES_ENABLED = True
