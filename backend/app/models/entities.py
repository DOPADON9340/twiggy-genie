import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


# =========================================================
# COMMON MIXINS
# =========================================================

class UUIDMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


# =========================================================
# 1. USERS
# =========================================================

class User(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "users"

    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True
    )

    password_hash: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )

    is_eval_user: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )


# =========================================================
# 2. USER PROFILES
# =========================================================

class Profile(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "profiles"

    __table_args__ = (
        CheckConstraint(
            "diet IN ('veg', 'nonveg', 'jain', 'eggetarian')",
            name="ck_profile_diet",
        ),
        CheckConstraint(
            "budget > 0",
            name="ck_profile_budget",
        ),
        CheckConstraint(
            "(lat IS NULL AND lng IS NULL) OR "
            "(lat IS NOT NULL AND lng IS NOT NULL)",
            name="ck_profile_coordinates_pair",
        ),
        CheckConstraint(
            "lat BETWEEN -90 AND 90",
            name="ck_profile_lat",
        ),
        CheckConstraint(
            "lng BETWEEN -180 AND 180",
            name="ck_profile_lng",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    city: Mapped[str] = mapped_column(String(100))

    address: Mapped[str] = mapped_column(
        Text, default="", server_default=""
    )

    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)

    diet: Mapped[str] = mapped_column(String(20))

    allergens: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
    )

    budget: Mapped[int] = mapped_column(
        Integer, default=500, server_default="500"
    )


# =========================================================
# 3. RESTAURANTS
# =========================================================

class Restaurant(Base):
    __tablename__ = "restaurants"

    __table_args__ = (
        CheckConstraint(
            "rating BETWEEN 0 AND 5",
            name="ck_restaurant_rating",
        ),
        CheckConstraint(
            "price_band > 0",
            name="ck_restaurant_price_band",
        ),
        Index("ix_restaurant_city_cuisine", "city", "cuisine"),
    )

    id: Mapped[str] = mapped_column(
        String(20), primary_key=True
    )

    name: Mapped[str] = mapped_column(String(255))
    city: Mapped[str] = mapped_column(String(100), index=True)
    cuisine: Mapped[str] = mapped_column(String(100))

    description: Mapped[str] = mapped_column(Text)

    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)

    rating: Mapped[float] = mapped_column(Float)
    open_hours: Mapped[str] = mapped_column(String(100))
    is_open: Mapped[bool] = mapped_column(Boolean)

    price_band: Mapped[int] = mapped_column(Integer)


# =========================================================
# 4. DISHES
# =========================================================

class Dish(Base):
    __tablename__ = "dishes"

    __table_args__ = (
        CheckConstraint(
            "veg_type IN ('veg', 'nonveg', 'egg')",
            name="ck_dish_veg_type",
        ),
        CheckConstraint(
            "spice_level BETWEEN 0 AND 5",
            name="ck_dish_spice_level",
        ),
        CheckConstraint(
            "price > 0",
            name="ck_dish_price",
        ),
        CheckConstraint(
            "prep_minutes > 0",
            name="ck_dish_preparation_time",
        ),
        CheckConstraint(
            "rating BETWEEN 0 AND 5",
            name="ck_dish_rating",
        ),
        Index(
            "ix_dish_restaurant_price",
            "restaurant_id",
            "price",
        ),
        Index(
            "ix_dish_diet_jain",
            "veg_type",
            "jain_friendly",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(20), primary_key=True
    )

    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id"), index=True
    )

    name: Mapped[str] = mapped_column(String(255))

    veg_type: Mapped[str] = mapped_column(String(20))
    jain_friendly: Mapped[bool] = mapped_column(Boolean)
    spice_level: Mapped[int] = mapped_column(Integer)

    allergens: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        server_default=text("'[]'::jsonb"),
    )

    price: Mapped[int] = mapped_column(Integer)
    prep_minutes: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float] = mapped_column(Float)


# =========================================================
# 5. CARTS
# =========================================================

