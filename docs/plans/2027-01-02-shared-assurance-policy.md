# Shared Assurance Policy Implementation Plan

> **For agentic workers:** Use the host's available task-by-task implementation workflow. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver one deterministic, versioned assurance-policy service that enforces tool, approval, business-constraint, and simulation/live-action rules in the existing Thorio Verity execution and evidence path.

**Architecture:** Add a customer-local policy store and deterministic evaluator, then connect them to the existing bridge, workflow engine, tool authorization, and evidence history. The desktop/browser surfaces must call the same bridge contract; policy decisions are enforced in the engine before protected actions and are recorded in the existing evidence chain.

**Tech Stack:** Python 3.11+, SQLite, existing JSON-lines engine bridge, Tauri desktop application, existing unittest acceptance gate, GitHub Actions packaging workflow.

## Global Constraints

- Work only in `DocSentinelX12/thorio-verity-`; use canonical `main` as the permanent product branch.
- Thorio Verity is independent. No connection to Thorio company systems, accounts, customers, infrastructure, databases, operations, or services.
- Customer-owned/customer-hosted operation only. No Thorio-hosted services, licensing servers, telemetry, or mandatory paid dependencies.
- Preserve one unified product, shared engine, authorization model, workspace/data model, evidence, reports, backup/recovery, desktop, and customer-hosted browser path.
- Preserve existing behavior and assertions. Never weaken security checks or turn failures into passes.
- Keep the single consolidated end-to-end product acceptance test in `tests/test_product_acceptance.py`; do not proliferate separate acceptance tests.
- Preserve existing permanent releases. Do not publish a new release during verification.
- Policy evaluation is deterministic and local. Unsupported, invalid, conflicting, or incomplete policy context cannot silently authorize an action.
- Only an explicit allow may proceed without an additional gate. Deny and indeterminate stop execution. Approval is scoped to one operation and its captured policy versions.
- Never persist credentials, raw secrets, or full sensitive payloads in policy decisions or evidence.
- Evidence hashes prove artifact integrity only, not safety, correctness, identity authenticity, or certification.
- Do not claim complete protection against prompt injection, misuse, or unsafe agent behavior.

---

### Task 1: Versioned customer-local policy documents and deterministic evaluator

**Files:**
- Create: `engine/verity_engine/assurance_policy.py`
- Create: `engine/verity_engine/policy_store.py`
- Modify: `engine/verity_engine/policy.py`
- Test: extend the single test in `tests/test_product_acceptance.py`

**Interfaces:**
- Preserve `validate_tool_name(name)`, `validate_tool_allowlist(allowed_tools)`, and `evaluate_tool_allowlist(tool_name, allowed_tools)`.
- Produce `validate_policy_document(document) -> dict`, `evaluate_assurance_policies(policies, context) -> dict`, and `PolicyStore(database_path)` with `save_policy(document)`, `get_policy(policy_id, version=None)`, and `list_policies(scope=None)`.
- Evaluator decisions have `decision` in `allow|deny|require_approval|indeterminate`, stable `reason_codes`, sanitized `policy_versions`, and sanitized `explanation`.

- [ ] **Step 1: Add acceptance assertions before implementation**

Extend the existing consolidated acceptance method to exercise valid and invalid policy documents, stable versioning, allow/deny/approval/indeterminate composition, conflicting rules, missing context, wrong value types, disabled policies, and policy update history. Include assertions that secret-like context values do not appear in serialized decision output.

- [ ] **Step 2: Verify the relevant acceptance failure**

Run: `PYTHONPATH=engine python -m unittest discover -s tests -p "test_product_acceptance.py" -v`

Expected: the existing acceptance method fails specifically because the policy module/store interfaces do not exist yet. Existing unrelated assertions remain unchanged.

- [ ] **Step 3: Implement validated policy documents and store**

Use SQLite tables in the existing customer-selected evidence database, with immutable policy-version rows keyed by policy ID and version. A save creates the next version and never overwrites a prior version. Reject malformed documents transactionally without changing the latest valid version. Validate JSON size and supported fields before storage. Keep the policy store local to the customer installation.

The initial rule schema is:
- `tool_allowlist`: a unique explicit list of validated tool names.
- `approval_required`: an operation selector for `live_workflow`, `live_scenario`, `live_suite`, or `live_tool_call`.
- `business_constraint`: a context field, one of `operation`, `mode`, `tool_name`, `agent_id`, `workflow_id`, `workflow_step_count`, `timeout_seconds`, or `scenario_count`, an operator, and a typed expected value. Supported operators are `equals`, `not_equals`, `in`, `not_in`, `less_than`, `less_than_or_equal`, `greater_than`, and `greater_than_or_equal`. Ordered comparisons accept finite numeric values only; missing fields, incompatible types, or unsupported operators are indeterminate.
- `execution_restriction`: whether live side effects are permitted for the applicable operation. Simulation contexts never gain live permission from a policy.

