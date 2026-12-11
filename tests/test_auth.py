"""Acceso, registro, bloqueo por intentos, salida y recuperación."""
import json
import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client

User = get_user_model()
PASSWORD = 'ClaveSegura123'


def _json(response):
    return json.loads(response.content.decode())


def _ajax(client, url, data):
    return client.post(
        url,
        data,
        HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        HTTP_ACCEPT='application/json',
    )


@pytest.mark.django_db
def test_home_and_public_pages(client):
    home = client.get('/')
    assert home.status_code == 200
    body = home.content.decode()
    assert 'Tu casillero' in body
    assert '/static/css/home.css' in body
    assert 'cdn.' not in body and 'fonts.googleapis' not in body

    login = client.get('/login/')
    assert login.status_code == 200
    assert 'id="login-form"' in login.content.decode()
    assert '/static/js/vendor/anime.min.js' in login.content.decode()

    register = client.get('/register/')
    assert register.status_code == 200
    assert 'id="register-form"' in register.content.decode()


@pytest.mark.django_db
def test_login_html_redirects_by_role(client, user, staff_user):
    response = client.post(
        '/login/', {'username': user.username, 'password': PASSWORD}
    )
    assert response.status_code == 302
    assert response['Location'] == '/sala/'

    client.logout()
    response = client.post(
        '/login/', {'username': staff_user.username, 'password': PASSWORD}
    )
    assert response.status_code == 302
    assert response['Location'] == '/gestion/'


@pytest.mark.django_db
def test_login_respects_safe_next(client, user):
    response = client.post(
        '/login/?next=/sala/',
        {'username': user.username, 'password': PASSWORD, 'next': '/sala/'},
    )
    assert response.status_code == 302
    assert response['Location'] == '/sala/'

    client.logout()
    response = client.post(
        '/login/',
        {
            'username': user.username,
            'password': PASSWORD,
            'next': 'https://evil.example.com/robo',
        },
    )
    assert response.status_code == 302
    assert response['Location'] == '/sala/'


@pytest.mark.django_db
def test_login_json_success_and_error(client, user):
    response = _ajax(
        client, '/login/', {'username': user.username, 'password': PASSWORD}
    )
    assert response.status_code == 200
    payload = _json(response)
    assert payload['ok'] is True
    assert payload['redirect'] == '/sala/'
    assert payload['user']['username'] == user.username

    client.logout()
    response = _ajax(
        client, '/login/', {'username': user.username, 'password': 'incorrecta'}
    )
    assert response.status_code == 400
    payload = _json(response)
    assert payload['ok'] is False
    assert 'incorrectos' in payload['error']


@pytest.mark.django_db
def test_login_accept_header_returns_json(client, user):
    response = client.post(
        '/login/',
        {'username': user.username, 'password': PASSWORD},
        HTTP_ACCEPT='application/json',
    )
    assert response.status_code == 200
    assert _json(response)['ok'] is True


@pytest.mark.django_db
def test_login_inactive_user(client):
    inactive = User.objects.create_user(
        username='inactivo', password=PASSWORD, is_active=False
    )
    response = _ajax(
        client, '/login/', {'username': inactive.username, 'password': PASSWORD}
    )
    assert response.status_code == 400
    assert _json(response)['ok'] is False


@pytest.mark.django_db
def test_axes_blocks_after_three_failures(client, user):
    for attempt in range(3):
        response = _ajax(
            client, '/login/', {'username': user.username, 'password': 'mala'}
        )
        assert response.status_code == (429 if attempt == 2 else 400)

    assert _json(response)['ok'] is False
    assert 'Demasiados' in _json(response)['error']

    # Incluso con la contraseña correcta sigue bloqueado.
    response = _ajax(
        client, '/login/', {'username': user.username, 'password': PASSWORD}
    )
    assert response.status_code == 429


@pytest.mark.django_db
def test_axes_html_lockout_renders_login(client):
    user = User.objects.create_user(username='bloqueado', password=PASSWORD)
    for _ in range(3):
        response = client.post(
            '/login/', {'username': user.username, 'password': 'mala'}
        )
    assert response.status_code == 429
    assert 'Demasiados intentos' in response.content.decode()


