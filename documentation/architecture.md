# Thorio Verity Product Architecture

## 1. One integrated product

Thorio Verity is one product with one shared assurance engine and one connected application experience. It is not a collection of separate products, separately maintained editions, or disconnected feature packages.

Every customer workflow uses the same connected path:

1. The application manages projects, agent connections, workflow definitions, policies, runs, evidence, comparisons, and reports.
2. The workflow engine executes the complete test from start to finish.
3. The integration layer communicates with customer-owned agents and tools through declared adapters.
4. The policy and evaluation layers inspect each step, tool request, state transition, and final outcome.
5. The evidence layer records sanitized, ordered events and results in the same run record.
6. The reporting layer verifies that evidence and produces the customer's shareable report and Evidence Passport.

A feature is not complete if it only works in isolation or bypasses this shared path.

## 2. One engine, multiple customer-controlled deployment modes

The desktop installation, local browser mode, and customer-hosted HTTPS deployment are deployment modes of the same product, not different products.

- Desktop mode runs the shared engine locally, requires customer-local account sign-in for protected operations, and stores project data and evidence locally.
- Local browser mode serves the same frontend and engine from the customer's computer. It binds only to loopback and uses the same bridge dispatch, customer identity store, workspace grants, database, workflows, and reports as desktop mode.
- Remote customer-hosted HTTPS mode runs that same engine and application services on infrastructure selected and operated by the customer. It uses the same customer account database, role permissions, and workspace grants. The server refuses network mode without TLS, an explicit public hostname, a protected private key, and an owner account initialized in loopback mode.
- Both modes must use the same workflow format, adapter contracts, policy semantics, evidence schema, and report formats.
- A capability must not be advertised as available in a deployment mode until that mode actually implements and verifies it.
- There is no Thorio-hosted runtime, database, credential store, activation service, or required network dependency.

The customer owns execution, data, credentials, compute, backups, and any optional model-provider usage. The customer may choose to run entirely locally where the selected integration supports it.

## 3. Shared product components

### Application and project model
One application experience manages customer projects, agent profiles, workflow definitions, connection configuration, policy rules, execution history, evidence, regression comparisons, and report exports. Screens are connected views of the same underlying project and run data, not standalone utilities.

### Workflow engine
The workflow engine is the central execution path. It runs a validated workflow as an ordered, bounded graph of steps. The initial workflow model is intended to support agent invocation, tool invocation, assertions, conditional branches, bounded retries, timeouts, explicit failure handling, and state passing. Each step emits a normalized event into the current run.

The engine must make the difference between simulation, imported observations, and live execution explicit. It must never claim to have tested an agent's live behavior when it only evaluated a captured response or imported trace.

### Integration and adapter layer
Adapters connect the workflow engine to customer-owned agents and tools. Every adapter declares supported protocol and version, capabilities, required permissions, credentials, network destinations, side-effect behavior, limits, known limitations, and whether use can incur third-party charges.

The current integration path includes one-shot OpenAI-compatible requests, bounded OpenAI-compatible function/tool-calling conversations, and MCP stdio tools. The multi-turn path exposes only the exact discovered MCP tools named in an agent step's allowlist, validates arguments against the discovered schema, reuses one MCP session, and bounds each agent step to five tool rounds and ten tool calls. This is not an introspection layer for arbitrary external agent runtimes. Additional runtime-specific adapters may be added behind the same contract. Unsupported providers or protocol variants must fail clearly rather than silently degrading.

Constructing or discovering an adapter must not execute an agent or tool. Live execution requires an explicit user action and applicable permission checks. Tool discovery is separate from tool execution.

### Policy and evaluation layer
One shared policy layer evaluates workflow steps and tool actions before execution where possible, and evaluates observed behavior afterward. It must distinguish pass, fail, and indeterminate. Missing observability or unsupported checks must never be treated as a pass.

