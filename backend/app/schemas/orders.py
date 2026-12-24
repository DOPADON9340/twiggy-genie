from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.commerce import (
    CartResponse,
    DishResponse,
)


OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]


# ========================================================
# ORDER PREVIEW
# ========================================================

class PreviewOrderResponse(BaseModel):

    confirmation_id: UUID

    confirmation_stage: Literal[
        "INITIAL",
        "FINAL",
    ]

    expires_at: datetime

    delivery_address: str
    city: str

    cart: CartResponse

    requires_extra_confirmation: bool

    message: str


class PlaceOrderInput(BaseModel):

    model_config = ConfigDict(extra="forbid")

    confirmation_id: UUID


# ========================================================
# ORDER ITEMS
# ========================================================

class OrderItemResponse(BaseModel):

    dish_id: str
    restaurant_id: str

    dish_name: str
    restaurant_name: str

    quantity: int
    unit_price: int
    line_total: int

    veg_type: str
    jain_friendly: bool
    allergens: list[str]


# ========================================================
# ORDER STATUS HISTORY
# ========================================================

class OrderStatusEvent(BaseModel):

    model_config = ConfigDict(
        from_attributes=True
    )

    status: OrderStatus
    message: str
    created_at: datetime


# ========================================================
# ORDER RESPONSE
# ========================================================

class OrderResponse(BaseModel):

    order_id: UUID

    status: OrderStatus

    subtotal: int
    delivery_fee: int
    total: int

    delivery_address: str
    city: str

    estimated_eta_minutes: int

    created_at: datetime
    status_updated_at: datetime

    cancelled_at: datetime | None

    can_cancel: bool

    items: list[OrderItemResponse]

    status_history: list[OrderStatusEvent]


# ========================================================
# PLACE ORDER RESPONSE
# ========================================================

class PlaceOrderResponse(BaseModel):

    result: Literal[
        "placed",
        "additional_confirmation_required",
    ]

    message: str

    order_id: UUID | None = None

    order: OrderResponse | None = None

    confirmation_id: UUID | None = None

    preview: PreviewOrderResponse | None = None


class OrderListResponse(BaseModel):

    count: int

    orders: list[OrderResponse]


# ========================================================
# PREFERENCE MEMORY
# ========================================================

class PreferenceItem(BaseModel):

    dish: DishResponse

    restaurant_name: str

    orders_count: int

    total_quantity: int

    last_ordered_at: datetime


class PreferenceMemoryResponse(BaseModel):

    preferences: list[PreferenceItem]