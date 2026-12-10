"""Settings read from CCO_* environment variables (design section 17)."""

import json
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# NoDecode lets the validator below accept "a,b" as well as a JSON list.
StrList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CCO_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./cco.db"
    demo_mode: bool = False
    api_key: str = ""
    cors_origins: StrList = Field(default_factory=lambda: ["http://localhost:5173"])
    max_upload_mb: int = 50
    scan_regions: StrList = Field(default_factory=lambda: ["eu-north-1"])
    log_level: str = "INFO"
    static_dir: str = "frontend/dist"

    @field_validator("cors_origins", "scan_regions", mode="before")
    @classmethod
    def split_comma_list(cls, value: object) -> object:
        """Accept "a,b" as well as a JSON list, so env vars stay simple."""
        if isinstance(value, str):
            if value.lstrip().startswith("["):
                return json.loads(value)
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
