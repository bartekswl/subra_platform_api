# BlazeAudit demo backups

The first release is for one manually provisioned demo account with a known
email, password, device limit, and the same Key X already used by the demo app.
Use synthetic inspections, company details, and assets in this environment.

## Link a device

1. The user signs in locally on either PC using the existing demo setup, then
   opens **Database** and signs in to the online service with the demo
   credentials. A fresh demo installation gets the same local demo account
   from the installer.
2. The API authenticates the account, checks its status, and checks whether
   this installation already has a device record or needs an available slot.
3. A device with an available slot is recorded and receives the account's
   existing Key X. A registered device authenticated with its existing
   credential uses its current slot. Each account shows active devices and
   the allowed total.
4. BlazeAudit verifies the returned fingerprint matches the local Key X
   before linking or restoring. The installed demo account provides local
   access on both PCs. The online sign-in registers the device for cloud access.

If the account is full, show the active count and the limit, with instructions
to contact the demo operator to free a slot. The operator deactivates the
chosen device explicitly. A clean install that lost its stored device identity
uses a new slot.

## Back up and restore

- **Save local backup** and **Restore local backup** work offline through the
  existing file workflow.
- **Back up online** creates a fresh encrypted snapshot in BlazeAudit, uploads
  it, and shows success after the API confirms storage. Interrupted uploads
  stay out of the restore list.
- **Show backups** loads the account history on demand. Opening the Database
  tab leaves the desktop offline. The list shows the machine that created
  each backup along with the snapshot and upload dates. Notes can be added when
  uploading or edited later. Removing a backup hides it immediately and
  queues deletion of its storage object after the upload window and grace period.
- The API stores device registration and last sign-in dates. Operators can
  inspect active and revoked entries through the database or device command.
- **Restore online backup** shows the account's available backups, with the
  date the snapshot was created. BlazeAudit downloads and verifies the file
  before showing the existing restore preview and confirmation.
- After a successful restore, the Database tab shows **Last restored from
  Local** or **Last restored from Online**, the backup creation date, and the
  restore time. Store this record outside the data being restored. A failed or
  canceled operation leaves the last successful restore visible.
- Use a local sign-in for offline work. Cloud actions report when the server
  is unavailable or the device lacks online access.

## Release acceptance

The demo passes when a second PC signs in, uses one additional slot, and
restores the first PC's sample report, settings, and assets using the same
Key X. Repeated sign-in on either PC uses the same slot. Attempting sign-in
past the limit leaves the device count unchanged. Local export and restore
pass both offline and with the API returning errors.

Self-service registration, email change and recovery, password reset, billing,
production activation tickets, scheduled uploads, and a graphical admin portal
belong to later releases.
