import asyncio
import logging

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.database import SessionLocal

from app.models import (
    Order,
    OrderStatusHistory,
)


logger = logging.getLogger(__name__)


STAGE_SCHEDULE = [
    (
        "PLACED",
        0,
        "Your order has been placed successfully.",
    ),
    (
        "ACCEPTED",
        15,
        "The restaurant has accepted your order.",
    ),
    (
        "PREPARING",
        35,
        "Your food is being prepared.",
    ),
    (
        "OUT_FOR_DELIVERY",
        60,
        "Your food is on the way.",
    ),
    (
        "DELIVERED",
        90,
        "Your order has been delivered.",
    ),
]


ACTIVE_STATUSES = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
)


CANCELLABLE_STATUSES = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
)


def advance_order(
    db,
    order: Order,
    now: datetime | None = None,
):

    if order.status not in ACTIVE_STATUSES:
        return order

    if now is None:
        now = datetime.now(timezone.utc)

    statuses = [
        stage[0]
        for stage in STAGE_SCHEDULE
    ]

    current_index = statuses.index(
        order.status
    )

    for status, seconds, message in (
        STAGE_SCHEDULE[current_index + 1:]
    ):

        due_at = (
            order.created_at
            + timedelta(seconds=seconds)
        )

        if now < due_at:
            break

        order.status = status

        order.status_updated_at = due_at

        db.add(
            OrderStatusHistory(
                order_id=order.id,
                status=status,
                message=message,
                created_at=due_at,
            )
        )

    return order


def advance_orders_once():

    with SessionLocal.begin() as db:

        statement = (
            select(Order)
            .where(
                Order.status.in_(ACTIVE_STATUSES)
            )
            .order_by(Order.created_at)
            .limit(100)
            .with_for_update(skip_locked=True)
        )

        orders = db.scalars(
            statement
        ).all()

        now = datetime.now(timezone.utc)

        for order in orders:
            advance_order(
                db,
                order,
                now,
            )


async def run_order_simulator():

    logger.info(
        "Twiggy order simulator started"
    )

    while True:

        try:

            await asyncio.to_thread(
                advance_orders_once
            )

        except asyncio.CancelledError:

            raise

        except Exception as error:

            logger.warning(
                "Order simulator tick failed: %s",
                type(error).__name__,
            )

        await asyncio.sleep(5)