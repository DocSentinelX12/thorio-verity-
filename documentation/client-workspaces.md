# Local client workspaces

Thorio Verity now provides a local agency workspace foundation through the shared desktop and browser application.

## What is included

- Create named client workspaces from the Client workspaces screen.
- Each workspace receives a distinct SQLite evidence database under the customer's Thorio Verity data directory.
- Open a workspace to direct the shared scenario runner, workflow engine, evidence history, reports, and Evidence Passport exports to that workspace's database.
- The registry stores workspace identifiers and names. Workspace database paths are generated from validated identifiers and are not accepted as arbitrary paths from the workspace API.
- Workspace evidence, customer accounts, access grants, the workspace registry, and local imports are included in the encrypted complete-installation backup and recovery workflow.
- Workspace creation and selection are available through the same engine bridge in desktop mode and the local loopback browser mode.

## Customer account passwords

New team accounts receive a temporary password and must replace it at first sign-in. Browser-mode customer accounts can change their own password from the Account security panel after signing in. The current password is required, the replacement must meet the account password length policy, and a successful change revokes all existing sessions for that account. The current browser session is then replaced with a newly issued session. Password changes are recorded in the customer security audit history without recording password values.

An owner or administrator can reset a non-owner account from the Customer administration panel. Only the owner can reset an administrator account. A reset assigns a temporary password, revokes every active session for that account, and requires the user to choose a new password before accessing the product again. Password values are never written to the security audit. The owner account itself cannot be reset through this panel; protect the owner credentials and encrypted installation backups accordingly.

## Security and current boundary

The customer-controlled local browser edition includes account setup and sign-in, owner/administrator/tester/reviewer roles, per-workspace grants, account disablement, password changes, administrator password resets, and engine-enforced workspace authorization. Separate evidence databases are resolved from trusted workspace identifiers. The local browser service remains loopback-only. Do not expose it through a LAN, reverse proxy, tunnel, or public internet.

Remote customer-hosted multi-user deployment and client portals are not enabled. They require a separate verified network deployment milestone, including customer-configured TLS, hardened session and CSRF controls, secure process lifecycle, and complete authorization coverage for every network-accessible operation. Desktop local mode continues to use the operating-system user boundary.

Workspace records are not deleted by this interface. Existing evidence databases are preserved when switching workspaces.
