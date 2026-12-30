from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str
    master_encryption_key: str
    redis_url: str
    require_rag_approval: bool = False
    mcp_timeout_seconds: int = 30
    allow_mcp_stdio: bool = False
    allow_mcp_private_urls: bool = False
    sandbox_timeout_seconds: int = 5

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()