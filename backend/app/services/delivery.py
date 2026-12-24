import math

from app.config import settings
from app.models import Profile, Restaurant, Dish


CITY_CENTRES = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Pune": (18.5204, 73.8567),
    "Chennai": (13.0827, 80.2707),
}


EARTH_RADIUS_KM = 6371.0


def haversine_distance(
    lat1: float,
    lng1: float,
    lat2: float,
    lng2: float,
) -> float:

    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)

    delta_lat = math.radians(lat2 - lat1)
    delta_lng = math.radians(lng2 - lng1)

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad)
        * math.cos(lat2_rad)
        * math.sin(delta_lng / 2) ** 2
    )

    a = max(0.0, min(1.0, a))

    c = 2 * math.asin(math.sqrt(a))

    return EARTH_RADIUS_KM * c


def get_delivery_coordinates(
    profile: Profile,
) -> tuple[float, float]:

    if (
        profile.lat is not None
        and profile.lng is not None
    ):
        return profile.lat, profile.lng

    return CITY_CENTRES[profile.city]


def calculate_distance(
    profile: Profile,
    restaurant: Restaurant,
) -> float:

    user_lat, user_lng = get_delivery_coordinates(
        profile
    )

    return haversine_distance(
        user_lat,
        user_lng,
        restaurant.lat,
        restaurant.lng,
    )


def calculate_eta(
    profile: Profile,
    restaurant: Restaurant,
    dish: Dish,
) -> int:

    distance = calculate_distance(
        profile,
        restaurant,
    )

    speed = settings.delivery_speed_kmph

    if speed <= 0:
        raise RuntimeError(
            "Delivery speed must be positive"
        )

    travel_minutes = distance / speed * 60

    return math.ceil(
        dish.prep_minutes + travel_minutes
    )