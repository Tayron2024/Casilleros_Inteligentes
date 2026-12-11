"""Vistas HTML: salud, sala protegida y panel de administración."""
import pytest
from django.test import Client


@pytest.mark.django_db
def test_health(client):
    response = client.get('/health/')
    assert response.status_code == 200
    assert response.json() == {'ok': True, 'db': True}


@pytest.mark.django_db
def test_sala_requires_login(client):
    response = client.get('/sala/')
    assert response.status_code == 302
    assert response['Location'].startswith('/login/')


@pytest.mark.django_db
def test_sala_renders_for_user(user_client):
    response = user_client.get('/sala/')
    assert response.status_code == 200
    body = response.content.decode()
    assert 'id="locker-grid"' in body
    assert 'id="sync-number"' in body
    assert '/static/js/panel.js' in body
    assert 'id="login-form"' not in body


@pytest.mark.django_db
def test_sala_renders_for_staff(staff_client):
    assert staff_client.get('/sala/').status_code == 200


@pytest.mark.django_db
def test_gestion_requires_login(client):
    response = client.get('/gestion/')
    assert response.status_code == 302
    assert response['Location'].startswith('/login/')


@pytest.mark.django_db
def test_gestion_redirects_non_staff(user_client):
    response = user_client.get('/gestion/')
    assert response.status_code == 302
    assert response['Location'] == '/sala/'


@pytest.mark.django_db
def test_gestion_renders_for_staff(staff_client):
    response = staff_client.get('/gestion/')
    assert response.status_code == 200
    body = response.content.decode()
    assert 'id="tab-lockers"' in body
    assert 'id="tab-users"' in body
    assert 'id="tab-activity"' in body
    assert '/static/js/admin.js' in body


@pytest.mark.django_db
def test_authenticated_login_redirects(user, staff_user):
    client = Client()
    client.force_login(user)
    assert client.get('/login/').status_code == 302
    assert client.get('/login/')['Location'] == '/sala/'

    client.force_login(staff_user)
    response = client.get('/login/')
    assert response.status_code == 302
    assert response['Location'] == '/gestion/'
