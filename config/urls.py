"""URLs raíz de SmartLock."""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from apps.mqtt_bridge import internal_api

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('apps.core.urls')),
    path('', include('apps.accounts.urls')),
    path('', include('apps.lockers.urls')),
    path('api/', include('apps.lockers.urls_api')),
    path(
        'internal/mqtt/events/',
        internal_api.mqtt_events,
        name='internal_mqtt_events',
    ),
]

if settings.METRICS_ENABLED:
    # Expone /metrics para Prometheus. En producción debe quedar en la red
    # interna (Prometheus -> web:8000) y no publicarse a Internet.
    urlpatterns.insert(0, path('', include('django_prometheus.urls')))
