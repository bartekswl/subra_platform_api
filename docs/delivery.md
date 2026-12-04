# Implementation and testing

## Build order

1. Create the FastAPI app and the BlazeAudit module. Add a private PostgreSQL
   connection, separate migration credentials, and the initial Alembic
   migration for the reviewed data model.
2. Build the management command to provision a demo account and key, set
   its device limit, and list or deactivate devices. Build device sign-in and
   verify that concurrent requests respect the configured limit.
3. Add backup reservation, completion, history, and download. Test the
   chosen object store's checksum and create-only guarantees before using
   it for the demo.
4. Connect BlazeAudit's main process. Reuse the current backup snapshot
   builder and restore flow, separating file dialogs from backup creation
   and inspection. Use the existing demo installer to set up the offline
   account on both PCs. Keep the device credential and Key X in the main
   process. Expose cloud actions and safe metadata to the renderer through IPC.
5. Add sign-in, device usage, and online backup controls to the Database tab.
   Record the source, snapshot date, and restore time in local protected state
   after the restore finishes. Verify this metadata survives a subsequent
   restart and that failed restores preserve the previous record.

## Review before deployment

- Confirm the demo storage provider's signed-header, checksum verification,
  and conditional-write support. Set the file-size cap, reservation window,
  and backup URL lifetime using a representative demo backup.
- Establish how the operator injects the existing demo Key X and backs up
  the server wrapping secret. Verify access in the demo environment.
- Pick a demo device limit and document who can reclaim slots.
- Select the server hostname, configure HTTPS, and run migrations with the
  migration role. Confirm that the API role cannot connect to another
  product's database.

## Release checks

| Test | Expected behavior |
| --- | --- |
| Sign in on two demo PCs below the limit | Two device records and the same key identity on both PCs |
| Retry after the sign-in response is lost | Same device record and active device count |
| Submit two sign-ins for the last free slot | Exactly one succeeds |
| Present a mismatched key on a locally initialized PC | Linking fails. The local database opens with its original key. |
| Suspend the account or deactivate a device | Cloud operations stop for the affected account or device. Local restore still works. |
| Upload an interrupted or altered snapshot | The object stays out of history. |
| Repeat a complete request or reuse an upload URL | One ready backup. The ready object cannot be replaced. |
| Request another account's backup or use a wrong key | Access or restore fails before local files are replaced. |
| Restore a verified online backup on a second PC | Sample reports, settings, and assets reopen correctly. The tab shows Online and both dates. |
| Restore an offline backup with the API unreachable | Local restore completes. The tab shows Local and both dates. |
| Fail during apply after a valid preview | Restore rolls back to the pre-restore state and retains the prior successful restore record. |

Use an isolated PostgreSQL test database and object bucket. Verify backup
restore with the actual desktop flow, including the confirmation for older
snapshots, before distributing the demo build.
