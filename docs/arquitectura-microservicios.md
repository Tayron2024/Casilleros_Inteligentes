# Arquitectura SmartLock — monolito modular + microservicio de dispositivos

## 1. Punto de partida

El proyecto nació como un monolito Django con cuatro apps:

| App | Responsabilidad |
|-----|-----------------|
| `apps.accounts` | Autenticación, registro, roles, recuperación de contraseña. |
| `apps.core` | Home, healthcheck y utilidades JSON. |
| `apps.lockers` | Dominio de casilleros, reservas, PIN, comandos y actividad. |
| `apps.mqtt_bridge` | Publicación MQTT, worker de eventos y simulador. |

El monolito funciona y tiene una suite de tests amplia, pero mezcla dos ritmos
muy distintos:

- **Dominio transaccional** (reservar, liberar, asignar, auditar): necesita
  consistencia fuerte y una sola base de datos.
- **Conectividad IoT** (broker MQTT, acks, heartbeats): necesita reconexión,
  colas, timeouts y escalado independiente.

## 2. Decisión: extracción incremental (strangler)

No se parte el proyecto en cuatro servicios de golpe. Se extrae primero la
pieza con el límite más natural: **la conectividad MQTT**. Django sigue siendo
dueño de usuarios, casilleros, comandos y actividad; el nuevo
`device_gateway` es un microservicio sin base de datos que habla con el broker
y reenvía eventos por HTTP. Un proceso ligero, `command_expirer`, mantiene la
expiración de comandos pendientes sin depender del worker legado.

```mermaid
flowchart LR
    B[Navegador<br/>sala / gestión] -->|HTTPS + JSON| W[Django Web/API]
    W -->|SQL| DB[(PostgreSQL)]
    E[command_expirer] -->|SQL| DB
    W -->|POST /v1/commands| G[Device Gateway<br/>FastAPI]
    G -->|MQTT publish| M[(Mosquitto)]
    M -->|ack / state / status / event| G
    G -->|POST /internal/mqtt/events| W
    P[Prometheus] -->|scrape /metrics| W
    P -->|scrape /metrics| G
    P --> GF[Grafana]
    S[ESP32 / simulador] <-->|MQTT| M
```

### Por qué este límite

- El gateway no necesita las tablas de Django para publicar un comando.
- Los eventos se siguen validando y persistiendo en el dominio de casilleros.
- Si el gateway cae, la web sigue funcionando (los comandos fallan con
  `503 mqtt_unavailable`, no se corrompe la base).
- Se puede escalar o reiniciar el gateway sin tocar gunicorn.
- La migración es reversible: si `DEVICE_GATEWAY_URL` está vacío, Django usa
  paho directamente (modo monolito).

## 3. Contratos

### 3.1 Django → Device Gateway

`POST /v1/commands`

```json
{
  "locker": 3,
  "action": "open",
  "request_id": "8f14e45f-ceea-467f-a3d0-9d1c1a0b6f2e",
  "wait": true,
  "timeout": 8
}
```

Cabecera obligatoria: `X-Internal-Token: <INTERNAL_API_TOKEN>`.

Respuesta:

```json
{
  "request_id": "8f14e45f-ceea-467f-a3d0-9d1c1a0b6f2e",
  "published": true,
  "ack": {"request_id": "8f14e45f-...", "ok": true, "door": "open"}
}
```

Si `wait=false`, `ack` es `null`. Si el broker no está disponible,
`published=false`.

### 3.2 Device Gateway → Django

`POST /internal/mqtt/events/`

```json
{
  "number": 3,
  "kind": "state",
  "payload": {"door": "open", "online": true}
}
```

El endpoint valida el token y llama a `apps.mqtt_bridge.handlers.dispatch`,
que es el mismo código que usaba el worker monolítico. Así la lógica de
negocio no se duplica.

### 3.3 Salud y métricas

| Servicio | Health | Métricas |
|----------|--------|----------|
| Django | `GET /health/` | `GET /metrics` |
| Device Gateway | `GET /health` | `GET /metrics` |

## 4. Flujo de apertura

```mermaid
sequenceDiagram
    autonumber
    actor U as Usuario
    participant W as Django Web/API
    participant DB as PostgreSQL
    participant G as Device Gateway
    participant M as Mosquitto
    participant E as ESP32

    U->>W: POST /api/lockers/3/open/?wait=1
    W->>DB: SELECT ... FOR UPDATE (valida dueño, claimed, online)
    W->>DB: INSERT device_command (pending)
    W->>G: POST /v1/commands {locker, action, request_id, wait}
    G->>M: publish smartlock/3/cmd
    M->>E: comando open
    E->>M: publish smartlock/3/ack
    M->>G: ack
    G-->>W: 200 {published: true, ack}
    G->>W: POST /internal/mqtt/events {kind: ack}
    W->>DB: UPDATE device_command = acked
    W->>DB: UPDATE locker door_state/online/last_seen
    W-->>U: 200 {command, locker}
```

## 5. Fases de migración

| Fase | Estado | Qué se hace |
|------|--------|-------------|
| 0 | Hecha | Monolito Django + worker MQTT. |
| 1 | Esta entrega | Extraer `device_gateway`; Django lo usa por HTTP; `command_expirer` mantiene la expiración; worker queda en perfil `legacy`. |
| 2 | Siguiente | Extraer notificaciones/correo a un worker de eventos. |
| 3 | Futuro | Separar identidad (auth) si se necesita escalar o reutilizar en otra app. |
| 4 | Futuro | API Gateway (Traefik/Nginx) y contratos versionados. |

