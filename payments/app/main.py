import asyncio
import json
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.broker import connect_broker, publish
from app.config import PAYMENT_RESULTS_QUEUE, PAYMENT_TASKS_QUEUE
from app.db import Session, engine, get_session
from app.models import Account, Base, Inbox, Outbox, Payment
from app.schemas import AccountOut, TopUp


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


async def on_payment_task(message):
    async with message.process(requeue=True):
        body = json.loads(message.body)
        message_id = UUID(body["message_id"])
        order_id = UUID(body["order_id"])
        user_id = str(body["user_id"])
        amount = int(body["amount"])

        async with Session() as session:
            async with session.begin():
                inbox_result = await session.execute(
                    insert(Inbox)
                    .values(message_id=message_id)
                    .on_conflict_do_nothing(index_elements=[Inbox.message_id])
                )
                if inbox_result.rowcount == 0:
                    return

                payment_result = await session.execute(
                    insert(Payment)
                    .values(
                        order_id=order_id,
                        user_id=user_id,
                        amount=amount,
                        status="PROCESSING",
                    )
                    .on_conflict_do_nothing(index_elements=[Payment.order_id])
                )
                if payment_result.rowcount == 0:
                    return

                debit_result = await session.execute(
                    update(Account)
                    .where(Account.user_id == user_id, Account.balance >= amount)
                    .values(balance=Account.balance - amount)
                    .returning(Account.id)
                )
                status = "SUCCESS" if debit_result.scalar_one_or_none() is not None else "FAILED"

                await session.execute(
                    update(Payment)
                    .where(Payment.order_id == order_id)
                    .values(status=status)
                )

                result_message_id = uuid4()
                session.add(
                    Outbox(
                        message_id=result_message_id,
                        topic=PAYMENT_RESULTS_QUEUE,
                        payload={
                            "message_id": str(result_message_id),
                            "order_id": str(order_id),
                            "user_id": user_id,
                            "status": status,
                        },
                    )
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
    await channel.declare_queue(PAYMENT_RESULTS_QUEUE, durable=True)
    tasks_queue = await channel.declare_queue(PAYMENT_TASKS_QUEUE, durable=True)
    await tasks_queue.consume(on_payment_task)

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


@app.post("/accounts", response_model=AccountOut, status_code=201)
async def create_account(
    user_id: str = Depends(get_user_id),
    session=Depends(get_session),
):
    account = Account(user_id=user_id, balance=0)
    session.add(account)

    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Account already exists")

    await session.refresh(account)
    return account


@app.post("/accounts/top-up", response_model=AccountOut)
async def top_up(
    payload: TopUp,
    user_id: str = Depends(get_user_id),
    session=Depends(get_session),
):
    result = await session.execute(
        update(Account)
        .where(Account.user_id == user_id)
        .values(balance=Account.balance + payload.amount)
        .returning(Account.balance)
    )
    balance = result.scalar_one_or_none()

    if balance is None:
        await session.rollback()
        raise HTTPException(status_code=404, detail="Account not found")

    await session.commit()
    return {"user_id": user_id, "balance": balance}


@app.get("/accounts/balance", response_model=AccountOut)
async def get_balance(
    user_id: str = Depends(get_user_id),
    session=Depends(get_session),
):
    account = await session.scalar(
        select(Account).where(Account.user_id == user_id)
    )
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return account