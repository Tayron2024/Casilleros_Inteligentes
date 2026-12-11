# SmartLock Device Gateway

Microservicio de conectividad MQTT. No tiene base de datos: publica comandos
en el broker y reenvía los eventos al backend Django.

## Responsabilidades

- Mantener una sesión MQTT persistente con Mosquitto.
- Publicar `smartlock/<n>/cmd` y, si se pide, esperar el `ack`.
- Suscribirse a `smartlock/+/ack|state|status|event`.
- Reenviar cada evento a `POST /internal/mqtt/events/` con reintentos.

## Endpoints

| Método | Ruta | Descripción |
|--------|------|-------------|
| `GET` | `/` | Identidad y estado del gateway. |
| `GET` | `/health` | `{ok, mqtt_connected, event_queue_depth}`. |
| `GET` | `/metrics` | Métricas Prometheus. |
| `POST` | `/v1/commands` | Publica un comando `open/close`. |

Todas las rutas de comando exigen `X-Internal-Token`.

## Variables

| Variable | Default | Descripción |
|----------|---------|-------------|
| `MQTT_HOST` | `localhost` | Host del broker. |
| `MQTT_PORT` | `1883` | Puerto del broker. |
| `MQTT_USER` / `MQTT_PASSWORD` | `django` / vacío | Credenciales MQTT. |
| `MQTT_TOPIC_PREFIX` | `smartlock` | Prefijo de topics. |
| `MQTT_COMMAND_TIMEOUT` | `8` | Segundos de espera del ack. |
| `INTERNAL_API_TOKEN` | vacío | Token compartido con Django. |
| `DJANGO_EVENTS_URL` | `http://web:8000/internal/mqtt/events/` | Webhook de eventos. |
| `EVENT_FORWARD_TIMEOUT` | `3` | Timeout HTTP por intento. |
| `EVENT_FORWARD_RETRIES` | `5` | Reintentos antes de descartar. |

## Desarrollo local

```bash
cd services/device_gateway
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export MQTT_HOST=localhost MQTT_PORT=1884 \
       INTERNAL_API_TOKEN=change-me-internal \
       DJANGO_EVENTS_URL=http://localhost:8000/internal/mqtt/events/
uvicorn app.main:app --reload --port 9101
```

## Prueba rápida

```bash
curl -s http://localhost:9101/health
curl -s -X POST http://localhost:9101/v1/commands \
  -H 'Content-Type: application/json' \
  -H 'X-Internal-Token: change-me-internal' \
  -d '{"locker":1,"action":"open","request_id":"00000000-0000-0000-0000-000000000001","wait":false}'
```
