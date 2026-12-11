"""Selectores de lectura y sus uniones."""
import pytest

from apps.lockers import selectors
from apps.lockers.models import ActivityLog

pytestmark = pytest.mark.django_db


def test_lockers_with_owner_preloads_join(user, make_locker):
    make_locker(1, owner=user)

    lockers = list(selectors.lockers_with_owner())

    assert lockers[0].owner.username == user.username


def test_locker_for_user(user, other_user, make_locker):
    make_locker(1, owner=other_user)

    assert selectors.locker_for_user(user) is None


def test_user_activity_includes_own_locker_events(user, other_user, make_locker):
    locker = make_locker(1, owner=user)
    ActivityLog.objects.create(user=user, action='reserve', locker=locker)
    ActivityLog.objects.create(
        user=other_user, action='device_ack', locker=locker
    )

    entries = list(selectors.user_activity(user))

    assert {entry.action for entry in entries} == {'reserve', 'device_ack'}


def test_admin_activity_filters(make_locker):
    locker = make_locker(1)
    ActivityLog.objects.create(action='reserve', locker=locker)
    ActivityLog.objects.create(action='release', locker=locker)

    entries = list(selectors.admin_activity(locker=1, action='reserve'))

    assert len(entries) == 1
    assert entries[0].action == 'reserve'


def test_users_with_lockers_prefetches(user, make_locker):
    make_locker(1, owner=user)

    users = list(selectors.users_with_lockers())

    assert users[0].lockers.all()[0].number == 1
