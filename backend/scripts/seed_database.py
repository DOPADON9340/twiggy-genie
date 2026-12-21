import json
from collections import Counter
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.database import SessionLocal
from app.models import Restaurant, Dish
from app.schemas.catalog_seed import RestaurantSeed, DishSeed


DATASET_DIR = Path(__file__).resolve().parents[2] / "dataset"

BATCH_SIZE = 500


def load_json(filename):
    path = DATASET_DIR / filename

    if not path.exists():
        raise FileNotFoundError(
            f"Dataset file not found: {path}"
        )

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def validate_dataset(restaurants, dishes):
    restaurant_ids = [restaurant.id for restaurant in restaurants]
    dish_ids = [dish.id for dish in dishes]

    if len(restaurants) != 120:
        raise ValueError(
            f"Expected 120 restaurants, found {len(restaurants)}"
        )

    if len(dishes) != 3000:
        raise ValueError(
            f"Expected 3000 dishes, found {len(dishes)}"
        )

    if len(restaurant_ids) != len(set(restaurant_ids)):
        raise ValueError("Duplicate restaurant IDs detected")

    if len(dish_ids) != len(set(dish_ids)):
        raise ValueError("Duplicate dish IDs detected")

    restaurant_id_set = set(restaurant_ids)

    for dish in dishes:
        if dish.restaurant_id not in restaurant_id_set:
            raise ValueError(
                f"Dish {dish.id} references an unknown restaurant"
            )

    print("Dataset validation successful")


def upsert_records(db, model, records):
    table = model.__table__

    for start in range(0, len(records), BATCH_SIZE):
        batch = records[start:start + BATCH_SIZE]

        statement = insert(table).values(batch)

        update_columns = {
            column.name: statement.excluded[column.name]
            for column in table.columns
            if not column.primary_key
        }

        statement = statement.on_conflict_do_update(
            index_elements=[table.c.id],
            set_=update_columns,
        )

        db.execute(statement)


def seed_database():
    print("=" * 55)
    print("TWIGGY GENIE - DATABASE SEEDING")
    print("=" * 55)

    print(f"Reading dataset from: {DATASET_DIR}")

    raw_restaurants = load_json("restaurants.json")
    raw_dishes = load_json("dishes.json")

    restaurants = [
        RestaurantSeed.model_validate(record)
        for record in raw_restaurants
    ]

    dishes = [
        DishSeed.model_validate(record)
        for record in raw_dishes
    ]

    validate_dataset(restaurants, dishes)

    restaurant_records = [
        restaurant.model_dump()
        for restaurant in restaurants
    ]

    dish_records = [
        dish.model_dump()
        for dish in dishes
    ]

    with SessionLocal.begin() as db:
        print("Seeding restaurants...")

        upsert_records(
            db,
            Restaurant,
            restaurant_records,
        )

        print("Seeding dishes...")

        upsert_records(
            db,
            Dish,
            dish_records,
        )

        restaurant_count = db.scalar(
            select(func.count()).select_from(Restaurant)
        )

        dish_count = db.scalar(
            select(func.count()).select_from(Dish)
        )

        if restaurant_count != 120 or dish_count != 3000:
            raise ValueError(
                "Unexpected database counts. "
                "Seeding transaction will be rolled back."
            )

    print("\nDatabase seeding completed successfully!")
    print(f"Restaurants: {restaurant_count}")
    print(f"Dishes: {dish_count}")

    print("\nRestaurants by city:")

    for city, count in sorted(
        Counter(r.city for r in restaurants).items()
    ):
        print(f"  {city}: {count}")

    print("\nDishes by dietary type:")

    for diet, count in sorted(
        Counter(d.veg_type for d in dishes).items()
    ):
        print(f"  {diet}: {count}")

    print("=" * 55)


if __name__ == "__main__":
    seed_database()
