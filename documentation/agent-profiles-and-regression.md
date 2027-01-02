# Agent Profiles and Version Regression Comparisons

## Scope

The agent profile system provides validated identity metadata, customer-local persistence, immutable configuration versions, and deterministic comparisons of scenario outcomes. Profiles are stored inside the selected customer workspace evidence database. Live execution continues through the explicitly supported OpenAI-compatible endpoint adapter and still requires the operator's per-run confirmation.

## Agent profile

A profile contains:

- `agent_id`: stable customer-defined identifier (1-64 letters, digits, dots, underscores, or hyphens).
- `display_name`: human-readable name (up to 120 characters).
- `version`: customer-supplied version label (up to 80 characters).
- `adapter_type`: one of `callable`, `mcp`, or `otlp_json`.

The profile is immutable after creation. A changed agent version should be represented by a new profile value using the same stable `agent_id` and a different `version`. Adapter labels identify intended integration types; they do not imply that those adapters are already implemented.

## Persistent multi-agent registry

The desktop and customer-hosted browser interfaces share the same registry actions and workspace database.

- Each stable `agent_id` identifies one independent agent within a workspace.
- Each save creates a new immutable revision. The supplied version label must be unique for that agent; an existing version cannot be overwritten.
- Different agents have independent version sequences, model/provider settings, endpoint settings, configuration fingerprints, and optional credential labels.
- The registry supports listing agents, loading a selected version, and inspecting the complete version history.
- Selecting and loading a profile pre-fills the existing scenario, suite, and workflow configuration controls. It does not start a run or bypass explicit operator confirmation.
- Profiles and histories are isolated by workspace because they are stored in that workspace's evidence database. A different workspace has a separate registry.
- The registry stores only an opaque `credential_id` label. API keys, passwords, tokens, and other secret values are rejected and must remain in the customer's operating-system credential vault. A credential label is not proof that a secret exists or is available in the current browser/desktop environment.
- A configuration fingerprint is an optional customer-supplied SHA-256 digest. It is a comparison aid, not attestation.

The registry is metadata and version management, not a claim that every adapter type listed by the profile schema is executable. The currently implemented live endpoint adapter is OpenAI-compatible chat completions. MCP is currently used for separately authorized tool connections; other agent runtime adapters require their own verified implementations.

## Registry actions

The authenticated local engine exposes `list_agent_profiles`, `get_agent_profile`, `list_agent_profile_versions`, and `save_agent_profile`. Read operations require workspace view access. Saving requires configure permission. The same customer-local engine and database are used by the desktop and customer-hosted browser interfaces.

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

The comparison is based on scenario-level pass/fail outcomes. It does not yet compare individual check details, independently attest agent configuration, verify model identity, inspect trace contents, or assess runtime performance. A customer-generated fingerprint is a comparison aid, not proof that two snapshots were produced by the stated agent versions. Those details require further adapter, evidence-binding, and provenance work.
