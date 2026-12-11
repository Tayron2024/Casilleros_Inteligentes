"""Vistas públicas y de salud."""
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render


def home(request):
    """Página de inicio pública."""
    return render(request, 'accounts/home.html')


def health(request):
    """Health check para Docker y monitorización."""
    try:
        connection.ensure_connection()
        db_ok = True
    except Exception:
        db_ok = False
    status = 200 if db_ok else 503
    return JsonResponse({'ok': db_ok, 'db': db_ok}, status=status)


def csrf_failure(request, reason=''):
    """Fallo de CSRF en JSON para la API y en HTML para el resto."""
    from apps.accounts.axes import wants_json

    if request.path.startswith('/api/') or wants_json(request):
        return JsonResponse(
            {
                'ok': False,
                'error': 'Token CSRF inválido o ausente. Recarga la página.',
                'code': 'csrf',
            },
            status=403,
        )
    return render(request, '403_csrf.html', status=403)
