# Customer accounts and client workspaces

Thorio Verity uses one customer-local identity store and one workspace registry shared by the desktop engine and customer-hosted browser deployment.

## Customer accounts

- The first owner account is created locally by the customer. Passwords are stored using salted scrypt hashes.
- The desktop application requires owner or team-member sign-in before protected engine operations.
- Browser deployments use the same customer account database, hashed expiring sessions, session revocation, and role permissions.
- Owners and administrators can create team accounts, disable accounts, reset non-owner passwords, and grant access to individual client workspaces through the browser team administration screen.
- Owners can recover their account using the one-time customer-held recovery code. Recovery rotates the code and revokes prior sessions.
- Account creation and recovery do not contact Thorio or depend on email or a hosted identity service.

## Workspace isolation

- Create named client workspaces from the Client workspaces screen.
- Each workspace receives a distinct SQLite evidence database under the customer's Thorio Verity data directory.
- Opening a workspace directs the shared scenario runner, workflow engine, evidence history, reports, and Evidence Passport exports to that workspace's database.
- Workspace identifiers are opaque references, not permissions. The engine checks the authenticated account's role and explicit workspace grant before accessing a client workspace.
- When an assigned user submits a workspace ID, the engine resolves the ID to the registered customer-owned database. A browser or desktop request cannot override that database with a different filesystem path.
- Workspace evidence, customer accounts, access grants, the workspace registry, and local imports are included in encrypted complete-installation backup and recovery.

## Roles

- **Owner:** full installation control, account administration, workspace management, backup and recovery.
- **Administrator:** team and workspace administration, operational access, backup and recovery.
- **Tester:** configure and execute permitted tests in explicitly assigned workspaces.
- **Reviewer:** read and export permitted evidence in explicitly assigned workspaces.

Role permissions and workspace assignments are checked by the shared engine. Hiding a screen in the frontend is not an authorization control.

## Deployment boundaries

The desktop application stores customer data locally and requires customer account sign-in for protected operations. Local browser mode binds only to loopback. Remote team access is available only through the customer-hosted HTTPS deployment described in [Customer browser deployment](browser-deployment.md).

Remote deployment is not a Thorio-hosted service. The customer operates the server, TLS certificate, network exposure, operating system, storage, backups, and maintenance. Do not expose the service until the first owner has been created locally and HTTPS has been configured.

The desktop UI does not yet provide a remote administration console for another server. Team and client access administration is performed through the browser interface connected to the same customer-hosted installation.
