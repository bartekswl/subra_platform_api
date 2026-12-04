# Subra Platform API technical design

BlazeAudit is the first product. The initial release supports cloud backup and
restore for one preconfigured demo account. An installation signs in with the
demo email and password. The API checks account status and device allowance,
then returns the account's existing Key X. Electron matches it against any
existing local key. Subsequent cloud requests use the device credential.

## Stack

| Layer | Technology | Responsibility |
| --- | --- | --- |
| API | Python 3.13, FastAPI, Uvicorn | HTTP routing, authentication, and service process |
| Validation | Pydantic 2, OpenAPI 3.1 | Request and response models for the API and desktop integration |
| Persistence | PostgreSQL 18, SQLAlchemy 2, psycopg 3, Alembic | Relational data, transactions, connection pooling, and versioned migrations |
| Backup storage | Private S3-compatible bucket, boto3 | Encrypted backup objects, checksums, and short-lived upload and download URLs |
| Credentials | argon2-cffi and cryptography | Argon2id password verification and authenticated server-side wrapping of Key X |
| Hosting | Docker Compose, Ubuntu PostgreSQL, Ubuntu Caddy | API container with independent database and HTTPS services |
| Tests | pytest and HTTPX | API contract and integration tests against PostgreSQL and S3-compatible storage |

Use synchronous SQLAlchemy sessions and FastAPI's regular `def` handlers with
psycopg and boto3. Each database transaction has an explicit scope. Upload and
download traffic goes directly between Electron and object storage. Pin exact
dependency versions when adding the Python project configuration.
[FastAPI](https://fastapi.tiangolo.com/) ·
[SQLAlchemy PostgreSQL dialect](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html)

## Database design

[The SQL schema](blazeaudit/schema.sql) defines the five tables in a
`blazeaudit` schema inside `blazeaudit_db`. Local app storage remains SQLite.
One PostgreSQL service on Ubuntu hosts a separate database for each
SubraLab product. The BlazeAudit module owns its Alembic migrations, which
use a role separate from the runtime role. A read-only database role exposes
inspection views to pgAdmin over SSH.

Use the account row as the lock for device enrollment, revocation, and device
limit changes. Verify the password before taking the lock, then recheck the
account's status and that the password hash used for verification still
matches. In the same transaction, reuse a matching active installation or
count current devices and grant a new slot. The database constraints enforce
identities and ownership, and the enrollment transaction enforces the limit.
[PostgreSQL row locks](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS)

Reserve each upload before issuing its URL. Bind the object key, checksum,
and create-only condition to the URL. On completion, verify the object in
storage before starting the final write transaction. Recheck authorization
and transition only an unexpired pending row to ready. Use the same actual
time for the expiry comparison and the `ready_at` value. A repeat after a
successful completion returns the existing record. If cleanup expires the
reservation first, completion fails and the desktop can reserve a new UUID.
The first release uses a single PUT per backup, with a configurable size
limit up to the contract ceiling of 5 GB.

## API contract

[The OpenAPI document](blazeaudit/openapi.yaml) specifies the first seven
operations under `/v1/blazeaudit`. Sign-in is the only operation that returns
Key X. Backup history lists ready records only, and download authorization
includes the expected encrypted file length and checksum. Apply
`Cache-Control: no-store` to authenticated responses and never log a Key X,
device credential, or signed storage URL.
[OpenAPI 3.1](https://spec.openapis.org/oas/v3.1.0.html)

The first integration checks cover two simultaneous sign-ins for the last
device slot, a retried sign-in after a lost response, a completed backup
download on a second authorized device, and a rejected restore with a
mismatched key. See the [delivery checklist](../docs/delivery.md) for the
rest of the demo acceptance criteria.
