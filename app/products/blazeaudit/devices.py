import hmac

from app.db import audit, execute, find
from app.errors import ApiError, invalid_credentials, temporarily_unavailable

from .credentials import dummy_password_hash, verify_password
from .enrollment import consume_challenge, verify_key_proof
from .models import AccountDetails, AccountSummary, Device, KeyIdentity


def inactive():
    return ApiError(403, "access_inactive", "Cloud access is disabled for this account or device.")


def account_count(connection, account_id):
    return execute(
        connection,
        "SELECT count(*) FROM blazeaudit.devices WHERE account_id = :account_id AND status = 'active'",
        account_id=account_id,
    ).scalar_one()


def lock_account(connection, account_id, *, write=False):
    statement = "SELECT * FROM blazeaudit.accounts WHERE id = :id"
    lock = " FOR UPDATE" if write else " FOR SHARE"
    return find(connection, statement + lock, id=account_id)


def account_key(connection, account_id):
    return find(connection, "SELECT * FROM blazeaudit.account_keys WHERE account_id = :id", id=account_id)


def require_active(connection, digest, *, write=False):
    account_id = execute(
        connection,
        "SELECT account_id FROM blazeaudit.devices WHERE credential_digest = :digest",
        digest=digest,
    ).scalar_one_or_none()
    if account_id is None:
        raise invalid_credentials()
    account = lock_account(connection, account_id, write=write)
    device = find(connection, "SELECT * FROM blazeaudit.devices WHERE credential_digest = :digest",
                  digest=digest)
    if account is None or device is None or device["key_verified_at"] is None:
        raise invalid_credentials()
    key = account_key(connection, account_id)
    if account["status"] != "active" or device["status"] != "active" or key is None or device["key_id"] != key["id"]:
        raise inactive()
    return account, device, key


def key_identity(key):
    return KeyIdentity(id=key["id"], fingerprint=key["fingerprint"].hex())


def account_details(connection, account, device, key):
    return AccountDetails(
        account=AccountSummary(id=account["id"], email=account["email"],
                               active_device_count=account_count(connection, account["id"]),
                               max_active_devices=account["max_active_devices"]),
        device=Device(id=device["id"], installation_id=device["installation_id"],
                      device_name=device["display_name"]),
        key=key_identity(key),
    )


def sign_in(engine, wrapper, payload, digest, expires_at, request_id):
    with engine.connect() as connection:
        initial = find(connection, """
            SELECT id, password_hash FROM blazeaudit.accounts
            WHERE email_normalized = lower(:email)
        """, email=payload.email)
    encoded = initial["password_hash"] if initial else dummy_password_hash
    if not verify_password(encoded, payload.password.get_secret_value()) or initial is None:
        raise invalid_credentials()

    with engine.begin() as connection:
        account = lock_account(connection, initial["id"], write=True)
        if (account is None or account["email_normalized"] != payload.email.lower()
                or account["password_hash"] != encoded):
            raise invalid_credentials()
        key = account_key(connection, account["id"])
        if key is None:
            raise temporarily_unavailable()
        verify_key_proof(payload, wrapper.unwrap(key))
        if account["status"] != "active":
            raise inactive()
        consume_challenge(connection, payload.challenge, expires_at)

        device = find(connection, """
            SELECT * FROM blazeaudit.devices WHERE account_id = :account_id AND installation_id = :installation
        """, account_id=account["id"], installation=payload.installation_id)
        if device:
            if not hmac.compare_digest(device["credential_digest"], digest):
                raise installation_conflict()
            if device["status"] != "active" or device["key_id"] != key["id"]:
                raise inactive()
            device = find(connection, """
                UPDATE blazeaudit.devices SET last_seen_at = now(), display_name = :name,
                    key_verified_at = now()
                WHERE id = :id RETURNING *
            """, id=device["id"], name=payload.device_name)
        else:
            count = account_count(connection, account["id"])
            if count >= account["max_active_devices"]:
                raise ApiError(409, "device_limit_reached", "All device slots are in use.",
                               active_device_count=count, max_active_devices=account["max_active_devices"])
            device = find(connection, """
                INSERT INTO blazeaudit.devices
                    (account_id, key_id, installation_id, credential_digest, display_name, key_verified_at)
                VALUES (:account_id, :key_id, :installation, :digest, :name, now())
                ON CONFLICT (credential_digest) DO NOTHING RETURNING *
            """, account_id=account["id"], key_id=key["id"], installation=payload.installation_id,
                digest=digest, name=payload.device_name)
            if device is None:
                raise installation_conflict()

        audit(connection, account_id=account["id"], device_id=device["id"], action="sign_in",
              request_id=request_id)
        return account_details(connection, account, device, key)


def installation_conflict():
    return ApiError(409, "installation_conflict", "This installation conflicts with an existing enrollment.")
