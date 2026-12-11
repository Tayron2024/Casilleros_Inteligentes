"""Utilidades para construir respuestas JSON coherentes en la API."""
import functools
import json

from django.http import JsonResponse


def json_ok(**payload):
    """Respuesta correcta con la marca `ok`."""
    return JsonResponse({'ok': True, **payload})


def json_error(error, status=400, code=None, **extra):
    """Respuesta de error con la marca `ok` y un código estable."""
    payload = {'ok': False, 'error': error, **extra}
    if code:
        payload['code'] = code
    return JsonResponse(payload, status=status)


def parse_payload(request):
    """Lee el cuerpo de la petición como JSON o como formulario."""
    if request.content_type and 'application/json' in request.content_type:
        if not request.body:
            return {}
        try:
            data = json.loads(request.body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None
    return request.POST.dict()


def api_login_required(view):
    """Como login_required, pero responde 401 JSON en lugar de redirigir."""

    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return json_error(
                'Debes iniciar sesión.', status=401, code='auth_required'
            )
        return view(request, *args, **kwargs)

    return wrapper


def api_staff_required(view):
    """Exige sesión iniciada y rol de administrador."""

    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return json_error(
                'Debes iniciar sesión.', status=401, code='auth_required'
            )
        if not request.user.is_staff:
            return json_error(
                'No tienes permisos de administrador.',
                status=403,
                code='forbidden',
            )
        return view(request, *args, **kwargs)

    return wrapper


def api_methods(*methods):
    """Restringe los métodos HTTP y responde 405 en JSON."""
    allowed = {method.upper() for method in methods}

    def decorator(view):
        @functools.wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method not in allowed:
                return json_error(
                    'Método no permitido.', status=405, code='method_not_allowed'
                )
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
