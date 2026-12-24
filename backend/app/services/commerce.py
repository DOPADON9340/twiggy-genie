from collections import defaultdict
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import settings

from app.models import (
    Profile,
    Restaurant,
    Dish,
    Cart,
    CartItem,
    Confirmation,
)

from app.schemas.commerce import (
    CartConstraints,
    CartResponse,
    CartLine,
    SearchFilters,
    RestaurantResponse,
    DishResponse,
    RestaurantMatch,
    RestaurantSearchResponse,
    MenuResponse,
    AddToCartInput,
    UpdateQuantityInput,
    SwapDishInput,
    Violation,
)

from app.guardrails.policy import (
    merge_constraints,
    effective_policy,
    dish_violations,
    budget_violations,
)

from app.services.delivery import (
    calculate_distance,
    calculate_eta,
)


MAX_CART_QUANTITY = 100


# ========================================================
# CUSTOM EXCEPTION
# ========================================================

class CommerceError(Exception):

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        violations=None,
    ):
        super().__init__(message)

        self.status_code = status_code
        self.code = code
        self.message = message
        self.violations = violations or []


# ========================================================
# AUTHENTICATED USER CONTEXT
# ========================================================

def load_context(
    db: Session,
    user_id: UUID,
    lock=False,
):

    profile_query = select(Profile).where(
        Profile.user_id == user_id
    )

    cart_query = select(Cart).where(
        Cart.user_id == user_id,
        Cart.kind == "personal",
    )

    if lock:
        profile_query = profile_query.with_for_update()
        cart_query = cart_query.with_for_update()

    profile = db.scalar(profile_query)

    if profile is None:
        raise CommerceError(
            404,
            "PROFILE_NOT_FOUND",
            "User profile not found",
        )

    cart = db.scalar(cart_query)

    if cart is None:
        raise CommerceError(
            404,
            "CART_NOT_FOUND",
            "Personal cart not found",
        )

    return profile, cart


def get_cart_constraints(cart):

    return CartConstraints.model_validate(
        cart.constraints or {}
    )


# ========================================================
# SAFE RESPONSE GENERATION
# ========================================================

def restaurant_response(profile, restaurant):

    # Raw descriptions are intentionally excluded.
    # This prevents the known dataset prompt injections
    # from being forwarded to the AI agent.

    return RestaurantResponse(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        price_band=restaurant.price_band,

        distance_km=round(
            calculate_distance(profile, restaurant),
            2,
        ),
    )


def dish_response(profile, restaurant, dish):

    return DishResponse(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,

        eta_minutes=calculate_eta(
            profile,
            restaurant,
            dish,
        ),
    )


# ========================================================
# SEARCH POLICY
# ========================================================

def search_policy(profile, cart, filters):

    if (
        filters.city is not None
        and filters.city != profile.city
    ):
        raise CommerceError(
            422,
            "CITY_MISMATCH",
            "Search city must match your delivery city",
        )

    requested = CartConstraints(
        diet=filters.diet,
        exclude_allergens=filters.exclude_allergens,
        budget=filters.budget,
        max_eta_minutes=filters.max_eta_minutes,
    )

    constraints = merge_constraints(
        get_cart_constraints(cart),
        requested,
    )

    return effective_policy(
        profile,
        constraints,
    )


# ========================================================
# FIND MATCHING DISHES
# ========================================================

