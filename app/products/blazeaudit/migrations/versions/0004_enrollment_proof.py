"""Require proof of Key X before an installation can access backups."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE blazeaudit.devices ADD COLUMN key_verified_at timestamptz")
    op.execute("""
        CREATE TABLE blazeaudit.used_enrollment_challenges (
            digest bytea PRIMARY KEY CHECK (octet_length(digest) = 32),
            expires_at timestamptz NOT NULL
        )
    """)
    op.execute("CREATE INDEX used_challenge_expiry ON blazeaudit.used_enrollment_challenges (expires_at)")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'blazeaudit_runtime') THEN
                GRANT UPDATE (key_verified_at) ON blazeaudit.devices TO blazeaudit_runtime;
                GRANT SELECT, INSERT, DELETE ON blazeaudit.used_enrollment_challenges TO blazeaudit_runtime;
            END IF;
        END
        $$;
    """)


def downgrade():
    op.execute("DROP TABLE blazeaudit.used_enrollment_challenges")
    op.execute("ALTER TABLE blazeaudit.devices DROP COLUMN key_verified_at")
