import hashlib
import hmac
import json

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update, func

from app.config import settings

from app.models import (
    Confirmation,
    Order,
    OrderItem,
    OrderStatusHistory,
    Dish,
    Restaurant,
)

from app.schemas.orders import (
    PreviewOrderResponse,
    PlaceOrderResponse,
    OrderResponse,
    OrderItemResponse,
    OrderStatusEvent,
    OrderListResponse,
    PreferenceItem,
    PreferenceMemoryResponse,
)

from app.services.commerce import (
    CommerceError,
    load_context,
    get_cart_items,
    get_cart_constraints,
    quantities_from_items,
    build_cart_response,
    dish_response,
)

from app.guardrails.policy import (
    effective_policy,
    dish_violations,
)

from app.simulator.order_simulator import (
    advance_order,
    CANCELLABLE_STATUSES,
)


def utc_now():
    return datetime.now(timezone.utc)


# ========================================================
# CART SNAPSHOT AND FINGERPRINT
# ========================================================

def create_snapshot(
    profile,
    cart_response,
):

    return {
        "user_id": str(profile.user_id),

        "delivery_address": profile.address,

        "city": profile.city,

        "lat": profile.lat,

        "lng": profile.lng,

        "cart": cart_response.model_dump(
            mode="json"
        ),
    }


