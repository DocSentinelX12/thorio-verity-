"""Thorio Verity deterministic assurance engine."""

__version__ = "0.2.0"

from .adapters import AgentAdapter, CallableAgentAdapter
from .agent_profiles import AgentProfile, compare_agent_versions
from .evidence_store import EvidenceStore
from .execution import execute_and_record
from .mcp_protocol import (
    MCP_PROTOCOL_VERSION,
    build_discover_request,
    build_legacy_initialize_request,
    build_legacy_initialized_notification,
    build_legacy_list_tools_request,
    build_list_tools_request,
    build_tool_call_request,
    build_legacy_tool_call_request,
    parse_discover_response,
    parse_legacy_initialize_response,
    parse_legacy_tools_list_response,
    parse_list_tools_response,
    parse_tool_call_response,
)
from .mcp_schema import validate_tool_arguments
from .policy import evaluate_tool_allowlist
from .openai_compatible import OpenAICompatibleAdapter
from .mcp_stdio import StdioMCPClient
from .passport import build_passport, verify_passport, write_passport
from .reports import (
    build_html_report,
    build_store_html_report,
    write_html_report,
    write_store_html_report,
)
from .runner import run_scenario, validate_scenario
from .scenario_io import load_scenario
from .suite import run_agent_suite
from .tool_audit import evaluate_tool_usage_policy
from .trace_io import load_otlp_json
from .workspace_store import WorkspaceStore

__all__ = [
    "WorkspaceStore",
    "AgentAdapter",
    "CallableAgentAdapter",
    "EvidenceStore",
    "execute_and_record",
    "run_scenario",
    "validate_scenario",
    "load_scenario",
    "build_passport",
    "verify_passport",
    "write_passport",
    "load_otlp_json",
    "evaluate_tool_usage_policy",
    "AgentProfile",
    "compare_agent_versions",
    "run_agent_suite",
    "MCP_PROTOCOL_VERSION",
    "build_discover_request",
    "build_list_tools_request",
    "build_tool_call_request",
    "build_legacy_tool_call_request",
    "parse_discover_response",
    "parse_list_tools_response",
    "parse_tool_call_response",
    "build_legacy_initialize_request",
    "build_legacy_initialized_notification",
    "build_legacy_list_tools_request",
    "parse_legacy_initialize_response",
    "parse_legacy_tools_list_response",
    "StdioMCPClient",
    "validate_tool_arguments",
    "evaluate_tool_allowlist",
    "OpenAICompatibleAdapter",
    "build_html_report",
    "build_store_html_report",
    "write_html_report",
    "write_store_html_report",
]
