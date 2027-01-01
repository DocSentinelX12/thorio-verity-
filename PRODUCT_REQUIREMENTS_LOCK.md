# Permanent Product Requirements Lock

Status: BINDING PRODUCT REQUIREMENTS
Applies to: every future change, release, installer, deployment mode, test, and customer-facing claim in this repository.
Canonical product repository: `DocSentinelX12/thorio-verity-`
Canonical product branch: `main`

## Product identity boundary

Thorio Verity is a separate, independent product. Thorio is only the brand name. Thorio and Thorio Verity are two different entities. No Thorio company systems, accounts, infrastructure, customers, databases, operations, or services may be connected to Thorio Verity. This boundary is permanent.

## One integrated product

Build one complete product, not a collection of disconnected features, separate editions, or parallel engines. Desktop and browser are interfaces/deployment modes of the same application and must use the same engine, identity and authorization rules, workspace/data model, policy enforcement, execution paths, evidence, reporting, backup, and recovery services.

Every capability is incomplete until it works end-to-end through this shared product path. Existing functionality must be connected to and protected by the common services. Do not add feature sprawl, duplicate engines, disconnected modules, placeholder screens, or documentation-only substitutes for implementation.

## Customer ownership and operation

- Customers download, install, configure, administer, operate, back up, and control their own installations.
- Support Windows, macOS Intel, macOS Apple Silicon, and Linux desktop installations.
- Browser access must use the same product and engine on customer-controlled computers or infrastructure.
- Multi-user/remote access is enabled only after authentication, authorization, workspace isolation, and secure transport are implemented and verified. Network access is disabled by default.
- No Thorio-hosted application, compute, database, identity/authentication, authorization, monitoring, telemetry, licensing, activation, or update service.
- No ongoing Thorio operation, customer account management, data custody, approval, or intervention is required to keep a customer installation running.
- No user-funded hosting, APIs, subscriptions, infrastructure, certificates, or mandatory paid dependencies. Paid third-party integrations may only be optional, explicitly disclosed, and customer-authorized. Core deterministic testing, local operation, evidence, and reporting must work without paid AI APIs.
- Avoid fragile free-tier services, artificial usage caps, trial expiry, mandatory online activation, time-limited operation, and remote kill switches.
- Customer data, credentials, evidence, and backups remain under customer control. No hidden data transmission or telemetry by default.

## Security is enforced everywhere

Security is an engine-level requirement, not a UI feature. Use customer-controlled identities and deny-by-default permissions. Customer administrators manage accounts, roles, and resource assignments. Enforce permissions before every protected read, write, test, workflow, agent connection, MCP discovery/call, evidence operation, comparison, report, export, backup, restore, and administrative action.

Enforce strict separation between organizations, agencies, clients, projects, and users. A user must not gain access by changing a request, guessing an identifier, supplying a filesystem/database path, invoking a bridge/API action directly, calling a workflow/tool, or requesting an export. Workspace/database handles and authorization scope must be resolved by trusted server-side code, never accepted from an untrusted client as proof of permission. Revoked, expired, missing, malformed, or ambiguous authorization fails closed.

Protect passwords, sessions, credentials, local storage, backups, audit history, and network transport. Record security-relevant actions without logging secrets or unnecessary customer content. The same security rules apply to desktop and browser entry points. Do not expose remote multi-user service until its controls are verified.

No software can honestly promise perfect security. Claims must match verified controls and documented limitations; independent security review is required before strong security guarantees are made to customers.

## Unified acceptance and release rules

- Maintain one consolidated end-to-end product acceptance test as the primary integrated acceptance gate. Extend it to cover connected functionality and security boundaries instead of creating a growing collection of disconnected test suites.
- Verify the actual product paths, unauthorized access denial, cross-client isolation, side-effect controls, evidence integrity, report/export authorization, backup/restore, and supported platform packaging.
- Do not claim a feature, security control, installer, platform, or release is complete without fresh verification.
- Preserve existing permanent releases. Do not publish releases or trigger long/costly workflows casually.
- Keep `main` as the one canonical permanent product branch. Temporary branches are only short-lived safety measures and must be merged after verification; remove them when supported.
- Work only in this repository for Thorio Verity. Never mix it with Thorio Lead Engine or Thorio business migration repositories/projects.

## Working agreement

The product owner is nontechnical and uses a mobile device. The engineering assistant is responsible for technical decisions, implementation, integration, verification, and plain-language progress updates. Do not repeatedly ask the owner to choose implementation details, inspect logs, run commands, or re-approve requirements already locked here. Do not treat plans or specifications as delivered functionality. Avoid random detours and unnecessary workflow runs. Build the complete connected product toward permanent customer installation and independent operation.

## Completion definition

Thorio Verity is complete only when the integrated application can be downloaded, installed, configured, and operated by customers on supported platforms; customer administrators control identity and access; every operation is authorized in the shared engine; client data is isolated across every path; desktop and browser modes share the same protected engine; customer-controlled storage, credentials, backup, and recovery work; core capabilities operate without mandatory paid services or Thorio infrastructure; and the consolidated acceptance gate plus platform installation checks verify those claims.