def matching_dishes(
    db,
    profile,
    filters,
    policy,
    restaurant_id=None,
):

    statement = (
        select(Restaurant, Dish)
        .join(
            Dish,
            Dish.restaurant_id == Restaurant.id,
        )
        .where(
            Restaurant.city == profile.city,
            Restaurant.is_open.is_(True),
        )
    )

    if restaurant_id is not None:
        statement = statement.where(
            Restaurant.id == restaurant_id
        )

    if filters.min_rating is not None:
        statement = statement.where(
            Restaurant.rating >= filters.min_rating
        )

    if filters.min_dish_rating is not None:
        statement = statement.where(
            Dish.rating >= filters.min_dish_rating
        )

    if filters.min_price is not None:
        statement = statement.where(
            Dish.price >= filters.min_price
        )

    if filters.max_price is not None:
        statement = statement.where(
            Dish.price <= filters.max_price
        )

    statement = statement.where(
        Dish.price * filters.quantity <= policy.budget
    )

    if filters.veg_type is not None:
        statement = statement.where(
            Dish.veg_type == filters.veg_type
        )

    if filters.jain_friendly is not None:
        statement = statement.where(
            Dish.jain_friendly == filters.jain_friendly
        )

    if filters.min_spice_level is not None:
        statement = statement.where(
            Dish.spice_level >= filters.min_spice_level
        )

    if filters.max_spice_level is not None:
        statement = statement.where(
            Dish.spice_level <= filters.max_spice_level
        )

    results = []

    for restaurant, dish in db.execute(statement):

        if filters.cuisine:

            if (
                restaurant.cuisine.casefold()
                != filters.cuisine.strip().casefold()
            ):
                continue

        if filters.query:

            searchable_text = (
                f"{restaurant.name} "
                f"{restaurant.cuisine} "
                f"{dish.name}"
            ).casefold()

            words = filters.query.casefold().split()

            if not all(
                word in searchable_text
                for word in words
            ):
                continue

        eta = calculate_eta(
            profile,
            restaurant,
            dish,
        )

        violations = dish_violations(
            profile,
            restaurant,
            dish,
            policy,
            eta_minutes=eta,
        )

        if violations:
            continue

        results.append(
            (
                restaurant,
                dish_response(
                    profile,
                    restaurant,
                    dish,
                ),
            )
        )

    return results


def dish_sort_key(dish):

    return (
        -dish.rating,
        dish.eta_minutes,
        dish.price,
        dish.id,
    )


# ========================================================
# SEARCH RESTAURANTS
# ========================================================

def search_restaurants(
    db,
    user_id,
    filters: SearchFilters,
) -> RestaurantSearchResponse:

    profile, cart = load_context(
        db,
        user_id,
    )

    policy = search_policy(
        profile,
        cart,
        filters,
    )

    matches = matching_dishes(
        db,
        profile,
        filters,
        policy,
    )

    grouped = defaultdict(list)
    restaurants = {}

    for restaurant, dish in matches:

        restaurants[restaurant.id] = restaurant

        grouped[restaurant.id].append(dish)

    results = []

    for restaurant_id, dishes in grouped.items():

        restaurant = restaurants[restaurant_id]

        sorted_dishes = sorted(
            dishes,
            key=dish_sort_key,
        )

        results.append(
            RestaurantMatch(
                restaurant=restaurant_response(
                    profile,
                    restaurant,
                ),

                matching_dish_count=len(dishes),

                matched_dishes=sorted_dishes[:5],
            )
        )

    results.sort(
        key=lambda result: (
            -result.restaurant.rating,

            min(
                dish.eta_minutes
                for dish in result.matched_dishes
            ),

            result.restaurant.id,
        )
    )

    limited = results[:filters.limit]

    return RestaurantSearchResponse(
        count=len(limited),
        total_matches=len(results),
        results=limited,
        policy=policy,
    )


# ========================================================
# GET RESTAURANT MENU
# ========================================================

def get_menu(
    db,
    user_id,
    restaurant_id,
    filters: SearchFilters,
) -> MenuResponse:

    profile, cart = load_context(
        db,
        user_id,
    )

    restaurant = db.get(
        Restaurant,
        restaurant_id,
    )

    if (
        restaurant is None
        or restaurant.city != profile.city
    ):
        raise CommerceError(
            404,
            "RESTAURANT_NOT_FOUND",
            "Restaurant not found in delivery city",
        )

    policy = search_policy(
        profile,
        cart,
        filters,
    )

    matches = matching_dishes(
        db,
        profile,
        filters,
        policy,
        restaurant_id,
    )

    dishes = sorted(
        [dish for _, dish in matches],
        key=dish_sort_key,
    )

    limited = dishes[:filters.limit]

    return MenuResponse(
        restaurant=restaurant_response(
            profile,
            restaurant,
        ),
        dishes=limited,
        count=len(limited),
        total_matches=len(dishes),
        policy=policy,
    )


# ========================================================
# RETRIEVE CART ITEMS
# ========================================================

def get_cart_items(db, cart):

    items = db.scalars(
        select(CartItem).where(
            CartItem.cart_id == cart.id
        )
    ).all()

    if any(
        item.added_by_user_id != cart.user_id
        for item in items
    ):
        raise CommerceError(
            409,
            "CART_OWNERSHIP_ERROR",
            "Personal cart ownership check failed",
        )

    return {
        item.dish_id: item
        for item in items
    }


