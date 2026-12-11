# Casos de uso y uniones — Reserva de casilleros

## 1. Actores

| Actor | Tipo | Objetivo |
|-------|------|----------|
| Usuario | Persona | Reservar, sincronizar, abrir, cerrar y liberar su casillero. |
| Administrador | Persona | Asignar casilleros, regenerar PIN, gestionar usuarios y auditar. |
| Dispositivo ESP32 | Sistema | Ejecutar `open/close`, reportar `ack`, estado y heartbeat. |
| Device Gateway | Sistema | Publicar comandos MQTT y reenviar eventos al dominio. |
| Prometheus / Grafana | Sistema | Observar salud, latencia y reglas de negocio. |

> Convención: **todos los casos de uso se nombran con un verbo en infinitivo**
> (`Reservar casillero`, `Validar disponibilidad`, `Generar PIN`). Así el
> diagrama expresa acciones, no sustantivos.

## 2. Diagrama general de casos de uso

```mermaid
flowchart LR
    U([Usuario])
    A([Administrador])
    D([Dispositivo ESP32])
    G([Device Gateway])
    O([Prometheus / Grafana])

    subgraph SL["SmartLock"]
        UC1(["Registrarse"])
        UC2(["Iniciar sesión"])
        UC3(["Reservar casillero"])
        UC4(["Sincronizar casillero con PIN"])
        UC5(["Abrir casillero"])
        UC6(["Cerrar casillero"])
        UC7(["Liberar casillero"])
        UC8(["Consultar actividad"])
        UC9(["Asignar casillero"])
        UC10(["Regenerar PIN"])
        UC11(["Gestionar usuarios"])
        UC12(["Auditar actividad"])
        UC13(["Publicar comando MQTT"])
        UC14(["Reportar estado del casillero"])
        UC15(["Observar métricas"])
        UC16(["Validar PIN"])
        UC17(["Bloquear PIN por intentos"])
    end

    U --> UC1
    U --> UC2
    U --> UC3
    U --> UC4
    U --> UC5
    U --> UC6
    U --> UC7
    U --> UC8

    A --> UC9
    A --> UC10
    A --> UC11
    A --> UC12

    D --> UC14
    G --> UC13
    O --> UC15

    UC5 -.->|include| UC13
    UC6 -.->|include| UC13
    UC4 -.->|include| UC16
    UC9 -.->|include| UC10
    UC17 -.->|extend| UC16
```

## 3. Detalle: reservar casillero (verbos + include/extend)

```mermaid
flowchart TD
    U([Usuario])

    subgraph RES["Caso de uso: Reservar casillero"]
        R(["Reservar casillero"])
        V(["Validar disponibilidad"])
        P(["Generar PIN"])
        C(["Cifrar PIN con Fernet"])
        L(["Registrar actividad"])
        X(["Notificar casillero ocupado"]):::extend
    end

    U --> R
    R -.->|include| V
    R -.->|include| P
    P -.->|include| C
    R -.->|include| L

    X -.->|extend: ya está ocupado| V

    classDef extend fill:#fff3cd,stroke:#b8860b,stroke-dasharray: 4 3;
```

> El bloqueo por intentos fallidos pertenece a `Sincronizar casillero con PIN`;
> en el diagrama general aparece como extensión de `Validar PIN`.

### Reglas de negocio asociadas

| Regla | Implementación |
|-------|----------------|
| Un casillero solo puede tener un dueño. | `Locker.owner` + `select_for_update()` en `reserve_locker`. |
| Un usuario solo puede tener un casillero. | `UniqueConstraint(owner)` con `condition=owner IS NOT NULL`. |
| El PIN se guarda cifrado. | `apps/lockers/crypto.py` con Fernet. |
| El PIN nunca se devuelve a terceros. | `serialize_locker` solo expone `claimed` al dueño. |
| La reserva deja auditoría. | `ActivityLog(action='reserve')`. |

## 4. Secuencia: reservar casillero

```mermaid
sequenceDiagram
    autonumber
    actor U as Usuario
    participant API as API Django
    participant S as services.reserve_locker
    participant DB as PostgreSQL

    U->>API: POST /api/lockers/3/reserve/
    API->>S: reserve_locker(user, 3)
    S->>DB: BEGIN
    S->>DB: SELECT * FROM lockers_locker WHERE number=3 FOR UPDATE
    DB-->>S: locker (owner_id = null)
    S->>DB: SELECT 1 FROM lockers_locker WHERE owner_id=:user
    DB-->>S: sin filas
    S->>S: generate_code(4) + encrypt_code()
    S->>DB: UPDATE locker SET owner, claimed, code_enc
    S->>DB: INSERT activity_log (action='reserve')
    S->>DB: COMMIT
    S-->>API: (locker, code)
    API-->>U: 200 {ok, locker, code}
```

