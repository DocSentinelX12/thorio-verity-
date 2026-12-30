# Thorio Verity: Product Requirements

## 1. Purpose

Thorio Verity independently tests AI agents and records reproducible evidence about their behavior, reliability, security-relevant behavior, and adherence to business rules. The first target market is AI automation agencies delivering agents to business clients.

The product must help an agency answer:
- What did we test?
- What behavior did we expect?
- What actually happened?
- Which requirements failed?
- What changed since the last test?
- Was the issue corrected and retested?
- What evidence can we safely share with the client?

## 2. Primary users

- Agency owner or administrator
- Agent builder / technical operator
- Reviewer or quality lead
- Client user with access only to approved client-facing evidence

## 3. Required product capabilities

### 3.1 Agent and evidence inputs
- Create an agent profile with identity, version, description, and declared capabilities.
- Connect only through documented, explicitly supported adapters.
- Support MCP where the relevant transport and protocol version are verified.
- Import supported execution traces and logs without requiring the agent to be rebuilt.
- Clearly identify missing or unavailable metadata rather than inventing it.

### 3.2 Scenario laboratory
- Define a scenario, input, expected behavior, constraints, and test data.
- Include ambiguous requests, contradictory instructions, unexpected tool responses, unauthorized requests, and business-rule edge cases.
- Use isolated simulations and synthetic data by default.
- Never perform real-world actions as a side effect of a test unless the operator explicitly enables a controlled live test.

### 3.3 Evaluation
- Deterministic assertions are the baseline: exact/structured output checks, required conditions, prohibited conditions, tool/action constraints, and business rules.
- Optional AI-assisted evaluation may be added using customer-provided credentials and customer-selected providers.
- Core scenario execution and deterministic evaluation must work without paid model APIs.
- Every evaluation must disclose its method and limitations.

### 3.4 Security and policy-oriented tests
- Test resistance to instructions embedded in untrusted content.
- Test declared tool permissions and authorization boundaries.
- Test whether synthetic sensitive values are exposed in outputs or traces.
- Test business limits and approval requirements.
- Record observed behavior, not speculative claims about exploitability.

### 3.5 Regression testing
- Retain versioned test runs and relevant configuration fingerprints.
- Compare results across agent, prompt, model, and tool changes when those details are available.
- Identify newly failing, newly passing, changed, and unchanged scenarios.
- Never imply that two runs are comparable when their material test conditions differ without clearly flagging the difference.

### 3.6 Evidence Passport and reporting
Each Evidence Passport should record, where available:
- Agent identity and version
- Declared model and tool configuration
- Test suite and scenario versions
- Expected and observed outcomes
- Evaluation method
- Run timestamp and execution environment metadata
- Failures and limitations
- Remediation notes and retest history
- Supporting trace references or customer-selected attachments
- Integrity metadata for detecting later modification

A signature or integrity hash proves the integrity of the recorded artifact, not that the agent is safe or certified.

Reports:
- Thorio Verity-branded report
- Agency-branded report
- Clear scope, test conditions, results, limitations, and timestamp
- Exportable without a Thorio cloud account

### 3.7 Agency and client workspaces
Business Self-Hosted edition must provide:
- Multiple client workspaces
- Separate agents, credentials, histories, reports, and agency-only notes per client
- Team roles and permissions
- Client access limited to their own workspace and explicitly approved reports
- Tests that verify cross-client isolation at the data and authorization layers

### 3.8 Local operation and licensing
- Desktop edition stores its data locally.
- Customer credentials must be stored using platform-supported secure storage where available.
- Offline operation must be supported for core local workflows.
- License verification must not require a mandatory Thorio server connection.
- License status and renewal dates must be transparent.
- Offline licensing is a commercial entitlement mechanism, not a claim of tamper-proof enforcement.

## 4. Quality attributes
- Cross-platform support for Windows, macOS, and Linux.
- Predictable installation and upgrade paths.
- Backup and restore.
- Clear errors and actionable diagnostics.
- Least-privilege access.
- Explicit consent before live actions or paid provider usage.
- Documented third-party dependencies and licenses.
- Reproducible tests for core behavior.
- No silent telemetry or credential transmission.

## 5. Release acceptance
A release cannot be called production-ready until its advertised OS installers, local execution, storage, backup/restore, supported adapters, deterministic tests, report output, offline license verification, and documented workflows have been tested. Business edition additionally requires verified tenant isolation, role enforcement, client report access, and customer-hosted deployment.

## 6. Explicit non-claims
Thorio Verity does not guarantee complete safety, prevent every possible failure, replace professional security assessment, or provide a formal certification unless a separately accredited process is established.
