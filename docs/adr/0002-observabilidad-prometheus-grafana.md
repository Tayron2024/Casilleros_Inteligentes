# ADR 0002 — Observabilidad con Prometheus y Grafana

- **Estado:** aceptado
- **Fecha:** 2026-12-04
- **Contexto:** TFA SmartLock.

## Contexto

El sistema ya tenía `/health/`, pero no había forma de responder preguntas
operativas: ¿cuántas reservas se hacen?, ¿cuál es la latencia p95?, ¿el
gateway está conectado al broker?, ¿se están perdiendo eventos?

## Decisión

- Instrumentar Django con `django-prometheus` y exponer `/metrics`.
- Añadir métricas de negocio en `apps/lockers/metrics.py`.
- Exponer `/metrics` en el gateway con `prometheus-client`.
- Aprovisionar Prometheus y Grafana en `docker-compose`.
- Versionar el dashboard `SmartLock — Operación` como JSON.

## Consecuencias

- **Positivas:** diagnóstico en minutos, alertas futuras, evidencia para la
  sustentación, comparación antes/después de cambios.
- **Negativas:** `/metrics` debe quedar en red interna; Grafana añade consumo
  de recursos; las métricas de negocio son por proceso (se reinician con el
  contenedor, como es normal en Prometheus).
- **Seguridad:** Prometheus escucha en loopback; Grafana usa credenciales por
  entorno. No se publican métricas a Internet.
