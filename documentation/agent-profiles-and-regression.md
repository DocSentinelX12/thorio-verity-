# Agent Profiles and Version Regression Comparisons

## Scope

The initial agent profile module provides validated identity metadata and compares normalized scenario outcomes from two versions of the same agent. It does not yet connect to a live agent, store profiles in a database, manage credentials, or run tests automatically.

## Agent profile

A profile contains:

- `agent_id`: stable customer-defined identifier (1-64 letters, digits, dots, underscores, or hyphens).
- `display_name`: human-readable name (up to 120 characters).
- `version`: customer-supplied version label (up to 80 characters).
- `adapter_type`: one of `callable`, `mcp`, or `otlp_json`.

The profile is immutable after creation. A changed agent version should be represented by a new profile value using the same stable `agent_id` and a different `version`. Adapter labels identify intended integration types; they do not imply that those adapters are already implemented.

## Regression comparison

`compare_agent_versions(before, after)` accepts two snapshots with the same `agent_id`, each containing a version label and a list of normalized results. Every result must have a unique `scenario_id` and a boolean `passed` value.

The report separates:

- New failures: passed before, failed after.
- Improvements: failed before, passed after.
- Unchanged passes.
- Unchanged failures.
- Scenarios added to the newer snapshot.
- Scenarios removed from the newer snapshot.

Only scenarios present in both snapshots are used to identify changed outcomes. Added and removed scenarios are reported separately and are not counted as regressions or improvements.

## Limitations

This first comparison is based only on scenario-level pass/fail outcomes. It does not yet compare individual check details, agent configuration, model identity, tool permissions, prompts, trace contents, or runtime performance. It also does not prove that two snapshots were produced by the stated agent versions. Those details require future adapter, evidence-binding, and provenance work.
