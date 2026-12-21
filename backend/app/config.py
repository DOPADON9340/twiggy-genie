from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Twiggy Genie"
    app_env: str = "development"

    database_url: str

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440

    gemini_api_key: str = ""
    gemini_model: str = ""

    frontend_url: str = "http://localhost:5173"
    mcp_server_url: str = "http://localhost:8000/mcp"

    confirmation_expiry_minutes: int = 5
    high_value_order_threshold: int = 2000
    default_budget: int = 500
    delivery_speed_kmph: float = 25.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
