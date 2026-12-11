"""Rutas de la API JSON de casilleros."""
from django.urls import path

from . import api

urlpatterns = [
    # Usuario
    path('lockers/', api.locker_list, name='api_lockers'),
    path('lockers/<int:number>/reserve/', api.reserve, name='api_reserve'),
    path('lockers/<int:number>/release/', api.release, name='api_release'),
    path('lockers/<int:number>/open/', api.open_locker, name='api_open'),
    path('lockers/<int:number>/close/', api.close_locker, name='api_close'),
    path('sync/', api.sync, name='api_sync'),
    path('commands/<uuid:request_id>/', api.command_detail, name='api_command'),
    path('me/', api.me, name='api_me'),
    path('activity/', api.activity, name='api_activity'),
    # Administración
    path('admin/lockers/', api.admin_lockers, name='api_admin_lockers'),
    path(
        'admin/lockers/<int:number>/',
        api.admin_locker_detail,
        name='api_admin_locker',
    ),
    path('admin/users/', api.admin_users, name='api_admin_users'),
    path(
        'admin/users/<int:user_id>/',
        api.admin_user_detail,
        name='api_admin_user',
    ),
    path('admin/activity/', api.admin_activity, name='api_admin_activity'),
]
