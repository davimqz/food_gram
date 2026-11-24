from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../infra/.env.example", extra="ignore")

    postgres_user: str = "foodgram"
    postgres_password: str = "foodgram"
    postgres_db: str = "foodgram"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    redis_host: str = "localhost"
    redis_port: int = 6379
    recommendation_stream: str = "foodgram:recommendations"
    recommendation_dead_letter_stream: str = "foodgram:recommendations:dead"
    recommendation_consumer_group: str = "recommendation-workers"
    recommendation_broker: Literal["redis", "rabbitmq"] = "redis"
    rabbitmq_url: str = "amqp://foodgram:foodgram@localhost:5672/"
    recommendation_queue: str = "foodgram.recommendations"
    recommendation_dead_letter_queue: str = "foodgram.recommendations.dead"
    recommendation_publish_timeout: float = Field(default=10.0, gt=0)
    recommendation_reconnect_delay: float = Field(default=2.0, gt=0)
    recommendation_worker_concurrency: int = Field(default=4, ge=1)
    recommendation_process_count: int = Field(default=2, ge=1, le=32)
    recommendation_fault_demo_mode: Literal[
        "none",
        "before_process",
        "after_commit_before_ack",
    ] = "none"
    recommendation_fault_demo_seconds: float = Field(default=0.0, ge=0, le=60)
    recommendation_max_retries: int = Field(default=5, ge=1)
    unsafe_demo_expected_users: int = 0

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def redis_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/0"


settings = Settings()
