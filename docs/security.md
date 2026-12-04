# Security and recovery

## Account and device credentials

Provision the demo account from the server's management command. Keep the
demo password and existing demo Key X in deployment secrets. The server
stores an Argon2id password hash and a digest of each random device
credential. Rate-limit sign-in by account and source, and avoid logging
request bodies or credential headers on these routes.
[Argon2 guidance](https://www.rfc-editor.org/rfc/rfc9106.html#section-4)

Electron keeps the device credential in its main process and protects it
with Windows DPAPI through Electron's safe storage. Each cloud request
checks device status, account status, and key identity. A device credential
can authorize backup operations. Retrieving Key X requires account
authentication. Deactivation blocks new cloud requests. An already issued
storage URL can remain usable until it expires, so keep its lifetime short.

The demo credentials and Key X are shared among demo installations. Use a
separate demo environment with synthetic data only. Keep production
accounts, storage, and secrets outside this environment.

## Key X

Import the demo's existing 32-byte Key X through the provisioning command
so it can open existing data. Wrap it on the server with authenticated
encryption and a separately managed wrapping key. Bind the wrapping
operation to the account and key IDs, record the wrapping key ID, and back
up the wrapping secret separately from PostgreSQL. A verified sign-in on an
authorized device returns the same Key X over HTTPS. Exclude that response
from caches and logs.

Desktop sign-in checks the returned key's fingerprint and compares it with
the existing local Key X when one exists. A mismatch stops linking and
leaves local data readable under its original key. Keep the existing local
manifest fingerprint format. The API's full fingerprint and stable key ID
are separate fields. Key X is used locally for the database and backup.
Routine cloud requests send the device credential and key ID.

## Backup format

The cloud format has its own version and omits the recovery copy currently
protected by the readable account email in legacy local backups. Use an
authenticated encryption format with a distinct cloud-backup key derived
from Key X using HKDF-SHA-256 and a fixed format-specific context. Use
AES-256-GCM with a fresh random nonce for each backup. Authenticate the
version, account UUID, key UUID, backup UUID, and snapshot date as
associated data. The desktop validates those fields and the encrypted
payload before restore.
[HKDF](https://www.rfc-editor.org/rfc/rfc5869.html) ·
[GCM authenticated encryption](https://csrc.nist.gov/pubs/sp/800/38/d/final)

Keep the current local file workflow, including offline reading of existing
`.blazebak` files. Track the legacy recovery format separately for migration
and retirement. Cloud upload accepts fresh snapshots in the cloud format.
The API verifies transfer size and checksum. The desktop also verifies the
encryption tag and account/key binding before exposing the restore action.

## Future account recovery

Use the server account UUID as the permanent link to devices, keys, and
online backups. Future email changes and resets can then update sign-in
credentials after verified recovery while the account and Key X stay the
same. Keep future online password recovery separate from the desktop
password. Before enabling email changes, design how the desktop migrates
its email-derived storage identity and how legacy offline backups are
verified under the new address.

Key X rotation is a separate recovery project. Backups must remain
associated with the actual key used to encrypt them. Define retention and
recovery of prior encryption keys before offering key rotation.
