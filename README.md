# Subra Platform API

Subra Platform API is the backend for SubraLab applications. BlazeAudit is the
first product. The first release lets a preconfigured demo account sign in on
authorized devices and upload or restore encrypted backups. BlazeAudit also
supports local backup and restore while offline.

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