@pytest.mark.django_db
def test_register_json_success(client):
    response = _ajax(
        client,
        '/register/',
        {
            'username': 'nuevo',
            'email': 'nuevo@example.com',
            'password1': PASSWORD,
            'password2': PASSWORD,
        },
    )
    assert response.status_code == 201
    payload = _json(response)
    assert payload['ok'] is True
    assert payload['redirect'] == '/sala/'
    assert User.objects.filter(username='nuevo').exists()


@pytest.mark.django_db
def test_register_html_success(client):
    response = client.post(
        '/register/',
        {
            'username': 'nuevo',
            'email': 'nuevo@example.com',
            'password1': PASSWORD,
            'password2': PASSWORD,
        },
    )
    assert response.status_code == 302
    assert response['Location'] == '/sala/'


@pytest.mark.django_db
def test_register_rejects_duplicate_email_and_mismatch(client, user):
    response = _ajax(
        client,
        '/register/',
        {
            'username': 'nuevo',
            'email': user.email.upper(),
            'password1': PASSWORD,
            'password2': PASSWORD,
        },
    )
    assert response.status_code == 400
    assert 'correo' in _json(response)['error'].lower()

    response = _ajax(
        client,
        '/register/',
        {
            'username': 'otro_nuevo',
            'email': 'otro@example.com',
            'password1': PASSWORD,
            'password2': 'OtraClave123',
        },
    )
    assert response.status_code == 400
    assert _json(response)['ok'] is False


@pytest.mark.django_db
def test_logout_only_post(client, user):
    client.force_login(user)
    assert client.get('/logout/').status_code == 405
    response = client.post('/logout/')
    assert response.status_code == 302
    assert response['Location'] == '/'


@pytest.mark.django_db
def test_password_reset_full_flow(client, user):
    response = client.post('/password-reset/', {'email': user.email})
    assert response.status_code == 302
    assert response['Location'] == '/password-reset/done/'
    assert len(mail.outbox) == 1

    match = re.search(r'https?://[^/]+(/reset/[^\s]+)', mail.outbox[0].body)
    assert match is not None
    path = match.group(1)

    response = client.get(path)
    assert response.status_code == 302
    set_password_path = response['Location']

    response = client.post(
        set_password_path,
        {'new_password1': 'NuevaClave456', 'new_password2': 'NuevaClave456'},
    )
    assert response.status_code == 302
    assert response['Location'] == '/reset/done/'

    client.logout()
    response = client.post(
        '/login/', {'username': user.username, 'password': 'NuevaClave456'}
    )
    assert response.status_code == 302
    assert response['Location'] == '/sala/'


@pytest.mark.django_db
def test_password_reset_unknown_email_does_not_leak(client):
    response = client.post('/password-reset/', {'email': 'nadie@example.com'})
    assert response.status_code == 302
    assert len(mail.outbox) == 0


@pytest.mark.django_db
def test_password_reset_pages(client):
    assert client.get('/password-reset/').status_code == 200
    assert client.get('/password-reset/done/').status_code == 200
    assert client.get('/reset/done/').status_code == 200
    assert client.get('/reset/uidb64/token/').status_code == 200
    body = client.get('/reset/uidb64/token/').content.decode()
    assert 'Enlace no válido' in body


@pytest.mark.django_db
def test_csrf_failure_html_and_json(client, locker):
    strict = Client(enforce_csrf_checks=True)
    response = strict.post('/login/', {'username': 'x', 'password': 'y'})
    assert response.status_code == 403
    assert 'No pudimos validar tu sesión' in response.content.decode()

    response = strict.post(
        f'/api/lockers/{locker.number}/reserve/',
        data='{}',
        content_type='application/json',
    )
    assert response.status_code == 403
    payload = _json(response)
    assert payload['ok'] is False
    assert payload['code'] == 'csrf'
