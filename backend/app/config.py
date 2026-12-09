from pathlib import Path

from pydantic import Field, SecretStr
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
    # Azure OpenAI; empty by default: the stack starts without, and a call then says so.
    azure_openai_endpoint: str = ""
    azure_openai_api_key: SecretStr = SecretStr("")
    azure_openai_api_version: str = ""  # the v1 API needs none
    azure_openai_llm_deployment: str = ""
    azure_openai_embedding_deployment: str = ""
    azure_openai_timeout_seconds: float = Field(120, gt=0)
    # Article text goes to the model only when a person has confirmed the data processing agreement
    # and an EU region or Data Zone for the deployment (plan 12, ADR 0014).
    screening_enabled: bool = False
    # Case extraction creates the cases, with patient data. It also needs screening_enabled, and
    # stays off while the fields and the priority rules are placeholders (ADR 0015).
    extraction_enabled: bool = False
    indexing_enabled: bool = False
    qdrant_url: str = "http://localhost:6333"
    article_embedding_space_version: str = "v1"
    case_embedding_space_version: str = "v1"
    case_explanation_enabled: bool = False
    synthetic_clinical_approval_enabled: bool = False
    embedding_dimensions: int = Field(3072, gt=0)
    activity_export_max_interval_days: int = Field(31, gt=0, le=366)
    activity_export_max_pending_per_role: int = Field(8, gt=0, le=100)
    activity_export_max_rows: int = Field(2_000, gt=0, le=10_000)
    activity_export_max_snapshot_bytes: int = Field(2_000_000, gt=0, le=20_000_000)
    activity_export_capture_timeout_ms: int = Field(10_000, gt=0, le=60_000)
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
