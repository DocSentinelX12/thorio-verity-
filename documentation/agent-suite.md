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
