"""Métricas de negocio expuestas a Prometheus."""
import pytest

from apps.lockers import metrics, services

pytestmark = pytest.mark.django_db


def test_reserve_increments_counter(user, make_locker):
    make_locker(1)
    before = metrics.locker_reservations_total._value.get()

    services.reserve_locker(user, 1)

    assert metrics.locker_reservations_total._value.get() == before + 1


def test_release_increments_counter(user, make_locker):
    make_locker(1, owner=user, claimed=True)
    before = metrics.locker_releases_total._value.get()

    services.release_locker(user, 1)

    assert metrics.locker_releases_total._value.get() == before + 1


def test_send_command_increments_counter(user, make_locker, published):
    make_locker(1, owner=user, claimed=True, online=True)
    before = metrics.device_commands_total.labels(action='open')._value.get()

    services.send_command(user, 1, 'open')

    assert (
        metrics.device_commands_total.labels(action='open')._value.get()
        == before + 1
    )


def test_metrics_endpoint_exposes_business_metrics(client, make_locker):
    make_locker(1, online=True)

    response = client.get('/metrics')

    assert response.status_code == 200
    body = response.content.decode()
    assert 'smartlock_lockers_total' in body
    assert 'smartlock_locker_reservations_total' in body


def test_refresh_locker_gauges(make_locker):
    make_locker(1, online=True)
    make_locker(2)

    metrics.refresh_locker_gauges()

    assert metrics.lockers_total._value.get() == 2
    assert metrics.lockers_online._value.get() == 1
    assert metrics.lockers_occupied._value.get() == 0
