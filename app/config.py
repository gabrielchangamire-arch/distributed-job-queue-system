from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"

    local_mode: bool = True

    max_retries: int = 3
    worker_poll_interval_seconds: int = 2
    worker_visibility_timeout_seconds: int = 60

    aws_region: str = "us-west-2"
    sqs_queue_url: str | None = None
    dynamodb_table: str = "jobs"


@lru_cache
def get_settings() -> Settings:
    return Settings()
