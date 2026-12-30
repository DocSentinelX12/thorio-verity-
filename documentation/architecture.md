# Initial Architecture

## 1. Architecture objective

Use one assurance engine with two delivery modes:
- A local desktop application.
- A customer-operated Business Self-Hosted deployment.

The customer's environment owns execution, data, credentials, compute, backups, and any optional model-provider usage. Thorio does not operate a required runtime service.

## 2. Architectural boundaries

### Core engine
Owns scenario definitions, deterministic execution, evaluation, result normalization, regression comparisons, evidence records, and report data models.

### Trace-based tool audit
The OTLP JSON importer discards span attributes by default. An explicit
opt-in retains only a fixed allowlist of bounded tool and operation names,
never tool arguments or outputs. A deterministic policy check compares those
observed names with a workspace allowlist. Missing trace metadata produces an
indeterminate result, not a pass.

### Adapters
Adapters isolate external agent interfaces from the core engine. The initial
customer-controlled OpenAI-compatible adapter sends one prompt and receives
one text response. It uses the Python standard library, requires HTTPS for
remote endpoints, permits plain HTTP only on loopback, blocks redirects and
ambient proxy inheritance, applies size/time limits, and never retries. API
keys are kept in process memory only. This is a single-turn test adapter, not
a complete multi-turn agent runtime or tool-cycle orchestrator.

An adapter must declare:
- Supported protocol and version
- Required permissions
- Required credentials, if any
- Whether it can execute actions or only import observations
- Network destinations
- Known limitations
- Whether operation can incur third-party charges

Unsupported providers or protocol variants must fail clearly rather than silently degrading.

### Desktop application
Owns local project management, local persistence, local credential access, and report export. The app must not require a Thorio-hosted backend.

### Business Self-Hosted application
Runs in infrastructure selected and operated by the customer. It adds authentication, organization/team administration, client workspaces, role-based access, and client-facing report views. The customer is responsible for infrastructure and operations.

### Evidence and reports
Evidence records are append-oriented and versioned. Integrity metadata should make accidental or unauthorized changes detectable. Reports must state the test scope and limitations. The initial HTML report renderer is self-contained, uses no remote assets, escapes untrusted values, omits raw prompts and agent responses, and supports agency branding. Reports built directly from an EvidenceStore verify the full local hash chain first; if verification fails, potentially tampered run details are withheld. The renderer itself does not prove authorship or timestamps.

## 3. Data separation

- Credentials are not copied into reports.
- Credentials are not included in ordinary logs.
- Client workspace identifiers are enforced by the data-access layer, not just by UI filtering.
- Every client-facing request is authorized against the authenticated user and workspace.
- Agency-only notes and other clients' data are never exposed to client users.
- Backups must preserve access controls and workspace relationships.

## 4. Integration policy

The initial product should favor stable local interfaces and documented open standards over a long list of fragile hosted integrations.

Priority order:
1. Deterministic scenario execution against a local test adapter.
2. Import of documented trace formats.
3. MCP support with explicit protocol/transport compatibility.
4. Carefully selected direct integrations only where demand and long-term supportability justify them.

No integration may be described as unlimited or permanently free without evidence. Paid-provider connections remain optional and must be clearly disclosed before use.

## 5. Initial implementation direction

The earlier candidate stack included Tauri, React/TypeScript, a local engine, SQLite, PostgreSQL for Business Self-Hosted, and containerized deployment. These are candidates, not binding decisions. Before adopting a dependency, verify:
- Current maintenance and supported versions
- Commercial redistribution license
- Transitive dependency licenses
- Known security advisories
- Supported operating systems and packaging
- Whether it introduces a paid service or usage limit
- Whether it can be replaced without rewriting the core engine

Keep provider-specific behavior behind adapters and keep the core test/evidence formats portable.

## 6. Trust and safety defaults

- Simulation and synthetic data by default.
- No live tool action without explicit operator authorization.
- No secrets in evidence exports.
- No telemetry by default.
- No hidden network calls.
- No automatic third-party API usage.
- Clear disclosure of test limitations and unsupported conditions.


## 7. Local evidence history (initial implementation)

The initial evidence store uses Python's standard-library SQLite support. It stores a versioned, sanitized record containing scenario ID, pass/fail status, individual deterministic checks, UTC creation time, a unique run ID, and a SHA-256 hash linked to the preceding record.

By default it does not persist scenario input or raw agent responses. This reduces accidental retention of sensitive customer content, but check expectations and scenario identifiers may themselves contain sensitive information; customers should avoid secrets and personal data in them.

The hash chain detects modification of retained rows and broken links. It is not a digital signature, external timestamp, trusted certification, or protection against replacement of the entire database or deletion of the final record. Stronger provenance requires exporting and retaining evidence outside the same database under customer-controlled controls.


## 8. Portable Evidence Passport (initial implementation)

The engine can build, write, and verify a versioned JSON Evidence Passport from a stored evidence record. Export uses exclusive file creation and refuses to overwrite an existing destination. The exported artifact includes the sanitized outcome, check details, preceding-record hash, and a SHA-256 integrity value.

The verifier detects changes to the fields covered by the hash. This is an integrity check, not a digital signature or proof of identity, authorship, execution environment, or timestamp. A customer can preserve exported passports in a separately controlled archive for stronger retention. The initial implementation exports JSON; a formatted PDF report and cryptographic signing are not yet implemented.
