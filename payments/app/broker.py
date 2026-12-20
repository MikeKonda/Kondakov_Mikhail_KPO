import asyncio
import json

import aio_pika

from app.config import RABBIT_URL


async def connect_broker():
    while True:
        try:
            connection = await aio_pika.connect_robust(RABBIT_URL)
            channel = await connection.channel()
            await channel.set_qos(prefetch_count=1)
            return connection, channel
        except Exception:
            await asyncio.sleep(2)


async def publish(channel, routing_key: str, payload: dict):
    await channel.default_exchange.publish(
        aio_pika.Message(
            body=json.dumps(payload).encode(),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        ),
        routing_key=routing_key,
    )