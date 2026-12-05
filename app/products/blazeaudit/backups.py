import base64
import binascii
import hmac
from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.db import audit, execute, find
from app.errors import ApiError

from .devices import key_identity, require_active
from .models import BackupDownload, BackupPage, PendingUpload, ReadyBackup


def record(connection, account_id, backup_id):
    return find(connection, """
        SELECT * FROM blazeaudit.backups WHERE account_id = :account_id AND id = :id
    """, account_id=account_id, id=backup_id)


def public_backup(backup):
    fields = (
        "id", "status", "key_id", "format_version", "snapshot_at", "size_bytes",
        "ready_at", "description", "source_device_name",
    )
    values = {field: backup[field] for field in fields}
    return ReadyBackup(**values, sha256=backup["sha256"].hex())


def matches(backup, request):
    return (
        backup["key_id"] == request.key_id
        and backup["format_version"] == request.format_version
        and backup["snapshot_at"] == request.snapshot_at
        and backup["size_bytes"] == request.size_bytes
        and hmac.compare_digest(backup["sha256"], bytes.fromhex(request.sha256))
    )


def expire_pending(connection, account_id):
    execute(connection, """
        UPDATE blazeaudit.backups SET status = 'expired'
        WHERE account_id = :account_id AND status = 'pending' AND expires_at <= clock_timestamp()
    """, account_id=account_id)


def reserve(engine, storage, settings, digest, backup_id, request):
    if request.size_bytes > settings.blazeaudit_max_backup_bytes:
        raise ApiError(422, "invalid_request", "The backup exceeds the allowed size.")
    with engine.begin() as connection:
        account, device, key = require_active(connection, digest, write=True)
        account_id = account["id"]
        if request.key_id != key["id"]:
            raise ApiError(409, "backup_conflict", "The backup key does not match this account.")
        expire_pending(connection, account_id)
        backup = record(connection, account_id, backup_id)
        if backup:
            if not matches(backup, request) or backup["status"] == "expired" or backup["deleted_at"] is not None:
                raise ApiError(409, "backup_conflict", "The backup reservation conflicts or has expired.")
            if backup["status"] == "ready":
                return public_backup(backup)
        else:
            pending_count = execute(connection, """
                SELECT count(*) FROM blazeaudit.backups WHERE account_id = :id AND status = 'pending'
            """, id=account_id).scalar_one()
            if pending_count >= settings.blazeaudit_max_pending_uploads:
                raise ApiError(429, "rate_limited", "Too many uploads are pending.")
            now = execute(connection, "SELECT clock_timestamp()").scalar_one()
            backup = find(connection, """
                INSERT INTO blazeaudit.backups
                    (id, account_id, device_id, key_id, object_key, format_version, size_bytes,
                     sha256, snapshot_at, reserved_at, expires_at, description, source_device_name)
                VALUES (:id, :account_id, :device_id, :key_id, :object_key, :format_version, :size,
                        :checksum, :snapshot_at, :now, :expires_at, :description, :source_device_name)
                RETURNING *
            """, id=backup_id, account_id=account_id, device_id=device["id"], key_id=key["id"],
                object_key=f"backups/{account_id}/{backup_id}.blazebak",
                format_version=request.format_version, size=request.size_bytes,
                checksum=bytes.fromhex(request.sha256), snapshot_at=request.snapshot_at, now=now,
                expires_at=now + timedelta(seconds=settings.blazeaudit_reservation_seconds),
                description=request.description, source_device_name=device["display_name"])

    seconds_left = int((backup["expires_at"] - datetime.now(UTC)).total_seconds())
    if seconds_left < 1:
        raise ApiError(409, "backup_conflict", "The backup reservation has expired.")
    upload = storage.upload(backup, min(seconds_left, settings.blazeaudit_url_seconds))
    return PendingUpload(id=backup_id, upload=upload)


def owned_backup(connection, account, key, backup_id, *, include_deleted=False):
    backup = record(connection, account["id"], backup_id)
    if (backup is None or backup["key_id"] != key["id"]
            or (backup["deleted_at"] is not None and not include_deleted)):
        raise ApiError(404, "backup_not_found", "This backup is unavailable.")
    return backup


