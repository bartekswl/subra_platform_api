"""Create the BlazeAudit product schema."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = Path(__file__).resolve().parents[5] / "design/blazeaudit/schema.sql"


def upgrade():
    # Alembic owns the transaction. The design script can also run standalone.
    script = SCHEMA.read_text(encoding="utf-8")
    statements = script.split("BEGIN;", 1)[1].rsplit("COMMIT;", 1)[0]
    for statement in statements.split(";"):
        if statement.strip():
            op.execute(statement)
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'blazeaudit_runtime') THEN
                GRANT USAGE ON SCHEMA blazeaudit TO blazeaudit_runtime;
                GRANT SELECT ON blazeaudit.accounts, blazeaudit.account_keys,
                    blazeaudit.devices, blazeaudit.backups TO blazeaudit_runtime;
                GRANT UPDATE (updated_at) ON blazeaudit.accounts TO blazeaudit_runtime;
                GRANT INSERT ON blazeaudit.devices, blazeaudit.backups,
                    blazeaudit.audit_events TO blazeaudit_runtime;
                GRANT UPDATE (last_seen_at, display_name) ON blazeaudit.devices TO blazeaudit_runtime;
                GRANT UPDATE (status, ready_at) ON blazeaudit.backups TO blazeaudit_runtime;
            END IF;
        END
        $$
    """)


def downgrade():
    raise RuntimeError("Restore a database backup to roll back the initial migration.")
