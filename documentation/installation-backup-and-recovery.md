# Complete customer installation backup and recovery

## Scope

The complete installation backup is one shared-engine operation. It includes the customer-local account database, workspace registry, the root evidence database when present, every registered client workspace evidence database, and files in the local imports directory. It does not connect to a Thorio-hosted service.

The archive is encrypted with AES-256-GCM. A customer-supplied passphrase is processed with scrypt to derive the encryption key. The encrypted archive authenticates its contents, and the internal manifest records a SHA-256 digest and byte size for every included file.

## Verification before recovery

Before any restore changes the active installation, the engine:

1. Authenticates and decrypts the archive using the supplied passphrase.
2. Rejects unsupported versions, duplicate entries, unsafe paths, symbolic links, missing files, and oversized archives.
3. Checks every file against its manifest size and SHA-256 digest.
4. Runs SQLite integrity checks on the customer account database, workspace registry, and included SQLite files.
5. Confirms every registered workspace has its own evidence database.
6. Confirms the workspace grants refer to existing users and workspaces.
7. Verifies the evidence hash chain in each registered workspace and the root evidence database, when present.
8. Confirms the backup does not restore active browser account sessions.

A failed check stops recovery before the active installation is replaced.

## Restore behavior

The engine extracts and validates the backup in a separate staging directory. Only after validation succeeds does it move the current customer data directory aside and atomically move the staged installation into place. The prior installation is retained beside the restored directory as a rollback copy. If the final move fails, the engine attempts to put the prior directory back.

Browser restore invalidates the current browser account session. The user must sign in again using an account in the restored installation. All saved account sessions are revoked in a portable backup, and failed-login counters are cleared. This avoids carrying an active session to another device.

## Customer responsibilities and boundaries

- The backup passphrase is not stored by Thorio Verity and cannot be recovered. Keep it separately from the backup.
- Backups contain sensitive customer and agency information. Store the encrypted file in a protected location.
- Credentials stored in Windows Credential Manager, macOS Keychain, or Linux Secret Service are not included. Re-save those credentials after moving to another computer.
- The backup is portable across supported desktop platforms, subject to the product version and data schema being compatible.
- The desktop application supports backups up to the engine's 2 GiB archive limit. Browser download is limited to 256 MiB; browser restore and verification accept uploads up to 2 GiB.
- Backup processing uses temporary local staging files that are removed after successful completion or handled failure. Customers should protect the local device and its temporary storage.
- The previous installation copy is intentionally retained after restore. After confirming the restored installation, the customer may remove that rollback copy using their own operating-system file manager.
- This feature protects installation data and detects archive/database tampering. It does not replace endpoint security, independent security review, or a customer disaster-recovery policy.
