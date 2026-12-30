"""Stable local agent adapter contract.

Adapters are invoked only when a user starts a test. Constructing an adapter
never makes a network connection or executes an agent.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable, Any


@runtime_checkable
class AgentAdapter(Protocol):
    """Minimal interface implemented by every supported agent connection."""

    def run(self, prompt: str) -> str:
        """Execute one explicitly supplied test input and return text output."""
        ...


@dataclass(frozen=True, slots=True)
class CallableAgentAdapter:
    """Wrap a customer-provided local callable in the standard adapter contract."""

    name: str
    invoke: Callable[[str], str]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip() or len(self.name) > 80:
            raise ValueError("adapter name must be a non-empty string of at most 80 characters")
        if not callable(self.invoke):
            raise ValueError("invoke must be callable")

    def run(self, prompt: str) -> str:
        if not isinstance(prompt, str):
            raise ValueError("adapter prompt must be a string")
        response: Any = self.invoke(prompt)
        if not isinstance(response, str):
            raise ValueError("agent adapter must return a string response")
        return response


def invoke_agent(agent: Callable[[str], str] | AgentAdapter, prompt: str) -> str:
    """Invoke either a legacy callable or an object implementing AgentAdapter."""
    if callable(agent):
        response = agent(prompt)
    elif isinstance(agent, AgentAdapter):
        response = agent.run(prompt)
    else:
        raise ValueError("agent must be callable or implement AgentAdapter.run")
    if not isinstance(response, str):
        raise ValueError("agent adapter must return a string response")
    return response
