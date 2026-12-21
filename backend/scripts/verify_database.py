from sqlalchemy import inspect, select, func

from app.database import engine, SessionLocal
from app.models import Restaurant, Dish


def verify_database():
    inspector = inspect(engine)

    tables = inspector.get_table_names()

    expected_tables = {
        "users",
        "profiles",
        "restaurants",
        "dishes",
        "carts",
        "cart_items",
        "confirmations",
        "orders",
        "order_items",
        "order_status_history",
        "conversations",
        "messages",
        "group_orders",
        "group_members",
    }

    missing_tables = expected_tables - set(tables)

    if missing_tables:
        raise AssertionError(
            f"Missing tables: {sorted(missing_tables)}"
        )

    with SessionLocal() as db:
        restaurant_count = db.scalar(
            select(func.count()).select_from(Restaurant)
        )

        dish_count = db.scalar(
            select(func.count()).select_from(Dish)
        )

        orphan_count = db.scalar(
            select(func.count())
            .select_from(Dish)
            .outerjoin(
                Restaurant,
                Dish.restaurant_id == Restaurant.id,
            )
            .where(Restaurant.id.is_(None))
        )

        open_count = db.scalar(
            select(func.count())
            .select_from(Restaurant)
            .where(Restaurant.is_open.is_(True))
        )

        jain_count = db.scalar(
            select(func.count())
            .select_from(Dish)
            .where(Dish.jain_friendly.is_(True))
        )

        assert restaurant_count == 120
        assert dish_count == 3000
        assert orphan_count == 0
        assert open_count == 111
        assert jain_count == 768

        print("All 14 application tables exist")
        print(f"Restaurants: {restaurant_count}")
        print(f"Dishes: {dish_count}")
        print(f"Open restaurants: {open_count}")
        print(f"Closed restaurants: {restaurant_count - open_count}")
        print(f"Jain-friendly dishes: {jain_count}")
        print(f"Orphan dishes: {orphan_count}")

    print("\nALL DATABASE VERIFICATION CHECKS PASSED")


if __name__ == "__main__":
    verify_database()