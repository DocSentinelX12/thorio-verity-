"""Orchestrate a validated scenario run and persist its evidence."""

from collections.abc import Callable
from typing import Any

from .adapters import AgentAdapter
from .evidence_store import EvidenceStore
from .runner import run_scenario


def execute_and_record(
    scenario: dict[str, Any],
    agent: Callable[[str], str] | AgentAdapter,
    evidence_store: EvidenceStore,
    *,
    agent_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run through an explicit adapter, then persist sanitized evidence.

    The agent adapter may have side effects. Callers must use a simulation or
    test account unless a live run has been explicitly approved. If persistence
    fails after execution, the exception is surfaced; the adapter is not rerun.
    """
    safe_agent_metadata = (
        EvidenceStore._sanitize_agent_metadata(agent_metadata)
        if agent_metadata is not None
        else None
    )
    result = run_scenario(scenario, agent)
    if safe_agent_metadata is not None:
        result["agent"] = safe_agent_metadata
    evidence = evidence_store.append_run(result)
    return {"result": result, "evidence": evidence}
