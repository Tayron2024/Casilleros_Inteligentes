"""Respuestas de bloqueo de django-axes adaptadas a HTML o JSON."""
from django.http import JsonResponse
from django.shortcuts import render

from axes.helpers import get_lockout_message


def wants_json(request):
    """True cuando la petición espera JSON (fetch) en lugar de HTML."""
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return True
    accept = request.headers.get('accept', '')
    return 'application/json' in accept and 'text/html' not in accept


def lockout_response(request, credentials=None):
    """Devuelve el bloqueo como JSON 429 o como página de login con aviso."""
    message = get_lockout_message()
    if wants_json(request):
        return JsonResponse({'ok': False, 'error': message}, status=429)

    from .forms import LoginForm

    form = LoginForm(request=request)
    return render(
        request,
        'accounts/login.html',
        {'form': form, 'error': message, 'locked_out': True},
        status=429,
    )
