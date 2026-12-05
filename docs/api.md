# BlazeAudit API contract

All paths below start with `/v1/blazeaudit`. Use HTTPS and JSON for API
requests. Use UTC timestamps in ISO 8601 format. Transfer backup bytes
directly between the desktop and the private object store.

The running service serves its OpenAPI contract at
`/v1/blazeaudit/openapi.json`. The source contract is in
[`design/blazeaudit/openapi.yaml`](../design/blazeaudit/openapi.yaml).

| Method and path | Request | Result |
| --- | --- | --- |
| `GET /health` | None | Service availability. No account data or configuration. |
| `POST /sessions/challenge` | Email, installation UUID, and proposed device credential in the bearer header | A signed challenge valid for two minutes |
| `POST /sessions` | Email, password, installation UUID, device label, challenge, proof of Key X, and the same bearer credential | Account summary, device ID, key ID, and fingerprint |
| `GET /account` | Device bearer credential | Account status, active device count, allowed count, current device, and key identity |
| `PUT /backups/{backup_id}` | Device credential plus key ID, format version, snapshot date, byte length, and SHA-256 | Pending reservation and a short-lived PUT URL with required headers, or the matching ready record |
| `POST /backups/{backup_id}/complete` | Device credential | Ready backup metadata after storage verification |
| `GET /backups` | Device credential and optional cursor | Account's ready backups ordered by snapshot date and ID, plus next cursor |
| `PATCH /backups/{backup_id}` | Device credential and `description` | Updated backup note, or `null` to clear it |
| `DELETE /backups/{backup_id}` | Device credential | Removes the backup from history and queues its storage object for cleanup |
| `POST /backups/{backup_id}/download` | Device credential | A short-lived GET URL and the expected size, checksum, format version, and Key X identity |

## Payload fields

- Sign-in accepts `email`, `password`, `installation_id`, `device_name`,
  `challenge`, and `proof`. It returns `account` with `id`, `email`, `status`,
  `active_device_count`, and `max_active_devices`; `device` with its server
  `id` and `installation_id`; and `key` with `id` and `fingerprint`.
  Key fingerprints use lowercase SHA-256 hex.
- A reservation accepts `key_id`, `format_version`, `snapshot_at`,
  `size_bytes`, and `sha256` as lowercase hex. The list and completion
  responses return these fields plus `id`, `status`, `ready_at`, and
  `description`. The response also includes `source_device_name`, captured
  when the originating device reserves the upload. An optional description can be saved on upload and later
  updated from any authorized device on the account.
- Transfer instructions have `url`, `expires_at`, and any
  `required_headers`. Keep those values in Electron's main process.

## Sign-in and retries

Electron creates and securely stores an installation UUID and a random
32-byte device credential before its first sign-in request. Encode the
credential as base64url. Request a challenge using that bearer credential and
installation UUID. The API binds the challenge to both values and the supplied
email without looking up the account. Derive the proof key as
`HMAC-SHA256(decoded_key_x, 'BlazeAudit.enrollment.proof.v1')`. Send `proof` as
lowercase hex of `HMAC-SHA256(proof_key, ASCII(challenge))`. The API verifies
the password and proof against the same account before registering the device.
A successful sign-in consumes the challenge. HTTPS protects the request and
the backup API never transmits raw Key X.

Other routes check the bearer credential's digest against an active device
that completed proof of Key X, and verify its active account and current key.
Devices enrolled before migration 0004 must sign in again to prove Key X.

After a lost sign-in response, request a fresh challenge with the same
installation UUID and credential. Successful sign-in reuses the device slot.
If a registered installation ID is presented with
a different credential, return a conflict and keep the existing registration.
Use a new installation identity when the old credential is lost.

## Upload and download

Generate a backup UUID on the desktop before encrypting the snapshot. Reuse
it for upload retries. An identical reservation request for an eligible
pending object can receive a renewed URL within the reservation window.
Changed metadata for that UUID returns a conflict. When a retry finds the
object already uploaded, finalize the existing upload.

Require the PUT link to bind the exact object key, checksum, and create-only
condition. Use a provider that supports signed request headers and a
conditional upload such as `If-None-Match: *`. This prevents a usable upload
URL from overwriting a verified backup. Check the length and the
storage-verified checksum during finalization. Only issue a GET link after
checking account ownership, key identity, device status, and ready state.
[S3 presigned URLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html) ·
[Conditional writes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)

## Errors

Return `code`, `message`, and `request_id` in an error response.

| HTTP | Code | Desktop behavior |
| --- | --- | --- |
| 401 | `invalid_credentials` | Prompt for sign-in. Use the same message for an unknown email, wrong password, or invalid key proof. |
| 403 | `access_inactive` | Explain that cloud access is disabled. Local sign-in and local backups remain available. |
| 404 | `backup_not_found` | Treat a missing, unauthorized, or unavailable backup as unavailable. |
| 409 | `device_limit_reached` | Show device usage after the password and Key X have been verified. |
| 409 | `installation_conflict`, `backup_conflict`, or `upload_incomplete` | Explain the conflict or retry the pending upload as appropriate. |
| 422 | `invalid_request` | Surface the validation issue using user-facing labels. |
| 429 | `rate_limited` | Respect `Retry-After` when supplied. |
| 503 | `service_unavailable` | Offer retry and keep the local workflow usable. |
