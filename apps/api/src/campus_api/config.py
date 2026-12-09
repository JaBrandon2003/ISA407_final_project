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
    milvus_collection: str = "knowledge_chunks"

    s3_endpoint: str = "http://127.0.0.1:8333"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket_files: str = "campus-files"
    s3_region: str = "us-east-1"

    redis_url: str = "redis://127.0.0.1:6379/0"

    # 鉴权：配置 jwt_secret 后启用注册/登录；为空时保留开发用户直连模式
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7
    dev_user_id: str = "dev-user"
    admin_token: str = ""
    # 内部服务调用（Agent → 知识库只读接口）的共享令牌；为空则关闭该通道
    internal_token: str = ""

    # 注册验证码邮件（QQ 邮箱 SMTP）
    smtp_host: str = "smtp.qq.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_sender_name: str = "校园助手"
    verification_code_ttl_minutes: int = 10
    verification_code_cooldown_seconds: int = 60
    verification_code_hourly_limit: int = 5

    # 上传与限流
    max_upload_bytes: int = 20 * 1024 * 1024
    session_upload_limit: int = 200 * 1024 * 1024
    rate_limit_per_minute: int = 20
    chat_concurrency: int = 2

    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "qwen4-max"
    llm_model_fallback: str = "qwen3.7-plus"
    embedding_model: str = "text-embedding-v4"
    embedding_dim: int = 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
