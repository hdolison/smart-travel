from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EXPERT_", extra="ignore")

    internal_token: str = ""

    siliconflow_base_url: str = "https://api.siliconflow.cn"
    siliconflow_api_key: str = ""
    model: str = "deepseek-ai/DeepSeek-V4.1-Flash"
    compress_model: str = "Qwen/Qwen2.5-7B-Instruct"
    temperature: float = 0.7
    max_output_tokens: int = 8192
    tool_compress_enabled: bool = True
    tool_compress_max_tokens: int = 4096
    train_mcp_url: str = "http://train-mcp:8080"
    amap_mcp_url: str = "https://mcp.amap.com"
    amap_mcp_key: str = ""
    openmeteo_mcp_enabled: bool = False
    openmeteo_mcp_url: str = "http://openmeteo-mcp:8000/mcp"
    rollinggo_mcp_enabled: bool = False
    rollinggo_mcp_url: str = "https://mcp.rollinggo.cn"
    rollinggo_mcp_endpoint: str = "/mcp"
    rollinggo_mcp_token: str = ""

    china_travel_kit_url: str = "http://china-travel-kit:8765"
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_api_key: str = ""
    search_provider: str = "deepseek"

    mcp_timeout_seconds: float = 20.0
    http_timeout_seconds: float = 20.0
    expert_timeout_seconds: float = 40.0
    long_expert_timeout_seconds: float = 90.0
    search_expert_timeout_seconds: float = 30.0
    plan_timeout_seconds: float = 8.0
    default_deadline_seconds: int = 170

    max_tool_calls: int = 26
    max_search_calls: int = 3
    max_fetch_calls: int = 3
    tool_result_max_chars: int = 8000
    max_expert_iterations: int = 6
    max_total_tokens: int = 200000
    max_history_messages: int = 20
    sse_heartbeat_seconds: float = 10.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
