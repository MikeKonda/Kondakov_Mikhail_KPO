import asyncio
import json
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import select, text, update

from app.broker import connect_broker, publish
from app.config import PAYMENT_RESULTS_QUEUE, PAYMENT_TASKS_QUEUE
from app.db import Session, engine, get_session
from app.models import Base, Order, Outbox
from app.schemas import OrderCreate, OrderOut


def get_user_id(x_user_id: str = Header(..., alias="X-User-Id")) -> str:
    return x_user_id


async def wait_for_db():
    while True:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return
        except Exception:
            await asyncio.sleep(2)


async def on_payment_result(message):
    async with message.process(requeue=True):
        body = json.loads(message.body)
        order_id = UUID(body["order_id"])
        status = "FINISHED" if body["status"] == "SUCCESS" else "CANCELLED"

        async with Session() as session:
            async with session.begin():
                await session.execute(
                    update(Order)
                    .where(Order.id == order_id, Order.status == "NEW")
                    .values(status=status)
                )


async def outbox_publisher(channel):
    while True:
        try:
            async with Session() as session:
                async with session.begin():
                    rows = (
                        await session.execute(
                            select(Outbox)
                            .where(Outbox.published.is_(False))
                            .order_by(Outbox.created_at)
                            .limit(100)
                            .with_for_update(skip_locked=True)
                        )
                    ).scalars().all()

                    for row in rows:
                        await publish(channel, row.topic, row.payload)
                        row.published = True
        except Exception:
            await asyncio.sleep(1)

        await asyncio.sleep(0.5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await wait_for_db()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    connection, channel = await connect_broker()
    await channel.declare_queue(PAYMENT_TASKS_QUEUE, durable=True)
    results_queue = await channel.declare_queue(PAYMENT_RESULTS_QUEUE, durable=True)
    await results_queue.consume(on_payment_result)

    task = asyncio.create_task(outbox_publisher(channel))

    yield

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    await connection.close()
    await engine.dispose()


app = FastAPI(lifespan=lifespan)


@app.post("/orders", response_model=OrderOut, status_code=201)
async def create_order(
    payload: OrderCreate,
    user_id: str = Depends(get_user_id),
    session=Depends(get_session),
):
    async with session.begin():
        order = Order(
            user_id=user_id,
            amount=payload.amount,
            description=payload.description,
        )
        session.add(order)
        await session.flush()

        message_id = uuid4()
        session.add(
            Outbox(
                message_id=message_id,
                topic=PAYMENT_TASKS_QUEUE,
                payload={
                    "message_id": str(message_id),
                    "order_id": str(order.id),
                    "user_id": user_id,
                    "amount": payload.amount,
                },
            )
        )

    await session.refresh(order)
    return order


@app.get("/orders", response_model=list[OrderOut])
async def list_orders(
    user_id: str = Depends(get_user_id),
    session=Depends(get_session),
):
    result = await session.scalars(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
    )
    return result.all()


@app.get("/orders/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: UUID,
    user_id: str = Depends(get_user_id),
    session=Depends(get_session),
):
    order = await session.get(Order, order_id)
    if order is None or order.user_id != user_id:
        raise HTTPException(status_code=404, detail="Order not found")
    return order