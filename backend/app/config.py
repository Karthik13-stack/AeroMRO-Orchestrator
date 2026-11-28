"""Settings loaded from environment / .env (see .env.example for every option)."""
from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False)

    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"
    log_json: bool = False

    database_url: str = "sqlite:///data/aeromro.db"
    erp_database_url: str = "sqlite:///data/erp.db"
    checkpoint_path: str = "data/checkpoints.sqlite"
    weights_dir: str = "data/weights"
    frontend_dist: str = "frontend/dist"

    erp_write_token: str = ""          # empty -> random per process
    anthropic_api_key: str = ""        # empty -> offline MockLLM
    kafka_bootstrap: str = ""          # empty -> in-process streams

    sim_autostart: bool = True
    sim_aircraft: int = 4
    sim_seed: int = 42
    sim_flight_interval_s: float = 0.5
    sim_pause_on_proposal: bool = True
    sim_warmup_flights: int = 60

    trigger_min_severity: str = "CAUTION"
    hold_ttl_s: float = 4 * 3600
    refine_steps: int = 120
    max_revisions: int = 3
    demo_key_enrollment: bool = True

    @field_validator("database_url", "erp_database_url")
    @classmethod
    def _url(cls, v: str) -> str:
        try:
            make_url(v)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"{v!r} is not a valid SQLAlchemy URL. Example: sqlite:///data/aeromro.db "
                             "or postgresql+psycopg://user:pass@host:5432/aeromro") from exc
        return v

    @field_validator("trigger_min_severity")
    @classmethod
    def _sev(cls, v: str) -> str:
        v = v.upper()
        if v not in ("ADVISORY", "CAUTION", "WARNING"):
            raise ValueError("TRIGGER_MIN_SEVERITY must be ADVISORY, CAUTION or WARNING")
        return v

    @field_validator("port")
    @classmethod
    def _port(cls, v: int) -> int:
        if not 1 <= v <= 65535:
            raise ValueError("PORT must be 1..65535")
        return v

    @field_validator("sim_aircraft")
    @classmethod
    def _n(cls, v: int) -> int:
        if not 1 <= v <= 99:
            raise ValueError("SIM_AIRCRAFT must be 1..99")
        return v


def get_settings() -> Settings:
    return Settings()
