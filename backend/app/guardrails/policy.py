from app.models import Profile, Restaurant, Dish

from app.schemas.commerce import (
    CartConstraints,
    EffectivePolicy,
    Violation,
)

from app.services.delivery import calculate_eta


DIET_STRENGTH = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}


SUPPORTED_ALLERGENS = {
    "dairy",
    "gluten",
    "soy",
    "peanut",
    "tree_nut",
    "egg",
    "shellfish",
}


def stricter_diet(*diets):
    values = [
        diet for diet in diets
        if diet is not None
    ]

    if not values:
        return None

    return max(
        values,
        key=lambda diet: DIET_STRENGTH[diet],
    )


def minimum_limit(*limits):
    values = [
        limit for limit in limits
        if limit is not None
    ]

    return min(values) if values else None


def merge_constraints(
    *constraints: CartConstraints,
) -> CartConstraints:

    allergens = set()

    for constraint in constraints:
        allergens.update(
            constraint.exclude_allergens
        )

    return CartConstraints(
        diet=stricter_diet(
            *(c.diet for c in constraints)
        ),
        exclude_allergens=sorted(allergens),
        budget=minimum_limit(
            *(c.budget for c in constraints)
        ),
        max_eta_minutes=minimum_limit(
            *(c.max_eta_minutes for c in constraints)
        ),
    )


def effective_policy(
    profile: Profile,
    constraints: CartConstraints,
) -> EffectivePolicy:

    return EffectivePolicy(
        diet=stricter_diet(
            profile.diet,
            constraints.diet,
        ),

        allergens=sorted(
            set(profile.allergens)
            | set(constraints.exclude_allergens)
        ),

        budget=minimum_limit(
            profile.budget,
            constraints.budget,
        ),

        max_eta_minutes=constraints.max_eta_minutes,
    )


def diet_allows(
    diet: str,
    dish: Dish,
) -> bool:

    if dish.veg_type not in {
        "veg", "egg", "nonveg"
    }:
        return False

    if diet == "jain":
        return (
            dish.veg_type == "veg"
            and dish.jain_friendly is True
        )

    if diet == "veg":
        return dish.veg_type == "veg"

    if diet == "eggetarian":
        return dish.veg_type in {
            "veg", "egg"
        }

    return diet == "nonveg"


def dish_violations(
    profile: Profile,
    restaurant: Restaurant,
    dish: Dish,
    policy: EffectivePolicy,
    eta_minutes: int | None = None,
) -> list[Violation]:

    violations = []

    def reject(code, message):
        violations.append(
            Violation(
                code=code,
                message=message,
                dish_id=dish.id,
            )
        )

    # CITY CHECK
    if restaurant.city != profile.city:
        reject(
            "CITY_MISMATCH",
            "Restaurant is outside your delivery city",
        )

    # AVAILABILITY CHECK
    if not restaurant.is_open:
        reject(
            "RESTAURANT_CLOSED",
            "This restaurant is currently unavailable",
        )

    # DIET CHECK
    if not diet_allows(policy.diet, dish):
        reject(
            "DIET_VIOLATION",
            f"Dish is incompatible with {policy.diet} diet",
        )

    # ALLERGEN CHECK
    metadata_valid = (
        isinstance(dish.allergens, list)
        and all(
            isinstance(value, str)
            and value in SUPPORTED_ALLERGENS
            for value in dish.allergens
        )
    )

    if not metadata_valid:

        reject(
            "INVALID_ALLERGEN_METADATA",
            "Allergen information cannot be verified",
        )

    else:

        conflicts = (
            set(policy.allergens)
            & set(dish.allergens)
        )

        if conflicts:
            reject(
                "ALLERGEN_VIOLATION",
                "Contains restricted allergens: "
                + ", ".join(sorted(conflicts)),
            )

    # ETA CHECK
    if policy.max_eta_minutes is not None:

        eta = (
            eta_minutes
            if eta_minutes is not None
            else calculate_eta(
                profile,
                restaurant,
                dish,
            )
        )

        if eta > policy.max_eta_minutes:
            reject(
                "ETA_LIMIT_EXCEEDED",
                f"Estimated delivery takes {eta} minutes",
            )

    return violations


def budget_violations(
    total: int,
    policy: EffectivePolicy,
) -> list[Violation]:

    if total <= policy.budget:
        return []

    return [
        Violation(
            code="BUDGET_EXCEEDED",
            message=(
                f"Cart total is Rs. {total}, "
                f"but the budget is Rs. {policy.budget}"
            ),
        )
    ]