class Cart(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "carts"

    __table_args__ = (
        CheckConstraint(
            "kind IN ('personal', 'group')",
            name="ck_cart_kind",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_cart_version",
        ),
        Index(
            "uq_user_personal_cart",
            "user_id",
            unique=True,
            postgresql_where=text("kind = 'personal'"),
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    kind: Mapped[str] = mapped_column(
        String(20),
        default="personal",
        server_default="personal",
    )

    version: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1"
    )

    constraints: Mapped[dict] = mapped_column(
    JSONB,
    default=dict,
    server_default=text("'{}'::jsonb"),
    nullable=False,
    )


# =========================================================
# 6. CART ITEMS
# =========================================================

class CartItem(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "cart_items"

    __table_args__ = (
        UniqueConstraint(
            "cart_id",
            "dish_id",
            "added_by_user_id",
            name="uq_cart_dish_member",
        ),
        CheckConstraint(
            "quantity > 0",
            name="ck_cart_item_quantity",
        ),
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id", ondelete="CASCADE"),
        index=True,
    )

    dish_id: Mapped[str] = mapped_column(
        ForeignKey("dishes.id"), index=True
    )

    added_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id")
    )

    quantity: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1"
    )


# =========================================================
# 7. ORDER CONFIRMATIONS
# =========================================================

class Confirmation(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "confirmations"

    __table_args__ = (
        CheckConstraint(
            "total > 0",
            name="ck_confirmation_total",
        ),
        CheckConstraint(
            "cart_version >= 1",
            name="ck_confirmation_cart_version",
        ),
        Index(
            "ix_confirmation_user_cart",
            "user_id",
            "cart_id",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id"), index=True
    )

    cart_version: Mapped[int] = mapped_column(Integer)

    cart_fingerprint: Mapped[str] = mapped_column(String(64))

    total: Mapped[int] = mapped_column(Integer)

    snapshot: Mapped[dict] = mapped_column(JSONB)

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    invalidated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    high_value_required: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false()
    )

    high_value_acknowledged_at: Mapped[datetime | None] = (
        mapped_column(DateTime(timezone=True), nullable=True)
    )


# =========================================================
# 8. GROUP ORDERS
# =========================================================

class GroupOrder(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "group_orders"

    __table_args__ = (
        CheckConstraint(
            "status IN ('OPEN', 'LOCKED', 'ORDERED', 'CANCELLED')",
            name="ck_group_order_status",
        ),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id"), unique=True
    )

    name: Mapped[str] = mapped_column(String(150))

    invite_token_hash: Mapped[str] = mapped_column(
        String(64), unique=True
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )

    status: Mapped[str] = mapped_column(
        String(20), default="OPEN", server_default="OPEN"
    )


# =========================================================
# 9. GROUP MEMBERS
# =========================================================

class GroupMember(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "group_members"

    __table_args__ = (
        UniqueConstraint(
            "group_id",
            "user_id",
            name="uq_group_member",
        ),
        CheckConstraint(
            "role IN ('owner', 'member')",
            name="ck_group_member_role",
        ),
    )

    group_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("group_orders.id", ondelete="CASCADE"),
        index=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    role: Mapped[str] = mapped_column(
        String(20),
        default="member",
        server_default="member",
    )


# =========================================================
# 10. ORDERS
# =========================================================

class Order(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "orders"

    __table_args__ = (
        CheckConstraint(
            "status IN ("
            "'PLACED', 'ACCEPTED', 'PREPARING', "
            "'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
            name="ck_order_status",
        ),
        CheckConstraint(
            "subtotal >= 0 AND delivery_fee >= 0 "
            "AND total > 0 "
            "AND total = subtotal + delivery_fee",
            name="ck_order_total",
        ),
        CheckConstraint(
            "estimated_eta_minutes >= 0",
            name="ck_order_eta",
        ),
        Index("ix_order_user_created", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id")
    )

    confirmation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("confirmations.id"),
        unique=True,
        nullable=False,
    )

    group_order_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("group_orders.id"),
        unique=True,
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="PLACED",
        server_default="PLACED",
        index=True,
    )

    subtotal: Mapped[int] = mapped_column(Integer)

    delivery_fee: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )

    total: Mapped[int] = mapped_column(Integer)

    delivery_address: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(String(100))

    estimated_eta_minutes: Mapped[int] = mapped_column(Integer)

    status_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# =========================================================
# 11. ORDER ITEMS
# =========================================================

class OrderItem(UUIDMixin, Base):
    __tablename__ = "order_items"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0 AND unit_price > 0",
            name="ck_order_item_values",
        ),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id"), index=True
    )

    dish_id: Mapped[str] = mapped_column(
        ForeignKey("dishes.id")
    )

    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id")
    )

    added_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id")
    )

    dish_name: Mapped[str] = mapped_column(String(255))
    restaurant_name: Mapped[str] = mapped_column(String(255))

    unit_price: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)

    veg_type: Mapped[str] = mapped_column(String(20))
    jain_friendly: Mapped[bool] = mapped_column(Boolean)
    allergens: Mapped[list[str]] = mapped_column(JSONB)


# =========================================================
# 12. ORDER STATUS HISTORY
# =========================================================

class OrderStatusHistory(UUIDMixin, Base):
    __tablename__ = "order_status_history"

    __table_args__ = (
        UniqueConstraint(
            "order_id",
            "status",
            name="uq_order_status_history",
        ),
        CheckConstraint(
            "status IN ("
            "'PLACED', 'ACCEPTED', 'PREPARING', "
            "'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
            name="ck_order_history_status",
        ),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id"), index=True
    )

    status: Mapped[str] = mapped_column(String(30))

    message: Mapped[str] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


# =========================================================
# 13. CONVERSATIONS
# =========================================================

class Conversation(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "conversations"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    title: Mapped[str] = mapped_column(
        String(150),
        default="New conversation",
        server_default="New conversation",
    )

    pending_confirmation_id: Mapped[uuid.UUID | None] = (
        mapped_column(
            ForeignKey("confirmations.id"), nullable=True
        )
    )

    context: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )


# =========================================================
# 14. MESSAGES
# =========================================================

class Message(UUIDMixin, Base):
    __tablename__ = "messages"

    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant', 'tool', 'system')",
            name="ck_message_role",
        ),
        Index(
            "ix_message_conversation_created",
            "conversation_id",
            "created_at",
        ),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
    )

    role: Mapped[str] = mapped_column(String(20))

    content: Mapped[str] = mapped_column(Text)

    details: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
