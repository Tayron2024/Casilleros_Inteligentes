# SmartLock — Instalación y ejecución

Sistema de casilleros inteligentes con **Django 5.2**, **PostgreSQL 16** y **MQTT (Mosquitto)**.  
El navegador **nunca** habla con el broker MQTT: el backend valida permisos, publica el comando y escucha la confirmación del dispositivo.

---

## 1. Requisitos

- Docker y Docker Compose
- Python 3.12 (solo si quieres correr sin Docker)

---

## 2. Instalación

```bash
git clone <TU_REPOSITORIO>
cd Modulo_Login

# Copia las variables de entorno y edítalas
cp .env.example .env
```

Edita `.env` y cambia al menos:
- `SECRET_KEY` — clave secreta de Django (larga y aleatoria).
- `MQTT_PASSWORD` y `MQTT_DEVICE_PASSWORD` — credenciales del broker Mosquitto.
- `LOCKER_CODE_KEY` — clave Fernet para cifrar los PIN. Genera una con:

  ```bash
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```

---

## 3. Ejecución con Docker (recomendado)

```bash
docker compose up --build -d
```

Servicios que se levantan:

| Servicio | Puerto host | Qué hace |
|----------|-------------|----------|
| `web` (Django) | `localhost:8000` | Aplicación principal |
| `db` (PostgreSQL) | `127.0.0.1:5433` | Base de datos |
| `mqtt` (Mosquitto) | `127.0.0.1:1884` | Broker MQTT con auth + ACL |
| `device_gateway` | interno `9101` | Microservicio MQTT (FastAPI) |
| `command_expirer` | — | Expira comandos sin confirmación |
| `prometheus` | `127.0.0.1:9090` | Métricas |
| `grafana` | `localhost:3000` | Dashboards |

Crea un superusuario para el panel de administración:

```bash
docker compose exec web python manage.py createsuperuser
```

Accede a:

- App: <http://localhost:8000/>
- Login: <http://localhost:8000/login/>
- Sala de casilleros (usuario): <http://localhost:8000/sala/>
- Gestión (solo staff): <http://localhost:8000/gestion/>
- Admin Django: <http://localhost:8000/admin/>

---

## 4. Login y autenticación

Las rutas viven en `apps/accounts/`. Devuelven **JSON para el frontend** con **fallback de formulario HTML**.

| Ruta | Método | Descripción |
|------|--------|-------------|
| `/login/` | GET/POST | Acceso |
| `/register/` | GET/POST | Registro con correo único |
| `/password-reset/` | GET/POST | Recuperación de contraseña |
| `/logout/` | POST | Cierre de sesión |

**Flujo de login:**
1. Envía credenciales a `POST /login/` (con header `X-CSRFToken` si usas fetch/AJAX).
2. Si son válidas, devuelve JSON: `{"ok": true, "redirect": "/sala/", "user": {"username": "...", "is_staff": false}}` o redirección HTML.
3. Redirección por rol: `staff` → `/gestion/`, usuario común → `/sala/`.
4. Tras 3 fallos por usuario+IP se activa **django-axes** (bloqueo de 10 s).

**API JSON protegida (requiere sesión y CSRF):**

| Método | Ruta | Descripción |
|--------|------|-------------|
| GET | `/api/lockers/` | Lista casilleros con estado visible |
| POST | `/api/lockers/<n>/reserve/` | Reserva casillero libre → devuelve PIN |
| POST | `/api/lockers/<n>/release/` | Libera tu casillero |
| POST | `/api/lockers/<n>/open/` | Abre tu casillero (comando MQTT) |
| POST | `/api/lockers/<n>/close/` | Cierra tu casillero |
| GET | `/api/commands/<uuid>/` | Estado del comando (`pending/acked/...`) |
| GET | `/api/me/` | Tu usuario y casillero |

`open`/`close` aceptan `?wait=1` para esperar el ack (máx. 8 s).

---

## 5. MQTT (abrir y cerrar casilleros)

El **navegador nunca se conecta al broker**. Django es el único dueño de la BD.

