"""Settings, read from environment variables or the .env file in the project root."""

from datetime import timedelta
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://twiggy:twiggy@127.0.0.1:5433/twiggy"
    environment: str = "development"
    public_url: str = "http://127.0.0.1:8000"
    # Genie uses our MCP server over HTTP, like any other client.
    mcp_url: str = "http://127.0.0.1:8000/mcp"
    web_dir: Path = PROJECT_ROOT / "frontend" / "dist"
    data_dir: Path = PROJECT_ROOT / "data"

    bedrock_api_key: str = ""
    bedrock_region: str = "ap-south-1"
    groq_api_key: str = ""
    reasoning_effort: str = "low"
    # After this, Genie uses the free backup model until the next day.
    daily_llm_budget_usd: float = 5

    default_budget: int = 500
    high_value_limit: int = 2000
    high_value_window: timedelta = timedelta(minutes=30)
    confirmation_ttl: timedelta = timedelta(minutes=10)
    session_ttl: timedelta = timedelta(days=7)
    mcp_token_ttl: timedelta = timedelta(days=30)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


settings = Settings()
