from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import User
from app.utils.dependencies import get_current_user

from app.schemas.orders import (
    PreviewOrderResponse,
    PlaceOrderInput,
    PlaceOrderResponse,
    OrderResponse,
    OrderListResponse,
    PreferenceMemoryResponse,
)

from app.services.orders import (
    preview_order,
    place_order,
    track_order,
    cancel_order,
    list_orders,
    get_preference_memory,
)


router = APIRouter(
    prefix="/api/orders",
    tags=["Orders"],
)


# 1. Preview order and generate confirmation ID
@router.post(
    "/preview",
    response_model=PreviewOrderResponse,
)
def preview_order_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return preview_order(
        db=db,
        user_id=current_user.id,
    )


# 2. Place order using a valid confirmation ID
@router.post(
    "/place",
    response_model=PlaceOrderResponse,
)
def place_order_endpoint(
    payload: PlaceOrderInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return place_order(
        db=db,
        user_id=current_user.id,
        confirmation_id=payload.confirmation_id,
    )


# 3. Preference memory from previous orders
@router.get(
    "/preferences",
    response_model=PreferenceMemoryResponse,
)
def preferences_endpoint(
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_preference_memory(
        db=db,
        user_id=current_user.id,
        limit=limit,
    )


# 4. Retrieve user's order history
@router.get(
    "",
    response_model=OrderListResponse,
)
def list_orders_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_orders(
        db=db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )


# 5. Track an existing order
@router.get(
    "/{order_id}",
    response_model=OrderResponse,
)
def track_order_endpoint(
    order_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return track_order(
        db=db,
        user_id=current_user.id,
        order_id=order_id,
    )


# 6. Cancel an existing order
@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
)
def cancel_order_endpoint(
    order_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return cancel_order(
        db=db,
        user_id=current_user.id,
        order_id=order_id,
    )