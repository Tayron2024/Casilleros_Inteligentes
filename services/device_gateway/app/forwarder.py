"""Reenvío de eventos MQTT al dominio de casilleros, con reintentos."""
import logging
import queue
import threading
from dataclasses import dataclass

import httpx

from . import metrics

logger = logging.getLogger(__name__)


@dataclass
class Event:
    number: int | str
    kind: str
    payload: dict


class EventForwarder:
    """Cola acotada + worker que entrega eventos al backend Django."""

    def __init__(
        self,
        url,
        token,
        timeout=3.0,
        max_retries=5,
        max_queue=1000,
    ):
        self.url = url
        self.token = token
        self.max_retries = max_retries
        self._queue = queue.Queue(maxsize=max_queue)
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name='event-forwarder',
        )
        self._client = httpx.Client(timeout=timeout)

    @property
    def depth(self):
        return self._queue.qsize()

    def start(self):
        if not self.token:
            logger.warning(
                'INTERNAL_API_TOKEN vacío: los eventos se descartarán'
            )
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=5)
        self._client.close()

    def submit(self, number, kind, payload):
        if not self.token:
            metrics.events_forwarded_total.labels(
                kind=kind, result='no_token'
            ).inc()
            return
        try:
            self._queue.put_nowait(
                Event(number=number, kind=kind, payload=payload)
            )
        except queue.Full:
            metrics.events_forwarded_total.labels(
                kind=kind, result='queue_full'
            ).inc()
            logger.error(
                'Cola de eventos llena; se descarta %s/%s', number, kind
            )
            return
        metrics.event_queue_depth.set(self.depth)

    def _run(self):
        while not self._stop.is_set():
            try:
                event = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._send(event)
            finally:
                self._queue.task_done()
                metrics.event_queue_depth.set(self.depth)

    def _send(self, event):
        body = {
            'number': event.number,
            'kind': event.kind,
            'payload': event.payload,
        }
        headers = {'X-Internal-Token': self.token}

        for attempt in range(self.max_retries):
            if self._stop.is_set():
                return
            try:
                response = self._client.post(
                    self.url, json=body, headers=headers
                )
                response.raise_for_status()
                metrics.events_forwarded_total.labels(
                    kind=event.kind, result='ok'
                ).inc()
                return
            except Exception as exc:  # noqa: BLE001 - se reintenta y se registra
                wait = min(0.5 * (2 ** attempt), 5.0)
                logger.warning(
                    'No se pudo reenviar %s/%s (intento %s/%s): %s',
                    event.number,
                    event.kind,
                    attempt + 1,
                    self.max_retries,
                    exc,
                )
                if attempt + 1 < self.max_retries and self._stop.wait(wait):
                    return

        metrics.events_forwarded_total.labels(
            kind=event.kind, result='dropped'
        ).inc()
        logger.error(
            'Evento descartado tras %s intentos: %s/%s',
            self.max_retries,
            event.number,
            event.kind,
        )
