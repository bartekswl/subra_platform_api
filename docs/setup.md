# Setup and operations

## Local configuration

Copy `.env.example` to `.env` and fill in the settings for the demo
environment. The PostgreSQL setup command creates or reuses the migration
and runtime passwords and writes their loopback database URLs. It checks
both logins before saving the URLs. Pass the migration URL to the operator
service only. Ubuntu administrators can use `sudo -u postgres psql`.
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

## PostgreSQL on Ubuntu

Install PostgreSQL 18 as a system service. Run the following on the Vultr host:

```sh
sudo apt update
sudo apt install -y postgresql-18
sudo systemctl enable --now postgresql
pg_lsclusters
```

Keep PostgreSQL on loopback port `5432`. In the project checkout, run
`sudo python3 deploy/setup_postgres.py` to create `blazeaudit_db` and its
roles or verify existing credentials. The command preserves other databases,
the R2 credentials, and the wrapping key. To move an existing Docker database,
back up and restore that database into the Ubuntu instance before switching
the API. Retain the Docker volume until the restored data is verified.

## API container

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
docker compose --profile operator build api operator
docker compose --profile operator run --rm operator alembic upgrade head
docker compose --profile operator run --rm operator app.products.blazeaudit.admin provision demo@example.com --limit 2
docker compose up -d api
curl --fail http://127.0.0.1:8000/v1/blazeaudit/health
```

Use the existing demo email in place of `demo@example.com`. The Linux API and
operator containers share the host network so they can reach PostgreSQL on
loopback. Uvicorn listens on loopback as well. Compose uses one API worker so
its in-memory sign-in limits are shared by all requests.
[Docker host networking](https://docs.docker.com/engine/network/drivers/host/)

## Caddy on Ubuntu

Install Caddy 2.10 or later from the upstream Caddy repository. Install
`deploy/Caddyfile` as a site configuration for `api.subralab.net`. On a
server with other sites, place it in the existing site import directory or
add its site block to the existing configuration. Validate the combined
configuration with `sudo caddy validate --config /etc/caddy/Caddyfile`
and reload with `sudo systemctl reload caddy`.
[Caddy installation](https://caddyserver.com/docs/install#debian-ubuntu-raspbian)

Check `/v1/blazeaudit/health` on the configured HTTPS hostname. The contract is
available at `/v1/blazeaudit/openapi.json`. Caddy is the public entry point.

## pgAdmin access

On Vultr, set a password for the inspection role after applying migrations:

```sh
sudo -u postgres psql -X -d postgres -c '\password blazeaudit_reader'
```

On the Windows PC, open an SSH tunnel to the host:

```powershell
ssh -N -L 127.0.0.1:15432:127.0.0.1:5432 -i "$env:USERPROFILE\.ssh\id_ed25519_subralab" root@155.138.145.221
```

In pgAdmin, use host `127.0.0.1`, port `15432`, maintenance database
`blazeaudit_db`, and username `blazeaudit_reader`. Use the password set in
psql. The `blazeaudit_read` schema shows accounts, devices, and backup
records. This role has read access to those views.

Keep separate, encrypted off-server PostgreSQL backups and the wrapping key
needed to recover existing Key X records. Establish a tested recovery process
before storing live accounts.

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
