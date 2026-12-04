import hmac

from app.db import audit, execute, find
from app.errors import ApiError, invalid_credentials, temporarily_unavailable

from .credentials import dummy_password_hash, verify_password
from .models import AccountDetails, AccountSummary, Device, EnrollmentKey, KeyIdentity, Session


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
    if account is None or device is None:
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


def sign_in(engine, wrapper, payload, digest, request_id):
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
        if account["status"] != "active":
            raise inactive()
        key = account_key(connection, account["id"])
        if key is None:
            raise temporarily_unavailable()

        device = find(connection, """
            SELECT * FROM blazeaudit.devices WHERE account_id = :account_id AND installation_id = :installation
        """, account_id=account["id"], installation=payload.installation_id)
        if device:
            if not hmac.compare_digest(device["credential_digest"], digest):
                raise installation_conflict()
            if device["status"] != "active" or device["key_id"] != key["id"]:
                raise inactive()
            device = find(connection, """
                UPDATE blazeaudit.devices SET last_seen_at = now(), display_name = :name
                WHERE id = :id RETURNING *
            """, id=device["id"], name=payload.device_name)
        else:
            count = account_count(connection, account["id"])
            if count >= account["max_active_devices"]:
                raise ApiError(409, "device_limit_reached", "All device slots are in use.",
                               active_device_count=count, max_active_devices=account["max_active_devices"])
            device = find(connection, """
                INSERT INTO blazeaudit.devices
                    (account_id, key_id, installation_id, credential_digest, display_name)
                VALUES (:account_id, :key_id, :installation, :digest, :name)
                ON CONFLICT (credential_digest) DO NOTHING RETURNING *
            """, account_id=account["id"], key_id=key["id"], installation=payload.installation_id,
                digest=digest, name=payload.device_name)
            if device is None:
                raise installation_conflict()

        details = account_details(connection, account, device, key)
        raw_key = wrapper.unwrap(key)
        audit(connection, account_id=account["id"], device_id=device["id"], action="sign_in",
              request_id=request_id)
        return Session(account=details.account, device=details.device,
                       key=EnrollmentKey(**details.key.model_dump(), key_x=raw_key.hex()))


def installation_conflict():
    return ApiError(409, "installation_conflict", "This installation conflicts with an existing enrollment.")
