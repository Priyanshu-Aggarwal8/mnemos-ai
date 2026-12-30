from typing import Optional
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
    embedroute_url: Optional[str] = None
    embedroute_api_key: Optional[str] = None
    embedroute_model: str = "bge-small-en-v1.5"
    embedroute_dimensions: int = 384
    embedroute_timeout_seconds: float = 30.0
    embedroute_rerank_enabled: bool = False
    embedroute_rerank_candidates: int = 20
    embedroute_rerank_top_n: int = 3
    embedroute_routing_enabled: bool = False
    embedroute_gateway_enabled: bool = False
    embedroute_models_dir: str = r"D:\EmbedRoute\models"
    local_dev_auth: bool = False
    local_dev_email: str = "dev@mnemos.local"
    local_dev_org_name: str = "Local Dev Workspace"
    nvidia_nim_base_url: str = "https://integrate.api.nvidia.com/v1"
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    llm_timeout_seconds: float = 120.0
    llm_max_tokens: int = 192

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()