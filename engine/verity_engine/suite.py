"""Repeatable agent test-suite execution with versioned evidence snapshots."""

from collections.abc import Callable, Sequence
from typing import Any

from .agent_profiles import AgentProfile
from .evidence_store import EvidenceStore
from .execution import execute_and_record
from .runner import validate_scenario


def run_agent_suite(
    profile: AgentProfile,
    scenarios: Sequence[dict[str, Any]],
    agent: Callable[[str], str],
    evidence_store: EvidenceStore,
    *,
    policy_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run a complete validated suite and return a version-labelled snapshot.

    All scenarios are validated before the agent is invoked. Runs are persisted
    individually, so if an adapter or database fails midway, earlier evidence
    remains saved and the exception is raised. The caller must treat the suite
    as incomplete in that case; this function never silently reports partial
    execution as a completed suite.
    """
    if not isinstance(profile, AgentProfile):
        raise ValueError("profile must be an AgentProfile")
    if not isinstance(scenarios, Sequence) or isinstance(scenarios, (str, bytes)) or not scenarios:
        raise ValueError("scenarios must be a non-empty sequence")
    if len(scenarios) > 10:
        raise ValueError("a suite cannot contain more than 10 scenarios")
    validated = [validate_scenario(scenario) for scenario in scenarios]
    scenario_ids = [scenario["id"] for scenario in validated]
    if len(set(scenario_ids)) != len(scenario_ids):
        raise ValueError("suite cannot contain duplicate scenario IDs")

    results = []
    for scenario in validated:
        metadata = {
            "agent_id": profile.agent_id,
            "name": profile.display_name,
            "version": profile.version,
            "adapter_type": profile.adapter_type,
        }
        execution = execute_and_record(
            scenario, agent, evidence_store, agent_metadata=metadata,
            policy_decisions=policy_decisions,
        )
        evidence = execution["evidence"]
        results.append({
            "scenario_id": evidence["scenario_id"],
            "passed": evidence["passed"],
            "checks": evidence["result"]["checks"],
            "run_id": evidence["run_id"],
            "record_hash": evidence["record_hash"],
        })

    return {
        "agent_id": profile.agent_id,
        "display_name": profile.display_name,
        "version": profile.version,
        "adapter_type": profile.adapter_type,
        "suite_complete": True,
        "scenario_count": len(results),
        "passed_count": sum(1 for result in results if result["passed"]),
        "failed_count": sum(1 for result in results if not result["passed"]),
        "results": results,
        "policy_decisions": list(policy_decisions or []),
    }
