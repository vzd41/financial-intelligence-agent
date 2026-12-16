from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )

    openai_api_key: str = ""
    openai_model: str = "gpt-6"

    finnhub_api_key: str = ""
    tavily_api_key: str = ""

    database_url: str = (
        "postgresql://postgres:postgres@localhost:5432/financial_intel"
    )

    search_max_concurrency: int = 4
    search_requests_per_minute: int = 5
    search_requests_per_day: int = 20


settings = Settings()
