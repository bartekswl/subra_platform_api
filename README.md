# Subra Platform API

Subra Platform API is the backend for SubraLab applications. BlazeAudit is the
first product. The first release lets a preconfigured demo account sign in on
authorized devices and upload or restore encrypted backups. BlazeAudit also
supports local backup and restore while offline.

Copyright © 2026 SubraLab. All rights reserved. [Proprietary notice](LICENSE)

## Features

- Preconfigured demo account sign-in with enrollment and revocation for individual devices.
- Device allowance enforced in PostgreSQL during enrollment.
- Private encrypted backup uploads, verified completion, history, and authorized download.
- Separate routes, database credentials, migrations, and storage policy for each product.

## Stack

Python 3.13, FastAPI, Pydantic, SQLAlchemy, psycopg, Alembic, PostgreSQL 18,
and private S3-compatible storage. Docker Compose runs the Python service on
Linux. PostgreSQL and Caddy run directly on Ubuntu as system services.

## Getting started

Create a local `.env` using [`.env.example`](.env.example) and follow the
[setup guide](docs/setup.md) to install PostgreSQL, provision the account, and
start the service. The guide includes pgAdmin access and local test commands.

## Project structure

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI application factory |
| `app/products/blazeaudit/` | BlazeAudit routes, credentials, devices, backups, and operator commands |
| `app/products/blazeaudit/migrations/` | BlazeAudit database migrations |
| `deploy/` | PostgreSQL role bootstrap and Caddy configuration |
| `design/` | Technical design, SQL schema, and OpenAPI contract |
| `tests/` | API and integration checks |

## Documentation

| Design | Purpose |
| --- | --- |
| [BlazeAudit demo backups](docs/blazeaudit-backups.md) | User flows, device limits, scope, and acceptance criteria |
| [Architecture](docs/architecture.md) | Product modules, deployment, and database isolation |
| [Data model](docs/data-model.md) | Accounts, keys, devices, backup records, and constraints |
| [API contract](docs/api.md) | Requests, responses, errors, and retry behavior |
| [Security and recovery](docs/security.md) | Credentials, Key X, encryption, and future account recovery |
| [Implementation and testing](docs/delivery.md) | Build order, integration points, and release checks |

The [technical design](design/README.md) records the Python stack,
[PostgreSQL schema](design/blazeaudit/schema.sql), and
[OpenAPI contract](design/blazeaudit/openapi.yaml). Verify an encrypted
backup round trip through the demo API before connecting the desktop app.
