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
) -> dict[str, Any]:
    """Run through an explicit adapter, then persist sanitized evidence.

    The agent adapter may have side effects. Callers must use a simulation or
    test account unless a live run has been explicitly approved. If persistence
    fails after execution, the exception is surfaced; the adapter is not rerun.
    """
    result = run_scenario(scenario, agent)
    evidence = evidence_store.append_run(result)
    return {"result": result, "evidence": evidence}
