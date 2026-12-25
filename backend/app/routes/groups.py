"""An invite grants access only to a shared draft. Checkout remains personal."""
import hashlib
import secrets
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.database import SessionLocal
from app.models.entities import Cart, CartItem, Dish, GroupMember, GroupOrder, Restaurant, User
from app.services import commerce as shop
from app.guardrails.policy import dish_violations, effective_policy
from app.utils.dependencies import get_current_user

router = APIRouter(prefix="/api/groups", tags=["Group orders"])


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invite: str = Field(pattern=r"^[a-zA-Z0-9_-]{43}$")
    action: Literal["view", "add", "remove", "transfer", "close"] = "view"
    dish_id: str | None = Field(None, max_length=20)
    version: int | None = None
    query: str = Field("", max_length=80)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def check(ok, message, code=409):
    if not ok:
        raise HTTPException(code, message)


@router.post("")
def create_group(current: User = Depends(get_current_user)):
    key = secrets.token_urlsafe(32)
    with SessionLocal.begin() as db:
        cart = Cart(user_id=current.id, kind="group")
        db.add(cart)
        db.flush()
        group = GroupOrder(owner_id=current.id, cart_id=cart.id, name="Shared meal",
                           invite_token_hash=digest(key), status="OPEN",
                           expires_at=datetime.now(timezone.utc)+timedelta(hours=2))
        db.add(group)
        db.flush()
        db.add(GroupMember(group_id=group.id, user_id=current.id, role="owner"))
    return {"invite": key}


def totals(lines):
    amounts = Counter()
    for line in lines:
        amounts[line.dish_id] += line.quantity
    return dict(amounts)


def validate(db, contexts, owner, lines):
    """Everyone contributing must be able to eat the entire shared meal."""
    amounts = totals(lines)
    for uid, (profile, cart) in contexts.items():
        constraints = shop.get_cart_constraints(cart)
        response = shop.build_cart_response(db, profile, cart, amounts, constraints)
        # Each guest pays attention to their own subtotal. Host covers the total.
        check(not any(v.code != "BUDGET_EXCEEDED" for v in response.violations),
              "A dish conflicts with a participant's food or delivery restrictions.")
        if uid == owner:
            check(not response.violations, "The host's budget would be exceeded.")
        else:
            own = totals([line for line in lines if line.added_by_user_id == uid])
            selection = shop.build_cart_response(db, profile, cart, own, constraints)
            check(not selection.violations, "A member's selection exceeds their limits.")


@router.post("/draft")
def draft(body: Action, current: User = Depends(get_current_user)):
    uid = current.id
    with SessionLocal() as db:
        group = db.scalar(select(GroupOrder).where(
            GroupOrder.invite_token_hash == digest(body.invite)).with_for_update())
        check(group and group.status == "OPEN" and
              group.expires_at > datetime.now(timezone.utc), "Link closed or expired.", 404)
        host = uid == group.owner_id
        if body.action in ("close", "transfer"):
            check(host, "Only the host can finish this group.", 403)
        cart = db.get(Cart, group.cart_id)
        check(cart and cart.kind == "group" and cart.user_id == group.owner_id,
              "Shared cart unavailable.")
        if body.action != "view":
            check(body.version == cart.version, "The meal changed. Refresh before editing.")
        if body.action == "close":
            group.status = "CANCELLED"
            db.commit()
            return {"closed": True}
        lines = list(db.scalars(select(CartItem).where(CartItem.cart_id == cart.id)))
        mine = next((x for x in lines if x.added_by_user_id == uid and x.dish_id == body.dish_id), None)
        if body.action == "remove":
            check(mine is not None, "You can only remove your own items.", 403)
            if mine.quantity == 1:
                db.delete(mine)
                lines.remove(mine)
            else:
                mine.quantity -= 1
        participants = {x.added_by_user_id for x in lines} | {group.owner_id, uid}
        contexts = {k: shop.load_context(db, k, lock=body.action in ("transfer", "add"))
                    for k in sorted(participants, key=str)}
        owner_profile, personal = contexts[group.owner_id]
        city = owner_profile.city
        check(contexts[uid][0].city == city or body.action == "remove",
              "Use a profile in the host's city.")
        selected = {line.dish_id for line in lines}
        dishes = {d.id:d for d in db.scalars(select(Dish).where(Dish.id.in_(selected)))}
        restaurant_id = next(iter(dishes.values())).restaurant_id if dishes else None
        if body.action == "add":
            dish = db.get(Dish, body.dish_id) if body.dish_id else None
            check(dish is not None, "Choose a dish.", 400)
            check(not restaurant_id or restaurant_id == dish.restaurant_id,
                  "Choose another dish from the same restaurant.")
            restaurant_id = dish.restaurant_id
            dishes[dish.id] = dish
            if mine:
                mine.quantity += 1
            else:
                line = CartItem(cart_id=cart.id, added_by_user_id=uid, dish_id=dish.id, quantity=1)
                db.add(line)
                lines.append(line)
            validate(db, contexts, group.owner_id, lines)
            member = db.scalar(select(GroupMember).where(
                GroupMember.group_id == group.id, GroupMember.user_id == uid))
            if not member:
                db.add(GroupMember(group_id=group.id, user_id=uid, role="member"))
        if body.action == "transfer":
            check(lines, "Add at least one dish.")
            existing = shop.get_cart_items(db, personal)
            check(not existing, "Finish or clear your personal cart first.")
            validate(db, contexts, uid, lines)
            group.status = "LOCKED"
            # The existing service commits this change with the cart version
            # and invalidates any older confirmation in the same transaction.
            updated = shop.apply_cart_changes(db, owner_profile, personal, existing,
                                              totals(lines), shop.get_cart_constraints(personal))
            db.commit()
            return {"cart": updated.model_dump(mode="json")}
        if body.action != "view":
            cart.version += 1
        stmt = select(Dish, Restaurant).join(Restaurant, Restaurant.id == Dish.restaurant_id).where(
            Restaurant.city == city, Restaurant.is_open.is_(True))
        if restaurant_id:
            stmt = stmt.where(Restaurant.id == restaurant_id)
        if body.query.strip():
            q = body.query.strip()
            stmt = stmt.where(Dish.name.icontains(q, autoescape=True) |
                              Restaurant.name.icontains(q, autoescape=True))
        menu = []
        policies = [(p,effective_policy(p, shop.get_cart_constraints(c))) for p,c in contexts.values()]
        for d, r in db.execute(stmt.order_by(Dish.rating.desc(), Dish.id)):
            if any(dish_violations(p, r, d, policy) for p,policy in policies):
                continue
            menu.append(dict(id=d.id, name=d.name, price=d.price, restaurant=r.name,
                             diet=d.veg_type, allergens=d.allergens))
            if len(menu) == 15:
                break
        items = [dict(id=x.dish_id, name=dishes[x.dish_id].name, allergens=dishes[x.dish_id].allergens, mine=x.added_by_user_id == uid,
                      quantity=x.quantity, amount=x.quantity*dishes[x.dish_id].price) for x in lines]
        result = dict(owner=host, city=city, version=cart.version, items=items, menu=menu,
                      expires=group.expires_at, total=sum(i["amount"] for i in items))
        db.commit()
        return result
