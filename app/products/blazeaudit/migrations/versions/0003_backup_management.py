"""Add backup notes and durable deletion records."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE blazeaudit.backups
        ADD COLUMN description text CHECK (length(description) BETWEEN 1 AND 500),
        ADD COLUMN source_device_name text CHECK (length(source_device_name) BETWEEN 1 AND 120),
        ADD COLUMN deleted_at timestamptz CHECK (
            deleted_at IS NULL OR (deleted_at >= ready_at AND status = 'ready')
        ),
        ADD COLUMN object_deleted_at timestamptz
    """)
    op.execute("""
        UPDATE blazeaudit.backups AS backup SET source_device_name = device.display_name
        FROM blazeaudit.devices AS device
        WHERE device.account_id = backup.account_id AND device.id = backup.device_id
    """)
    op.execute("ALTER TABLE blazeaudit.backups ALTER COLUMN source_device_name SET NOT NULL")
    op.execute("""
        CREATE INDEX backups_object_cleanup ON blazeaudit.backups (expires_at)
        WHERE object_deleted_at IS NULL AND (status = 'expired' OR deleted_at IS NOT NULL)
    """)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'blazeaudit_runtime') THEN
                GRANT UPDATE (description, deleted_at, object_deleted_at)
                    ON blazeaudit.backups TO blazeaudit_runtime;
            END IF;
        END
        $$;
    """)


def downgrade():
    op.execute("DROP INDEX blazeaudit.backups_object_cleanup")
    op.execute("""
        ALTER TABLE blazeaudit.backups DROP COLUMN description,
        DROP COLUMN source_device_name, DROP COLUMN deleted_at, DROP COLUMN object_deleted_at
    """)