## 5. Modelo entidad-relación (uniones)

```mermaid
erDiagram
    AUTH_USER ||--o| LOCKERS_LOCKER : "posee (owner)"
    AUTH_USER ||--o{ LOCKERS_DEVICECOMMAND : "solicita (requested_by)"
    AUTH_USER ||--o{ LOCKERS_ACTIVITYLOG : "genera (user)"
    LOCKERS_LOCKER ||--o{ LOCKERS_DEVICECOMMAND : "recibe"
    LOCKERS_LOCKER ||--o{ LOCKERS_ACTIVITYLOG : "registra"

    AUTH_USER {
        int id PK
        string username
        string email
        bool is_staff
    }

    LOCKERS_LOCKER {
        int id PK
        int number UK
        int owner_id FK
        text code_enc
        bool claimed
        string door_state
        bool online
        datetime last_seen
        int pin_fail_count
        datetime pin_locked_until
    }

    LOCKERS_DEVICECOMMAND {
        int id PK
        int locker_id FK
        string action
        uuid request_id UK
        string status
        int requested_by_id FK
        datetime created_at
        datetime acked_at
    }

    LOCKERS_ACTIVITYLOG {
        int id PK
        int user_id FK
        string role
        string action
        int locker_id FK
        json detail
        datetime created_at
    }
```

### Cardinalidades

- `AUTH_USER 1 — 0..1 LOCKERS_LOCKER`: un usuario tiene como máximo un
  casillero (restricción única parcial).
- `LOCKERS_LOCKER 1 — N LOCKERS_DEVICECOMMAND`: cada apertura/cierre genera un
  comando.
- `LOCKERS_LOCKER 1 — N LOCKERS_ACTIVITYLOG`: toda operación queda auditada.
- `AUTH_USER 1 — N LOCKERS_ACTIVITYLOG`: la actividad puede ser del usuario o
  del dispositivo.

## 6. Uniones usadas por la API

Las consultas viven en `apps/lockers/selectors.py`:

| Selector | Unión | Uso |
|----------|-------|-----|
| `lockers_with_owner()` | `LOCKERS_LOCKER LEFT JOIN AUTH_USER` | Sala y panel admin. |
| `locker_for_user(user)` | `LOCKERS_LOCKER LEFT JOIN AUTH_USER WHERE owner_id` | `/api/me/`. |
| `user_activity(user)` | `ACTIVITYLOG LEFT JOIN LOCKER WHERE user OR locker.owner` | `/api/activity/`. |
| `admin_activity(...)` | `ACTIVITYLOG JOIN AUTH_USER JOIN LOCKER` | `/api/admin/activity/`. |
| `users_with_lockers()` | `AUTH_USER + prefetch LOCKERS` | `/api/admin/users/`. |

### Equivalencia SQL de la reserva

```sql
BEGIN;

SELECT id, number, owner_id, claimed
FROM lockers_locker
WHERE number = 3
FOR UPDATE;

SELECT 1
FROM lockers_locker
WHERE owner_id = :user_id
LIMIT 1;

UPDATE lockers_locker
SET owner_id = :user_id,
    claimed = TRUE,
    code_enc = :ciphertext,
    pin_fail_count = 0,
    pin_locked_until = NULL
WHERE id = :locker_id;

INSERT INTO lockers_activitylog (user_id, role, action, locker_id, detail, created_at)
VALUES (:user_id, 'user', 'reserve', :locker_id, '{"number": 3}', NOW());

COMMIT;
```

## 7. Trazabilidad con el código

| Elemento del diagrama | Archivo |
|-----------------------|---------|
| `Reservar casillero` | `apps/lockers/services.py::reserve_locker` |
| `Validar disponibilidad` | `apps/lockers/services.py::_get_locker_for_update` |
| `Generar PIN` | `apps/lockers/crypto.py::generate_code` |
| `Cifrar PIN con Fernet` | `apps/lockers/crypto.py::encrypt_code` |
| `Validar PIN` | `apps/lockers/crypto.py::verify_code` |
| `Registrar actividad` | `apps/lockers/models.py::ActivityLog` |
| `Abrir/Cerrar casillero` | `apps/lockers/services.py::send_command` |
| `Publicar comando MQTT` | `services/device_gateway/app/mqtt_bridge.py` |
| `Reportar estado` | `apps/mqtt_bridge/handlers.py` + gateway |
| `Observar métricas` | `apps/lockers/metrics.py` + `docker/grafana` |
