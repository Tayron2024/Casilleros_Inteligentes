"""Configuración de producción (gunicorn + whitenoise + cookies seguras)."""
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = env.bool('DEBUG', default=False)

ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=[])
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured('ALLOWED_HOSTS es obligatorio en producción.')

CSRF_TRUSTED_ORIGINS = env.list('CSRF_TRUSTED_ORIGINS', default=[])

if SECRET_KEY.startswith('django-insecure') or len(SECRET_KEY) < 32:  # noqa: F405
    raise ImproperlyConfigured('Define un SECRET_KEY fuerte en producción.')

if not LOCKER_CODE_KEY:  # noqa: F405
    raise ImproperlyConfigured(
        'LOCKER_CODE_KEY es obligatorio en producción. Genera una clave Fernet.'
    )

# En local (Docker sobre HTTP) estas tres se desactivan por variables de entorno.
SECURE_SSL_REDIRECT = env.bool('SECURE_SSL_REDIRECT', default=True)
SESSION_COOKIE_SECURE = env.bool('SESSION_COOKIE_SECURE', default=True)
CSRF_COOKIE_SECURE = env.bool('CSRF_COOKIE_SECURE', default=True)
SECURE_HSTS_SECONDS = env.int('SECURE_HSTS_SECONDS', default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}
