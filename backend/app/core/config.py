"""Application configuration.

All settings are sourced from environment variables so the same image can be
promoted across environments without rebuilds. Nothing here requires a paid
third-party API: the defaults describe a fully self-hosted deployment.
"""

from __future__ import annotations

from enum import Enum
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import AnyHttpUrl, BeforeValidator, Field, PostgresDsn, computed_field
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _split_csv(value: Any) -> Any:
    """Allow list-valued env vars to be written as comma-separated strings.

    Accepts both forms, so an operator can write either of these in ``.env``::

        CORS_ORIGINS=https://a.example,https://b.example
        CORS_ORIGINS=["https://a.example", "https://b.example"]
    """
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            # JSON form: let pydantic's own list validation handle it.
            import json

            try:
                return json.loads(text)
            except ValueError:
                # Fall through to comma splitting rather than failing outright.
                pass
        return [item.strip() for item in text.split(",") if item.strip()]
    return value


#: A list field that may be written as a plain comma-separated string.
#:
#: ``NoDecode`` is essential. Without it, pydantic-settings tries to ``json.loads``
#: any complex-typed value read from a dotenv file *before* validators run, so
#: ``CORS_ORIGINS=http://localhost:3000`` raises SettingsError and the application
#: cannot start. ``NoDecode`` hands the raw string to :func:`_split_csv` instead.
CsvList = Annotated[list[str], NoDecode, BeforeValidator(_split_csv)]


class LLMProviderName(str, Enum):
    """Available explanation/enrichment backends.

    ``local`` is the default and has zero external dependencies. The remaining
    providers are strictly optional enhancements; the platform's core
    functionality never requires them.
    """

    LOCAL = "local"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"


