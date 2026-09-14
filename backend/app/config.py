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
    recommendation_worker_concurrency: int = 4
    recommendation_max_retries: int = 5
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
