# Customer-Controlled Identity and End-to-End Authorization Design

Status: binding implementation specification under the permanent requirements lock. The owner has already approved the product requirements; do not request further technical approval for implementation.
Scope: one integrated security foundation shared by desktop and customer-hosted browser deployment
Product boundary: Thorio Verity is independent. Thorio is only the brand name. No Thorio company systems, accounts, infrastructure, services, or operations are connected.

## Goal

Make customer-controlled identity, workspace isolation, and permissions enforceable throughout the existing Thorio Verity engine. This is not a separate security application or a collection of UI features. Every existing capability must execute through the same authenticated and authorized application path.

Customers install, configure, operate, back up, and control their own installation. No Thorio-hosted identity, application, database, licensing, telemetry, or authorization service is required.

## Approved product constraints

- Preserve one product, one shared engine, one policy and authorization foundation, one evidence model, and one reporting pipeline.
- Preserve Windows, macOS Intel, macOS Apple Silicon, and Linux desktop support.
- Desktop and browser deployment modes use the same authorization and data-access contracts.
- Local single-user operation remains available without requiring an internet connection.
- Multi-user access is optional and runs only on customer-owned infrastructure selected and operated by that customer.
- Network exposure remains disabled by default. Remote access requires customer-configured secure transport and a deliberate network configuration.
- No trial expiry, mandatory online activation, remote kill switch, Thorio-operated service, or artificial shutdown.
- Existing projects, workflows, evidence, and published releases must remain compatible.
- No customer may access another customer's workspace unless an authorized customer administrator explicitly grants that access.
- A passing security test is evidence of tested controls, not a guarantee of perfect security.

## Architecture

### 1. Customer-owned identity

The installation owns its local identity database and account lifecycle. The customer administrator creates, disables, and manages accounts. Passwords are stored using a modern, salted, memory-hard password hashing scheme. Sessions are generated and validated by the customer's installation, have bounded lifetimes, support revocation, and are protected against fixation and cross-site request forgery.

No account is created, hosted, approved, or administered by Thorio. Local desktop use can operate as the local device owner without requiring a network login. When multi-user browser access is enabled, every human request must resolve to an authenticated customer account.

Account recovery must be customer-admin controlled and must not depend on contacting Thorio.

### 2. One authorization model

Use deny-by-default authorization with a small, documented set of roles and explicit resource assignments. Initial roles should cover owner, administrator, operator/tester, and read-only reviewer. Roles define permitted actions; resource assignments define which client workspaces and projects those actions apply to.

Authorization decisions are made by the shared engine, not by frontend visibility. The authenticated principal, organization, role grants, and authorized workspace scope are derived from trusted server-side session state. They are never accepted as authoritative values from browser-supplied request fields.

The policy must distinguish at least: view, create, edit/configure, execute, approve side effects, export, manage users, manage permissions, and administer installation. Deny by default when a permission or resource assignment is absent, malformed, or indeterminate.

### 3. Workspace and data isolation

The server resolves an opaque workspace identifier to a database handle only after checking the authenticated principal's assignment and requested action. Browser clients must not choose arbitrary filesystem database paths. Raw database paths must not be returned to untrusted clients or accepted as authority for protected operations.

Every database read, write, backup, export, evidence lookup, report generation, and workspace-management operation must use the same authorized workspace context. Workspace IDs are identifiers, not secrets or permissions. Path traversal, symlink escapes, guessed identifiers, and cross-workspace object references must fail closed.

### 4. One protected execution path

Every existing bridge action must be classified as public health, authenticated read, authenticated mutation, execution, privileged administration, or local-only operation. The browser server authenticates the request, creates a trusted request context, and passes it into the shared engine. The engine enforces authorization again at the operation boundary so alternate callers cannot bypass the checks.

The same policy context must travel through:
- scenario and suite execution;
- workflow validation and execution;
- agent and provider connections;
- MCP discovery and tool execution;
- policy evaluation and approvals;
- evidence creation, listing, verification, and retention;
- regression comparisons and snapshots;
- reports, Evidence Passports, imports, exports, backups, and recovery;
- workspace, project, user, role, and permission administration.

A tool or workflow action must not gain permissions merely because another step or user authorized a different action. Side effects require explicit execution permission and the existing confirmation safeguards.

### 5. Desktop and browser integration

Desktop and browser remain interfaces to the same application services. Desktop local mode uses the current operating-system user and local data protections. Customer-hosted multi-user mode uses authenticated sessions and server-owned workspace resolution. Both call the same engine authorization and policy services. No security rule may exist only in one interface.

