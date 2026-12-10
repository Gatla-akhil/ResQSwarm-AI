from functools import lru_cache
import os
from typing import List
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "ResQSwarm AI"
    APP_ENV: str = "production"
    APP_MODE: str = "live"  # demo | live
    DEBUG: bool = False

    SECRET_KEY: str = "dev-resqswarm-change-me-in-production-min-32-chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    DATABASE_URL: str = "sqlite:///./resqswarm.db"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # External APIs
    OPEN_METEO_BASE_URL: str = "https://api.open-meteo.com/v1"
    WEATHER_ALERT_FEED_URL: str = ""

    ROUTING_PROVIDER: str = "osrm"  # osrm | custom
    OSRM_BASE_URL: str = "https://router.project-osrm.org"
    CUSTOM_ROUTING_URL: str = ""
    CUSTOM_ROUTING_API_KEY: str = ""

    AI_PROVIDER: str = "deterministic"  # deterministic | gemini | openai
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    TRANSLATION_PROVIDER: str = "builtin"  # builtin | google | openai | gemini
    GOOGLE_TRANSLATE_API_KEY: str = ""

    GPS_PROVIDER: str = "simulator"  # simulator | webhook
    GPS_API_URL: str = ""
    GPS_API_KEY: str = ""

    EMAIL_PROVIDER: str = "console"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = "alerts@resqswarm.local"

    SMS_PROVIDER: str = "console"
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_FROM_NUMBER: str = ""

    # Agent Orchestration Safety Limits
    AGENT_MAX_STEPS: int = 20
    AGENT_TIMEOUT_SECONDS: int = 45
    AGENT_MAX_RETRIES: int = 2

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _configure_vercel_defaults(self):
        # Vercel serverless filesystem is read-only outside /tmp
        if os.getenv("VERCEL") and self.DATABASE_URL == "sqlite:///./resqswarm.db":
            self.DATABASE_URL = "sqlite:////tmp/resqswarm.db"
        return self

    @property
    def cors_origin_list(self) -> List[str]:
        origins = [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]
        for env_key in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
            host = os.getenv(env_key, "").strip()
            if host:
                url = host if host.startswith("http") else f"https://{host}"
                if url not in origins:
                    origins.append(url)
        return origins

    @property
    def is_demo_mode(self) -> bool:
        return self.APP_MODE.lower() == "demo"


@lru_cache
def get_settings() -> Settings:
    return Settings()
