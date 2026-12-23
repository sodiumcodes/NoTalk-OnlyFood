from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


# Locate the project root.
# config.py -> core -> app -> backend -> project root
BASE_DIR = Path(__file__).resolve().parents[3]

def split_api_keys(value: str | None) -> list[str]:
    """Return the keys in an API key variable, which may hold several separated by commas."""
    keys = (key.strip() for key in (value or "").split(","))
    return list(dict.fromkeys(key for key in keys if key))


class Settings(BaseSettings):

    # Application settings
    APP_NAME: str = "Cafe Chatbot"
    APP_ENV: str = "development"
    DEBUG: bool = False
    SQL_ECHO: bool = False
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str
    # Frontend configuration allowing both localhost and 127.0.0.1 loopbacks
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # API configuration
    MAX_MESSAGE_LENGTH: int = 500
    # Earlier messages sent to the model with each new one; 0 turns memory off.
    CHAT_HISTORY_LIMIT: int = 8
    CART_MAX_QUANTITY: int = 10

    # Rate limiting configuration (in-memory; assumes a single worker process)
    CHAT_RATE_LIMIT: str = "10/minute"
    CHAT_IP_RATE_LIMIT: str = "120/minute"
    SESSION_RATE_LIMIT: str = "30/minute"
    CART_RATE_LIMIT: str = "30/minute"
    CART_IP_RATE_LIMIT: str = "180/minute"
    ORDER_RATE_LIMIT: str = "20/minute"
    STAFF_LOGIN_RATE_LIMIT: str = "5/minute"

    # Session and order lifecycle configuration
    SESSION_IDLE_TTL_MINUTES: int = 120
    ORDER_CANCEL_WINDOW_SECONDS: int = 120
    ORDER_ALLERGY_EDIT_WINDOW_SECONDS: int = 30
    # A dine-in table stays held by its customer while their order is open, but at most this long.
    TABLE_HOLD_HOURS: int = 2
    
    # Data retention
    RETENTION_DAYS: int = 30

    # Retrieval configuration
    RETRIEVAL_TOP_K: int = 5

    # Today's specials: how many dishes, and whose midnight starts a new day
    SPECIALS_COUNT: int = 4
    CAFE_TIMEZONE: str = "Asia/Kolkata"

    # Embedding configuration
    EMBEDDING_PROVIDER: str 
    EMBEDDING_MODEL: str 
    EMBEDDING_DIM: int = 2048
    EMBEDDING_BATCH_SIZE: int = 10
    # One key, or several separated by commas
    OPENROUTER_API_KEY: str
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"

    # LLM router configuration
    LLM_MODELS_CONFIG: str = "app/config/llm_models.yaml"
    LLM_TEMPERATURE: float = 0.0
    LLM_TIMEOUT_SECONDS: float = 15.0
    PRIMARY_LLM_PROVIDER: str = "groq"
    # One key, or several separated by commas
    GROQ_API_KEY: str | None = None

    # Staff authentication (staff login is disabled until a strong secret is set)
    JWT_SECRET_KEY: str | None = None
    JWT_EXPIRE_MINUTES: int = 480

    # Pydantic settings configuration
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / "backend" / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )

# Create one settings instance for the application
settings = Settings()
