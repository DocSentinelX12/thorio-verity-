# Local client workspaces

Thorio Verity now provides a local agency workspace foundation through the shared desktop and browser application.

## What is included

- Create named client workspaces from the Client workspaces screen.
- Each workspace receives a distinct SQLite evidence database under the customer's Thorio Verity data directory.
- Open a workspace to direct the shared scenario runner, workflow engine, evidence history, reports, and Evidence Passport exports to that workspace's database.
- The registry stores workspace identifiers and names. Workspace database paths are generated from validated identifiers and are not accepted as arbitrary paths from the workspace API.
- Workspace evidence, customer accounts, access grants, the workspace registry, and local imports are included in the encrypted complete-installation backup and recovery workflow.
- Workspace creation and selection are available through the same engine bridge in desktop mode and the local loopback browser mode.

## Security and current boundary

This milestone provides separate local evidence stores for one trusted operator. It is not multi-user authentication, team role management, remote tenant isolation, or a client portal. The local browser service remains loopback-only. Do not expose it through a LAN, reverse proxy, tunnel, or public internet.

Remote customer-hosted agency deployment still requires authenticated user sessions, server-side organization and workspace authorization, role-based access, secure session lifecycle, transport protection, and authorization checks on every database and file operation. The local workspace registry is a foundation for that work, not a substitute for it.

Workspace records are not deleted by this interface. Existing evidence databases are preserved when switching workspaces.
