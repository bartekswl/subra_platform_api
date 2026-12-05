# Security and recovery

## Account and device credentials

Provision accounts from the server's management command. The server stores
an Argon2id password hash and a digest of each random device credential.
Sign-in and challenge issuance are rate-limited by account and source. Keep
request bodies and credential headers out of logs.
[Argon2 guidance](https://www.rfc-editor.org/rfc/rfc9106.html#section-4)

Electron keeps the device credential in its main process and protects it
with Windows DPAPI through Electron's safe storage. Each cloud request
checks the enrollment proof status, device status, account status, and key
identity. A valid bearer credential authorizes backup operations until
revoked. Deactivation blocks new cloud requests. An already issued storage
URL can remain usable until it expires, so keep its lifetime short.

The tester installer carries a shared credential fixture. Use that account
with synthetic data only. Provision production accounts with independently
generated keys and passwords.

## Key X

Import the demo's existing 32-byte Key X through the provisioning command
so it can open existing data. Wrap it on the server with authenticated
encryption and a separately managed wrapping key. Bind the wrapping
operation to the account and key IDs, record the wrapping key ID, and back
up the wrapping secret separately from PostgreSQL. The application needs the
account's existing Key X before enrollment. It sends a proof for a two-minute
server challenge bound to the account email, installation UUID, and bearer
credential. The API verifies the proof against that account's wrapped key
and records successful use of the challenge in PostgreSQL. The signing
response includes a key ID and SHA-256 fingerprint. Raw Key X stays outside
the public protocol.
[Proof-of-possession replay prevention](https://www.rfc-editor.org/rfc/rfc9449.html#section-11.1)

Desktop sign-in checks the returned key's fingerprint and compares it with
the existing local Key X. A mismatch stops linking and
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
