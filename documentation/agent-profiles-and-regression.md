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

## Configuration-aware comparability

Snapshots may include an optional `configuration_fingerprint`: a lowercase SHA-256 digest of a canonical, customer-generated configuration manifest. The manifest should cover the material conditions that affect test behavior, such as model/provider identity, prompt or agent build revision, tool permissions, adapter settings, and relevant scenario-suite revision. The fingerprint itself is retained in the snapshot; secret values and raw credentials must never be included in the manifest.

When both snapshots contain valid fingerprints:
- Matching fingerprints permit the normal scenario-level comparison.
- Different fingerprints produce `comparison_status: "not_comparable"`. The result reports observed outcome changes separately and leaves regression, improvement, and unchanged classifications empty.

If only one snapshot has a fingerprint, the comparison is also marked not comparable. If neither has one, the legacy comparison remains available and is explicitly marked `legacy_unverified`; it must not be presented as configuration-verified.

A matching fingerprint only establishes that the supplied manifests match. It does not attest that the manifest is complete or truthful, and it does not prove the agent's identity or safety.

## Limitations

The comparison is based on scenario-level pass/fail outcomes. It does not yet compare individual check details, independently attest agent configuration, verify model identity, inspect trace contents, or assess runtime performance. A customer-generated fingerprint is a comparison aid, not proof that two snapshots were produced by the stated agent versions. Those details require future adapter, evidence-binding, and provenance work.
