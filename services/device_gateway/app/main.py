"""API HTTP del microservicio de dispositivos SmartLock."""
import hmac
import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from .config import Settings
from .forwarder import EventForwarder
from .mqtt_bridge import MqttBridge

logging.basicConfig(
    level=logging.INFO,
    format='[%(levelname)s] %(asctime)s %(name)s: %(message)s',
)
logger = logging.getLogger(__name__)

settings = Settings.from_env()
forwarder = EventForwarder(
    url=settings.django_events_url,
    token=settings.internal_api_token,
    timeout=settings.event_timeout,
    max_retries=settings.event_max_retries,
)
bridge = MqttBridge(settings, forwarder)


@asynccontextmanager
async def lifespan(app):
    forwarder.start()
    bridge.start()
    logger.info('Device Gateway listo en :9101')
    yield
    bridge.stop()
    forwarder.stop()


app = FastAPI(
    title='SmartLock Device Gateway',
    version='1.0.0',
    description='Microservicio de conectividad MQTT para casilleros.',
    lifespan=lifespan,
)


class CommandRequest(BaseModel):
    locker: int = Field(ge=1, description='Número de casillero')
    action: Literal['open', 'close']
    request_id: str = Field(min_length=1)
    wait: bool = False
    timeout: float | None = Field(default=None, gt=0, le=60)


def _authorize(token):
    expected = settings.internal_api_token
    if not expected or not token or not hmac.compare_digest(expected, token):
        raise HTTPException(status_code=403, detail='forbidden')


@app.get('/')
def root():
    return {
        'service': 'smartlock-device-gateway',
        'version': '1.0.0',
        'mqtt_connected': bridge.connected,
    }


@app.get('/health')
def health():
    return {
        'ok': True,
        'mqtt_connected': bridge.connected,
        'event_queue_depth': forwarder.depth,
    }


@app.get('/metrics')
def metrics():
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )


@app.post('/v1/commands')
def publish_command(
    payload: CommandRequest,
    x_internal_token: str | None = Header(default=None),
):
    _authorize(x_internal_token)
    result = bridge.publish_command(
        locker=payload.locker,
        action=payload.action,
        request_id=payload.request_id,
        wait=payload.wait,
        timeout=payload.timeout,
    )
    return {
        'request_id': payload.request_id,
        'published': result['published'],
        'ack': result['ack'],
    }