def complete(engine, storage, digest, backup_id, request_id):
    with engine.begin() as connection:
        account, _, key = require_active(connection, digest)
        backup = owned_backup(connection, account, key, backup_id)
        if backup["status"] == "ready":
            return public_backup(backup)
        if backup["status"] != "pending" or backup["expires_at"] <= datetime.now(UTC):
            raise ApiError(409, "backup_conflict", "The backup reservation has expired.")

    if not storage.verified(backup):
        raise ApiError(409, "upload_incomplete", "The uploaded backup could not be verified.")

    with engine.begin() as connection:
        account, device, key = require_active(connection, digest, write=True)
        backup = owned_backup(connection, account, key, backup_id)
        if backup["status"] == "ready":
            return public_backup(backup)
        ready = find(connection, """
            WITH instant AS MATERIALIZED (SELECT clock_timestamp() AS value)
            UPDATE blazeaudit.backups SET status = 'ready', ready_at = instant.value
            FROM instant WHERE account_id = :account_id AND id = :id
                AND status = 'pending' AND expires_at > instant.value
            RETURNING backups.*
        """, account_id=account["id"], id=backup_id)
        if ready is None:
            raise ApiError(409, "backup_conflict", "The backup reservation has expired.")
        audit(connection, account_id=account["id"], device_id=device["id"], action="backup_completed",
              request_id=request_id)
        return public_backup(ready)


def encode_cursor(row):
    raw = f'{row["snapshot_at"].isoformat()}|{row["id"]}'.encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor):
    try:
        raw = base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
        date, backup_id = raw.decode("ascii").split("|", 1)
        snapshot_at = datetime.fromisoformat(date)
        if snapshot_at.utcoffset() is None:
            raise ValueError
        return snapshot_at, UUID(backup_id)
    except (ValueError, binascii.Error):
        raise ApiError(422, "invalid_request", "The backup cursor is invalid.") from None


def history(engine, digest, cursor, limit):
    cursor_clause = ""
    values = {"limit": limit + 1}
    if cursor:
        snapshot_at, backup_id = decode_cursor(cursor)
        values.update(snapshot_at=snapshot_at, backup_id=backup_id)
        cursor_clause = "AND (snapshot_at, id) < (:snapshot_at, :backup_id)"
    with engine.begin() as connection:
        account, _, key = require_active(connection, digest)
        rows = execute(connection, f"""
            SELECT * FROM blazeaudit.backups
            WHERE account_id = :account_id AND key_id = :key_id AND status = 'ready'
            AND deleted_at IS NULL
            {cursor_clause}
            ORDER BY snapshot_at DESC, id DESC LIMIT :limit
        """, account_id=account["id"], key_id=key["id"], **values).mappings().all()
        page = rows[:limit]
        return BackupPage(items=[public_backup(row) for row in page],
                          next_cursor=encode_cursor(page[-1]) if len(rows) > limit else None)


def download(engine, storage, settings, digest, backup_id):
    with engine.begin() as connection:
        account, _, key = require_active(connection, digest)
        backup = owned_backup(connection, account, key, backup_id)
        if backup["status"] != "ready":
            raise ApiError(404, "backup_not_found", "This backup is unavailable.")
        return BackupDownload(backup=public_backup(backup), key=key_identity(key),
                              download=storage.download(backup, settings.blazeaudit_url_seconds))


def update_note(engine, digest, backup_id, description):
    with engine.begin() as connection:
        account, _, key = require_active(connection, digest, write=True)
        backup = owned_backup(connection, account, key, backup_id)
        if backup["status"] != "ready":
            raise ApiError(404, "backup_not_found", "This backup is unavailable.")
        updated = find(connection, """
            UPDATE blazeaudit.backups SET description = :description
            WHERE account_id = :account_id AND id = :id RETURNING *
        """, description=description, account_id=account["id"], id=backup_id)
        return public_backup(updated)


def remove(engine, digest, backup_id, request_id):
    with engine.begin() as connection:
        account, device, key = require_active(connection, digest, write=True)
        backup = owned_backup(connection, account, key, backup_id, include_deleted=True)
        if backup["status"] != "ready":
            raise ApiError(404, "backup_not_found", "This backup is unavailable.")
        if backup["deleted_at"] is None:
            execute(connection, """
                UPDATE blazeaudit.backups SET deleted_at = clock_timestamp(), description = NULL
                WHERE account_id = :account_id AND id = :id
            """, account_id=account["id"], id=backup_id)
            audit(connection, account_id=account["id"], device_id=device["id"], action="backup_deleted",
                  request_id=request_id)


def cleanup_expired(engine, storage):
    with engine.begin() as connection:
        execute(connection, """
            UPDATE blazeaudit.backups SET status = 'expired'
            WHERE status = 'pending' AND expires_at <= clock_timestamp()
        """)
        keys = execute(connection, """
            SELECT object_key FROM blazeaudit.backups
            WHERE object_deleted_at IS NULL AND (status = 'expired' OR deleted_at IS NOT NULL)
            AND expires_at < clock_timestamp() - interval '1 hour'
            ORDER BY expires_at LIMIT 50
        """).scalars().all()
    for key in keys:
        storage.delete(key)
        with engine.begin() as connection:
            execute(connection, """
                UPDATE blazeaudit.backups SET object_deleted_at = clock_timestamp() WHERE object_key = :key
            """, key=key)
    return len(keys)
