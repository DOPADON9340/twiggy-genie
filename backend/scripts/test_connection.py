from sqlalchemy import text
from app.database import engine


def test_connection():
    try:
        with engine.connect() as connection:
            result = connection.execute(
                text("SELECT version()")
            )

            print("Database connected successfully!")
            print(result.scalar())

    except Exception:
        print("Database connection failed.")
        raise


if __name__ == "__main__":
    test_connection()