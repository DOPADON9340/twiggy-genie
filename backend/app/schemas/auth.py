from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)


Diet = Literal["veg", "nonveg", "jain", "eggetarian"]

City = Literal[
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Pune",
    "Chennai",
]

Allergen = Literal[
    "dairy",
    "gluten",
    "soy",
    "peanut",
    "tree_nut",
    "egg",
    "shellfish",
]


CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "hyderabad": "Hyderabad",
    "pune": "Pune",
    "chennai": "Chennai",
}


DIET_ALIASES = {
    "veg": "veg",
    "vegetarian": "veg",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non-vegetarian": "nonveg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "egg": "eggetarian",
}


ALLERGEN_ALIASES = {
    "dairy": ["dairy"],
    "milk": ["dairy"],
    "gluten": ["gluten"],
    "soy": ["soy"],
    "soya": ["soy"],
    "peanut": ["peanut"],
    "peanuts": ["peanut"],
    "groundnut": ["peanut"],
    "groundnuts": ["peanut"],
    "tree_nut": ["tree_nut"],
    "tree_nuts": ["tree_nut"],
    "nuts": ["peanut", "tree_nut"],
    "egg": ["egg"],
    "eggs": ["egg"],
    "shellfish": ["shellfish"],
    "prawn": ["shellfish"],
    "prawns": ["shellfish"],
    "shrimp": ["shellfish"],
    "crab": ["shellfish"],
}


# =========================================================
# COMMON PROFILE FIELDS
# =========================================================

class ProfileFields(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    city: City
    diet: Diet
    allergens: list[Allergen]

    budget: int = Field(
        strict=True,
        gt=0,
        le=1_000_000,
    )

    @field_validator("city", mode="before")
    @classmethod
    def normalize_city(cls, value):
        if isinstance(value, str):
            key = value.strip().casefold()
            return CITY_ALIASES.get(key, value)

        return value

    @field_validator("diet", mode="before")
    @classmethod
    def normalize_diet(cls, value):
        if isinstance(value, str):
            key = value.strip().casefold()
            return DIET_ALIASES.get(key, value)

        return value

    @field_validator("allergens", mode="before")
    @classmethod
    def normalize_allergens(cls, values):
        if not isinstance(values, list):
            raise ValueError("Allergens must be a list")

        normalized = set()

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

            normalized.update(ALLERGEN_ALIASES[key])

        return sorted(normalized)


# =========================================================
# SIGNUP AND PROFILE UPDATE
# =========================================================

class ProfileInput(ProfileFields):
    address: str = Field(
        min_length=3,
        max_length=500,
    )

    lat: float | None = Field(
        default=None,
        ge=-90,
        le=90,
    )

    lng: float | None = Field(
        default=None,
        ge=-180,
        le=180,
    )

    @model_validator(mode="after")
    def validate_coordinates(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError(
                "Latitude and longitude must be provided together"
            )

        return self


class SignupInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    name: str = Field(
        min_length=1,
        max_length=100,
    )

    email: EmailStr

    password: SecretStr = Field(
        min_length=12,
        max_length=128,
    )

    profile: ProfileInput


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    password: SecretStr = Field(
        min_length=1,
        max_length=128,
    )


# =========================================================
# EVALUATOR CONTRACT
# =========================================================

class EvalTokenInput(ProfileFields):
    pass


class EvalTokenResponse(BaseModel):
    token: str


# =========================================================
# API RESPONSE SCHEMAS
# =========================================================

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    email: str
    is_eval_user: bool


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID

    city: City
    address: str

    lat: float | None
    lng: float | None

    diet: Diet
    allergens: list[Allergen]

    budget: int


class AccountResponse(BaseModel):
    user: UserResponse
    profile: ProfileResponse


class AuthResponse(AccountResponse):
    token: str
    token_type: Literal["bearer"] = "bearer"
