# Setup and operations

## Local configuration

Copy `.env.example` to `.env` and fill in the settings for the demo
environment. Use distinct PostgreSQL administrator, migration, and runtime
passwords. For Compose, build both database URLs with the `postgresql+psycopg`
scheme, host `db`, port `5432`, and database `blazeaudit_db`. Use the
`blazeaudit_runtime` and `blazeaudit_migrator` roles and their matching
passwords. Percent-encode any reserved characters in the URL passwords.
Pass the migration URL to the operator service only.
Generate a separate wrapping key with `python -c "import secrets; print(secrets.token_hex(32))"`.
Put it in the local configuration and keep a separate secure copy. Keep the
wrapping key ID with that copy so wrapped account keys can be recovered.

The tracked `.env.example` leaves deployment credentials blank. Store
database and storage credentials, the wrapping key, and private certificates
in an ignored `.env` or `secrets/` folder or inject them from the server's
secret store. Keep database dumps and sample backup files beneath `local/`.
Keep those files available to the operator separately from the repository.

Use only synthetic inspection data and the existing demo account. Provision
the existing password and Key X at the terminal prompts. The API stores an
Argon2id hash and an encrypted Key X. The raw values do not belong in the
configuration file.

## Docker Compose

On the Linux host, point the API hostname at the server so Caddy can obtain a
certificate. Provision a private demo bucket. Enable block public access and
provide the API with credentials scoped to that bucket. The API needs
`s3:PutObject`, `s3:GetObject`, and `s3:ListBucket` on the isolated demo
bucket and its objects. Use a separate operator identity with
`s3:DeleteObject` for cleanup. Confirm the provider supports signed
create-only PUTs and exposes SHA-256 checksums on HEAD requests.
[S3 PUT](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutObject.html) ·
[S3 HEAD](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadObject.html)

From the project directory, run:

```sh
docker compose build api operator
docker compose up -d db
docker compose run --rm operator alembic upgrade head
docker compose run --rm operator app.products.blazeaudit.admin provision demo@example.com --limit 2
docker compose up -d api caddy
```

Use the existing demo email in place of `demo@example.com`. Check
`/v1/blazeaudit/health` on the configured HTTPS hostname. The contract is
available at `/v1/blazeaudit/openapi.json`. Compose uses one API worker so its in-memory
sign-in limits are shared by all requests. Keep the API and PostgreSQL ports
internal. Caddy is the public entry point.

The role bootstrap runs on an empty PostgreSQL volume. On an existing shared
instance, create `blazeaudit_db`, its migration and runtime roles, and its
connect grants with the server administrator before running Alembic. Keep the
same database boundary for future products.

## Operator commands

```sh
docker compose run --rm operator app.products.blazeaudit.admin devices demo@example.com
docker compose run --rm operator app.products.blazeaudit.admin revoke-device demo@example.com DEVICE_UUID
docker compose run --rm operator app.products.blazeaudit.admin set-device-limit demo@example.com 3
docker compose run --rm operator app.products.blazeaudit.admin set-status demo@example.com suspended
```

Run `cleanup-expired` periodically with the cleanup identity. It expires
abandoned reservations and retries deletion after a one-hour grace period.
Pass the operator's S3 credentials in the job environment using the
`BLAZEAUDIT_S3_` settings. This job leaves completed backups intact.

## Local development and tests

Use Python 3.13 and a disposable PostgreSQL database. For direct Python runs,
set both database URLs to the reachable PostgreSQL hostname and port.

Create the environment with `python -m venv .venv`. Activate it with
`.venv\Scripts\Activate.ps1` on PowerShell or `. .venv/bin/activate` on Linux.

```sh
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m uvicorn app.main:create_app --factory --no-access-log
```

Set `TEST_BLAZEAUDIT_DATABASE_URL` and `TEST_MIGRATION_DATABASE_URL` to the
runtime and migration roles on a disposable, migrated PostgreSQL database.
Then run `python -m pytest`. The API integration tests write synthetic demo
accounts and backups. They exercise the database with an in-memory storage
substitute. A separate test verifies the exact headers in the boto3 signature
and the checksum returned by storage. Use the deployed bucket and desktop app
for the real transfer and restore checks in [delivery](delivery.md).
