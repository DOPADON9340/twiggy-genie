import re

from app.schemas.auth import ALLERGEN_ALIASES


APPROVAL_MESSAGES = {
    "yes",
    "yes please",
    "yes confirm",
    "yes place order",
    "confirm",
    "confirm order",
    "place order",
    "place the order",
    "proceed",
    "haan",
    "han",
    "ha",
    "haan kar do",
    "haan order kar do",
    "order kar do",
    "confirm kar do",
    "हाँ",
}


REJECTION_MESSAGES = {
    "no",
    "no thanks",
    "not now",
    "cancel",
    "dont order",
    "do not order",
    "nahi",
    "nahi chahiye",
    "नहीं",
}


VAGUE_MESSAGES = {
    "order food",
    "order something",
    "get me food",
    "i am hungry",
    "im hungry",
    "food",
    "something to eat",
    "something nice",
    "make it two",
    "do kar do",
    "mujhe bhook lagi hai",
    "kuch khana hai",
}


def normalize_message(message: str) -> str:

    return re.sub(
        r"[^\w\u0900-\u097F]+",
        " ",
        message.casefold(),
    ).strip()


def is_explicit_approval(message: str) -> bool:

    return (
        normalize_message(message)
        in APPROVAL_MESSAGES
    )


def is_rejection(message: str) -> bool:

    return (
        normalize_message(message)
        in REJECTION_MESSAGES
    )


def is_vague_request(message: str) -> bool:

    return (
        normalize_message(message)
        in VAGUE_MESSAGES
    )


def is_cancel_request(message: str) -> bool:

    normalized = normalize_message(message)

    return bool(
        re.search(
            r"^(please )?cancel\b"
            r"|^i want to cancel\b"
            r"|^i need to cancel\b"
            r"|cancel kar do\b"
            r"|order cancel karo\b",
            normalized,
        )
    )


def extract_constraints(message: str):

    """
    Extract commonly expressed food restrictions
    before Gemini is allowed to modify the cart.

    Returns:
        constraints: dict
        blocker: str | None
    """

    text = message.casefold()

    normalized = text.replace("-", " ")

    constraints = {}

    # --------------------------------------
    # DIET
    # --------------------------------------

    if (
        re.search(r"\bjain\b", normalized)
        and not re.search(
            r"\b(?:non|not)\s+jain\b",
            normalized,
        )
    ):
        constraints["diet"] = "jain"

    elif (
        re.search(
            r"\b(?:vegetarian|veg)\b",
            normalized,
        )
        and not re.search(
            r"\b(?:non\s*veg|non\s*vegetarian"
            r"|not\s+vegetarian|not\s+veg)\b",
            normalized,
        )
    ):
        constraints["diet"] = "veg"

    elif re.search(
        r"\b(?:eggetarian|eggitarian)\b",
        normalized,
    ):
        constraints["diet"] = "eggetarian"

    # --------------------------------------
    # ALLERGENS
    # --------------------------------------

    allergy_cue = re.search(
        r"\b(?:no|without|avoid|allergic to"
        r"|allergy to|allergies to"
        r"|free of|allergens?|bina)\b",
        normalized,
    )

    allergy_statement = re.search(
        r"\b(?:allergic|allergy|allergies)\b",
        normalized,
    )

    detected_allergens = set()

    aliases = {
        **ALLERGEN_ALIASES,
        "moongfali": ["peanut"],
        "mungfali": ["peanut"],
        "moongphali": ["peanut"],
        "doodh": ["dairy"],
        "anda": ["egg"],
        "groundnut": ["peanut"],
        "groundnuts": ["peanut"],
    }

    for alias, canonical in aliases.items():

        term = alias.replace("_", " ")

        mentioned = re.search(
            rf"\b{re.escape(term)}\b",
            normalized,
        )

        free_from = re.search(
            rf"\b{re.escape(term)}\s+free\b",
            normalized,
        )

        excluded = re.search(
            rf"\b{re.escape(term)}\s+(?:nahi|nahin|mat|se allergy)\b", normalized
        )
        if mentioned and (allergy_cue or free_from or excluded):

            detected_allergens.update(canonical)

    if detected_allergens:

        constraints["exclude_allergens"] = sorted(
            detected_allergens
        )

    # These allergens are not reliably represented
    # in the supplied catalogue metadata.

    unsupported = re.search(
        r"\b(?:fish|sesame|mustard|celery"
        r"|sulphites?|sulfites?|lupin)\b",
        normalized,
    )

    if allergy_statement and unsupported:

        return constraints, (
            "The catalogue cannot reliably verify that "
            "allergy. I won't add or order food that "
            "I cannot verify as compatible."
        )

    if allergy_statement and not detected_allergens:

        return constraints, (
            "Which allergen must I avoid? I need to "
            "know before selecting food."
        )

    # --------------------------------------
    # BUDGET
    # --------------------------------------

    budget_values = []

    pattern = (
        r"(?:\bbudget(?:\s+(?:is|of))?\s*[:=]?"
        r"|\b(?:under|below|within|up to"
        r"|less than|at most|maximum"
        r"|not more than)\s*)"
        r"\s*(?:₹|rs\.?|inr)?\s*"
        r"(\d[\d,]*)"
    )

    for match in re.finditer(pattern, text):

        suffix = text[match.end():].strip()

        if re.match(
            r"^(?:minutes?|mins?|min|hours?"
            r"|people|persons|items?)\b",
            suffix,
        ):
            continue

        value = int(
            match.group(1).replace(",", "")
        )

        if re.match(r"(?:under|below|less than)\b", match.group(0)):
            value -= 1
            if value < 1:
                return constraints, "Please choose a higher budget."
        if 0 < value <= 1_000_000:

            budget_values.append(value)

    # Hinglish budget expressions.
    hinglish_budget = re.search(
        r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*)"
        r"\s*(?:rupees?|rupaye)?\s*"
        r"se kam\b",
        text,
    )

    if hinglish_budget:

        value = int(
            hinglish_budget.group(1).replace(",", "")
        ) - 1
        if value < 1:
            return constraints, "Please choose a higher budget."

        if 0 < value <= 1_000_000:

            budget_values.append(value)

    if budget_values:

        constraints["budget"] = min(
            budget_values
        )

    # --------------------------------------
    # DELIVERY ETA
    # --------------------------------------

    eta_matches = re.findall(
        r"\b(?:within|under|in|at most"
        r"|less than|up to)\s*"
        r"(\d{1,3})\s*"
        r"(?:minutes?|mins?|min)\b",
        normalized,
    )

    eta_matches += re.findall(
        r"\b(\d{1,3})\s*"
        r"(?:minutes?|mins?|min)\s*"
        r"(?:mein|me|max)\b",
        normalized,
    )

    valid_eta = [
        int(value)
        for value in eta_matches
        if 0 < int(value) <= 180
    ]

    if valid_eta:

        constraints["max_eta_minutes"] = min(
            valid_eta
        )

    return constraints, None
