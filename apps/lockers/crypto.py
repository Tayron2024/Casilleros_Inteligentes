"""Cifrado y verificación de códigos de casillero."""
import hmac
import secrets

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def _fernet():
    key = settings.LOCKER_CODE_KEY
    if not key:
        raise ImproperlyConfigured('LOCKER_CODE_KEY no está configurada.')
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except Exception as exc:  # clave con formato inválido
        raise ImproperlyConfigured(
            'LOCKER_CODE_KEY debe ser una clave Fernet válida.'
        ) from exc


def generate_code(length=4):
    """Genera un código numérico con secrets (admite ceros a la izquierda)."""
    return ''.join(str(secrets.randbelow(10)) for _ in range(length))


def encrypt_code(code):
    return _fernet().encrypt(str(code).encode()).decode()


def decrypt_code(token):
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def verify_code(locker, code):
    """Compara en tiempo constante el código contra el cifrado del casillero."""
    stored = decrypt_code(locker.code_enc)
    if not stored or code is None:
        return False
    return hmac.compare_digest(stored, str(code).strip())


def has_code(locker):
    return bool(locker.code_enc)
