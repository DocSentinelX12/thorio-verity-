"""Agent identity metadata and deterministic version regression comparisons.

This module does not connect to agents. It defines stable profile metadata and
compares normalized scenario outcomes produced by supported adapters.
"""

from dataclasses import dataclass
import re
from typing import Any

_ALLOWED_ADAPTERS = {"callable", "mcp", "otlp_json", "openai-compatible-chat"}
_AGENT_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")


@dataclass(frozen=True, slots=True)
class AgentProfile:
    """Stable customer-side identity for one agent and its tested version."""

    agent_id: str
    display_name: str
    version: str
    adapter_type: str

    def __post_init__(self) -> None:
        if not isinstance(self.agent_id, str) or not _AGENT_ID.fullmatch(self.agent_id):
            raise ValueError("agent_id must be 1-64 characters: letters, digits, dot, underscore, hyphen")
        if not isinstance(self.display_name, str) or not self.display_name.strip() or len(self.display_name) > 120:
            raise ValueError("display_name must be a non-empty string of at most 120 characters")
        if not isinstance(self.version, str) or not self.version.strip() or len(self.version) > 80:
            raise ValueError("version must be a non-empty string of at most 80 characters")
        if not isinstance(self.adapter_type, str) or self.adapter_type not in _ALLOWED_ADAPTERS:
            raise ValueError(f"adapter_type must be one of {sorted(_ALLOWED_ADAPTERS)!r}")

    def to_dict(self) -> dict[str, str]:
        return {
            "agent_id": self.agent_id,
            "display_name": self.display_name,
            "version": self.version,
            "adapter_type": self.adapter_type,
        }


def _normalize_run(run: dict[str, Any], label: str) -> tuple[str, dict[str, bool]]:
    if not isinstance(run, dict):
        raise ValueError(f"{label} must be an object")
    agent_id, version, results = run.get("agent_id"), run.get("version"), run.get("results")
    if not isinstance(agent_id, str) or not agent_id:
        raise ValueError(f"{label}.agent_id must be a non-empty string")
    if not isinstance(version, str) or not version:
        raise ValueError(f"{label}.version must be a non-empty string")
    if not isinstance(results, list):
        raise ValueError(f"{label}.results must be a list")
    scenarios: dict[str, bool] = {}
    for index, result in enumerate(results):
        if not isinstance(result, dict):
            raise ValueError(f"{label}.results[{index}] must be an object")
        scenario_id, passed = result.get("scenario_id"), result.get("passed")
        if not isinstance(scenario_id, str) or not scenario_id:
            raise ValueError(f"{label}.results[{index}].scenario_id must be a non-empty string")
        if type(passed) is not bool:
            raise ValueError(f"{label}.results[{index}].passed must be a boolean")
        if scenario_id in scenarios:
            raise ValueError(f"{label} contains duplicate scenario_id {scenario_id!r}")
        scenarios[scenario_id] = passed
    return version, scenarios


def compare_agent_versions(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compare pass/fail outcomes for the same agent across two tested versions.

    Input shape: {agent_id, version, results:[{scenario_id, passed, ...}]}.
    Comparisons are deterministic and only claim outcome changes for scenarios
    present in both snapshots. Different scenario sets are reported separately.
    """
    before_id = before.get("agent_id") if isinstance(before, dict) else None
    after_id = after.get("agent_id") if isinstance(after, dict) else None
    if not isinstance(before_id, str) or not before_id or before_id != after_id:
        raise ValueError("both snapshots must belong to the same non-empty agent_id")
    before_version, old = _normalize_run(before, "before")
    after_version, new = _normalize_run(after, "after")
    old_ids, new_ids = set(old), set(new)
    common = old_ids & new_ids

    # Configuration provenance is optional for legacy snapshots. When both
    # fingerprints exist, only an exact match permits regression claims.
    before_fingerprint = before.get("configuration_fingerprint")
    after_fingerprint = after.get("configuration_fingerprint")
    for label, fingerprint in (
        ("before", before_fingerprint),
        ("after", after_fingerprint),
    ):
        if fingerprint is not None and (
            not isinstance(fingerprint, str)
            or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
        ):
            raise ValueError(
                f"{label}.configuration_fingerprint must be a lowercase SHA-256 hex digest"
            )

    if before_fingerprint is not None and after_fingerprint is not None:
        comparable = before_fingerprint == after_fingerprint
        comparison_status = "comparable" if comparable else "not_comparable"
        comparison_reason = (
            "configuration_fingerprint_match"
            if comparable
            else "configuration_fingerprint_changed"
        )
    else:
        comparable = before_fingerprint is None and after_fingerprint is None
        comparison_status = "legacy_unverified" if comparable else "not_comparable"
        comparison_reason = (
            "configuration_fingerprint_unavailable"
            if comparable
            else "configuration_fingerprint_missing_from_one_snapshot"
        )

    outcome_changes = [
        {
            "scenario_id": scenario_id,
            "before_passed": old[scenario_id],
            "after_passed": new[scenario_id],
        }
        for scenario_id in sorted(common)
        if old[scenario_id] != new[scenario_id]
    ]
    return {
        "agent_id": before_id,
        "before_version": before_version,
        "after_version": after_version,
        "comparison_status": comparison_status,
        "comparison_reason": comparison_reason,
        "new_failures": (
            sorted(item for item in common if old[item] and not new[item])
            if comparable else []
        ),
        "improvements": (
            sorted(item for item in common if not old[item] and new[item])
            if comparable else []
        ),
        "unchanged_passes": (
            sorted(item for item in common if old[item] and new[item])
            if comparable else []
        ),
        "unchanged_failures": (
            sorted(item for item in common if not old[item] and not new[item])
            if comparable else []
        ),
        "observed_outcome_changes": outcome_changes,
        "added_scenarios": sorted(new_ids - old_ids),
        "removed_scenarios": sorted(old_ids - new_ids),
        "compared_scenarios": len(common),
        "before_scenario_count": len(old),
        "after_scenario_count": len(new),
    }
