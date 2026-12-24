from fastapi import APIRouter, Depends

from sqlalchemy.orm import Session

from app.database import get_db

from app.models import User

from app.utils.dependencies import get_current_user

from app.services import commerce

from app.schemas.commerce import (
    SearchFilters,
    RestaurantSearchResponse,
    MenuResponse,
    CartResponse,
    CartConstraints,
    AddToCartInput,
    UpdateQuantityInput,
    SwapDishInput,
)


router = APIRouter(prefix="/api")


@router.post(
    "/restaurants/search",
    response_model=RestaurantSearchResponse,
    tags=["Restaurants"],
)
def search_restaurants_endpoint(
    filters: SearchFilters,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.search_restaurants(
        db,
        current_user.id,
        filters,
    )


@router.get(
    "/restaurants/{restaurant_id}/menu",
    response_model=MenuResponse,
    tags=["Restaurants"],
)
def get_menu_endpoint(
    restaurant_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.get_menu(
        db,
        current_user.id,
        restaurant_id,
        SearchFilters(limit=50),
    )


@router.post(
    "/restaurants/{restaurant_id}/menu",
    response_model=MenuResponse,
    tags=["Restaurants"],
)
def filtered_menu_endpoint(
    restaurant_id: str,
    filters: SearchFilters,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.get_menu(
        db,
        current_user.id,
        restaurant_id,
        filters,
    )


@router.get(
    "/cart",
    response_model=CartResponse,
    tags=["Cart"],
)
def view_cart_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.view_cart(
        db,
        current_user.id,
    )


@router.post(
    "/cart/items",
    response_model=CartResponse,
    tags=["Cart"],
)
def add_cart_item_endpoint(
    payload: AddToCartInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.add_to_cart(
        db,
        current_user.id,
        payload,
    )


@router.put(
    "/cart/items/{dish_id}",
    response_model=CartResponse,
    tags=["Cart"],
)
def update_cart_item_endpoint(
    dish_id: str,
    payload: UpdateQuantityInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.update_cart_quantity(
        db,
        current_user.id,
        dish_id,
        payload,
    )


@router.delete(
    "/cart/items/{dish_id}",
    response_model=CartResponse,
    tags=["Cart"],
)
def remove_cart_item_endpoint(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.remove_from_cart(
        db,
        current_user.id,
        dish_id,
    )


@router.post(
    "/cart/swap",
    response_model=CartResponse,
    tags=["Cart"],
)
def swap_cart_item_endpoint(
    payload: SwapDishInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.swap_cart_dish(
        db,
        current_user.id,
        payload,
    )


@router.put(
    "/cart/constraints",
    response_model=CartResponse,
    tags=["Cart"],
)
def set_constraints_endpoint(
    payload: CartConstraints,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.set_cart_constraints(
        db,
        current_user.id,
        payload,
    )


@router.delete(
    "/cart",
    response_model=CartResponse,
    tags=["Cart"],
)
def clear_cart_endpoint(
    reset_constraints: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return commerce.clear_cart(
        db,
        current_user.id,
        reset_constraints=reset_constraints,
    )