### 6. Audit and privacy

Record security-relevant events such as sign-in outcomes, session revocation, permission changes, workspace access denials, execution approvals, exports, and administrative changes. Audit records must identify the actor, action, resource, outcome, and time without storing passwords, API keys, raw prompts, or unnecessary customer content. Audit history itself must be access-controlled and protected against casual alteration.

Customer data remains local to customer-controlled infrastructure unless a customer explicitly configures an external integration. Any external network action and potential third-party charge must be disclosed and authorized.

## Request and data flow

1. A user signs in to the customer-operated installation when multi-user access is enabled.
2. The server validates the session and derives a trusted principal.
3. The requested action and workspace are resolved from server-controlled records.
4. The shared authorization service checks the principal's role and resource assignment for that exact action.
5. The engine receives an authorized execution context and performs the operation against the resolved workspace handle.
6. Policy checks apply to agent, workflow, and tool actions before side effects.
7. Evidence and audit events are written to the same authorized workspace.
8. Reports and exports are generated only after a fresh authorization check.
9. The response contains only data the principal is permitted to see.

Any failed, missing, expired, or ambiguous identity or permission check denies access. The system must not fall back to an unrestricted database path or privileged default user.

## Offline owner account recovery

Initial owner setup creates a high-entropy, one-time recovery code. Only its SHA-256 digest is stored in the customer-local identity database. The code is shown once and must be saved by the customer outside the installation. It is not emailed, transmitted to Thorio, or recoverable from the database.

If the owner loses the password, the customer can use the saved code in the local browser sign-in screen to set a new password. Recovery revokes all existing owner sessions and rotates the recovery code. The replacement code is shown once and must be saved before continuing. The previous code immediately becomes invalid. The recovery code is not a substitute for protecting the customer's device, backups, and offline records.

Existing installations created before this feature may not have a recovery code yet. They must be upgraded and a code provisioned through the signed-in owner account before relying on owner recovery. Losing both the owner password and the saved recovery code requires restoring a customer-controlled backup or performing a documented local administrator recovery procedure; Thorio cannot recover the account.

## Error handling and operational safety

- Invalid, expired, revoked, or missing sessions fail closed.
- Permission denials do not disclose whether another customer's workspace, report, or record exists.
- Unexpected authorization errors stop the protected operation before data access or side effects.
- Session and authorization failures are recorded without logging secrets or request bodies.
- A customer administrator can disable an account and revoke its active sessions.
- Backups preserve customer data and access-control metadata consistently; restore must validate integrity before making data available.
- Existing single-operator local workflows remain usable, but must not be misrepresented as multi-user protected access.

## Verification strategy

Keep the repository's single consolidated product acceptance test as the primary end-to-end acceptance gate. Extend it to exercise the complete product through the shared engine and both applicable application entry points.

The acceptance flow must prove:
- account creation, sign-in, session expiry, and revocation;
- role and per-workspace assignment behavior;
- deny-by-default behavior for unassigned and unknown resources;
- cross-client denial for direct API requests, guessed IDs, path manipulation, and report/export attempts;
- authorization before every protected bridge and engine action;
- authorized and unauthorized behavior across scenarios, suites, workflows, agent calls, MCP tools, evidence, reports, passports, imports, exports, backups, and recovery;
- no permission escalation through workflow steps, tool arguments, alternate bridge actions, or frontend manipulation;
- desktop local mode remains usable and customer data stays in its local data directory;
- browser mode remains loopback-only by default and multi-user network mode cannot start without secure customer configuration;
- no Thorio-hosted dependency or online activation requirement;
- existing evidence, workflow, and release compatibility.

A separate independent security review and platform-level installation testing remain necessary before making strong security claims to customers. The consolidated acceptance test does not replace those reviews.

## Explicit exclusions

- No Thorio-to-Thorio Verity system integration. The shared name is branding only.
- No Thorio-operated hosting, identity, licensing, monitoring, database, telemetry, or customer support control plane.
- No mandatory third-party identity provider or paid authentication service.
- No public internet exposure by default.
- No separate security product, duplicate engine, disconnected admin portal, or alternate evidence store.
- No claim of absolute or perfect security.

## Completion criteria

This design is implemented only when all existing protected actions use the same trusted authorization context, every workspace data operation is scoped server-side, desktop and browser modes share the same enforcement, unauthorized cross-client access is rejected at the engine boundary, the consolidated acceptance flow proves the integrated behavior, and the supported customer installation packages continue to build and pass their smoke checks.
