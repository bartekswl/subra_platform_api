import argparse
import hashlib
from getpass import getpass
from uuid import UUID, uuid4

from email_validator import EmailNotValidError, validate_email
from sqlalchemy.exc import SQLAlchemyError

from app.config import MigrationSettings, Settings
from app.db import audit, connect, execute, find
from app.errors import ApiError

from .credentials import KeyWrapper, passwords
from .devices import account_count
from .storage import BackupStorage


def normalized_email(email):
    return validate_email(email, check_deliverability=False).normalized


def provision(engine, wrapper, email, limit, password, raw_key):
    account_id, key_id = uuid4(), uuid4()
    password_hash = passwords.hash(password)
    wrapped = wrapper.wrap(raw_key, account_id, key_id)
    with engine.begin() as connection:
        account = find(connection, """
            INSERT INTO blazeaudit.accounts (id, email, password_hash, max_active_devices)
            VALUES (:id, :email, :password_hash, :limit)
            ON CONFLICT (email_normalized) DO NOTHING RETURNING id
        """, id=account_id, email=email, password_hash=password_hash, limit=limit)
        if account is None:
            raise ValueError("This account already exists.")
        execute(connection, """
            INSERT INTO blazeaudit.account_keys (id, account_id, wrapped_key_x, wrapping_key_id, fingerprint)
            VALUES (:id, :account_id, :wrapped, :key_id, :fingerprint)
        """, id=key_id, account_id=account_id, wrapped=wrapped, key_id=wrapper.key_id,
            fingerprint=hashlib.sha256(raw_key).digest())
        audit(connection, account_id=account_id, device_id=None, action="account_provisioned", request_id=uuid4())
    return account_id


def manage_account(engine, args):
    with engine.begin() as connection:
        account = find(connection, """
            SELECT * FROM blazeaudit.accounts WHERE email_normalized = lower(:email) FOR UPDATE
        """, email=normalized_email(args.email))
        if account is None:
            raise ValueError("Account not found.")
        account_id = account["id"]
        device_id = None
        if args.command == "devices":
            for device in execute(connection, """
                SELECT id, status, display_name, registered_at FROM blazeaudit.devices
                WHERE account_id = :id ORDER BY registered_at, id
            """, id=account_id).mappings():
                print(device["id"], device["status"], device["registered_at"].isoformat(),
                      repr(device["display_name"]))
            return
        if args.command == "revoke-device":
            device = find(connection, """
                UPDATE blazeaudit.devices SET status = 'revoked', revoked_at = now()
                WHERE id = :id AND account_id = :account_id AND status = 'active' RETURNING id
            """, id=args.device_id, account_id=account_id)
            if device is None:
                raise ValueError("Active device not found.")
            device_id = device["id"]
        if args.command == "set-device-limit":
            if args.limit < account_count(connection, account_id):
                raise ValueError("Revoke devices before lowering the limit below the active count.")
            execute(connection, """
                UPDATE blazeaudit.accounts SET max_active_devices = :limit, updated_at = now() WHERE id = :id
            """, limit=args.limit, id=account_id)
        if args.command == "set-status":
            execute(connection, """
                UPDATE blazeaudit.accounts SET status = :status, updated_at = now() WHERE id = :id
            """, status=args.status, id=account_id)
        audit(connection, account_id=account_id, device_id=device_id,
              action=args.command.replace("-", "_"), request_id=uuid4())


def cleanup_expired(engine, storage):
    with engine.begin() as connection:
        execute(connection, """
            UPDATE blazeaudit.backups SET status = 'expired'
            WHERE status = 'pending' AND expires_at <= clock_timestamp()
        """)
        objects = execute(connection, """
            SELECT object_key FROM blazeaudit.backups
            WHERE status = 'expired' AND expires_at < clock_timestamp() - interval '1 hour'
        """).scalars().all()
    for object_key in objects:
        storage.delete(object_key)
    return len(objects)


def positive_limit(value):
    limit = int(value)
    if not 1 <= limit <= 2_147_483_647:
        raise argparse.ArgumentTypeError("Enter a positive device limit.")
    return limit


def main():
    parser = argparse.ArgumentParser(description="Manage the BlazeAudit demo API.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("provision")
    create.add_argument("email")
    create.add_argument("--limit", type=positive_limit, required=True)
    commands.add_parser("devices").add_argument("email")
    revoke = commands.add_parser("revoke-device")
    revoke.add_argument("email")
    revoke.add_argument("device_id", type=UUID)
    limit = commands.add_parser("set-device-limit")
    limit.add_argument("email")
    limit.add_argument("limit", type=positive_limit)
    status = commands.add_parser("set-status")
    status.add_argument("email")
    status.add_argument("status", choices=("active", "suspended"))
    commands.add_parser("cleanup-expired")
    args = parser.parse_args()

    try:
        engine = connect(MigrationSettings().migration_database_url)
        if args.command == "provision":
            email = normalized_email(args.email)
            password = getpass("Existing demo password: ")
            if not 1 <= len(password) <= 1024 or password != getpass("Repeat demo password: "):
                raise ValueError("The passwords must be valid and match.")
            key = getpass("Existing demo Key X (64 hex characters): ")
            if len(key) != 64 or len(bytes.fromhex(key)) != 32:
                raise ValueError("Enter the existing 32-byte Key X as hex.")
            print("Provisioned account", provision(engine, KeyWrapper(Settings()), email, args.limit,
                                                   password, bytes.fromhex(key)))
        elif args.command == "cleanup-expired":
            print("Expired object keys checked:", cleanup_expired(engine, BackupStorage(Settings())))
        else:
            manage_account(engine, args)
    except EmailNotValidError:
        parser.exit(1, "Enter a valid account email.\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    except (ApiError, SQLAlchemyError):
        parser.exit(1, "Could not finish the operation. Check database or storage availability.\n")


if __name__ == "__main__":
    main()
