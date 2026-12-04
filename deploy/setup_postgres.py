"""Prepare the BlazeAudit database on Ubuntu and update the server's .env."""

import os
import subprocess
from pathlib import Path
from secrets import token_hex
from urllib.parse import quote

MIGRATOR_PASSWORD = "BLAZEAUDIT_MIGRATOR_PASSWORD"
RUNTIME_PASSWORD = "BLAZEAUDIT_RUNTIME_PASSWORD"
ADMIN_PSQL = [
    "sudo", "-u", "postgres",
    f"--preserve-env={MIGRATOR_PASSWORD},{RUNTIME_PASSWORD}",
    "psql", "-X", "--no-password", "--set=ON_ERROR_STOP=1",
    "--host=/var/run/postgresql", "--port=5432", "--username=postgres", "--dbname=postgres",
]


def setup():
    deploy_dir = Path(__file__).resolve().parent
    env_path = deploy_dir.parent / ".env"
    if not env_path.is_file() or env_path.stat().st_mode & 0o077:
        raise SystemExit("Create .env with owner-only permissions before setup.")
    lines = env_path.read_text(encoding="utf-8").splitlines()
    settings = {}
    for line in lines:
        name, sep, value = line.partition("=")
        name = name.strip()
        if sep and name in (MIGRATOR_PASSWORD, RUNTIME_PASSWORD):
            if name in settings:
                raise SystemExit(f"Remove the duplicate {name} definition from .env.")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            settings[name] = value

    context = subprocess.check_output(
        ADMIN_PSQL + ["-At", "-c", "SHOW listen_addresses"], text=True
    ).strip()
    listeners = {address.strip() for address in context.split(",")}
    if not listeners or not listeners <= {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("PostgreSQL must listen on loopback for this deployment.")

    generated_passwords = not all(settings.get(name) for name in (MIGRATOR_PASSWORD, RUNTIME_PASSWORD))
    settings[MIGRATOR_PASSWORD] = settings.get(MIGRATOR_PASSWORD) or token_hex(32)
    settings[RUNTIME_PASSWORD] = settings.get(RUNTIME_PASSWORD) or token_hex(32)
    if settings[MIGRATOR_PASSWORD] == settings[RUNTIME_PASSWORD]:
        raise SystemExit("The migration and runtime roles need different passwords.")
    if generated_passwords:
        # Keep the same credentials if PostgreSQL setup stops halfway through.
        write_settings(env_path, lines, settings)
        lines = env_path.read_text(encoding="utf-8").splitlines()
    subprocess.run(
        ADMIN_PSQL + ["--quiet", "--file=-"],
        input=(deploy_dir / "postgres-init.sql").read_text(encoding="utf-8"),
        text=True, env=os.environ | settings, check=True,
    )
    for role, password_field, url_field in (
        ("blazeaudit_migrator", MIGRATOR_PASSWORD, "MIGRATION_DATABASE_URL"),
        ("blazeaudit_runtime", RUNTIME_PASSWORD, "BLAZEAUDIT_DATABASE_URL"),
    ):
        password = settings[password_field]
        result = subprocess.run(
            ["psql", "-X", "--no-password", "-At", "--host=127.0.0.1", "--port=5432",
             f"--username={role}", "--dbname=blazeaudit_db", "-c", "SELECT 1"],
            text=True, env=os.environ | {"PGPASSWORD": password, "PGREQUIREAUTH": "scram-sha-256"},
            capture_output=True,
        )
        if result.returncode != 0 or result.stdout.strip() != "1":
            raise SystemExit(f"Could not sign in as {role}. Check the local PostgreSQL role and .env.")
        settings[url_field] = (
            f"postgresql+psycopg://{role}:{quote(password, safe='')}@127.0.0.1:5432/blazeaudit_db"
        )

    write_settings(env_path, lines, settings)
    print("Ubuntu PostgreSQL is ready. Both database logins were verified and .env was updated.")


def write_settings(path, lines, settings):
    os.umask(0o077)
    temporary = path.with_name(".env.postgres.new")
    with temporary.open("x", encoding="utf-8") as target:
        for line in lines:
            if line.partition("=")[0].strip() not in settings:
                target.write(line + "\n")
        for name, value in settings.items():
            target.write(f"{name}={value}\n")
    os.replace(temporary, path)


if __name__ == "__main__":
    setup()
