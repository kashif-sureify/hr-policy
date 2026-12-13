from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "Enterprise HR Policy Agentic RAG Copilot"
    app_version: str = "0.1.0"
    app_env: str = "development"
    openai_api_key: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""
    tavily_api_key: str = ""
    pinecone_api_key: str = ""
    pinecone_index_name: str = "hr-policy"
    pinecone_namespace: str = ""
    embedding_model: str = "gemini-embedding-001"
    openai_model: str = "gpt-4"
    gemini_model: str = "gemini-2.5-flash"
    groq_model: str = "openai/gpt-oss-120b"
    top_k: int = 5
    max_retries: int = 3
    admin_api_key: str = "test-admin-key"
    database_url: str = ""
    upload_dir: str = str(BASE_DIR / "uploads")
    sample_kb_dir: str = str(BASE_DIR / "data" / "sample_kb")
    model_config = SettingsConfigDict(env_file=str(BASE_DIR / ".env"), extra="ignore")
    

@lru_cache()
def get_settings() -> Settings:
    return Settings()