def calculate_fingerprint(snapshot):

    serialized = json.dumps(
        snapshot,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


# ========================================================
# CHECKOUT CART VALIDATION
# ========================================================

def validate_checkout_cart(
    db,
    profile,
    cart,
    items,
):

    quantities = quantities_from_items(items)

    # Lock relevant catalogue rows against changes
    # while validating and placing the order.

    if quantities:

        statement = (
            select(Dish.id, Restaurant.id)
            .join(
                Restaurant,
                Dish.restaurant_id == Restaurant.id,
            )
            .where(
                Dish.id.in_(list(quantities))
            )
            .order_by(Dish.id)
            .with_for_update(read=True)
        )

        db.execute(statement).all()

    response = build_cart_response(
        db,
        profile,
        cart,
        quantities,
        get_cart_constraints(cart),
    )

    if not response.items:

        raise CommerceError(
            409,
            "EMPTY_CART",
            "Your cart is empty",
        )

    if not response.checkout_ready:

        raise CommerceError(
            409,
            "CHECKOUT_CONSTRAINT_VIOLATION",
            "Cart cannot be checked out",
            response.violations,
        )

    return response


# ========================================================
# CONFIRMATION CREATION
# ========================================================

def invalidate_confirmations(
    db,
    cart_id,
    exclude_id=None,
):

    statement = (
        update(Confirmation)
        .where(
            Confirmation.cart_id == cart_id,

            Confirmation.consumed_at.is_(None),

            Confirmation.invalidated_at.is_(None),
        )
    )

    if exclude_id is not None:

        statement = statement.where(
            Confirmation.id != exclude_id
        )

    db.execute(
        statement.values(
            invalidated_at=utc_now()
        )
    )


def create_confirmation(
    db,
    profile,
    cart,
    cart_response,
    high_value_acknowledged_at=None,
):

    if settings.confirmation_expiry_minutes <= 0:

        raise RuntimeError(
            "Confirmation expiry must be positive"
        )

    snapshot = create_snapshot(
        profile,
        cart_response,
    )

    confirmation = Confirmation(
        user_id=profile.user_id,

        cart_id=cart.id,

        cart_version=cart.version,

        cart_fingerprint=calculate_fingerprint(
            snapshot
        ),

        total=cart_response.total,

        snapshot=snapshot,

        expires_at=(
            utc_now()
            + timedelta(
                minutes=settings.confirmation_expiry_minutes
            )
        ),

        high_value_required=(
            cart_response.requires_extra_confirmation
        ),

        high_value_acknowledged_at=(
            high_value_acknowledged_at
        ),
    )

    db.add(confirmation)

    db.flush()

    return confirmation


def build_preview_response(
    confirmation,
    profile,
    cart_response,
):

    final_stage = (
        confirmation.high_value_acknowledged_at
        is not None
    )

    requires_extra = (
        confirmation.high_value_required
        and not final_stage
    )

    if final_stage:

        message = (
            f"Your order total is Rs. {cart_response.total}. "
            "Please provide your final confirmation "
            "before placing this high-value order."
        )

    elif requires_extra:

        message = (
            f"Your order total is Rs. {cart_response.total}. "
            "This order requires two separate confirmations."
        )

    else:

        message = (
            f"Your order total is Rs. {cart_response.total}. "
            "Please confirm to place the order."
        )

    return PreviewOrderResponse(
        confirmation_id=confirmation.id,

        confirmation_stage=(
            "FINAL" if final_stage else "INITIAL"
        ),

        expires_at=confirmation.expires_at,

        delivery_address=profile.address,

        city=profile.city,

        cart=cart_response,

        requires_extra_confirmation=requires_extra,

        message=message,
    )


# ========================================================
# PREVIEW ORDER
# ========================================================

def preview_order(
    db,
    user_id: UUID,
) -> PreviewOrderResponse:

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    items = get_cart_items(
        db,
        cart,
    )

    cart_response = validate_checkout_cart(
        db,
        profile,
        cart,
        items,
    )

    # Previous previews become invalid.

    invalidate_confirmations(
        db,
        cart.id,
    )

    confirmation = create_confirmation(
        db,
        profile,
        cart,
        cart_response,
    )

    response = build_preview_response(
        confirmation,
        profile,
        cart_response,
    )

    db.commit()

    return response


# ========================================================
# VALIDATE CONFIRMATION
# ========================================================

def get_valid_confirmation(
    db,
    user_id,
    cart_id,
    confirmation_id,
):

    confirmation = db.scalar(
        select(Confirmation)
        .where(
            Confirmation.id == confirmation_id,

            Confirmation.user_id == user_id,

            Confirmation.cart_id == cart_id,
        )
        .with_for_update()
    )

    if confirmation is None:

        raise CommerceError(
            404,
            "CONFIRMATION_NOT_FOUND",
            "A valid confirmation was not found",
        )

    if confirmation.consumed_at is not None:

        raise CommerceError(
            409,
            "CONFIRMATION_ALREADY_USED",
            "This confirmation has already been used",
        )

    if confirmation.invalidated_at is not None:

        raise CommerceError(
            409,
            "CONFIRMATION_INVALIDATED",
            "Your cart or order preview has changed. "
            "Please preview your order again.",
        )

    if confirmation.expires_at <= utc_now():

        raise CommerceError(
            409,
            "CONFIRMATION_EXPIRED",
            "Your confirmation has expired. "
            "Please preview your order again.",
        )

    return confirmation


# ========================================================
# VERIFY CURRENT CART MATCHES PREVIEW
# ========================================================

def verify_confirmation_snapshot(
    confirmation,
    profile,
    cart,
    cart_response,
):

    if confirmation.expires_at <= utc_now():

        raise CommerceError(
            409,
            "CONFIRMATION_EXPIRED",
            "Your order confirmation has expired",
        )

    current_snapshot = create_snapshot(
        profile,
        cart_response,
    )

    current_fingerprint = calculate_fingerprint(
        current_snapshot
    )

    matches = hmac.compare_digest(
        confirmation.cart_fingerprint,
        current_fingerprint,
    )

    if (
        confirmation.cart_version != cart.version

        or confirmation.total != cart_response.total

        or not matches

        or confirmation.high_value_required
        != cart_response.requires_extra_confirmation
    ):

        raise CommerceError(
            409,
            "CONFIRMATION_MISMATCH",
            "Order details have changed. "
            "Generate a new order preview.",
        )


# ========================================================
# ORDER RESPONSE SERIALIZATION
# ========================================================

def build_order_response(
    db,
    order,
):

    items = db.scalars(
        select(OrderItem)
        .where(
            OrderItem.order_id == order.id
        )
        .order_by(OrderItem.dish_id)
    ).all()

    history = db.scalars(
        select(OrderStatusHistory)
        .where(
            OrderStatusHistory.order_id == order.id
        )
        .order_by(
            OrderStatusHistory.created_at
        )
    ).all()

    item_responses = []

    for item in items:

        item_responses.append(
            OrderItemResponse(
                dish_id=item.dish_id,

                restaurant_id=item.restaurant_id,

                dish_name=item.dish_name,

                restaurant_name=item.restaurant_name,

                quantity=item.quantity,

                unit_price=item.unit_price,

                line_total=(
                    item.unit_price
                    * item.quantity
                ),

                veg_type=item.veg_type,

                jain_friendly=item.jain_friendly,

                allergens=item.allergens,
            )
        )

# Step 5.4 — `backend/app/services/orders.py`

'''This is the most important file in Phase 5. It implements the complete order confirmation and placement transaction.

python'''
import hashlib
import hmac
import json

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update, func

from app.config import settings

from app.models import (
    Confirmation,
    Order,
    OrderItem,
    OrderStatusHistory,
    Dish,
    Restaurant,
)

from app.schemas.orders import (
    PreviewOrderResponse,
    PlaceOrderResponse,
    OrderResponse,
    OrderItemResponse,
    OrderStatusEvent,
    OrderListResponse,
    PreferenceItem,
    PreferenceMemoryResponse,
)

from app.services.commerce import (
    CommerceError,
    load_context,
    get_cart_items,
    quantities_from_items,
    get_cart_constraints,
    build_cart_response,
    dish_response,
)

from app.guardrails.policy import (
    effective_policy,
    dish_violations,
)

from app.simulator.order_simulator import (
    advance_order,
    CANCELLABLE_STATUSES,
)


# ========================================================
# TIME HELPER
# ========================================================

def utc_now():

    return datetime.now(timezone.utc)


# ========================================================
# CART VALIDATION
# ========================================================

def validate_checkout_cart(cart_view):

    if not cart_view.items:

        raise CommerceError(
            409,
            "EMPTY_CART",
            "Your cart is empty",
        )

    if not cart_view.checkout_ready:

        raise CommerceError(
            409,
            "CART_CONSTRAINT_VIOLATION",
            "Your cart violates ordering constraints",
            cart_view.violations,
        )


def get_locked_cart_view(
    db,
    profile,
    cart,
    items,
):

    quantities = quantities_from_items(items)

    # Lock the relevant catalogue rows against updates
    # while checkout validation and placement run.

    if quantities:

        statement = (
            select(Dish.id, Restaurant.id)
            .join(
                Restaurant,
                Dish.restaurant_id == Restaurant.id,
            )
            .where(
                Dish.id.in_(list(quantities))
            )
            .with_for_update(read=True)
        )

        db.execute(statement).all()

    cart_view = build_cart_response(
        db,
        profile,
        cart,
        quantities,
        get_cart_constraints(cart),
    )

    validate_checkout_cart(cart_view)

    return cart_view


# ========================================================
# FINGERPRINT GENERATION
# ========================================================

def build_confirmation_snapshot(
    user_id,
    profile,
    cart_view,
):

    return {
        "user_id": str(user_id),

        "delivery_address": profile.address,

        "city": profile.city,

        "coordinates": {
            "lat": profile.lat,
            "lng": profile.lng,
        },

        "profile": {
            "diet": profile.diet,
            "allergens": sorted(profile.allergens),
            "budget": profile.budget,
        },

        "cart": cart_view.model_dump(
            mode="json"
        ),
    }


def calculate_fingerprint(snapshot: dict) -> str:

    serialized = json.dumps(
        snapshot,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


# ========================================================
# INVALIDATE PREVIOUS CONFIRMATIONS
# ========================================================

def invalidate_confirmations(
    db,
    cart_id,
    except_id=None,
):

    statement = (
        update(Confirmation)
        .where(
            Confirmation.cart_id == cart_id,
            Confirmation.consumed_at.is_(None),
            Confirmation.invalidated_at.is_(None),
        )
    )

    if except_id is not None:

        statement = statement.where(
            Confirmation.id != except_id
        )

    db.execute(
        statement.values(
            invalidated_at=utc_now()
        )
    )


# ========================================================
# CREATE CONFIRMATION
# ========================================================

def create_confirmation(
    db,
    user_id,
    profile,
    cart,
    cart_view,
    high_value_acknowledged_at=None,
):

    if settings.confirmation_expiry_minutes <= 0:
        raise RuntimeError(
            "Confirmation expiry must be positive"
        )

    snapshot = build_confirmation_snapshot(
        user_id,
        profile,
        cart_view,
    )

    confirmation = Confirmation(
        user_id=user_id,

        cart_id=cart.id,

        cart_version=cart.version,

        cart_fingerprint=calculate_fingerprint(
            snapshot
        ),

        total=cart_view.total,

        snapshot=snapshot,

        expires_at=(
            utc_now()
            + timedelta(
                minutes=settings.confirmation_expiry_minutes
            )
        ),

        high_value_required=(
            cart_view.requires_extra_confirmation
        ),

        high_value_acknowledged_at=(
            high_value_acknowledged_at
        ),
    )

    db.add(confirmation)

    db.flush()

    return confirmation


# ========================================================
# PREVIEW RESPONSE GENERATION
# ========================================================

def build_preview_response(
    confirmation,
    profile,
    cart_view,
):

    final_stage = (
        confirmation.high_value_required
        and confirmation.high_value_acknowledged_at
        is not None
    )

    if final_stage:

        stage = "FINAL"

        message = (
            f"Your order total is Rs. {cart_view.total}. "
            "This is a high-value order. "
            "Please explicitly confirm again before placing it."
        )

    elif confirmation.high_value_required:

        stage = "INITIAL"

        message = (
            f"Your order total is Rs. {cart_view.total}. "
            "Please review and confirm. "
            "An additional confirmation will be required."
        )

    else:

        stage = "INITIAL"

        message = (
            "Please review your cart and confirm "
            "before placing the order."
        )

    return PreviewOrderResponse(
        confirmation_id=confirmation.id,

        confirmation_stage=stage,

        expires_at=confirmation.expires_at,

        delivery_address=profile.address,

        city=profile.city,

        cart=cart_view,

        requires_extra_confirmation=(
            confirmation.high_value_required
            and not final_stage
        ),

        message=message,
    )


# ========================================================
# PREVIEW ORDER
# ========================================================

def preview_order(
    db,
    user_id: UUID,
) -> PreviewOrderResponse:

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    items = get_cart_items(
        db,
        cart,
    )

    cart_view = get_locked_cart_view(
        db,
        profile,
        cart,
        items,
    )

    # Only the latest preview remains valid.

    invalidate_confirmations(
        db,
        cart.id,
    )

    confirmation = create_confirmation(
        db,
        user_id,
        profile,
        cart,
        cart_view,
    )

    response = build_preview_response(
        confirmation,
        profile,
        cart_view,
    )

    db.commit()

    return response


# ========================================================
# VALIDATE CONFIRMATION
# ========================================================

def get_confirmation(
    db,
    user_id,
    cart_id,
    confirmation_id,
):

    statement = (
        select(Confirmation)
        .where(
            Confirmation.id == confirmation_id,

            Confirmation.user_id == user_id,

            Confirmation.cart_id == cart_id,
        )
        .with_for_update()
    )

    confirmation = db.scalar(
        statement
    )

    if confirmation is None:

        raise CommerceError(
            404,
            "CONFIRMATION_NOT_FOUND",
            "Confirmation is invalid or does not belong to you",
        )

    if confirmation.consumed_at is not None:

        raise CommerceError(
            409,
            "CONFIRMATION_ALREADY_USED",
            "This confirmation has already been used",
        )

    if confirmation.invalidated_at is not None:

        raise CommerceError(
            409,
            "CONFIRMATION_INVALIDATED",
            "This confirmation is no longer valid",
        )

    if confirmation.expires_at <= utc_now():

        raise CommerceError(
            409,
            "CONFIRMATION_EXPIRED",
            "Confirmation expired. Preview the order again",
        )

    return confirmation


# ========================================================
# ORDER RESPONSE
# ========================================================

def build_order_response(
    db,
    order: Order,
) -> OrderResponse:

    items = db.scalars(
        select(OrderItem)
        .where(
            OrderItem.order_id == order.id
        )
        .order_by(OrderItem.dish_id)
    ).all()

    history = db.scalars(
        select(OrderStatusHistory)
        .where(
            OrderStatusHistory.order_id == order.id
        )
        .order_by(
            OrderStatusHistory.created_at
        )
    ).all()

    response_items = []

    for item in items:

        response_items.append(
            OrderItemResponse(
                dish_id=item.dish_id,

                restaurant_id=item.restaurant_id,

                dish_name=item.dish_name,

                restaurant_name=item.restaurant_name,

                quantity=item.quantity,

                unit_price=item.unit_price,

                line_total=(
                    item.unit_price * item.quantity
                ),

                veg_type=item.veg_type,

                jain_friendly=item.jain_friendly,

                allergens=item.allergens,
            )
        )

    return OrderResponse(
        order_id=order.id,

        status=order.status,

        subtotal=order.subtotal,

        delivery_fee=order.delivery_fee,

        total=order.total,

        delivery_address=order.delivery_address,

        city=order.city,

        estimated_eta_minutes=(
            order.estimated_eta_minutes
        ),

        created_at=order.created_at,

        status_updated_at=order.status_updated_at,

        cancelled_at=order.cancelled_at,

        can_cancel=(
            order.status in CANCELLABLE_STATUSES
        ),

        items=response_items,

        status_history=[
            OrderStatusEvent.model_validate(event)
            for event in history
        ],
    )


# ========================================================
# PLACE ORDER
# ========================================================

def place_order(
    db,
    user_id: UUID,
    confirmation_id: UUID,
) -> PlaceOrderResponse:

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    confirmation = get_confirmation(
        db,
        user_id,
        cart.id,
        confirmation_id,
    )

    # Reject stale cart versions.

    if confirmation.cart_version != cart.version:

        raise CommerceError(
            409,
            "CART_CHANGED",
            "Cart changed. Preview the order again",
        )

    items = get_cart_items(
        db,
        cart,
    )

    # Revalidate every item at placement time.

    cart_view = get_locked_cart_view(
        db,
        profile,
        cart,
        items,
    )

    current_snapshot = build_confirmation_snapshot(
        user_id,
        profile,
        cart_view,
    )

    current_fingerprint = calculate_fingerprint(
        current_snapshot
    )

    if not hmac.compare_digest(
        confirmation.cart_fingerprint,
        current_fingerprint,
    ):

        raise CommerceError(
            409,
            "CONFIRMATION_MISMATCH",
            "Order details changed. Generate a new preview",
        )

    if confirmation.total != cart_view.total:

        raise CommerceError(
            409,
            "TOTAL_CHANGED",
            "Order total changed. Preview again",
        )

    now = utc_now()

    # Check expiry again after acquiring catalogue locks.

    if confirmation.expires_at <= now:

        raise CommerceError(
            409,
            "CONFIRMATION_EXPIRED",
            "Confirmation expired. Preview the order again",
        )

    # ====================================================
    # HIGH-VALUE ORDER: FIRST CONFIRMATION
    # ====================================================

    if (
        cart_view.requires_extra_confirmation

        and confirmation.high_value_acknowledged_at
        is None
    ):

        # The original confirmation can never place
        # this high-value order directly.

        confirmation.invalidated_at = now

        confirmation.high_value_acknowledged_at = now

        second_confirmation = create_confirmation(
            db,
            user_id,
            profile,
            cart,
            cart_view,
            high_value_acknowledged_at=now,
        )

        preview = build_preview_response(
            second_confirmation,
            profile,
            cart_view,
        )

        response = PlaceOrderResponse(
            result="additional_confirmation_required",

            message=(
                "Order exceeds the high-value threshold. "
                "A second explicit confirmation is required."
            ),

            confirmation_id=second_confirmation.id,

            preview=preview,
        )

        db.commit()

        # No order has been created.
        return response

    # ====================================================
    # CREATE ORDER ATOMICALLY
    # ====================================================

    order = Order(
        user_id=user_id,

        cart_id=cart.id,

        confirmation_id=confirmation.id,

        group_order_id=None,

        status="PLACED",

        subtotal=cart_view.subtotal,

        delivery_fee=cart_view.delivery_fee,

        total=cart_view.total,

        delivery_address=profile.address,

        city=profile.city,

        estimated_eta_minutes=cart_view.eta_minutes,

        created_at=now,

        updated_at=now,

        status_updated_at=now,
    )

    db.add(order)

    db.flush()

    # Store immutable order-item snapshots.

    for line in cart_view.items:

        dish = line.dish

        db.add(
            OrderItem(
                order_id=order.id,

                dish_id=dish.id,

                restaurant_id=dish.restaurant_id,

                added_by_user_id=user_id,

                dish_name=dish.name,

                restaurant_name=line.restaurant_name,

                unit_price=dish.price,

                quantity=line.quantity,

                veg_type=dish.veg_type,

                jain_friendly=dish.jain_friendly,

                allergens=dish.allergens,
            )
        )

    # Record the initial lifecycle event.

    db.add(
        OrderStatusHistory(
            order_id=order.id,

            status="PLACED",

            message="Your order has been placed successfully.",

            created_at=now,
        )
    )

    # Consume the confirmation.

    confirmation.consumed_at = now

    # Invalidate any other outstanding previews.

    invalidate_confirmations(
        db,
        cart.id,
        except_id=confirmation.id,
    )

    # Clear purchased items from the cart.

    for item in items.values():

        db.delete(item)

    # Start a fresh cart context.

    cart.constraints = {}

    cart.version += 1

    db.flush()

    order_response = build_order_response(
        db,
        order,
    )

    response = PlaceOrderResponse(
        result="placed",

        message="Your order has been placed successfully.",

        order_id=order.id,

        order=order_response,
    )

    # Everything succeeds or fails together.

    db.commit()

    return response


# ========================================================
# AUTHORIZED ORDER LOOKUP
# ========================================================

def get_owned_order(
    db,
    user_id: UUID,
    order_id: UUID,
    lock=False,
):

    statement = select(Order).where(
        Order.id == order_id,

        Order.user_id == user_id,
    )

    if lock:

        statement = statement.with_for_update()

    order = db.scalar(statement)

    if order is None:

        raise CommerceError(
            404,
            "ORDER_NOT_FOUND",
            "Order not found",
        )

    return order


# ========================================================
# TRACK ORDER
# ========================================================

def track_order(
    db,
    user_id: UUID,
    order_id: UUID,
) -> OrderResponse:

    order = get_owned_order(
        db,
        user_id,
        order_id,
        lock=True,
    )

    # Catch up even if the background worker was paused.

    advance_order(
        db,
        order,
    )

    db.flush()

    response = build_order_response(
        db,
        order,
    )

    db.commit()

    return response


# ========================================================
# ORDER HISTORY
# ========================================================

def list_orders(
    db,
    user_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> OrderListResponse:

    statement = (
        select(Order)
        .where(
            Order.user_id == user_id
        )
        .order_by(
            Order.created_at.desc()
        )
        .offset(offset)
        .limit(limit)
        .with_for_update()
    )

    orders = db.scalars(
        statement
    ).all()

    now = utc_now()

    for order in orders:

        advance_order(
            db,
            order,
            now,
        )

    db.flush()

    responses = [
        build_order_response(db, order)
        for order in orders
    ]

    db.commit()

    return OrderListResponse(
        count=len(responses),
        orders=responses,
    )


# ========================================================
# CANCEL ORDER
# ========================================================

def cancel_order(
    db,
    user_id: UUID,
    order_id: UUID,
) -> OrderResponse:

    order = get_owned_order(
        db,
        user_id,
        order_id,
        lock=True,
    )

    now = utc_now()

    advance_order(
        db,
        order,
        now,
    )

    # Repeated cancellation is idempotent.

    if order.status == "CANCELLED":

        response = build_order_response(
            db,
            order,
        )

        db.commit()

        return response

    if order.status not in CANCELLABLE_STATUSES:

        db.commit()

        raise CommerceError(
            409,
            "ORDER_CANNOT_BE_CANCELLED",
            "Order has already left for delivery or was delivered",
        )

    order.status = "CANCELLED"

    order.cancelled_at = now

    order.status_updated_at = now

    db.add(
        OrderStatusHistory(
            order_id=order.id,

            status="CANCELLED",

            message="Your order has been cancelled.",

            created_at=now,
        )
    )

    db.flush()

    response = build_order_response(
        db,
        order,
    )

    db.commit()

    return response


# ========================================================
# PREFERENCE MEMORY
# ========================================================

def get_preference_memory(
    db,
    user_id: UUID,
    limit: int = 5,
) -> PreferenceMemoryResponse:

    profile, cart = load_context(
        db,
        user_id,
    )

    policy = effective_policy(
        profile,
        get_cart_constraints(cart),
    )

    statement = (
        select(
            OrderItem.dish_id,

            func.count(
                func.distinct(Order.id)
            ).label("orders_count"),

            func.sum(
                OrderItem.quantity
            ).label("total_quantity"),

            func.max(
                Order.created_at
            ).label("last_ordered_at"),
        )

        .join(
            Order,
            OrderItem.order_id == Order.id,
        )

        .where(
            Order.user_id == user_id,

            OrderItem.added_by_user_id == user_id,

            Order.status == "DELIVERED",
        )

        .group_by(
            OrderItem.dish_id
        )

        .order_by(
            func.sum(OrderItem.quantity).desc(),

            func.max(Order.created_at).desc(),

            OrderItem.dish_id,
        )

        .limit(50)
    )

    rows = db.execute(
        statement
    ).all()

    preferences = []

    for row in rows:

        dish = db.get(
            Dish,
            row.dish_id,
        )

        if dish is None:

            continue

        restaurant = db.get(
            Restaurant,
            dish.restaurant_id,
        )

        if restaurant is None:

            continue

        # Historic preferences must still respect
        # the user's current restrictions.

        if dish.price > policy.budget:

            continue

        if dish_violations(
            profile,
            restaurant,
            dish,
            policy,
        ):

            continue

        preferences.append(
            PreferenceItem(
                dish=dish_response(
                    profile,
                    restaurant,
                    dish,
                ),

                restaurant_name=restaurant.name,

                orders_count=row.orders_count,

                total_quantity=row.total_quantity,

                last_ordered_at=row.last_ordered_at,
            )
        )

        if len(preferences) >= limit:

            break

    return PreferenceMemoryResponse(
        preferences=preferences
    )