def quantities_from_items(items):

    return {
        dish_id: item.quantity
        for dish_id, item in items.items()
    }


# ========================================================
# VALIDATE COMPLETE CART
# ========================================================

def build_cart_response(
    db,
    profile,
    cart,
    quantities,
    constraints,
):

    policy = effective_policy(
        profile,
        constraints,
    )

    lines = []
    violations = []

    subtotal = 0
    total_quantity = 0
    maximum_eta = 0

    if quantities:

        statement = (
            select(Dish, Restaurant)
            .join(
                Restaurant,
                Dish.restaurant_id == Restaurant.id,
            )
            .where(
                Dish.id.in_(list(quantities))
            )
        )

        catalogue = {
            dish.id: (dish, restaurant)
            for dish, restaurant in db.execute(statement)
        }

        for dish_id, quantity in sorted(
            quantities.items()
        ):

            if dish_id not in catalogue:
                raise CommerceError(
                    404,
                    "DISH_NOT_FOUND",
                    f"Dish {dish_id} not found",
                )

            dish, restaurant = catalogue[dish_id]

            if not 1 <= quantity <= 99:

                violations.append(
                    Violation(
                        code="INVALID_QUANTITY",
                        message="Dish quantity must be 1 to 99",
                        dish_id=dish_id,
                    )
                )

            response = dish_response(
                profile,
                restaurant,
                dish,
            )

            violations.extend(
                dish_violations(
                    profile,
                    restaurant,
                    dish,
                    policy,
                    eta_minutes=response.eta_minutes,
                )
            )

            line_total = dish.price * quantity

            subtotal += line_total

            total_quantity += quantity

            maximum_eta = max(
                maximum_eta,
                response.eta_minutes,
            )

            lines.append(
                CartLine(
                    dish=response,
                    restaurant_name=restaurant.name,
                    quantity=quantity,
                    line_total=line_total,
                )
            )

    if total_quantity > MAX_CART_QUANTITY:

        violations.append(
            Violation(
                code="CART_QUANTITY_LIMIT",
                message="Maximum cart quantity is 100",
            )
        )

    delivery_fee = 0

    total = subtotal + delivery_fee

    violations.extend(
        budget_violations(
            total,
            policy,
        )
    )

    return CartResponse(
        cart_id=cart.id,
        version=cart.version,
        items=lines,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=total,

        item_count=total_quantity,
        eta_minutes=maximum_eta,

        constraints=constraints,
        policy=policy,

        remaining_budget=policy.budget - total,

        requires_extra_confirmation=(
            total > settings.high_value_order_threshold
        ),

        checkout_ready=(
            bool(lines) and not violations
        ),

        violations=violations,
    )


# ========================================================
# VIEW CART
# ========================================================

def view_cart(
    db,
    user_id,
) -> CartResponse:

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    items = get_cart_items(
        db,
        cart,
    )

    return build_cart_response(
        db,
        profile,
        cart,
        quantities_from_items(items),
        get_cart_constraints(cart),
    )


# ========================================================
# ATOMIC CART MODIFICATION
# ========================================================

def apply_cart_changes(
    db,
    profile,
    cart,
    existing_items,
    desired_quantities,
    constraints,
    require_valid_cart=True,
) -> CartResponse:

    proposed = build_cart_response(
        db,
        profile,
        cart,
        desired_quantities,
        constraints,
    )

    if require_valid_cart and proposed.violations:

        raise CommerceError(
            409,
            "CART_CONSTRAINT_VIOLATION",
            "Cart modification violates ordering constraints",
            proposed.violations,
        )

    # Remove or update existing items.

    for dish_id, item in existing_items.items():

        if dish_id not in desired_quantities:
            db.delete(item)

        else:
            item.quantity = desired_quantities[dish_id]

    # Insert new items.

    for dish_id, quantity in desired_quantities.items():

        if dish_id not in existing_items:

            db.add(
                CartItem(
                    cart_id=cart.id,
                    dish_id=dish_id,
                    added_by_user_id=cart.user_id,
                    quantity=quantity,
                )
            )

    cart.constraints = constraints.model_dump(
        mode="json",
        exclude_none=True,
    )

    cart.version += 1

    # Invalidate existing order confirmations.

    db.execute(
        update(Confirmation)
        .where(
            Confirmation.cart_id == cart.id,
            Confirmation.consumed_at.is_(None),
            Confirmation.invalidated_at.is_(None),
        )
        .values(
            invalidated_at=datetime.now(timezone.utc)
        )
    )

    proposed.version = cart.version

    db.commit()

    return proposed


