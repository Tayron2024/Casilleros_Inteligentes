# ADR 0001 — Extraer la conectividad MQTT a un microservicio

- **Estado:** aceptado
- **Fecha:** 2026-12-04
- **Contexto:** TFA SmartLock, monolito Django con worker MQTT.

## Contexto

El monolito Django publica comandos y mantiene un worker que escribe
directamente en PostgreSQL. La lógica de casilleros y la conectividad IoT
tienen requisitos distintos:

- El dominio necesita transacciones y una única fuente de verdad.
- La conectividad necesita reconexión, colas, timeouts y reinicios
  independientes.

## Decisión

Extraer la conectividad a `services/device_gateway` (FastAPI + paho):

- Django llama `POST /v1/commands` para publicar `open/close`.
- El gateway se suscribe a `ack/state/status/event` y reenvía cada mensaje a
  `POST /internal/mqtt/events/`.
- Django sigue siendo dueño de `Locker`, `DeviceCommand` y `ActivityLog`.
- Si `DEVICE_GATEWAY_URL` está vacío, Django usa paho directamente (modo
  monolito reversible).

## Alternativas consideradas

1. **Partir todo en 4 servicios ahora.** Descartado: alto riesgo, sin necesidad
   inmediata y con más superficie de fallo para un TFA.
2. **Dejar todo en el monolito.** Descartado: el worker compite por recursos y
   no se puede escalar/reiniciar sin afectar la web.
3. **Gateway con su propia base de datos.** Descartado por ahora: duplicaría el
   estado de comandos y exigiría sincronización bidireccional.

## Consecuencias

- **Positivas:** límite claro, despliegue independiente, métricas propias,
  menor acoplamiento, migración reversible.
- **Negativas:** un salto de red más; la cola de eventos es en memoria; hay que
  proteger el token interno.
- **Siguiente paso:** si se necesita garantía de entrega, mover la cola a
  Redis Streams o RabbitMQ.
