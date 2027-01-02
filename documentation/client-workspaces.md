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

Browser-mode customer accounts can change their own password from the Account security panel after signing in. The current password is required, the replacement must meet the account password length policy, and a successful change revokes all existing sessions for that account. The current browser session is then replaced with a newly issued session. Password changes are recorded in the customer security audit history without recording password values.

A customer owner or administrator can reset a non-owner team member's password from Team accounts and client access. The reset revokes all sessions for that account and records a secret-free security audit event. The administrator must share the temporary password through a separate secure channel; the team member should change it after signing in. Administrators cannot reset the owner account, and users cannot reset their own password through this administrative action. A forgotten owner password still requires a customer-controlled installation recovery procedure and cannot be reset through the browser interface.

## Security and current boundary

This milestone provides separate local evidence stores for one trusted operator. It is not multi-user authentication, team role management, remote tenant isolation, or a client portal. The local browser service remains loopback-only. Do not expose it through a LAN, reverse proxy, tunnel, or public internet.

Remote customer-hosted agency deployment still requires authenticated user sessions, server-side organization and workspace authorization, role-based access, secure session lifecycle, transport protection, and authorization checks on every database and file operation. The local workspace registry is a foundation for that work, not a substitute for it.

Workspace records are not deleted by this interface. Existing evidence databases are preserved when switching workspaces.
