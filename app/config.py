from typing import Annotated

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_ignore_empty=True, extra="ignore", hide_input_in_errors=True,
    )

    blazeaudit_database_url: SecretStr
    blazeaudit_wrapping_key: SecretStr
    blazeaudit_wrapping_key_id: str = "demo-v1"
    blazeaudit_s3_bucket: str
    blazeaudit_s3_region: str = "us-east-1"
    blazeaudit_s3_endpoint: str | None = None
    blazeaudit_s3_access_key_id: SecretStr | None = None
    blazeaudit_s3_secret_access_key: SecretStr | None = None
    blazeaudit_max_backup_bytes: Annotated[int, Field(gt=0, le=5_000_000_000)] = 256 * 1024**2
    blazeaudit_max_pending_uploads: Annotated[int, Field(gt=0)] = 5
    blazeaudit_url_seconds: Annotated[int, Field(ge=5, le=900)] = 300
    blazeaudit_reservation_seconds: Annotated[int, Field(ge=60, le=86_400)] = 3600

    @field_validator("blazeaudit_wrapping_key")
    @classmethod
    def validate_wrapping_key(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw) != 64 or len(bytes.fromhex(raw)) != 32:
            raise ValueError("Wrapping key must be 32 bytes encoded as hex.")
        return value

    @model_validator(mode="after")
    def validate_storage_settings(self):
        if self.blazeaudit_s3_endpoint and not self.blazeaudit_s3_endpoint.startswith("https://"):
            raise ValueError("The S3 endpoint must use HTTPS.")
        if bool(self.blazeaudit_s3_access_key_id) != bool(self.blazeaudit_s3_secret_access_key):
            raise ValueError("Set both S3 access credentials.")
        if self.blazeaudit_url_seconds >= self.blazeaudit_reservation_seconds:
            raise ValueError("The transfer URL must expire before the reservation.")
        return self


class MigrationSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    migration_database_url: SecretStr
