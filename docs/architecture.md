# Architecture

Run one FastAPI application in Docker behind the Ubuntu Caddy service. Keep BlazeAudit
under `app/products/blazeaudit/`. When another product joins, give it its own
router, database connection, migrations, and storage policy. Share only
infrastructure code that the products actually need.

```text
BlazeAudit desktop -- HTTPS --> Caddy --> Subra Platform API
                                               |
                                               +--> PostgreSQL / blazeaudit_db
                                               +--> Private BlazeAudit backup bucket

BlazeAudit desktop -- short-lived HTTPS URL --> BlazeAudit backup bucket
```

One Ubuntu PostgreSQL instance hosts separate databases and stays available
when Docker is stopped. The initial database is
`blazeaudit_db`. The BlazeAudit module owns its Alembic history and the first
migration uses the [initial SQL schema](../design/blazeaudit/schema.sql).
The runtime role has the data privileges it
needs and connects only to `blazeaudit_db`. Use a separate migration role for
schema changes. Remove default `PUBLIC` connect grants on the product
databases and grant access explicitly, including for future databases.
[PostgreSQL privileges](https://www.postgresql.org/docs/current/ddl-priv.html)

The API stores account and backup metadata in PostgreSQL. The object bucket
stores encrypted backup bytes. Electron builds, encrypts, downloads, and
opens the backup locally. The API authorizes transfers by issuing short-lived
URLs scoped to one object and one operation. Keep PostgreSQL off the public
network and keep the bucket private.
[Presigned S3 URLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html)

## Repository layout

```text
app/
  main.py
  products/
    blazeaudit/
      router.py
      service.py
      admin.py
      devices.py
      backups.py
      storage.py
      migrations/
tests/
deploy/
design/
docs/
local/                     # Ignored work notes and fixtures
```

Use SQLAlchemy and Alembic for persistence, Pydantic for request validation,
and Docker Compose for the API. Runtime versions
are pinned in `requirements.txt`. Keep backup storage credentials,
database credentials, and Key X wrapping secrets outside the repository.
Provision demo and test environments with distinct database, storage, and
wrapping credentials.
