from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field, SecretStr, StringConstraints, field_validator

Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
ChallengeToken = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{96}$")]
DeviceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
BackupDescription = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChallengeRequest(Payload):
    email: EmailStr = Field(max_length=254)
    installation_id: UUID


class EnrollmentChallenge(Payload):
    challenge: ChallengeToken


class SignInRequest(ChallengeRequest):
    password: SecretStr = Field(min_length=1, max_length=1024)
    device_name: DeviceName
    challenge: ChallengeToken
    proof: Digest


class AccountSummary(Payload):
    id: UUID
    email: str
    status: Literal["active"] = "active"
    active_device_count: int
    max_active_devices: int


class Device(Payload):
    id: UUID
    installation_id: UUID
    device_name: str


class KeyIdentity(Payload):
    id: UUID
    fingerprint: Digest


class AccountDetails(Payload):
    account: AccountSummary
    device: Device
    key: KeyIdentity


class BackupNote(Payload):
    description: BackupDescription | None

    @field_validator("description", mode="before")
    @classmethod
    def normalize_blank(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


class BackupReservation(BackupNote):
    description: BackupDescription | None = None
    key_id: UUID
    format_version: Literal[2]
    snapshot_at: AwareDatetime
    size_bytes: Annotated[int, Field(strict=True, ge=1, le=5_000_000_000)]
    sha256: Digest


class ReadyBackup(BackupReservation):
    id: UUID
    status: Literal["ready"] = "ready"
    ready_at: datetime
    source_device_name: DeviceName


class Transfer(Payload):
    url: str
    expires_at: datetime
    required_headers: dict[str, str]


class PendingUpload(Payload):
    id: UUID
    status: Literal["pending"] = "pending"
    upload: Transfer


class BackupPage(Payload):
    items: list[ReadyBackup]
    next_cursor: str | None


class BackupDownload(Payload):
    backup: ReadyBackup
    key: KeyIdentity
    download: Transfer