class VectorBackend(str, Enum):
    CHROMA = "chroma"
    FAISS = "faiss"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---------------------------------------------------------------- general
    PROJECT_NAME: str = "MFT Shiraz Course Recommender"
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"
    API_V1_PREFIX: str = "/api/v1"
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = True

    @computed_field
    @property
    def DEBUG(self) -> bool:
        return self.ENVIRONMENT == "local"

    # ------------------------------------------------------------------- http
    CORS_ORIGINS: CsvList = Field(default_factory=lambda: ["http://localhost:3000"])

    # --------------------------------------------------------------- security
    SECRET_KEY: str = Field(
        default="dev-only-insecure-key-change-me",
        min_length=16,
        description="HMAC key for JWT signing. MUST be overridden in production.",
    )
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_TTL_MINUTES: int = 30
    REFRESH_TOKEN_TTL_DAYS: int = 14
    # Bootstrap administrator, created on first startup if absent.
    FIRST_ADMIN_EMAIL: str = "admin@mftshiraz.local"
    FIRST_ADMIN_PASSWORD: str = "ChangeMe!2024"

    # --------------------------------------------------------------- database
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "mft"
    POSTGRES_PASSWORD: str = "mft"
    POSTGRES_DB: str = "mft_recommender"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DB_ECHO: bool = False

    @computed_field
    @property
    def DATABASE_URL(self) -> str:
        """Async DSN used by the application at runtime."""
        return str(
            PostgresDsn.build(
                scheme="postgresql+asyncpg",
                username=self.POSTGRES_USER,
                password=self.POSTGRES_PASSWORD,
                host=self.POSTGRES_HOST,
                port=self.POSTGRES_PORT,
                path=self.POSTGRES_DB,
            )
        )

    @computed_field
    @property
    def SYNC_DATABASE_URL(self) -> str:
        """Blocking DSN, required by Alembic and background CLI tasks."""
        return self.DATABASE_URL.replace("+asyncpg", "+psycopg")

    # ------------------------------------------------------------------ redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # -------------------------------------------------- wordpress integration
    WP_BASE_URL: AnyHttpUrl = "https://mftshiraz.ir"  # type: ignore[assignment]
    # Discovered empirically: courses are WooCommerce products, not a custom
    # `course` post type. See docs/wordpress-integration.md for the audit.
    WP_PRODUCT_REST_BASE: str = "product"
    WP_CATEGORY_REST_BASE: str = "product_cat"
    WP_PAGE_SIZE: int = 100  # WP hard-caps per_page at 100.
    WP_REQUEST_TIMEOUT_SECONDS: float = 30.0
    WP_MAX_CONCURRENCY: int = 4  # Politeness: never hammer a live institute site.
    WP_MIN_REQUEST_INTERVAL_SECONDS: float = 0.25
    WP_MAX_RETRIES: int = 3
    WP_USER_AGENT: str = "MFTShirazRecommender/1.0 (+https://mftshiraz.ir; sync-bot)"
    # Optional WooCommerce REST credentials. When present the richer wc/v3
    # endpoint is used; when absent the platform falls back to wp/v2 + scraping.
    WC_CONSUMER_KEY: str | None = None
    WC_CONSUMER_SECRET: str | None = None
    # Category slugs whose courses are archived offerings and must never be
    # recommended, only retained for historical analytics.
    WP_ARCHIVED_CATEGORY_SLUGS: CsvList = Field(
        default_factory=lambda: ["دوره-های-برگزاره-شده", "دوره-های-برگزار-شده"]
    )
    SYNC_SCHEDULE_CRON: str = "0 3 * * *"  # Nightly at 03:00 local time.
    SYNC_ENABLED: bool = True

    # -------------------------------------------------------------------- nlp
    # Multilingual sentence encoder with strong Persian support. Runs on CPU,
    # ~120 MB, Apache-2.0 licensed. Fully local, no API key.
    EMBEDDING_MODEL: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    EMBEDDING_DIMENSIONS: int = 384
    EMBEDDING_BATCH_SIZE: int = 16
    EMBEDDING_DEVICE: str = "cpu"
    MODEL_CACHE_DIR: str = "/app/.model_cache"
    # Set true in air-gapped deployments after the model has been baked in.
    HF_OFFLINE: bool = False

    VECTOR_BACKEND: VectorBackend = VectorBackend.CHROMA
    VECTOR_STORE_PATH: str = "/app/.vector_store"
    VECTOR_COLLECTION: str = "courses"

    # --------------------------------------------------------- recommendation
    RECOMMENDATION_TOP_N: int = 5
    # Candidate pool retrieved from the vector index before re-ranking.
    RECOMMENDATION_CANDIDATE_POOL: int = 60
    # Hybrid scoring weights. Validated to sum to 1.0 at startup.
    WEIGHT_SEMANTIC: float = 0.35
    WEIGHT_CONTENT: float = 0.25
    WEIGHT_RULE: float = 0.30
    WEIGHT_POPULARITY: float = 0.10
    # Below this blended score a course is withheld rather than padded in.
    MIN_CONFIDENCE_THRESHOLD: float = 0.30

    # -------------------------------------------------------- optional llm
    LLM_PROVIDER: LLMProviderName = LLMProviderName.LOCAL
    LLM_MODEL: str | None = None
    LLM_API_KEY: str | None = None
    LLM_TIMEOUT_SECONDS: float = 20.0
    # When the optional provider errors or times out, fall back to the
    # deterministic local explainer instead of failing the request.
    LLM_FALLBACK_TO_LOCAL: bool = True

    def validate_runtime(self) -> None:
        """Fail fast on configurations that would misbehave in production."""
        total = (
            self.WEIGHT_SEMANTIC
            + self.WEIGHT_CONTENT
            + self.WEIGHT_RULE
            + self.WEIGHT_POPULARITY
        )
        if abs(total - 1.0) > 1e-6:
            raise ValueError(
                f"Recommendation weights must sum to 1.0, got {total:.4f}. "
                "Adjust WEIGHT_SEMANTIC / WEIGHT_CONTENT / WEIGHT_RULE / WEIGHT_POPULARITY."
            )
        if self.ENVIRONMENT == "production":
            if self.SECRET_KEY == "dev-only-insecure-key-change-me":
                raise ValueError("SECRET_KEY must be set to a unique value in production.")
            if self.FIRST_ADMIN_PASSWORD == "ChangeMe!2024":
                raise ValueError("FIRST_ADMIN_PASSWORD must be changed in production.")
        if self.LLM_PROVIDER is not LLMProviderName.LOCAL and not self.LLM_API_KEY:
            raise ValueError(
                f"LLM_PROVIDER={self.LLM_PROVIDER.value} requires LLM_API_KEY. "
                "Leave LLM_PROVIDER=local to run without any commercial API."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
