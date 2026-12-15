from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RW_", extra="ignore", hide_input_in_errors=True)

    env: Literal["dev", "test", "production"] = "dev"
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://reporterswatch@localhost:5432/reporterswatch"
    )
    redis_url: SecretStr = SecretStr("redis://localhost:6379/0")
    retention_seconds: int = Field(default=86400, ge=5, le=604800)
    enable_dev_accounts: bool = False
    enable_test_account: bool = False
    uat_synthetic_clips: bool = False
    encryption_key: SecretStr | None = None
    dev_accounts_file: Path | None = None
    storage_dir: Path = Path("/var/lib/reporterswatch")
    temp_dir: Path = Path("/run/reporterswatch-tmp")
    max_upload_bytes: int = Field(default=268435456, ge=1024, le=268435456)
    session_seconds: int = Field(default=3600, ge=60, le=86400)
    worker_timeout_seconds: int = Field(default=600, ge=10, le=3600)
    local_models_enabled: bool = False
    require_worker_readiness: bool = False
    face_model_path: Path = Path(
        "/opt/reporterswatch/models/yunet/face_detection_yunet_2023mar.onnx"
    )
    asr_model_dir: Path = Path("/opt/reporterswatch/models/whisper-base")
    asr_cpu_threads: int = Field(default=2, ge=1, le=4)

    @model_validator(mode="after")
    def validate_settings(self) -> "Settings":
        try:
            url = make_url(self.database_url.get_secret_value())
            valid_db = url.drivername == "postgresql+psycopg" or (
                self.env == "test" and url.drivername == "sqlite"
            )
        except Exception:
            valid_db = False
        if not valid_db:
            raise ValueError("database_url must use postgresql+psycopg (sqlite only in test)")
        if not self.redis_url.get_secret_value().startswith(("redis://", "rediss://")):
            raise ValueError("redis_url must use redis:// or rediss://")
        if self.enable_dev_accounts and self.env != "dev":
            raise ValueError("example accounts are available only in dev")
        if self.enable_test_account and (
            self.env != "test" or url.database != "reporterswatch_uat_test"
        ):
            raise ValueError("test account requires the dedicated reporterswatch_uat_test database")
        if self.uat_synthetic_clips and not self.enable_test_account:
            raise ValueError("synthetic clips require the isolated UAT account")
        if self.env == "production":
            # Sprint 1 deliberately has no authentication, TLS or media storage.
            raise ValueError(
                "production startup is disabled until security controls are implemented"
            )
        return self
