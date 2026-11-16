"""应用配置：统一从环境变量与仓库根目录 .env 读取。"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", REPO_ROOT / ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "campus-agent"
    app_env: str = "dev"
    debug: bool = True
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    mongo_uri: str = "mongodb://campus:campus@127.0.0.1:27017/?authSource=admin"
    mongo_db: str = "campus_agent"

    milvus_uri: str = "http://127.0.0.1:19530"

    s3_endpoint: str = "http://127.0.0.1:8333"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket_files: str = "campus-files"
    s3_region: str = "us-east-1"

    redis_url: str = "redis://127.0.0.1:6379/0"

    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
