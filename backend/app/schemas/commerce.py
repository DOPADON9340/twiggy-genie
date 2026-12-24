from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.schemas.auth import (
    Diet,
    City,
    Allergen,
    ALLERGEN_ALIASES,
    CITY_ALIASES,
    DIET_ALIASES,
)


VegType = Literal["veg", "egg", "nonveg"]


class CartConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: Diet | None = None

    exclude_allergens: list[Allergen] = Field(
        default_factory=list
    )

    budget: int | None = Field(
        default=None, gt=0, le=1_000_000, strict=True
    )

    max_eta_minutes: int | None = Field(
        default=None, gt=0, le=180, strict=True
    )

    @field_validator("diet", mode="before")
    @classmethod
    def normalize_diet(cls, value):
        if isinstance(value, str):
            return DIET_ALIASES.get(
                value.strip().casefold(),
                value,
            )
        return value

    @field_validator("exclude_allergens", mode="before")
    @classmethod
    def normalize_allergens(cls, values):
        if not isinstance(values, list):
            raise ValueError("Allergens must be a list")

        result = set()

        for value in values:
            if not isinstance(value, str):
                raise ValueError("Allergens must be strings")

            key = (
                value.strip()
                .casefold()
                .replace(" ", "_")
                .replace("-", "_")
            )

            if key not in ALLERGEN_ALIASES:
                raise ValueError(
                    f"Unsupported allergen: {value}"
                )

            result.update(ALLERGEN_ALIASES[key])

        return sorted(result)


class EffectivePolicy(BaseModel):
    diet: Diet
    allergens: list[Allergen]
    budget: int
    max_eta_minutes: int | None = None


# ========================================================
# RESTAURANT SEARCH INPUT
# ========================================================

class SearchFilters(CartConstraints):
    city: City | None = None

    query: str | None = Field(
        default=None, max_length=150
    )

    cuisine: str | None = Field(
        default=None, max_length=100
    )

    veg_type: VegType | None = None
    jain_friendly: bool | None = None

    min_price: int | None = Field(
        default=None, ge=0
    )

    max_price: int | None = Field(
        default=None, gt=0
    )

    min_rating: float | None = Field(
        default=None, ge=0, le=5
    )

    min_dish_rating: float | None = Field(
        default=None, ge=0, le=5
    )

    min_spice_level: int | None = Field(
        default=None, ge=0, le=5
    )

    max_spice_level: int | None = Field(
        default=None, ge=0, le=5
    )

    quantity: int = Field(
        default=1, ge=1, le=99
    )

    limit: int = Field(
        default=20, ge=1, le=50
    )

    @field_validator("city", mode="before")
    @classmethod
    def normalize_city(cls, value):
        if isinstance(value, str):
            return CITY_ALIASES.get(
                value.strip().casefold(),
                value,
            )
        return value

    @model_validator(mode="after")
    def validate_ranges(self):
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("Invalid price range")

        if (
            self.min_spice_level is not None
            and self.max_spice_level is not None
            and self.min_spice_level > self.max_spice_level
        ):
            raise ValueError("Invalid spice range")

        return self


# ========================================================
# CART INPUTS
# ========================================================

class AddToCartInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(pattern=r"^D\d{4}$")

    quantity: int = Field(
        default=1, ge=1, le=99, strict=True
    )

    constraints: CartConstraints = Field(
        default_factory=CartConstraints
    )


class UpdateQuantityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(
        ge=0, le=99, strict=True
    )

    constraints: CartConstraints = Field(
        default_factory=CartConstraints
    )


class SwapDishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    old_dish_id: str = Field(pattern=r"^D\d{4}$")
    new_dish_id: str = Field(pattern=r"^D\d{4}$")

    quantity: int | None = Field(
        default=None, ge=1, le=99, strict=True
    )

    constraints: CartConstraints = Field(
        default_factory=CartConstraints
    )


# ========================================================
# RESTAURANT OUTPUTS
# ========================================================

class RestaurantResponse(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    price_band: int
    distance_km: float


class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class RestaurantMatch(BaseModel):
    restaurant: RestaurantResponse
    matching_dish_count: int
    matched_dishes: list[DishResponse]


class RestaurantSearchResponse(BaseModel):
    count: int
    total_matches: int
    results: list[RestaurantMatch]
    policy: EffectivePolicy


class MenuResponse(BaseModel):
    restaurant: RestaurantResponse
    dishes: list[DishResponse]
    count: int
    total_matches: int
    policy: EffectivePolicy


# ========================================================
# CART OUTPUTS
# ========================================================

class Violation(BaseModel):
    code: str
    message: str
    dish_id: str | None = None


class CartLine(BaseModel):
    dish: DishResponse
    restaurant_name: str
    quantity: int
    line_total: int


class CartResponse(BaseModel):
    cart_id: UUID
    version: int
    items: list[CartLine]

    subtotal: int
    delivery_fee: int
    total: int

    item_count: int
    eta_minutes: int

    constraints: CartConstraints
    policy: EffectivePolicy

    remaining_budget: int
    requires_extra_confirmation: bool
    checkout_ready: bool

    violations: list[Violation]