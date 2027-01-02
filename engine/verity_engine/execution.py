"""Orchestrate a validated scenario run and persist its evidence."""

from collections.abc import Callable
from typing import Any

from .adapters import AgentAdapter
from .evidence_store import EvidenceStore
from .runner import run_scenario, validate_scenario


def execute_and_record(
    scenario: dict[str, Any],
    agent: Callable[[str], str] | AgentAdapter,
    evidence_store: EvidenceStore,
    *,
    agent_metadata: dict[str, Any] | None = None,
    policy_decisions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run through an explicit adapter and persist success or execution failure.

    Agent invocation failures create a sanitized failed evidence record before
    the original exception is re-raised. Persistence failures are surfaced and
    never cause the agent to be invoked a second time.
    """
    safe_agent_metadata = (
        EvidenceStore._sanitize_agent_metadata(agent_metadata)
        if agent_metadata is not None
        else None
    )
    validated = validate_scenario(scenario)
    try:
        result = run_scenario(validated, agent)
    except Exception:
        failure = {
            "scenario_id": validated["id"],
            "passed": False,
            "checks": [{
                "index": 0,
                "type": "execution_error",
                "expected": "Agent invocation completed successfully",
                "passed": False,
            }],
        }
        if safe_agent_metadata is not None:
            failure["agent"] = safe_agent_metadata
        if policy_decisions:
            failure["policy_decisions"] = policy_decisions
        evidence_store.append_run(failure)
        raise

    if safe_agent_metadata is not None:
        result["agent"] = safe_agent_metadata
    if policy_decisions:
        result["policy_decisions"] = policy_decisions
    evidence = evidence_store.append_run(result)
    return {"result": result, "evidence": evidence}
