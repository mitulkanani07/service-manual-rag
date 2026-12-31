from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    gemini_api_key: str = ""
    database_url: str = "postgresql://rag:rag@localhost:5433/rag"

    answer_model: str = "gemini-3.8-flash"
    fast_model: str = "gemini-3.5-flash-lite"
    judge_model: str = "gemini-3.8-flash"
    embed_model: str = "gemini-embedding-2"
    embed_dim: int = 768
    embed_pause_seconds: float = 0.0
    gemini_timeout_seconds: float = 60

    min_rerank_score: int = 2
    demo_mode: bool = False
    frontend_origin: str = "http://localhost:3000"


settings = Settings()
