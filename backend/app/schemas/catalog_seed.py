from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


Allergen = Literal[
    "dairy",
    "gluten",
    "soy",
    "peanut",
    "tree_nut",
    "egg",
    "shellfish",
]


City = Literal[
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Pune",
    "Chennai",
]


class RestaurantSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^R\d{3}$")
    name: str
    city: City
    cuisine: str
    description: str

    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)

    rating: float = Field(ge=0, le=5)

    open_hours: str
    is_open: bool

    price_band: int = Field(gt=0)


class DishSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^D\d{4}$")

    restaurant_id: str = Field(pattern=r"^R\d{3}$")

    name: str

    veg_type: Literal["veg", "nonveg", "egg"]

    jain_friendly: bool

    spice_level: int = Field(ge=0, le=5)

    allergens: list[Allergen]

    price: int = Field(gt=0)

    prep_minutes: int = Field(gt=0)

    rating: float = Field(ge=0, le=5)