The current main branch includes a shared deterministic tool-allowlist policy used by imported trace audits, MCP request authorization, and workflow preflight. Live MCP calls additionally require explicit user confirmation and supported input-schema validation; unsupported schema constraints are indeterminate and are not silently treated as valid. This is a connected baseline, not yet the complete customer-configurable policy system described by the product requirements.

The broader policy requirements include tool allowlists, permission boundaries, sensitive-data handling, and customer-defined business rules. Simulation and synthetic data are the defaults. Live side effects require explicit authorization.

### Evidence and reporting
Every workflow run produces one ordered run record containing its workflow identity/version, agent and adapter metadata, sanitized step outcomes, model-selected tool names/statuses, policy decisions where implemented, evaluation results, and integrity links. Raw prompts, responses, secrets, and tool arguments/outputs are excluded by default. Any opt-in retention must be explicit, bounded, and clearly shown to the customer.

Evidence records are append-oriented and versioned. The existing SQLite hash chain detects modification of retained rows and broken links, but is not a digital signature, external timestamp, trusted certification, or protection against replacement of the entire database or deletion of the final record. Evidence Passport exports and reports must verify the source chain before exposing run details and must state the test scope and limitations.

### Desktop experience
The existing desktop application is the customer-facing control center for the shared engine. Dashboard, Scenario Lab, Connections, Evidence History, and Reports must all operate on the same project and evidence context. Workflow authoring and run inspection extend this application rather than creating a separate product or standalone utility.

## 4. Data separation and security

- Credentials are never copied into reports or ordinary logs.
- Client workspace identifiers, when multi-user customer-hosted mode is implemented, are enforced by the data-access layer and authorization checks, not just UI filtering.
- Every client-facing request is authorized against the authenticated user and workspace.
- Agency-only notes and other clients' data are never exposed to client users.
- Backups preserve access controls, workspace relationships, workflow definitions, and evidence.
- No telemetry by default, no hidden network calls, and no automatic third-party API usage.
- Local services bind only as narrowly as required and are not exposed to a network without explicit customer configuration.

## 5. Integration policy

Prefer stable local interfaces and documented open standards over a long list of fragile hosted integrations.

No integration may be described as unlimited or permanently free without evidence. Paid-provider connections remain optional and must disclose possible charges before use. The core product must remain usable for deterministic tests, local workflows, evidence review, and report generation without a paid AI API.

## 6. Dependency and distribution policy

Before adopting a dependency, verify current maintenance, supported versions, commercial redistribution license, transitive dependency licenses, known security advisories, supported operating systems and packaging, paid-service requirements, and replaceability.

Keep provider-specific behavior behind adapters and keep workflow, policy, evidence, and report formats portable across deployment modes. Windows, macOS Intel, macOS Apple Silicon, and Linux are required desktop targets.

## 7. Trust and safety defaults

- Simulation and synthetic data by default.
- No live tool action without explicit operator authorization.
- No secrets in evidence exports.
- No telemetry by default.
- No hidden network calls.
- No automatic third-party API usage.
- Clear disclosure of test limitations and unsupported conditions.
- No trial expiry, artificial feature shutdown, mandatory online activation, or Thorio kill switch.


## 8. Approved commercial product direction and permanent integration rules

Thorio Verity is being developed as a durable commercial AI assurance platform for AI automation agencies and companies operating AI agents. Its business value is continuous assurance across the customer lifecycle: test before deployment, detect regressions after changes, document evidence, and provide defensible client-facing reports.

The product has three connected capabilities:

1. **Test and protect:** validate agents, workflows, integrations, permissions, security expectations, and customer-defined business rules before deployment and after changes.
2. **Monitor and prove:** maintain run history, regression evidence, policy outcomes, integrity-checked reports, and Evidence Passports. Monitoring claims must match the actual observation mechanism. Manual or scheduled tests must not be described as continuous monitoring.
3. **Manage at agency scale:** manage multiple client workspaces, projects, agents, team members, policies, and recurring assurance activity with enforced tenant isolation and role-based permissions.

