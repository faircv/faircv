"""Configurazione letta dal file .env (vedi .env.example nella radice del repository)."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://faircv:faircv@localhost:5432/faircv"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"  # screening e valutazione finale del colloquio
    gemini_fast_model: str = "gemini-3.5-flash-lite"  # anonimizzazione e domande del colloquio
    gemini_thinking_level: str = "low"  # minimal / low / medium / high; vuoto = predefinito del modello
    interview_max_questions: int = 4

    jwt_secret: str = "dev-secret-change-me"
    jwt_expire_minutes: int = 480
    cv_encryption_key: str = ""

    ghosting_days: int = 30
    scheduler_interval_seconds: int = 3600  # 0 = scheduler automatico spento
    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()
