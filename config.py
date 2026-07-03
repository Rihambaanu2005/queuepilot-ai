import secrets
from typing import List, Union
from pydantic_settings import BaseSettings
from pydantic import AnyHttpUrl, field_validator

class Settings(BaseSettings):
    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "QueuePilot AI"
    
    # 60 minutes * 24 hours * 8 days = 8 days
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    SECRET_KEY: str = "e2c34bc1a78e1bcf8de24a919cf67d4f9bf35a4d678de0b18f0a0d922bc961cd" # Fallback secure default
    
    # PostgreSQL by default, with SQLite fallback logic handled in database.py
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/queuepilot"

    # CORS Origins (JSON-serialized string of list)
    BACKEND_CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000", "http://127.0.0.1:3000"]

    class Config:
        case_sensitive = True
        env_file = ".env"

settings = Settings()