### Topics (QoS 1)

| Topic | Dirección | Contenido |
|-------|-----------|-----------|
| `smartlock/<n>/cmd` | Django → dispositivo | `{"action": "open\|close", "request_id": "<uuid>"}` |
| `smartlock/<n>/ack` | dispositivo → Django | `{"request_id": "...", "ok": true, "door": "open"}` |
| `smartlock/<n>/state` | dispositivo → Django | `{"door": "open\|closed", "online": true}` (retained) |
| `smartlock/<n>/status` | dispositivo → Django | Heartbeat `{"online": true, "door": "..."}` |
| `smartlock/<n>/event` | dispositivo → Django | Evento físico `{"event": "opened", "by": "..."}` |

`<n>` es el número de casillero (1..8). Prefijo configurable con `MQTT_TOPIC_PREFIX`.

### ACL del broker

| Usuario | Permisos |
|---------|----------|
| `django` | `readwrite smartlock/#` |
| `device-1..N` | `readwrite smartlock/<n>/#` (solo el suyo) |

### Flujo de apertura

1. Usuario pulsa **Abrir** → `POST /api/lockers/<n>/open/`.
2. Backend valida dueño + estado, crea `DeviceCommand` y llama al gateway.
3. El **gateway** (`device_gateway`) publica en `smartlock/<n>/cmd` y espera el `ack`.
4. El dispositivo responde `ack` (y `state`/`event`).
5. El gateway reenvía a `POST /internal/mqtt/events/` y Django actualiza comando + casillero.
6. Si no llega `ack` en 8 s, `command_expirer` marca el comando como `timeout`.

### Probar sin hardware (simulador)

```bash
docker compose --profile sim up -d simulator
```

El simulador responde a `cmd` con `ack`+`state`+`event`, auto-cierra a los 4 s y publica heartbeat cada 20 s.

---

## 6. Comandos útiles (Makefile)

```bash
make up        # Levantar todo
make down      # Parar todo
make logs      # Ver logs en vivo
make ps        # Estado de servicios
make restart   # Reiniciar servicios
make test      # Ejecutar pruebas pytest
make sim       # Levantar con simulador de dispositivos
make shell     # Shell de Django dentro del contenedor web
make grafana   # Levantar Prometheus + Grafana
make gateway   # Logs del microservicio MQTT
```

Logs de un servicio concreto:

```bash
docker compose logs -f web
docker compose logs -f device_gateway
docker compose logs -f mqtt
```

---

## 7. Ejecución sin Docker (opcional)

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export DJANGO_SETTINGS_MODULE=config.settings.dev
python manage.py migrate && python manage.py seed_lockers
python manage.py runserver
```

Luego abre <http://localhost:8000/>.  
Nota: sin Docker necesitas un broker Mosquitto corriendo en `MQTT_HOST:MQTT_PORT` y configurar `.env` en modo monolito (`DEVICE_GATEWAY_URL` vacío).

---

## 8. Variables de entorno clave (`.env`)

| Variable | Para qué sirve |
|----------|----------------|
| `SECRET_KEY` | Clave secreta de Django |
| `DEBUG` | `True` desarrollo / `False` producción |
| `DATABASE_URL` | Conexión a PostgreSQL |
| `MQTT_HOST` / `MQTT_PORT` | Broker Mosquitto |
| `MQTT_USER` / `MQTT_PASSWORD` | Credenciales de Django en el broker |
| `MQTT_DEVICE_PASSWORD` | Contraseña de `device-1..N` |
| `MQTT_DEVICE_COUNT` | Cantidad de casilleros (por defecto `8`) |
| `MQTT_COMMAND_TIMEOUT` | Tiempo de espera del ack (por defecto `8`) |
| `LOCKER_CODE_KEY` | Clave Fernet para cifrar PIN |
| `INTERNAL_API_TOKEN` | Token Django ↔ `device_gateway` |
| `DEVICE_GATEWAY_URL` | URL del gateway; vacío = modo monolito paho directo |