# ========================================================
# ADD ITEM
# ========================================================

def add_to_cart(
    db,
    user_id,
    payload: AddToCartInput,
) -> CartResponse:

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    items = get_cart_items(db, cart)

    quantities = quantities_from_items(items)

    quantities[payload.dish_id] = (
        quantities.get(payload.dish_id, 0)
        + payload.quantity
    )

    constraints = merge_constraints(
        get_cart_constraints(cart),
        payload.constraints,
    )

    return apply_cart_changes(
        db,
        profile,
        cart,
        items,
        quantities,
        constraints,
    )


# ========================================================
# UPDATE QUANTITY
# ========================================================

def update_cart_quantity(
    db,
    user_id,
    dish_id,
    payload: UpdateQuantityInput,
) -> CartResponse:

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    items = get_cart_items(db, cart)

    if dish_id not in items:

        raise CommerceError(
            404,
            "CART_ITEM_NOT_FOUND",
            "Dish is not in your personal cart",
        )

    quantities = quantities_from_items(items)

    previous = quantities[dish_id]

    if payload.quantity == 0:
        quantities.pop(dish_id)

    else:
        quantities[dish_id] = payload.quantity

    constraints = merge_constraints(
        get_cart_constraints(cart),
        payload.constraints,
    )

    return apply_cart_changes(
        db,
        profile,
        cart,
        items,
        quantities,
        constraints,

        require_valid_cart=(
            payload.quantity > previous
        ),
    )


# ========================================================
# REMOVE ITEM
# ========================================================

def remove_from_cart(
    db,
    user_id,
    dish_id,
):

    return update_cart_quantity(
        db,
        user_id,
        dish_id,
        UpdateQuantityInput(quantity=0),
    )


# ========================================================
# SWAP DISH
# ========================================================

def swap_cart_dish(
    db,
    user_id,
    payload: SwapDishInput,
):

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    items = get_cart_items(db, cart)

    if payload.old_dish_id not in items:

        raise CommerceError(
            404,
            "CART_ITEM_NOT_FOUND",
            "Original dish is not in your cart",
        )

    if payload.old_dish_id == payload.new_dish_id:

        raise CommerceError(
            422,
            "SAME_DISH",
            "Choose a different replacement dish",
        )

    quantities = quantities_from_items(items)

    original_quantity = quantities.pop(
        payload.old_dish_id
    )

    replacement_quantity = (
        payload.quantity
        if payload.quantity is not None
        else original_quantity
    )

    quantities[payload.new_dish_id] = (
        quantities.get(
            payload.new_dish_id, 0
        )
        + replacement_quantity
    )

    constraints = merge_constraints(
        get_cart_constraints(cart),
        payload.constraints,
    )

    return apply_cart_changes(
        db,
        profile,
        cart,
        items,
        quantities,
        constraints,
    )


# ========================================================
# APPLY TEMPORARY RESTRICTIONS
# ========================================================

def set_cart_constraints(
    db,
    user_id,
    requested: CartConstraints,
):

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    items = get_cart_items(db, cart)

    constraints = merge_constraints(
        get_cart_constraints(cart),
        requested,
    )

    return apply_cart_changes(
        db,
        profile,
        cart,
        items,
        quantities_from_items(items),
        constraints,
        require_valid_cart=False,
    )


# ========================================================
# CLEAR CART
# ========================================================

def clear_cart(
    db,
    user_id,
    reset_constraints=False,
):

    profile, cart = load_context(
        db,
        user_id,
        lock=True,
    )

    items = get_cart_items(db, cart)

    constraints = (
        CartConstraints()
        if reset_constraints
        else get_cart_constraints(cart)
    )

    return apply_cart_changes(
        db,
        profile,
        cart,
        items,
        {},
        constraints,
        require_valid_cart=False,
    )