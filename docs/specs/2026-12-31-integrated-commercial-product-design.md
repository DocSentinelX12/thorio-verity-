# Thorio Verity Integrated Commercial Product Direction

**Status:** Approved product direction; implementation requirements are not yet delivered in full  
**Date:** 2026-12-31  
**Repository:** DocSentinelX12/thorio-verity-

## Product vision

Thorio Verity is one integrated, customer-controlled AI assurance platform for AI automation agencies and companies operating AI agents. It helps customers test systems before deployment, detect regressions after changes, enforce declared security and business rules, retain trustworthy evidence, and demonstrate assurance to their own clients.

It is not a collection of separate products, disconnected editions, or standalone utilities.

## Connected product capabilities

### 1. Test and protect
- Test agents, multi-step workflows, integrations, tool permissions, security expectations, and customer-defined business rules.
- Support deterministic and live tests through explicitly supported adapters.
- Make test scope, limitations, side effects, and possible third-party charges clear before execution.
- Distinguish pass, fail, and indeterminate. Unsupported or unobserved behavior is never silently treated as passing.

### 2. Monitor and prove
- Maintain ordered run history and regression comparisons.
- Support recurring assurance checks where the customer configures and controls the scheduler.
- Produce integrity-checked evidence, reports, and Evidence Passports that explain scope and limitations.
- Never describe manual or periodic tests as continuous monitoring unless an actual continuous observation mechanism exists.
- Preserve evidence and customer data through upgrades, license changes, backup, and recovery.

### 3. Manage at agency scale
- Support multiple client workspaces, projects, agents, workflows, policies, and team members.
- Enforce client isolation and role-based access in service and data-access layers, not merely in the UI.
- Provide agency-only administration and client-appropriate report sharing without cross-client data leakage.
- Scale commercial entitlements primarily by managed agents and client workspaces, with generous included test execution. Prices and quotas remain unfinalized pending product completion and market validation.

## One application, two deployment modes

### Desktop
- Native installers for Windows, macOS Intel, macOS Apple Silicon, and Linux.
- Local execution and local customer-controlled storage.

### Browser
- The same product served from customer-controlled equipment.
- Local browser access works without public hosting.
- Remote access is optional and requires infrastructure, network configuration, authentication, and secure transport chosen by the customer.
- No Thorio-hosted application, database, execution service, credential store, or mandatory licensing server.

### Shared implementation contract

Both modes use the same project and workspace model, workflow definitions and execution engine, adapter contracts and tool authorization semantics, policy and evaluation services, evidence schema and integrity verification, report formats, and backup/recovery semantics.

Deployment-specific differences are limited to host concerns such as authentication, process supervision, storage configuration, and network binding. The product must not fork into separate desktop and browser feature sets.

## Commercial, licensing, and cost principles

- The owner's private entitlement remains free.
- Commercial subscriptions are intended to be recurring and scale mainly with managed agent and client-workspace capacity, with generous test allowances. Exact pricing, plan names, quotas, and included features are not approved by this design.
- Customers control and pay directly for optional third-party model-provider usage.
- Core deterministic tests, local workflows where supported, evidence review, and reporting must remain useful without a paid AI API.
- No Thorio-hosted runtime or recurring Thorio hosting bill is required to operate a customer installation.
- Licensing must be verifiable without a live Thorio server. Subscription expiry must never destroy data, erase evidence, or prevent viewing and exporting existing customer records. Entitlement enforcement must be explicit and documented.
- No trial expiry, artificial feature shutdown, mandatory online activation, undisclosed limits, or remote kill switch.

## Permanent engineering rule: one well-connected product

A capability is not complete merely because its code or screen exists. It must connect to the shared product path and be verified end-to-end through all applicable layers:

1. Application and project/workspace context.
2. Shared engine and supported adapter contracts.
3. Authentication, authorization, and policy checks.
4. Execution, failure handling, and clear outcome semantics.
5. Sanitized evidence and integrity verification.
6. Reports, export, backup, and recovery.
7. Applicable desktop and browser deployment modes.
8. Consolidated product acceptance checks and platform packaging checks.

Existing customer workflows, evidence, projects, and permanent releases must remain compatible. New capabilities must not introduce a second product, duplicate data path, hidden network dependency, or disconnected evidence store.

## Current implementation boundary

The published v0.2.0 release includes the desktop product and bounded integrated workflow engine described in the repository architecture documentation. It does not yet deliver customer-hosted browser deployment, multi-user workspace isolation, complete customer-configurable security/business policy management, or universal framework adapters. These remain requirements for future implementation and must not be advertised as already available.

This design records product direction and acceptance principles. It does not claim unfinished features are implemented, does not finalize pricing, and does not authorize paid infrastructure or services.
