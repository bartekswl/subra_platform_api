from functools import cache
from pathlib import Path
from typing import Annotated
from uuid import UUID

import yaml
from fastapi import APIRouter, Depends, Header, Query, Request

from app.db import execute

from . import backups, devices
from .credentials import credential_digest
from .models import (
    AccountDetails, BackupDownload, BackupNote, BackupPage, BackupReservation, ChallengeRequest,
    EnrollmentChallenge, PendingUpload, ReadyBackup, SignInRequest,
)

router = APIRouter(prefix="/v1/blazeaudit")
CONTRACT = Path(__file__).resolve().parents[3] / "design/blazeaudit/openapi.yaml"


def device_digest(authorization: Annotated[str | None, Header()] = None):
    return credential_digest(authorization)


Credential = Annotated[bytes, Depends(device_digest)]


@router.get("/openapi.json", include_in_schema=False)
@cache
def contract():
    return yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))


@router.get("/health", operation_id="getHealth")
def health(request: Request):
    with request.app.state.blazeaudit.engine.connect() as connection:
        execute(connection, "SELECT 1 FROM blazeaudit.accounts LIMIT 1")
    return {"status": "ok"}


@router.post("/sessions/challenge", response_model=EnrollmentChallenge, operation_id="getEnrollmentChallenge")
def enrollment_challenge(request: Request, payload: ChallengeRequest, digest: Credential):
    state = request.app.state.blazeaudit
    source = request.client.host if request.client else "unknown"
    state.challenge_limiter.check(source, payload.email.lower())
    return EnrollmentChallenge(challenge=state.challenges.issue(payload, digest))


@router.post("/sessions", response_model=AccountDetails, operation_id="signIn")
def sign_in(request: Request, payload: SignInRequest, digest: Credential):
    state = request.app.state.blazeaudit
    source = request.client.host if request.client else "unknown"
    state.sign_in_limiter.check(source, payload.email.lower())
    expires_at = state.challenges.validate(payload, digest)
    return devices.sign_in(state.engine, state.wrapper, payload, digest, expires_at, request.state.request_id)


@router.get("/account", response_model=AccountDetails, operation_id="getAccount")
def account(request: Request, digest: Credential):
    with request.app.state.blazeaudit.engine.begin() as connection:
        account_row, device, key = devices.require_active(connection, digest)
        return devices.account_details(connection, account_row, device, key)


@router.put("/backups/{backup_id}", response_model=PendingUpload | ReadyBackup, operation_id="reserveBackup")
def reserve(request: Request, backup_id: UUID, payload: BackupReservation, digest: Credential):
    state = request.app.state.blazeaudit
    return backups.reserve(state.engine, state.storage, state.settings, digest, backup_id, payload)


@router.patch("/backups/{backup_id}", response_model=ReadyBackup, operation_id="updateBackupNote")
def update_note(request: Request, backup_id: UUID, payload: BackupNote, digest: Credential):
    return backups.update_note(request.app.state.blazeaudit.engine, digest, backup_id, payload.description)


@router.delete("/backups/{backup_id}", status_code=204, operation_id="removeBackup")
def remove(request: Request, backup_id: UUID, digest: Credential):
    backups.remove(request.app.state.blazeaudit.engine, digest, backup_id, request.state.request_id)


@router.post("/backups/{backup_id}/complete", response_model=ReadyBackup, operation_id="completeBackup")
def complete(request: Request, backup_id: UUID, digest: Credential):
    state = request.app.state.blazeaudit
    return backups.complete(state.engine, state.storage, digest, backup_id, request.state.request_id)


@router.get("/backups", response_model=BackupPage, operation_id="listBackups")
def history(request: Request, digest: Credential,
            cursor: Annotated[str | None, Query(min_length=1, max_length=512)] = None,
            limit: Annotated[int, Query(ge=1, le=100)] = 25):
    return backups.history(request.app.state.blazeaudit.engine, digest, cursor, limit)


@router.post("/backups/{backup_id}/download", response_model=BackupDownload, operation_id="authorizeDownload")
def download(request: Request, backup_id: UUID, digest: Credential):
    state = request.app.state.blazeaudit
    return backups.download(state.engine, state.storage, state.settings, digest, backup_id)