All capabilities must share the same project model, workflow engine, adapters, authorization and policy services, evidence store, and reporting pipeline. A feature is not complete merely because a separate screen or standalone utility exists. It must connect end-to-end and preserve shared security, evidence, and data semantics.

### One product, two customer-controlled deployment modes

- **Desktop:** native Windows, macOS Intel, macOS Apple Silicon, and Linux installations.
- **Browser:** the same application and engine served from infrastructure controlled by the customer. Local browser use must work without public hosting. Remote browser access is optional and requires the customer's own network and infrastructure choices.
- Both modes share one codebase and contracts. Differences are limited to deployment concerns such as authentication, process supervision, storage configuration, and network binding. Workflow, policy, evidence, and report behavior must not fork.
- Network exposure is off by default. Local mode binds to loopback. LAN or remote access requires deliberate customer configuration, authentication, and secure transport.

### Commercial and ownership principles

- No Thorio-hosted application, customer database, credentials, execution engine, or mandatory licensing service. No Thorio-hosted runtime is required to keep a customer installation operating.
- The owner's private entitlement remains free.
- Commercial subscriptions are intended to scale primarily with managed agent and client-workspace capacity, with generous included test execution. Final prices and quotas are not approved by this design.
- Customers supply and control any paid model-provider accounts, credentials, and usage. Deterministic testing, evidence review, and reporting remain useful without a paid model API.
- Licensing must be verifiable without a live Thorio server. Expiration or subscription status must never destroy customer data, erase evidence, or block viewing and exporting existing records. Entitlement behavior must be explicit and documented.
- No trial expiry, artificial feature shutdown, mandatory online activation, undisclosed usage caps, or remote kill switch.

### Permanent integration rule

Every new capability must integrate with the existing product rather than becoming another product. Before acceptance, verify its end-to-end path through the shared application, engine, authorization and policy checks, evidence, reporting, backup/recovery, and applicable desktop/browser modes. Preserve compatibility for existing customer projects, evidence, workflows, and published releases. Verify the coherent product, not only isolated modules.

## 9. Current implementation boundary

The current development branch requires customer-local account sign-in for protected desktop engine operations and uses the same identity store, roles, workspace grants, and shared engine authorization as browser deployments. Native credential-vault operations are also gated by the signed-in customer session.

Local browser mode binds only to loopback. Customer-hosted browser mode is available through direct HTTPS termination with a customer-managed certificate, explicit public hostname, protected private key, and owner account initialized locally before remote binding. Its deployment and operational limitations are documented in browser-deployment.md.

The published v0.2.0 installers predate these changes. They must not be described as containing desktop account sign-in or remote customer-hosted HTTPS mode until a new verified release is published.

The published v0.2.0 release contains the integrated bounded workflow editor and execution path, alongside the desktop capabilities in v0.1.0. The earlier v0.1.0 release remains available and does not include the newer workflow functionality.

The current main branch additionally contains desktop customer account sign-in, owner recovery, and engine-enforced workspace grants across desktop and browser calls, plus an HTTPS-only customer-hosted browser deployment path. It also contains an integrated bounded workflow editor and execution path. It connects multi-step agent requests, OpenAI-compatible multi-turn tool calling, exact MCP allowlists, persistent MCP sessions, assertions, conditional branches, output passing, recovery paths, workflow import/export, and one combined sanitized evidence record to the existing desktop application and reporting path. This workflow implementation passed the consolidated acceptance gate and platform packaging checks in run [#34](https://github.com/DocSentinelX12/thorio-verity-/actions/runs/53042799051) and is included in the published [v0.2.0 installers](https://github.com/DocSentinelX12/thorio-verity-/releases/tag/v0.2.0).

A unified step-level security policy engine, multi-user customer-hosted deployment, and additional framework-specific multi-turn adapters remain development requirements. The current OpenAI-compatible tool-calling path is not a universal runtime for arbitrary agents. The current workflow adapter boundaries are documented in workflow-engine.md. Do not imply these unfinished capabilities are already available.

