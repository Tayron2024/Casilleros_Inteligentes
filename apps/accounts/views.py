"""Vistas de cuentas: acceso, registro, salida y recuperación de contraseña."""
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.views import (
    PasswordResetConfirmView,
    PasswordResetView,
)
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import TemplateView

from .axes import wants_json
from .forms import LoginForm, RegisterForm


def redirect_for_user(user):
    """Destino posterior al acceso según el rol."""
    return reverse('gestion') if user.is_staff else reverse('sala')


def _safe_next(request):
    """Devuelve `next` solo si es una URL local segura."""
    candidate = request.POST.get('next') or request.GET.get('next')
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return None


def _first_error(form):
    for errors in form.errors.values():
        if errors:
            return str(errors[0])
    return None


def _form_errors(form):
    return {
        field: [str(message) for message in messages]
        for field, messages in form.errors.items()
    }


@require_http_methods(['GET', 'POST'])
def login(request):
    if request.user.is_authenticated:
        return redirect(redirect_for_user(request.user))

    form = LoginForm(request=request)
    error = None

    if request.method == 'POST':
        form = LoginForm(request=request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            auth_login(request, user)
            target = _safe_next(request) or redirect_for_user(user)
            if wants_json(request):
                return JsonResponse(
                    {
                        'ok': True,
                        'redirect': target,
                        'user': {
                            'username': user.get_username(),
                            'is_staff': user.is_staff,
                        },
                    }
                )
            return redirect(target)

        error = _first_error(form) or 'Usuario o contraseña incorrectos.'
        if wants_json(request):
            return JsonResponse(
                {'ok': False, 'error': error, 'errors': _form_errors(form)},
                status=400,
            )

    return render(request, 'accounts/login.html', {'form': form, 'error': error})


@require_http_methods(['GET', 'POST'])
def register(request):
    if request.user.is_authenticated:
        return redirect(redirect_for_user(request.user))

    form = RegisterForm()
    error = None

    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            auth_login(
                request,
                user,
                backend='django.contrib.auth.backends.ModelBackend',
            )
            target = reverse('sala')
            if wants_json(request):
                return JsonResponse(
                    {
                        'ok': True,
                        'redirect': target,
                        'user': {
                            'username': user.get_username(),
                            'is_staff': user.is_staff,
                        },
                    },
                    status=201,
                )
            return redirect(target)

        error = _first_error(form) or 'Revisa los datos del formulario.'
        if wants_json(request):
            return JsonResponse(
                {'ok': False, 'error': error, 'errors': _form_errors(form)},
                status=400,
            )

    return render(request, 'accounts/registro.html', {'form': form, 'error': error})


@require_POST
def logout_view(request):
    auth_logout(request)
    if wants_json(request):
        return JsonResponse({'ok': True, 'redirect': reverse('home')})
    return redirect('home')


class PasswordReset(PasswordResetView):
    template_name = 'accounts/password_reset_form.html'
    email_template_name = 'accounts/password_reset_email.txt'
    subject_template_name = 'accounts/password_reset_subject.txt'
    success_url = reverse_lazy('password_reset_done')


class PasswordResetDone(TemplateView):
    template_name = 'accounts/password_reset_done.html'


class PasswordResetConfirm(PasswordResetConfirmView):
    template_name = 'accounts/password_reset_confirm.html'
    success_url = reverse_lazy('password_reset_complete')


class PasswordResetComplete(TemplateView):
    template_name = 'accounts/password_reset_complete.html'


password_reset = PasswordReset.as_view()
password_reset_done = PasswordResetDone.as_view()
password_reset_confirm = PasswordResetConfirm.as_view()
password_reset_complete = PasswordResetComplete.as_view()
