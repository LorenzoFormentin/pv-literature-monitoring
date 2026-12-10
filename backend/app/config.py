from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class BrokerSettings(BaseSettings):
    """Needed at import time, so it must not require the database settings."""

    redis_url: str = "redis://localhost:6379/0"
    support_enabled: bool = False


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
    azure_openai_endpoint: str = ""  # one resource for both, when no endpoint below is set
    azure_openai_llm_endpoint: str = ""  # the resource root, or the full /openai/v1/responses URL
    azure_openai_embedding_endpoint: str = ""  # the resource root, or the full .../embeddings URL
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
    # Limits of the crawler (ADR 0030): seconds the worker waits for one request to the scraper,
    # list pages read per source in one search, new articles registered per source in one search.
    # Size and number of model calls (ADR 0031): characters of one article sent to the model, and
    # articles screened per search (the others wait for the next search).
    llm_max_input_characters: int = Field(60_000, gt=0)
    screening_max_articles_per_search: int = Field(50, ge=1)
    scraper_page_timeout_seconds: float = Field(300, gt=0)
    search_max_issues_per_source: int = Field(20, ge=1)
    search_max_articles_per_source: int = Field(300, ge=1)
    support_enabled: bool = False
    support_smtp_host: str = ""
    support_smtp_sender: str = ""
    support_smtp_recipient: str = ""
    support_body_limit: int = Field(16384, ge=8192, le=65536)
    support_rate_per_role: int = Field(5, ge=1, le=100)
    support_rate_window_seconds: int = Field(600, ge=1, le=3600)
    support_queue_limit: int = Field(20, ge=1, le=200)

    @property
    def support_mail_configured(self) -> bool:
        return bool(
            self.support_enabled
            and self.support_smtp_host == "mailpit"
            and self.support_smtp_sender == "literature-monitoring@example.invalid"
            and self.support_smtp_recipient == "support@example.invalid"
        )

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
