from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class BrokerSettings(BaseSettings):
    """Needed at import time, so it must not require the database settings."""

    redis_url: str = "redis://localhost:6379/0"


class Settings(BaseSettings):
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str
    db_user: str
    db_password: SecretStr
    storage_path: Path = Path("storage")
    ocr_url: str = "http://localhost:5001"
    scraper_url: str = "http://localhost:8001"
    # Demo auth; empty by default because migrations do not need them.
    demo_passphrase: SecretStr = SecretStr("")
    jwt_secret: SecretStr = SecretStr("")

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )
