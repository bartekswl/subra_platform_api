-- Run against an empty blazeaudit_db as its migration role.
BEGIN;

CREATE SCHEMA blazeaudit;

CREATE TABLE blazeaudit.accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text NOT NULL CHECK (email = btrim(email) AND length(email) BETWEEN 1 AND 254),
    email_normalized text GENERATED ALWAYS AS (lower(btrim(email))) STORED UNIQUE,
    password_hash text NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
    max_active_devices integer NOT NULL CHECK (max_active_devices > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE blazeaudit.account_keys (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL UNIQUE REFERENCES blazeaudit.accounts (id),
    wrapped_key_x bytea NOT NULL CHECK (octet_length(wrapped_key_x) > 32),
    wrapping_key_id text NOT NULL CHECK (length(btrim(wrapping_key_id)) > 0),
    fingerprint bytea NOT NULL CHECK (octet_length(fingerprint) = 32),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (account_id, id)
);

CREATE TABLE blazeaudit.devices (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL,
    key_id uuid NOT NULL,
    installation_id uuid NOT NULL,
    credential_digest bytea NOT NULL UNIQUE CHECK (octet_length(credential_digest) = 32),
    display_name text NOT NULL CHECK (length(btrim(display_name)) BETWEEN 1 AND 120),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked')),
    registered_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    CHECK ((status = 'revoked') = (revoked_at IS NOT NULL)),
    UNIQUE (account_id, installation_id),
    UNIQUE (account_id, id),
    UNIQUE (account_id, id, key_id),
    FOREIGN KEY (account_id, key_id) REFERENCES blazeaudit.account_keys (account_id, id)
);

CREATE INDEX devices_active_by_account ON blazeaudit.devices (account_id)
    WHERE status = 'active';

CREATE TABLE blazeaudit.backups (
    account_id uuid NOT NULL,
    id uuid NOT NULL,
    device_id uuid NOT NULL,
    key_id uuid NOT NULL,
    object_key text NOT NULL UNIQUE CHECK (length(object_key) > 0),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'ready', 'expired')),
    format_version smallint NOT NULL CHECK (format_version = 2),
    size_bytes bigint NOT NULL CHECK (size_bytes BETWEEN 1 AND 5000000000),
    sha256 bytea NOT NULL CHECK (octet_length(sha256) = 32),
    snapshot_at timestamptz NOT NULL,
    reserved_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL CHECK (expires_at > reserved_at),
    ready_at timestamptz,
    CHECK ((status = 'ready') = (ready_at IS NOT NULL)),
    CHECK (ready_at IS NULL OR (ready_at >= reserved_at AND ready_at < expires_at)),
    PRIMARY KEY (account_id, id),
    FOREIGN KEY (account_id, device_id, key_id)
        REFERENCES blazeaudit.devices (account_id, id, key_id)
);

CREATE INDEX backups_ready_history ON blazeaudit.backups (account_id, snapshot_at DESC, id DESC)
    WHERE status = 'ready';

CREATE INDEX backups_pending_expiry ON blazeaudit.backups (expires_at)
    WHERE status = 'pending';

CREATE INDEX backups_pending_by_account ON blazeaudit.backups (account_id)
    WHERE status = 'pending';

CREATE TABLE blazeaudit.audit_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid REFERENCES blazeaudit.accounts (id),
    device_id uuid,
    action text NOT NULL CHECK (length(btrim(action)) > 0),
    outcome text NOT NULL CHECK (length(btrim(outcome)) > 0),
    request_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (device_id IS NULL OR account_id IS NOT NULL),
    FOREIGN KEY (account_id, device_id) REFERENCES blazeaudit.devices (account_id, id)
);

CREATE INDEX audit_events_by_request ON blazeaudit.audit_events (request_id);

COMMIT;