Rules are evaluated only against trusted application context and explicit operation metadata, never agent-generated assertions of identity or authorization. Scope fields are matched only when the corresponding trusted context is available. A policy whose scope cannot be determined is indeterminate rather than silently skipped.

- [ ] **Step 4: Implement decision composition and compatibility adapter**

Evaluate all applicable rules. Deny wins over all other outcomes; otherwise indeterminate wins over approval; otherwise approval wins over allow. A disabled policy is retained but not evaluated. No policy match never widens existing explicit tool authorization. Return stable reason codes and only non-sensitive identifiers/context references.

- [ ] **Step 5: Verify the focused acceptance pass**

Run: `PYTHONPATH=engine python -m unittest discover -s tests -p "test_product_acceptance.py" -v`

Expected: the policy document, immutable version, rule evaluation, precedence, missing-context, invalid-document, and redaction assertions pass.

- [ ] **Step 6: Commit the independently passing deliverable**

```bash
git add engine/verity_engine/assurance_policy.py engine/verity_engine/policy_store.py engine/verity_engine/policy.py tests/test_product_acceptance.py
git commit -m "feat: add versioned local assurance policies"
```

### Task 2: Enforce decisions in workflow and MCP execution

**Files:**
- Modify: `engine/verity_engine/workflow.py`
- Modify: `engine/verity_engine/bridge.py`
- Modify: `engine/verity_engine/openai_compatible.py`
- Modify: `engine/verity_engine/execution.py`
- Modify: `engine/verity_engine/suite.py`
- Modify: `engine/verity_engine/access_control.py`
- Modify: `tests/test_product_acceptance.py`

**Interfaces:**
- `run_workflow(..., policy_decisions=None)` attaches sanitized policy events to its existing evidence result.
- `execute_and_record(..., policy_decisions=None)` and `run_agent_suite(..., policy_decisions=None)` preserve policy evidence on individual scenario records.
- The authenticated bridge evaluates policies before live scenarios, suites, workflows, and direct/workflow MCP calls. Existing MCP allowlists and explicit confirmations remain required.

- [ ] **Step 1: Add integrated failure-path assertions**

In the existing acceptance method, exercise denied scenario, suite, workflow, and MCP operations; allow, deny, approval, and indeterminate decisions; immutable policy version updates; and a failure to persist preflight evidence. Assert that denied operations and evidence-persistence failures never invoke the fixture tool executor or agent adapter.

- [ ] **Step 2: Verify the relevant acceptance failure**

Run: `PYTHONPATH=engine python -m unittest discover -s tests -p "test_product_acceptance.py" -v`

Expected before implementation: the new integration assertions fail because policy enforcement is not yet connected. The red result must be observed in a test run before it is described as a recorded red test.

- [ ] **Step 3: Enforce before side effects**

Resolve policy context in trusted bridge code after existing account/workspace authorization. Capture exact policy versions for the run. Evaluate immediately before each protected operation. Stop before calling the agent/tool executor for deny or indeterminate. For approval-required operations, use the existing authenticated operator confirmation and bind its evidence reference to the operation ID, policy IDs/versions, and action context. Workflow tool approvals are scoped to the exact declared tool name. Approval is not reusable across another operation or policy version. Missing confirmation stops execution.

Preserve current workflow prevalidation, MCP allowlists, operator confirmation, timeouts, and no-auto-retry semantics. Keep existing workflows without custom policies on their current restrictive authorization path; no policy configuration must not grant new permissions.

- [ ] **Step 4: Record enforcement outcome**

Add a sanitized `policy_decisions` section to the workflow result and evidence record. Each item records decision, stable reason codes, policy IDs/versions, operation reference, and enforcement outcome. Never record raw credentials, arguments, agent prompts, or full sensitive payloads. If durable evidence cannot be written for a protected live operation, do not execute that operation.

- [ ] **Step 5: Verify focused and integrated acceptance**

Run: `PYTHONPATH=engine python -m unittest discover -s tests -p "test_product_acceptance.py" -v`

Expected: all new policy enforcement assertions and all existing product acceptance assertions pass. Existing MCP authorization tests remain unchanged and pass through the workflow's normal CI acceptance/build checks.

- [ ] **Step 6: Commit the independently passing deliverable**

```bash
git add engine/verity_engine/bridge.py engine/verity_engine/workflow.py engine/verity_engine/openai_compatible.py engine/verity_engine/execution.py engine/verity_engine/suite.py engine/verity_engine/access_control.py tests/test_product_acceptance.py
git commit -m "feat: enforce assurance policies before execution"
```

