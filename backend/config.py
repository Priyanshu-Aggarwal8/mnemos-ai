from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from pydantic_settings import BaseSettings, SettingsConfigDict


def _normalize_db_url(raw: str, *, for_asyncpg: bool) -> str:
    url = (raw or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if for_asyncpg and url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    if not for_asyncpg and url.startswith("postgresql+asyncpg://"):
        url = "postgresql://" + url[len("postgresql+asyncpg://"):]

    parts = urlsplit(url)
    if not parts.query:
        return url
    params = dict(parse_qsl(parts.query, keep_blank_values=True))
    if for_asyncpg:
        params.pop("channel_binding", None)
        if "sslmode" in params and "ssl" not in params:
            sslmode = params.pop("sslmode")
            if sslmode in ("require", "verify-ca", "verify-full"):
                params["ssl"] = "require"
    else:
        if "ssl" in params and "sslmode" not in params:
            ssl_val = params.pop("ssl")
            if ssl_val == "require":
                params["sslmode"] = "require"
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))


def _normalize_redis_url(raw: str) -> str:
    url = (raw or "").strip().strip('"').strip("'")
    for prefix in ("redis-cli -u ", "redis-cli --uri "):
        if url.lower().startswith(prefix):
            url = url[len(prefix):].strip().strip('"').strip("'")
    if url and "://" not in url:
        url = "redis://" + url
    if url.startswith("rediss://"):
        parts = urlsplit(url)
        params = dict(parse_qsl(parts.query, keep_blank_values=True))
        if "ssl_cert_reqs" not in params:
            params["ssl_cert_reqs"] = "CERT_REQUIRED"
            url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))
    return url


class Settings(BaseSettings):
    database_url: str
    master_encryption_key: str
    redis_url: str
    extra_cors_origins: str = ""
    firebase_credentials_json: Optional[str] = None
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

    @property
    def async_database_url(self) -> str:
        return _normalize_db_url(self.database_url, for_asyncpg=True)

    @property
    def sync_database_url(self) -> str:
        return _normalize_db_url(self.database_url, for_asyncpg=False)

    @property
    def normalized_redis_url(self) -> str:
        return _normalize_redis_url(self.redis_url)


settings = Settings()