> Regla: cada extracción debe tener contrato, healthcheck, métricas y una
> prueba de integración. Si no, es solo un módulo con más despliegue.

## 6. Observabilidad con Prometheus + Grafana

### Métricas de Django

| Métrica | Uso |
|---------|-----|
| `smartlock_django_http_requests_total_by_method_total` | Tráfico por método. |
| `smartlock_django_http_requests_latency_seconds_by_view_method_bucket` | Latencia p95 por vista. |
| `smartlock_django_http_responses_total_by_status_total` | Errores 4xx/5xx. |
| `smartlock_locker_reservations_total` | Reservas completadas. |
| `smartlock_locker_releases_total` | Liberaciones. |
| `smartlock_lockers_total` / `_occupied` / `_online` | Inventario y ocupación. |
| `smartlock_device_commands_total` | Comandos creados por acción. |
| `smartlock_device_command_results_total` | Resultado: acked, failed, timeout, published. |
| `smartlock_mqtt_events_total` | Eventos MQTT procesados/ignorados. |
| `smartlock_pin_failures_total` / `_pin_lockouts_total` | Seguridad de PIN. |

### Métricas del gateway

| Métrica | Uso |
|---------|-----|
| `smartlock_gateway_mqtt_connected` | 1 = conectado al broker. |
| `smartlock_gateway_commands_total` | Comandos publicados por resultado. |
| `smartlock_gateway_command_latency_seconds` | Latencia publicación/ack. |
| `smartlock_gateway_events_forwarded_total` | Eventos reenviados (ok, dropped, queue_full). |
| `smartlock_gateway_event_queue_depth` | Backlog de la cola de eventos. |

### Acceso

| Servicio | URL | Credenciales |
|----------|-----|--------------|
| Grafana | <http://localhost:3000> | `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` |
| Prometheus | <http://127.0.0.1:9090> | Solo loopback |

El dashboard **SmartLock — Operación** se aprovisiona automáticamente desde
`docker/grafana/dashboards/smartlock.json`.

## 7. Uniones (JOIN) en la reserva de casilleros

La reserva es el caso de uso con más relaciones. Las consultas de lectura se
centralizan en `apps/lockers/selectors.py` para que las uniones sean
explícitas y no se produzca el problema N+1.

```sql
-- 1) Casillero + dueño (JOIN lockers_locker -> auth_user)
SELECT l.number, l.claimed, l.door_state, l.online, u.username
FROM lockers_locker l
LEFT JOIN auth_user u ON u.id = l.owner_id
ORDER BY l.number;

-- 2) Actividad del usuario y de su casillero
SELECT a.*
FROM lockers_activitylog a
LEFT JOIN lockers_locker l ON l.id = a.locker_id
WHERE a.user_id = :user_id OR l.owner_id = :user_id
ORDER BY a.created_at DESC
LIMIT 50;

-- 3) Comando + casillero + usuario que lo pidió
SELECT c.request_id, c.action, c.status, l.number, u.username
FROM lockers_devicecommand c
JOIN lockers_locker l ON l.id = c.locker_id
LEFT JOIN auth_user u ON u.id = c.requested_by_id
WHERE c.request_id = :request_id;
```

La reserva usa `SELECT ... FOR UPDATE` sobre el casillero y una restricción
única parcial (`unique_locker_per_owner`) para evitar dos reservas simultáneas
del mismo usuario. Los detalles visuales están en
[`docs/diagramas/casos-uso-reserva.md`](diagramas/casos-uso-reserva.md).

## 8. Operación

```bash
# Stack completo (web, db, mqtt, device_gateway, command_expirer,
# prometheus, grafana)
docker compose up --build -d

# Simulador de ESP32
docker compose --profile sim up -d simulator

# Modo monolito legado (worker MQTT dentro de Django)
docker compose --profile legacy up -d mqtt_worker

# Ver estado y logs
docker compose ps
docker compose logs -f device_gateway command_expirer prometheus grafana
```

### Variables nuevas

| Variable | Descripción |
|----------|-------------|
| `INTERNAL_API_TOKEN` | Token compartido Django ↔ gateway. |
| `DEVICE_GATEWAY_URL` | URL del gateway. Vacío = paho directo. |
| `METRICS_ENABLED` | Activa `/metrics`. |
| `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` | Credenciales de Grafana. |

## 9. Riesgos y siguientes pasos

- **Token interno**: hoy es estático. En producción conviene rotarlo y
  restringir `/internal/*` y `/metrics` a la red interna.
- **Entrega de eventos**: la cola del gateway es en memoria. Si el proceso
  muere, se pierden eventos pendientes; para garantía total se necesita un
  broker de mensajes (Redis Streams, RabbitMQ o Kafka).
- **Idempotencia**: un `ack` repetido vuelve a actualizar el comando; es
  aceptable porque la operación es idempotente, pero conviene registrar
  `event_id` si se añade reintento persistente.
- **Identidad**: sigue dentro de Django. Es el siguiente candidato natural
  cuando haya más de una aplicación consumidora.