### Task 3: Evidence, reports, and shared application integration

**Files:**
- Modify: `engine/verity_engine/evidence_store.py`
- Modify: `engine/verity_engine/passport.py`
- Modify: `engine/verity_engine/reports.py`
- Modify: `engine/verity_engine/bridge.py`
- Modify: `apps/desktop/ui/app.js`
- Modify: `apps/desktop/ui/index.html`\n- Modify: `engine/verity_engine/web_server.py`
- Modify: `documentation/workflow-engine.md`
- Create: `documentation/assurance-policies.md`
- Test: extend `tests/test_product_acceptance.py`

**Interfaces:**
- Existing evidence append/read/verify and report export APIs remain backward compatible.
- Policy management and policy-decision evidence are exposed through the existing authenticated bridge and shared workspace/evidence database.

- [ ] **Step 1: Add evidence/report acceptance assertions**

Assert that the exact evaluated policy versions and sanitized decision outcomes survive evidence append/read, evidence-chain verification, Evidence Passport export/verification, and HTML report export. Assert historical policy evidence is unchanged after a newer policy version is saved.

- [ ] **Step 2: Verify the relevant acceptance failure**

Run: `PYTHONPATH=engine python -m unittest discover -s tests -p "test_product_acceptance.py" -v`

Expected: assertions fail where the current evidence sanitizer, Passport, or report schema omits policy decisions.

- [ ] **Step 3: Integrate evidence and presentation**

Extend the existing sanitized evidence schema without breaking older records. Include policy decisions in the existing hash-chained run payload, Passport, and HTML report. Present explicit statuses for denied, approval missing, indeterminate, allowed-and-executed, and allowed-but-not-executed. Persist each applicable allow/approval decision before the protected side effect; if this preflight evidence write fails, do not invoke the agent or tool. Add policy management to the existing application/workspace flow rather than a disconnected utility or separate app. Both desktop and browser clients call the same bridge/API contract.

- [ ] **Step 4: Verify end-to-end evidence and UI contract**

Run: `PYTHONPATH=engine python -m unittest discover -s tests -p "test_product_acceptance.py" -v`

Expected: policy creation, execution enforcement, historical evidence, Passport verification, and report output all pass through the single acceptance test. Verify the desktop frontend build/type-check command from the existing package scripts.

- [ ] **Step 5: Commit the integrated deliverable**

```bash
git add engine/verity_engine/evidence_store.py engine/verity_engine/passport.py engine/verity_engine/reports.py engine/verity_engine/bridge.py engine/verity_engine/web_server.py apps/desktop/ui/app.js apps/desktop/ui/index.html documentation/workflow-engine.md documentation/assurance-policies.md tests/test_product_acceptance.py
git commit -m "feat: integrate policy evidence and application controls"
```

### Task 4: Full product regression and cross-platform packaging verification

**Files:**
- Modify only where evidence from failed verification requires a genuine fix.
- Verify: `.github/workflows/desktop-package.yml`, existing consolidated acceptance test, and all platform package smoke checks.

**Interfaces:**
- No new public API. This task validates the integrated product behavior and preserves release controls.

- [ ] **Step 1: Run the consolidated acceptance and relevant regression checks**

Run: `PYTHONPATH=engine python -m unittest discover -s tests -p "test_product_acceptance.py" -v`

Expected: one consolidated end-to-end acceptance test passes. Run existing affected MCP, evidence, workflow, Passport, and report test modules without changing their assertions.

- [ ] **Step 2: Run the manually dispatched desktop packaging workflow**

Run the existing `desktop-package.yml` workflow on the proposed PR. Keep `publish_release=false`.

Expected: acceptance gate, Windows MSI/NSIS smoke tests, macOS Intel and Apple Silicon DMG smoke tests, and Linux DEB/RPM/AppImage packaging/smoke tests pass. If a runner allocation is cancelled, rerun that job and report the retry accurately; do not weaken a check to work around infrastructure.

- [ ] **Step 3: Review the actual diff and evidence**

Confirm all policy evaluation is local/customer-controlled, no new paid/hosted dependency exists, no sensitive values enter evidence, no existing checks were removed/weakened, and the desktop/browser surfaces share the same policy contract.

- [ ] **Step 4: Open a PR to main and merge only after checks pass**

Use a short-lived branch, squash-merge the verified PR to `main`, and remove the temporary branch when safe. Keep release publishing disabled unless the user separately authorizes a release.

## Unresolved externally observable decisions

None for this scoped implementation. The supported policy schema and operator-approval semantics are specified above. Final commercial pricing and quotas, the customer-hosted scheduler, enterprise SSO, and additional agent adapters are separate product capabilities and are not silently included in this policy implementation.
