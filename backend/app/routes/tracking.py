import asyncio
import json
import time

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Request,
)

from fastapi.responses import StreamingResponse

from starlette.concurrency import run_in_threadpool

from app.database import SessionLocal
from app.models.entities import User
from app.utils.dependencies import get_current_user
from app.services.orders import track_order


router = APIRouter(
    prefix="/api/orders",
    tags=["Live Tracking"],
)


TERMINAL_STATUSES = {
    "DELIVERED",
    "CANCELLED",
}


def read_order(user_id, order_id):

    with SessionLocal() as db:

        order = track_order(
            db,
            user_id,
            order_id,
        )

        return order.model_dump(
            mode="json"
        )


def encode_event(event, data):

    return (
        f"event: {event}\n"
        f"data: {json.dumps({'type': event, **data})}\n\n"
    )


@router.get("/{order_id}/stream")
async def live_order_tracking(
    order_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
):

    user_id = current_user.id

    # Validate ownership before starting the stream.

    first_order = await run_in_threadpool(
        read_order,
        user_id,
        order_id,
    )

    async def generate_events():

        order = first_order

        previous_status = None

        deadline = time.monotonic() + 180

        while time.monotonic() < deadline:

            if await request.is_disconnected():

                break

            if order["status"] != previous_status:

                previous_status = order["status"]

                yield encode_event(
                    "order_status",
                    {"order": order},
                )

            if order["status"] in TERMINAL_STATUSES:

                break

            await asyncio.sleep(3)

            try:

                order = await run_in_threadpool(
                    read_order,
                    user_id,
                    order_id,
                )

            except Exception:

                yield encode_event(
                    "error",
                    {
                        "message": (
                            "Unable to refresh order status"
                        )
                    },
                )

                break

            yield ": heartbeat\n\n"

        yield encode_event(
            "done",
            {"order_id": str(order_id)},
        )

    return StreamingResponse(
        generate_events(),

        media_type="text/event-stream",

        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )