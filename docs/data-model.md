# BlazeAudit data model

Use UUIDs for server identifiers and timezone-aware UTC timestamps. The
server account ID stays stable. Email is a normalized sign-in name that can
change in a later release.

| Table | Fields | Rules |
| --- | --- | --- |
| `accounts` | `id`, `email`, `email_normalized`, `password_hash`, `status`, `max_active_devices`, `created_at`, `updated_at` | Unique normalized email. Status is `active` or `suspended`. The device limit is a positive integer. |
| `account_keys` | `id`, `account_id`, `wrapped_key_x`, `wrapping_key_id`, `fingerprint`, `created_at` | One key per account for the first release. The fingerprint is SHA-256 of the decoded key bytes. Wrap Key X with an authenticated encryption mechanism using a separately managed server key. |
| `devices` | `id`, `account_id`, `key_id`, `installation_id`, `credential_digest`, `display_name`, `status`, `registered_at`, `last_seen_at`, `key_verified_at`, `revoked_at` | Unique account and installation pair. Unique credential digest for lookup. Cloud access requires an active device, an active account, and verified possession of the account's current key. |
| `used_enrollment_challenges` | `digest`, `expires_at` | Digest of a challenge used for successful enrollment. Expired entries can be removed. |
| `backups` | `id`, `account_id`, `key_id`, `device_id`, `object_key`, `status`, `format_version`, `size_bytes`, `sha256`, `snapshot_at`, `reserved_at`, `expires_at`, `ready_at` | The recorded device and key must belong to the backup account. Each object key is unique. Status is `pending`, `ready`, or `expired`. A ready record has a verified object and a server completion time. |
| `audit_events` | `id`, `account_id`, `device_id`, `action`, `outcome`, `request_id`, `created_at` | Record administrative changes, sign-in and device outcomes, and backup completion. Allow account or device IDs to be absent where they could not be established. |

Use composite foreign keys for the account, device, and key relationships so
the database rejects mixed ownership. Index the active-device count by
account and the history query by account, status, snapshot date, and backup
ID. Cursor pagination uses the snapshot date and ID together for a stable
sort. Record the snapshot timestamp reported by the app separately from the
server completion time.

## Device limit transaction

After authenticating the account password, lock the account row in a
transaction. Verify the proof of Key X, check account status, and consume the
challenge in that transaction. Look up the installation. If it is active
and its credential matches, update the last-seen time and return the current
device. For a fresh installation, count active devices and create the device
only if a slot is free. Deactivation and limit changes take the same account
lock. A limit reduction below the active count requires the operator to
deactivate devices first. A revoked device record stays available for audit.

## Backup lifecycle

Reserve the record as `pending` before issuing an upload URL. Record the
client-declared length and SHA-256 with the reservation. Finalization verifies
the stored object's checksum and length, then conditionally changes the
record from `pending` to `ready`. If finalization repeats, return the existing
ready record. History and downloads expose ready backups only.

Expire incomplete reservations after their upload window. A cleanup job can
remove their objects after link expiry and a grace period for in-flight
uploads. Recheck for late objects. Keep completed backups during the demo,
with configurable limits on object size and pending work per account.
