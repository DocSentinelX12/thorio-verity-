# Repeatable Agent Test Suites

## Purpose

`run_agent_suite(profile, scenarios, agent, evidence_store)` runs a predefined set of deterministic scenarios against one explicitly supplied agent adapter. Each completed scenario is saved to the local evidence store and included in a version-labelled snapshot.

## Before execution

The function validates the profile, every scenario, and uniqueness of scenario IDs before invoking the adapter. Invalid suite input therefore cannot cause a partial live run.

## Snapshot

The returned snapshot contains the agent ID, display name, version, adapter label, completion flag, scenario totals, per-scenario pass/fail outcomes, check details, evidence run IDs, and evidence record hashes.

The snapshot is a summary of the completed test executions. Evidence run IDs and hashes allow a caller to retrieve and verify the corresponding local evidence records. The snapshot itself is not yet a separately signed artifact.

## Failure behavior

Each scenario is committed to the evidence store individually. If an adapter or database operation fails partway through, previously completed evidence remains stored and the exception is propagated. The caller must mark the suite as incomplete; the function does not return a completed snapshot for partial execution.

An agent adapter may cause real-world side effects. Use a simulation or isolated test account by default. This suite runner does not automatically sandbox an agent or prevent it from performing external actions.

## Version comparisons

Snapshots returned by this function can be passed to `compare_agent_versions(before, after)`. Compare only snapshots created from equivalent scenario definitions and comparable test conditions. The comparison reports outcome changes and scenario-set differences; it does not prove that the agent's declared version is authentic.

## Desktop application

The Scenario Lab includes a complete-suite runner. It accepts a JSON array of scenarios, validates the entire array before the first request, and sends one prompt per scenario to the configured OpenAI-compatible endpoint. A suite is limited to 10 scenarios so the desktop process can wait for a complete run within its bounded timeout. The desktop action requires a separate explicit confirmation for the whole suite.

The agent ID, display name, version, adapter type, model label, individual run IDs, and evidence hashes are retained in the suite snapshot. Agent identity metadata is also stored with each sanitized evidence record. Prompts, raw responses, and API keys are not written to the evidence database.

A saved operating-system credential or a temporary key can be used. The key is held in memory for the suite and each per-scenario adapter clears its own one-shot key buffer after its request. The bridge drops its reference after the suite finishes. This is best-effort memory handling, not a guarantee that every runtime copy is erased.

Each scenario is a separate provider request and may incur provider charges. There are no automatic retries. If a request fails partway through, earlier evidence records remain saved and the suite is not reported as complete. Check Evidence History before retrying.

## Portable snapshots and regression review

The desktop app can save a completed suite snapshot as a new JSON file, load a previous snapshot, and compare the two versions. Snapshot files are limited to 1 MiB and are created without overwriting an existing file. The comparison requires the same stable agent ID and reports new failures, improvements, unchanged outcomes, and scenario-set changes.

Keep snapshots with the release or deployment records they describe. A snapshot is a portable summary, not a digital signature or independent proof that the declared agent version was actually running.

## Offline captured-response evaluation

The desktop Scenario Lab can evaluate a response copied from an existing agent run. It applies the selected scenario's deterministic checks locally and records sanitized evidence without contacting a model provider. This is useful for reviewing captured outputs and avoiding additional API usage. It does not reproduce the agent's execution, prove the response came from the declared agent, or test tools that were not exercised.
