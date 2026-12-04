"""Provide database views for read-only administration."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE SCHEMA blazeaudit_read")
    op.execute("""
        CREATE VIEW blazeaudit_read.accounts AS
        SELECT id, email, status, max_active_devices, created_at, updated_at
        FROM blazeaudit.accounts
    """)
    op.execute("""
        CREATE VIEW blazeaudit_read.devices AS
        SELECT id, account_id, display_name, status, registered_at, last_seen_at, revoked_at
        FROM blazeaudit.devices
    """)
    op.execute("""
        CREATE VIEW blazeaudit_read.backups AS
        SELECT id, account_id, device_id, status, size_bytes, snapshot_at, reserved_at, expires_at, ready_at
        FROM blazeaudit.backups
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'blazeaudit_reader') THEN
                GRANT USAGE ON SCHEMA blazeaudit_read TO blazeaudit_reader;
                GRANT SELECT ON ALL TABLES IN SCHEMA blazeaudit_read TO blazeaudit_reader;
            END IF;
        END
        $$;
    """)


def downgrade():
    op.execute("DROP VIEW blazeaudit_read.backups")
    op.execute("DROP VIEW blazeaudit_read.devices")
    op.execute("DROP VIEW blazeaudit_read.accounts")
    op.execute("DROP SCHEMA blazeaudit_read")
