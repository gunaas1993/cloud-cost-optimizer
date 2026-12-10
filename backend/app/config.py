"""Settings read from CCO_* environment variables (design section 17)."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# NoDecode lets the validator below accept "a,b" as well as a JSON list.
StrList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    """Every setting, read from CCO_* environment variables or a .env file (design 17)."""

    model_config = SettingsConfigDict(env_prefix="CCO_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./cco.db"
    demo_mode: bool = False
    api_key: SecretStr = SecretStr("")
    cors_origins: StrList = Field(default_factory=lambda: ["http://localhost:5173"])
    max_upload_mb: int = 50
    max_uncompressed_mb: int = Field(1024, ge=1)
    scan_regions: StrList = Field(default_factory=lambda: ["eu-north-1"])
    log_level: str = "INFO"
    static_dir: str = str(Path(__file__).resolve().parents[2] / "frontend" / "dist")
    samples_dir: str = str(Path(__file__).resolve().parents[2] / "samples")

    # Rule thresholds (design section 8.3)
    billing_window_days: int = Field(30, ge=1, le=366)
    rule_ec2_idle_cpu_avg_pct: float = 5
    rule_ec2_idle_cpu_max_pct: float = 15
    rule_ec2_idle_lookback_days: int = Field(14, ge=1, le=63)
    rule_ec2_idle_min_days: int = Field(7, ge=0)
    rule_ec2_stopped_days: int = Field(30, ge=0)
    rule_snapshot_age_days: int = Field(90, ge=0)
    rule_elb_idle_lcu_max: float = 1
    rule_nat_idle_gb_max: float = 1
    rules_disabled: StrList = Field(default_factory=list)

    @field_validator("cors_origins", "scan_regions", "rules_disabled", mode="before")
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
    """The settings from the environment, read once per process."""
    return Settings()
