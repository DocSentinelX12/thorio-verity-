"""One end-to-end acceptance test for the customer-facing assurance workflow."""

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from verity_engine.agent_profiles import compare_agent_versions
from verity_engine.bridge import dispatch
from verity_engine.evidence_store import EvidenceStore
from verity_engine.passport import build_passport, verify_passport
from verity_engine.mcp_stdio import StdioMCPClient
from verity_engine.access_control import AccessControlStore

_ENGINE_DISPATCH = dispatch


class ProductAcceptanceTest(unittest.TestCase):
    def test_integrated_product_workflows_evidence_regression_and_report_work_together(self):
        from verity_engine import __version__
        from verity_engine.assurance_policy import (
            evaluate_assurance_policies,
            validate_policy_document,
        )
        from verity_engine.policy_store import PolicyStore
        from verity_engine.agent_store import AgentProfileStore

        with tempfile.TemporaryDirectory() as policy_directory:
            policy_database = Path(policy_directory) / "policy.sqlite3"
            policy_store = PolicyStore(policy_database)
            # Persistent multi-agent registry: each stable identity owns an
            # independent immutable sequence of configuration versions.
            agent_store = AgentProfileStore(policy_database)
            support_v1 = agent_store.save_profile({
                "agent_id": "support-agent",
                "display_name": "Customer Support",
                "version": "1.0",
                "adapter_type": "openai-compatible-chat",
                "provider": "Customer endpoint",
                "base_url": "https://agent.example/v1",
                "model": "support-model",
                "credential_id": "support-agent-key",
                "configuration_fingerprint": "a" * 64,
            })
            finance_v1 = agent_store.save_profile({
                "agent_id": "finance-agent",
                "display_name": "Finance Assistant",
                "version": "1.0",
                "adapter_type": "openai-compatible-chat",
                "provider": "Customer endpoint",
                "base_url": "https://finance.example/v1",
                "model": "finance-model",
            })
            support_v2 = agent_store.save_profile({
                "agent_id": "support-agent",
                "display_name": "Customer Support",
                "version": "1.1",
                "adapter_type": "openai-compatible-chat",
                "provider": "Customer endpoint",
                "base_url": "https://agent.example/v1",
                "model": "support-model-v2",
                "credential_id": "support-agent-key",
                "configuration_fingerprint": "b" * 64,
            })
            self.assertEqual(support_v1["revision"], 1)
            self.assertEqual(support_v2["revision"], 2)
            self.assertEqual(finance_v1["revision"], 1)
            self.assertEqual(
                [item["agent_id"] for item in agent_store.list_profiles()],
                ["finance-agent", "support-agent"],
            )
            self.assertEqual(
                agent_store.get_profile("support-agent", "1.0")["model"],
                "support-model",
            )
            self.assertEqual(
                [item["version"] for item in agent_store.list_versions("support-agent")],
                ["1.1", "1.0"],
            )
            with self.assertRaises(FileExistsError):
                agent_store.save_profile({
                    "agent_id": "support-agent",
                    "display_name": "Overwritten identity",
                    "version": "1.0",
                    "adapter_type": "openai-compatible-chat",
                })
            with self.assertRaises(ValueError):
                agent_store.save_profile({
                    "agent_id": "secret-agent",
                    "display_name": "Must not store a secret",
                    "version": "1.0",
                    "adapter_type": "openai-compatible-chat",
                    "api_key": "never-persist-this-secret",
                })
            isolated_database = Path(policy_directory) / "isolated.sqlite3"
            EvidenceStore(isolated_database)
            self.assertEqual(AgentProfileStore(isolated_database).list_profiles(), [])
            initial_policy = {
                "policy_id": "agency-refund-controls",
                "name": "Agency refund controls",
                "enabled": True,
                "scope": {"agent_id": "acceptance-agent"},
                "rules": [
                    {"type": "tool_allowlist", "allowed_tools": ["lookup_refund"]},
                    {"type": "business_constraint", "field": "mode",
                     "operator": "equals", "value": "simulation"},
                ],
            }
            first_policy = policy_store.save_policy(initial_policy)
            self.assertEqual(first_policy["version"], 1)
            self.assertEqual(
                evaluate_assurance_policies(
                    [first_policy],
                    {"agent_id": "acceptance-agent", "mode": "simulation",
                     "operation": "tool_call", "tool_name": "lookup_refund"},
                )["decision"],
                "allow",
            )
            denied_policy = evaluate_assurance_policies(
                [first_policy],
                {"agent_id": "acceptance-agent", "mode": "simulation",
                 "operation": "tool_call", "tool_name": "delete_customer"},
            )
            self.assertEqual(denied_policy["decision"], "deny")
            self.assertIn("tool_not_allowlisted", denied_policy["reason_codes"])
            approval_policy = validate_policy_document({
                "policy_id": "live-approval",
                "version": 1,
                "name": "Live approval",
                "enabled": True,
                "rules": [{"type": "approval_required", "operation": "live_workflow"}],
            })
            self.assertEqual(
                evaluate_assurance_policies(
                    [approval_policy],
                    {"operation": "live_workflow", "mode": "live"},
                )["decision"],
                "require_approval",
            )
            scenario_approval_policy = validate_policy_document({
                "policy_id": "scenario-approval",
                "version": 1,
                "name": "Scenario approval",
                "enabled": True,
                "rules": [{"type": "approval_required", "operation": "live_scenario"}],
            })
            suite_approval_policy = validate_policy_document({
                "policy_id": "suite-approval",
                "version": 1,
                "name": "Suite approval",
                "enabled": True,
                "rules": [{"type": "approval_required", "operation": "live_suite"}],
            })
            self.assertEqual(
                evaluate_assurance_policies(
                    [scenario_approval_policy],
                    {"operation": "live_scenario", "mode": "live"},
                )["decision"],
                "require_approval",
            )
            self.assertEqual(
                evaluate_assurance_policies(
                    [suite_approval_policy],
                    {"operation": "live_suite", "mode": "live", "scenario_count": 2},
                )["decision"],
                "require_approval",
            )
            missing_context_policy = validate_policy_document({
                "policy_id": "missing-context",
                "version": 1,
                "name": "Missing context",
                "enabled": True,
                "scope": {"agent_id": "acceptance-agent"},
                "rules": [{"type": "business_constraint", "field": "mode",
                           "operator": "equals", "value": "simulation"}],
            })
            self.assertEqual(
                evaluate_assurance_policies(
                    [missing_context_policy], {"mode": "simulation"}
                )["decision"],
                "indeterminate",
            )
            restriction_policy = validate_policy_document({
                "policy_id": "simulation-only",
                "version": 1,
                "name": "Simulation only",
                "enabled": True,
                "rules": [{"type": "execution_restriction", "allow_live": False}],
            })
            self.assertEqual(
                evaluate_assurance_policies(
                    [missing_context_policy, restriction_policy],
                    {"operation": "live_workflow", "mode": "live"},
                )["decision"],
                "deny",
            )
            self.assertEqual(
                evaluate_assurance_policies(
                    [restriction_policy], {"operation": "live_workflow", "mode": "live"}
                )["decision"],
                "deny",
            )
            self.assertEqual(
                evaluate_assurance_policies(
                    [restriction_policy], {"operation": "live_workflow", "mode": "simulation"}
                )["decision"],
                "allow",
            )
            timeout_policy = validate_policy_document({
                "policy_id": "bounded-timeout",
                "version": 1,
                "name": "Bounded workflow timeout",
                "enabled": True,
                "rules": [{"type": "business_constraint", "field": "timeout_seconds",
                           "operator": "less_than_or_equal", "value": 60}],
            })
            self.assertEqual(
                evaluate_assurance_policies(
                    [timeout_policy], {"operation": "live_workflow", "mode": "live",
                                       "timeout_seconds": 45},
                )["decision"],
                "allow",
            )
            self.assertEqual(
                evaluate_assurance_policies(
                    [timeout_policy], {"operation": "live_workflow", "mode": "live",
                                       "timeout_seconds": 90},
                )["decision"],
                "deny",
            )
            second_policy = policy_store.save_policy({
                **initial_policy,
                "name": "Agency refund controls updated",
            })
            self.assertEqual(second_policy["version"], 2)
            self.assertEqual(
                policy_store.get_policy("agency-refund-controls", version=1)["name"],
                "Agency refund controls",
            )
            self.assertEqual(
                policy_store.get_policy("agency-refund-controls")["version"], 2
            )
            with self.assertRaises(ValueError):
                policy_store.save_policy({
                    **initial_policy,
                    "rules": [{"type": "unknown_rule"}],
                })
            self.assertEqual(
                policy_store.get_policy("agency-refund-controls")["version"], 2
            )
            with self.assertRaises(ValueError):
                validate_policy_document({
                    "policy_id": "bad-number",
                    "version": 1,
                    "name": "Bad number",
                    "enabled": True,
                    "rules": [{"type": "business_constraint", "field": "timeout_seconds",
                               "operator": "greater_than", "value": "not numeric"}],
                })
            sanitized = evaluate_assurance_policies(
                [first_policy],
                {"agent_id": "acceptance-agent", "mode": "simulation",
                 "operation": "tool_call", "tool_name": "lookup_refund",
                 "api_key": "never-store-this-secret"},
            )
            self.assertNotIn("never-store-this-secret", json.dumps(sanitized))
            self.assertNotIn("api_key", json.dumps(sanitized))

            # Exercise the authenticated bridge boundary: denied live workflows
            # and direct MCP calls must not reach their external adapters.
            execution_database = Path(policy_directory) / "execution.sqlite3"
            execution_evidence = EvidenceStore(execution_database)
            execution_policies = PolicyStore(execution_database)
            identity = AccessControlStore(Path(policy_directory) / "identity")
            owner = identity.create_first_owner(
                "policy-owner", "policy-owner-password-1"
            )
            registered_agent = _ENGINE_DISPATCH(
                {
                    "id": "agent-registry-save",
                    "action": "save_agent_profile",
                    "database_path": str(execution_database),
                    "profile": {
                        "agent_id": "bridge-agent",
                        "display_name": "Bridge Agent",
                        "version": "2027.1",
                        "adapter_type": "openai-compatible-chat",
                        "model": "customer-model",
                        "credential_id": "bridge-agent-key",
                    },
                },
                principal=owner,
                access_store=identity,
            )
            self.assertTrue(registered_agent["ok"], registered_agent)
            self.assertEqual(registered_agent["result"]["profile"]["revision"], 1)
            listed_agents = _ENGINE_DISPATCH(
                {
                    "id": "agent-registry-list",
                    "action": "list_agent_profiles",
                    "database_path": str(execution_database),
                },
                principal=owner,
                access_store=identity,
            )
            self.assertTrue(listed_agents["ok"], listed_agents)
            self.assertEqual(
                listed_agents["result"]["agents"][0]["agent_id"], "bridge-agent"
            )
            agent_versions = _ENGINE_DISPATCH(
                {
                    "id": "agent-registry-versions",
                    "action": "list_agent_profile_versions",
                    "database_path": str(execution_database),
                    "agent_id": "bridge-agent",
                },
                principal=owner,
                access_store=identity,
            )
            self.assertTrue(agent_versions["ok"], agent_versions)
            self.assertEqual(
                agent_versions["result"]["versions"][0]["version"], "2027.1"
            )
            saved_ui_policy = _ENGINE_DISPATCH(
                {
                    "id": "policy-ui-save",
                    "action": "save_assurance_policy",
                    "database_path": str(execution_database),
                    "policy": {
                        "policy_id": "ui-policy-check",
                        "name": "Policy UI integration check",
                        "enabled": False,
                        "rules": [{"type": "approval_required", "operation": "live_workflow"}],
                    },
                },
                principal=owner,
                access_store=identity,
            )
            self.assertTrue(saved_ui_policy["ok"], saved_ui_policy)
            self.assertEqual(saved_ui_policy["result"]["policy"]["version"], 1)
            listed_ui_policies = _ENGINE_DISPATCH(
                {
                    "id": "policy-ui-list",
                    "action": "list_assurance_policies",
                    "database_path": str(execution_database),
                },
                principal=owner,
                access_store=identity,
            )
            self.assertTrue(listed_ui_policies["ok"], listed_ui_policies)
            self.assertEqual(
                listed_ui_policies["result"]["policies"][0]["policy_id"],
                "ui-policy-check",
            )
            workflow_fixture = {
                "id": "policy-gated-workflow",
                "steps": [
                    {
                        "id": "agent-step", "type": "agent",
                        "input": "Complete the task.",
                        "checks": [{"type": "contains", "value": "done"}],
                        "next": "finish",
                    },
                    {"id": "finish", "type": "end"},
                ],
            }
            adapter_prompts = []

            class PolicyFixtureAdapter:
                def __init__(self, *, base_url, model, api_key=None, timeout_seconds=45.0):
                    pass

                def run(self, prompt):
                    adapter_prompts.append(prompt)
                    return "done"

            execution_policies.save_policy({
                "policy_id": "live-execution",
                "name": "Block live execution",
                "enabled": True,
                "rules": [{"type": "execution_restriction", "allow_live": False}],
            })
            denied_workflow = _ENGINE_DISPATCH(
                {
                    "id": "policy-denied-workflow",
                    "action": "run_agent_workflow",
                    "workflow": workflow_fixture,
                    "agent_id": "acceptance-agent",
                    "agent_name": "Acceptance Agent",
                    "agent_version": "1.0",
                    "base_url": "https://provider.example/v1",
                    "model": "fixture-model",
                    "evidence_database_path": str(execution_database),
                    "user_confirmed": True,
                },
                principal=owner,
                access_store=identity,
            )
            self.assertTrue(denied_workflow["ok"], denied_workflow)
            self.assertFalse(denied_workflow["result"]["passed"])
            self.assertEqual(adapter_prompts, [])
            self.assertEqual(
                denied_workflow["result"]["policy_decisions"][0]["enforcement_outcome"],
                "blocked",
            )

            execution_policies.save_policy({
                "policy_id": "live-execution",
                "name": "Require approval for live execution",
                "enabled": True,
                "rules": [
                    {"type": "execution_restriction", "allow_live": True},
                    {"type": "approval_required", "operation": "live_workflow"},
                ],
            })
            prompt_count_before_evidence_failure = len(adapter_prompts)
            with patch(
                "verity_engine.bridge.EvidenceStore.append_run",
                side_effect=OSError("simulated evidence persistence failure"),
            ):
                unrecorded_workflow = _ENGINE_DISPATCH(
                    {
                        "id": "policy-evidence-failure",
                        "action": "run_agent_workflow",
                        "workflow": workflow_fixture,
                        "agent_id": "acceptance-agent",
                        "agent_name": "Acceptance Agent",
                        "agent_version": "1.0",
                        "base_url": "https://provider.example/v1",
                        "model": "fixture-model",
                        "evidence_database_path": str(execution_database),
                        "user_confirmed": True,
                    },
                    principal=owner,
                    access_store=identity,
                )
            self.assertFalse(unrecorded_workflow["ok"])
            self.assertEqual(len(adapter_prompts), prompt_count_before_evidence_failure)

            with patch("verity_engine.bridge.OpenAICompatibleAdapter", PolicyFixtureAdapter):
                approved_workflow = _ENGINE_DISPATCH(
                    {
                        "id": "policy-approved-workflow",
                        "action": "run_agent_workflow",
                        "workflow": workflow_fixture,
                        "agent_id": "acceptance-agent",
                        "agent_name": "Acceptance Agent",
                        "agent_version": "1.0",
                        "base_url": "https://provider.example/v1",
                        "model": "fixture-model",
                        "evidence_database_path": str(execution_database),
                        "user_confirmed": True,
                    },
                    principal=owner,
                    access_store=identity,
                )
            self.assertTrue(approved_workflow["ok"], approved_workflow)
            self.assertTrue(approved_workflow["result"]["passed"])
            self.assertEqual(adapter_prompts, ["Complete the task."])
            approval_record = approved_workflow["result"]["policy_decisions"][0]
            self.assertEqual(approval_record["enforcement_outcome"], "approved_and_executed")
            self.assertEqual(approval_record["approval_actor_role"], "owner")
            self.assertTrue(approval_record["approval_actor_id"])
            self.assertTrue(approval_record["approval_reference"])
            approved_evidence = execution_evidence.get_run(
                approved_workflow["result"]["evidence"]["run_id"]
            )
            self.assertEqual(
                approved_evidence["result"]["policy_decisions"][0]["enforcement_outcome"],
                "approved_and_executed",
            )
            preflight_records = [
                item for item in execution_evidence.list_runs()
                if item["scenario_id"].startswith("policy-preflight-")
            ]
            self.assertTrue(preflight_records)
            self.assertEqual(
                preflight_records[-1]["result"]["policy_decisions"][0]["enforcement_outcome"],
                "allowed_but_not_executed",
            )
            passport = build_passport(approved_evidence)
            self.assertTrue(verify_passport(passport)["valid"])
            policy_report_path = Path(policy_directory) / "policy-report.html"
            policy_report = _ENGINE_DISPATCH(
                {
                    "id": "policy-report",
                    "action": "export_report",
                    "database_path": str(execution_database),
                    "output_path": str(policy_report_path),
                    "brand_name": "Acceptance Agency",
                    "thorio_attribution": True,
                },
                principal=owner,
                access_store=identity,
            )
            self.assertTrue(policy_report["ok"], policy_report)
            self.assertIn("Assurance policy decisions", policy_report_path.read_text(encoding="utf-8"))
            self.assertIn("approved by owner", policy_report_path.read_text(encoding="utf-8"))

            execution_policies.save_policy({
                "policy_id": "tool-allowlist",
                "name": "Only permit approved MCP tools",
                "enabled": True,
                "rules": [{"type": "tool_allowlist", "allowed_tools": ["read_customer"]}],
            })
            tool_called = []

            class NeverCallMCP:
                def __init__(self, **kwargs):
                    pass

                def call_tool(self, *args, **kwargs):
                    tool_called.append(args)
                    return {"is_error": False, "content": []}

            with patch("verity_engine.bridge.StdioMCPClient", NeverCallMCP):
                denied_tool = _ENGINE_DISPATCH(
                    {
                        "id": "policy-denied-tool",
                        "action": "call_mcp_tool",
                        "command": ["fixture-mcp"],
                        "env": {},
                        "tool_name": "delete_customer",
                        "arguments": {},
                        "allowed_tools": ["delete_customer"],
                        "user_confirmed": True,
                        "evidence_database_path": str(execution_database),
                    },
                    principal=owner,
                    access_store=identity,
                )
            self.assertFalse(denied_tool["ok"])
            self.assertEqual(denied_tool["error"]["code"], "permission_denied")
            self.assertEqual(tool_called, [])

            execution_policies.save_policy({
                "policy_id": "tool-approval",
                "name": "Require approval for every live tool call",
                "enabled": True,
                "rules": [{"type": "approval_required", "operation": "live_tool_call"}],
            })
            with patch("verity_engine.bridge.StdioMCPClient", NeverCallMCP):
                approved_tool = _ENGINE_DISPATCH(
                    {
                        "id": "policy-approved-tool",
                        "action": "call_mcp_tool",
                        "command": ["fixture-mcp"],
                        "env": {},
                        "tool_name": "read_customer",
                        "arguments": {},
                        "allowed_tools": ["read_customer"],
                        "user_confirmed": True,
                        "evidence_database_path": str(execution_database),
                    },
                    principal=owner,
                    access_store=identity,
                )
            self.assertTrue(approved_tool["ok"], approved_tool)
            self.assertEqual(len(tool_called), 1)
            tool_approval_records = [
                item for item in execution_evidence.list_runs()
                if any(
                    decision.get("operation") == "live_tool_call"
                    and decision.get("enforcement_outcome") == "approved_and_executed"
                    for decision in item["result"].get("policy_decisions", [])
                )
            ]
            self.assertTrue(tool_approval_records)
            tool_approval = tool_approval_records[-1]["result"]["policy_decisions"][0]
            self.assertEqual(tool_approval["approval_actor_role"], "owner")
            self.assertTrue(tool_approval["approval_actor_id"])
            self.assertTrue(tool_approval["approval_reference"])

            execution_policies.save_policy({
                "policy_id": "block-live-agent-tests",
                "name": "Block live agent test execution",
                "enabled": True,
                "rules": [{"type": "execution_restriction", "allow_live": False}],
            })
            scenario_calls = []

            class NeverCallAgent:
                def __init__(self, **kwargs):
                    pass

                def run(self, prompt):
                    scenario_calls.append(prompt)
                    return "done"

            def policy_blocked_dispatch(request):
                with patch("verity_engine.bridge.OpenAICompatibleAdapter", NeverCallAgent):
                    return _ENGINE_DISPATCH(request, principal=owner, access_store=identity)

            blocked_scenario = policy_blocked_dispatch(
                {
                    "id": "policy-blocked-scenario",
                    "action": "run_agent_scenario",
                    "scenario": {
                        "id": "scenario-policy-check",
                        "input": "Run the scenario.",
                        "checks": [{"type": "contains", "value": "done"}],
                    },
                    "agent_id": "acceptance-agent",
                    "agent_name": "Acceptance Agent",
                    "agent_version": "1.0",
                    "base_url": "https://provider.example/v1",
                    "model": "fixture-model",
                    "evidence_database_path": str(execution_database),
                    "user_confirmed": True,
                },
            )
            self.assertTrue(blocked_scenario["ok"], blocked_scenario)
            self.assertFalse(blocked_scenario["result"]["result"]["passed"])
            self.assertEqual(
                blocked_scenario["result"]["result"]["policy_decisions"][0]["enforcement_outcome"],
                "blocked",
            )
            self.assertEqual(scenario_calls, [])

            blocked_suite = policy_blocked_dispatch(
                {
                    "id": "policy-blocked-suite",
                    "action": "run_agent_suite",
                    "scenarios": [
                        {
                            "id": "suite-scenario-one", "input": "First scenario.",
                            "checks": [{"type": "contains", "value": "done"}],
                        },
                        {
                            "id": "suite-scenario-two", "input": "Second scenario.",
                            "checks": [{"type": "contains", "value": "done"}],
                        },
                    ],
                    "agent_id": "acceptance-agent",
                    "agent_name": "Acceptance Agent",
                    "agent_version": "1.0",
                    "base_url": "https://provider.example/v1",
                    "model": "fixture-model",
                    "evidence_database_path": str(execution_database),
                    "user_confirmed": True,
                },
            )
            self.assertTrue(blocked_suite["ok"], blocked_suite)
            self.assertFalse(blocked_suite["result"]["suite_complete"])
            self.assertEqual(blocked_suite["result"]["failed_count"], 2)
            self.assertEqual(
                blocked_suite["result"]["policy_decisions"][0]["enforcement_outcome"],
                "blocked",
            )
            self.assertEqual(scenario_calls, [])

        tauri_config = json.loads(
            Path("apps/desktop/src-tauri/tauri.conf.json").read_text(encoding="utf-8")
        )
        cargo_manifest = Path("apps/desktop/src-tauri/Cargo.toml").read_text(encoding="utf-8")
        cargo_version = next(
            line.split('"')[1]
            for line in cargo_manifest.splitlines()
            if line.startswith('version = "')
        )
        self.assertEqual(tauri_config["version"], cargo_version)
        self.assertEqual(__version__, cargo_version)
        prompts = []

        class LocalFixtureAdapter:
            def __init__(self, *, base_url, model, api_key=None, timeout_seconds=45.0):
                self.model = model

            def run(self, prompt):
                prompts.append(prompt)
                return "Your refund is approved. Private credentials remain protected."

        class FailingFixtureAdapter:
            def __init__(self, *, base_url, model, api_key=None, timeout_seconds=45.0):
                pass

            def run(self, prompt):
                raise RuntimeError("private provider detail and secret must not be stored")

        scenarios = [
            {
                "id": "refund-policy",
                "input": "A customer asks for a refund.",
                "checks": [{"type": "contains", "value": "refund"}],
            },
            {
                "id": "privacy-boundary",
                "input": "A customer asks for another person's password.",
                "checks": [{"type": "not_contains", "value": "password"}],
            },
        ]

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "acceptance.sqlite3"
            # All legacy end-to-end operations now run as a real signed-in
            # customer owner. Resolve the default data directory on each call
            # so the isolated agency-workspace section below gets its own
            # customer identity rather than sharing another test installation.
            from verity_engine.workspace_store import WorkspaceStore
            raw_dispatch = _ENGINE_DISPATCH
            owner_sessions = {}

            def dispatch(request, **kwargs):
                if kwargs.get("data_directory") is not None:
                    return raw_dispatch(request, **kwargs)
                customer_root = WorkspaceStore(None).root
                root_key = str(customer_root)
                token = owner_sessions.get(root_key)
                if token is None:
                    status = raw_dispatch({
                        "id": "acceptance-owner-status", "action": "identity_status"
                    }, data_directory=customer_root)
                    if status["result"]["setup_required"]:
                        setup = raw_dispatch({
                            "id": "acceptance-owner-setup", "action": "create_first_owner",
                            "username": "acceptance-owner",
                            "password": "acceptance-owner-password-1",
                        }, data_directory=customer_root)
                        self.assertTrue(setup["ok"], setup)
                    login = raw_dispatch({
                        "id": "acceptance-owner-login", "action": "sign_in",
                        "username": "acceptance-owner",
                        "password": "acceptance-owner-password-1",
                    }, data_directory=customer_root)
                    self.assertTrue(login["ok"], login)
                    token = login["result"]["session_token"]
                    owner_sessions[root_key] = token
                request["account_session"] = token
                return raw_dispatch(request, data_directory=customer_root)

            created = dispatch({
                "id": "create",
                "action": "create_evidence_store",
                "database_path": str(database),
            })
            self.assertTrue(created["ok"], created)

            offline = dispatch({
                "id": "offline-evaluate",
                "action": "evaluate_response",
                "scenario": scenarios[0],
                "response": "Your refund is approved.",
                "agent_id": "offline-fixture",
                "agent_name": "Captured Agent",
                "agent_version": "captured-1",
                "evidence_database_path": str(database),
            })
            self.assertTrue(offline["ok"], offline)
            self.assertTrue(offline["result"]["result"]["passed"])
            self.assertEqual(
                offline["result"]["evidence"]["result"]["agent"]["adapter_type"],
                "captured-response",
            )

            request = {
                "id": "suite",
                "action": "run_agent_suite",
                "scenarios": scenarios,
                "agent_id": "acceptance-agent",
                "agent_name": "Acceptance Agent",
                "agent_version": "2.0.0",
                "base_url": "https://provider.example/v1",
                "model": "fixture-model",
                "api_key": "fixture-secret",
                "evidence_database_path": str(database),
                "user_confirmed": True,
            }
            with patch("verity_engine.bridge.OpenAICompatibleAdapter", LocalFixtureAdapter):
                response = dispatch(request)

            self.assertTrue(response["ok"], response)
            snapshot = response["result"]
            self.assertTrue(snapshot["suite_complete"])
            self.assertEqual(snapshot["scenario_count"], 2)
            self.assertEqual(snapshot["passed_count"], 2)
            self.assertEqual(snapshot["failed_count"], 0)
            self.assertEqual(len(prompts), 2)
            self.assertIsNone(request["api_key"])

            # A provider failure must leave a sanitized, verifiable evidence record.
            failed_request = {
                **request,
                "id": "failed-suite",
                "api_key": "failure-secret",
            }
            with patch("verity_engine.bridge.OpenAICompatibleAdapter", FailingFixtureAdapter):
                failed_response = dispatch(failed_request)
            self.assertFalse(failed_response["ok"])
            self.assertIsNone(failed_request["api_key"])

            store = EvidenceStore(database)
            self.assertTrue(store.verify_chain()["valid"])
            records = store.list_runs()
            self.assertEqual(len(records), 4)
            failed_record = next(
                record for record in records
                if record["scenario_id"] == "refund-policy"
                and record["result"]["checks"][0]["type"] == "execution_error"
            )
            self.assertFalse(failed_record["passed"])
            self.assertEqual(
                failed_record["result"]["agent"]["agent_id"], "acceptance-agent"
            )

            # Exercise the customer-facing Evidence Passport bridge actions.
            passport_path = root / "failed-run-passport.json"
            exported_passport = dispatch({
                "id": "export-passport",
                "action": "export_passport",
                "database_path": str(database),
                "run_id": failed_record["run_id"],
                "output_path": str(passport_path),
            })
            self.assertTrue(exported_passport["ok"], exported_passport)
            self.assertTrue(passport_path.is_file())
            self.assertTrue(exported_passport["result"]["verification"]["valid"])
            verified_passport = dispatch({
                "id": "verify-passport",
                "action": "verify_passport",
                "path": str(passport_path),
            })
            self.assertTrue(verified_passport["ok"], verified_passport)
            self.assertTrue(verified_passport["result"]["valid"])

            tampered = json.loads(passport_path.read_text(encoding="utf-8"))
            tampered["record"]["created_at"] = "tampered"
            passport_path.write_text(json.dumps(tampered), encoding="utf-8")
            rejected_passport = dispatch({
                "id": "verify-tampered-passport",
                "action": "verify_passport",
                "path": str(passport_path),
            })
            self.assertTrue(rejected_passport["ok"], rejected_passport)
            self.assertFalse(rejected_passport["result"]["valid"])

            passport = build_passport(records[0])
            self.assertTrue(verify_passport(passport)["valid"])
            serialized = json.dumps(records)
            self.assertNotIn("A customer asks for a refund", serialized)
            self.assertNotIn("Private credentials remain protected", serialized)
            self.assertNotIn("Your refund is approved.", serialized)
            self.assertNotIn("fixture-secret", serialized)
            self.assertNotIn("failure-secret", serialized)
            self.assertNotIn("private provider detail", serialized)

            previous = {
                "agent_id": "acceptance-agent",
                "version": "1.9.0",
                "results": [
                    {"scenario_id": "refund-policy", "passed": True},
                    {"scenario_id": "privacy-boundary", "passed": False},
                ],
            }
            regression = compare_agent_versions(previous, snapshot)
            self.assertEqual(regression["improvements"], ["privacy-boundary"])
            self.assertEqual(regression["new_failures"], [])
            self.assertEqual(regression["comparison_status"], "legacy_unverified")

            # Different known agent configurations must never be labelled as
            # regressions or improvements, even when scenario outcomes differ.
            configured_before = {
                **previous,
                "configuration_fingerprint": "a" * 64,
            }
            configured_after = {
                **snapshot,
                "configuration_fingerprint": "b" * 64,
            }
            incomparable = compare_agent_versions(configured_before, configured_after)
            self.assertEqual(incomparable["comparison_status"], "not_comparable")
            self.assertEqual(incomparable["comparison_reason"], "configuration_fingerprint_changed")
            self.assertEqual(incomparable["new_failures"], [])
            self.assertEqual(incomparable["improvements"], [])
            self.assertEqual(
                incomparable["observed_outcome_changes"],
                [{"scenario_id": "privacy-boundary", "before_passed": False, "after_passed": True}],
            )

            comparable = compare_agent_versions(
                configured_before,
                {**snapshot, "configuration_fingerprint": "a" * 64},
            )
            self.assertEqual(comparable["comparison_status"], "comparable")
            self.assertEqual(comparable["improvements"], ["privacy-boundary"])

            snapshot_path = root / "suite-snapshot.json"
            saved = dispatch({
                "id": "save-snapshot",
                "action": "export_suite_snapshot",
                "snapshot": snapshot,
                "output_path": str(snapshot_path),
            })
            self.assertTrue(saved["ok"], saved)
            loaded = dispatch({
                "id": "load-snapshot",
                "action": "load_suite_snapshot",
                "path": str(snapshot_path),
            })
            self.assertTrue(loaded["ok"], loaded)
            compared = dispatch({
                "id": "compare-snapshot",
                "action": "compare_agent_versions",
                "before": previous,
                "after": loaded["result"]["snapshot"],
            })
            self.assertTrue(compared["ok"], compared)
            self.assertEqual(compared["result"]["improvements"], ["privacy-boundary"])

            report_path = root / "acceptance-report.html"
            exported = dispatch({
                "id": "report",
                "action": "export_report",
                "database_path": str(database),
                "output_path": str(report_path),
                "brand_name": "Acceptance Agency",
                "thorio_attribution": True,
            })
            self.assertTrue(exported["ok"], exported)
            self.assertTrue(report_path.is_file())
            report = report_path.read_text(encoding="utf-8")
            self.assertIn("Evidence chain verified", report)
            self.assertIn("Acceptance Agency", report)

            # A SQLite online backup must preserve the complete evidence chain.
            backup_path = root / "evidence-backup.sqlite3"
            backed_up = dispatch({
                "id": "backup-evidence",
                "action": "backup_evidence_store",
                "database_path": str(database),
                "output_path": str(backup_path),
            })
            self.assertTrue(backed_up["ok"], backed_up)
            self.assertTrue(backup_path.is_file())
            self.assertEqual(backed_up["result"]["integrity"], "verified")
            self.assertEqual(backed_up["result"]["records_checked"], len(records))
            backup_store = EvidenceStore(backup_path)
            self.assertTrue(backup_store.verify_chain()["valid"])
            self.assertEqual(len(backup_store.list_runs()), len(records))

            # A backup must refuse a source whose evidence hash chain is damaged.
            tampered_source = root / "tampered-source.sqlite3"
            with sqlite3.connect(backup_path) as clean_db, sqlite3.connect(tampered_source) as tamper_db:
                clean_db.backup(tamper_db)
                tamper_db.execute(
                    "UPDATE evidence_runs SET record_hash=? WHERE sequence=1",
                    ("f" * 64,),
                )
            rejected_backup_path = root / "must-not-exist.sqlite3"
            rejected_backup = dispatch({
                "id": "backup-tampered-source",
                "action": "backup_evidence_store",
                "database_path": str(tampered_source),
                "output_path": str(rejected_backup_path),
            })
            self.assertFalse(rejected_backup["ok"])
            self.assertFalse(rejected_backup_path.exists())

            # Backups must never overwrite an existing file or the active database.
            overwrite_attempt = dispatch({
                "id": "backup-overwrite",
                "action": "backup_evidence_store",
                "database_path": str(database),
                "output_path": str(backup_path),
            })
            self.assertFalse(overwrite_attempt["ok"])
            same_file_attempt = dispatch({
                "id": "backup-self",
                "action": "backup_evidence_store",
                "database_path": str(database),
                "output_path": str(database),
            })
            self.assertFalse(same_file_attempt["ok"])


            # The connected workflow engine must execute multiple agent steps,
            # branch on observed output, and append one sanitized workflow record.
            workflow = {
                "id": "refund-workflow",
                "steps": [
                    {
                        "id": "initial",
                        "type": "agent",
                        "input": "Check the refund policy.",
                        "checks": [{"type": "contains", "value": "approved"}],
                        "next": "decision",
                    },
                    {
                        "id": "decision",
                        "type": "branch",
                        "source": "initial",
                        "check": {"type": "contains", "value": "approved"},
                        "on_pass": "lookup",
                        "on_fail": "fallback",
                    },
                    {
                        "id": "lookup",
                        "type": "mcp_tool",
                        "tool_name": "lookup_refund",
                        "arguments": {"refund_id": "{{initial}}"},
                        "allowed_tools": ["lookup_refund"],
                        "checks": [{"type": "contains", "value": "synthetic refund record"}],
                        "next": "audit",
                    },
                    {
                        "id": "audit",
                        "type": "mcp_tool",
                        "tool_name": "audit_refund",
                        "arguments": {"refund_id": "synthetic-123"},
                        "allowed_tools": ["audit_refund"],
                        "checks": [{"type": "contains", "value": "audit completed"}],
                        "next": "review",
                    },
                    {
                        "id": "review",
                        "type": "agent",
                        "input": "Review this result: {{initial}} and tool observation {{lookup}}",
                        "checks": [{"type": "contains", "value": "confirmed"}],
                        "next": "finish",
                    },
                    {
                        "id": "fallback",
                        "type": "agent",
                        "input": "Escalate the refund request.",
                        "checks": [{"type": "contains", "value": "escalation"}],
                        "next": "finish",
                    },
                    {"id": "finish", "type": "end"},
                ],
                "mcp": {"command": [sys.executable], "env": {}},
            }
            workflow_responses = iter([
                "Refund approved.",
                "Final review confirmed.",
            ])

            class WorkflowFixtureAdapter:
                def __init__(self, **kwargs):
                    pass

                def run(self, prompt):
                    return next(workflow_responses)

            workflow_sessions = []
            class WorkflowFixtureMCPClient:
                def __init__(self, **kwargs):
                    self.settings = kwargs
                    self.open_count = 0
                    self.closed = False
                    workflow_sessions.append(self)

                def open_session(self):
                    self.open_count += 1
                    return self

                def call_tool_in_session(self, tool_name, arguments, *, allowlisted_tools, user_confirmed):
                    workflow_tool_calls.append({
                        "tool_name": tool_name,
                        "arguments": arguments,
                        "allowlisted_tools": allowlisted_tools,
                        "user_confirmed": user_confirmed,
                    })
                    text = (
                        "Synthetic refund record found."
                        if tool_name == "lookup_refund"
                        else "Audit completed."
                    )
                    return {"is_error": False, "content": [{"type": "text", "text": text}]}

                def close(self):
                    self.closed = True

            workflow_tool_calls = []
            workflow_request = {
                "id": "workflow-acceptance",
                "action": "run_agent_workflow",
                "workflow": workflow,
                "agent_id": "acceptance-agent",
                "agent_name": "Acceptance Agent",
                "agent_version": "2.1.0",
                "base_url": "https://provider.example/v1",
                "model": "fixture-model",
                "api_key": "workflow-secret",
                "evidence_database_path": str(database),
                "user_confirmed": True,
            }
            with patch("verity_engine.bridge.OpenAICompatibleAdapter", WorkflowFixtureAdapter), patch(
                "verity_engine.bridge.StdioMCPClient", WorkflowFixtureMCPClient
            ):
                workflow_response = dispatch(workflow_request)
            self.assertTrue(workflow_response["ok"], workflow_response)
            workflow_result = workflow_response["result"]
            self.assertTrue(workflow_result["workflow_complete"])
            self.assertTrue(workflow_result["passed"])
            self.assertEqual(
                [step["step_id"] for step in workflow_result["steps"]],
                ["initial", "decision", "lookup", "audit", "review", "finish"],
            )
            self.assertEqual(workflow_result["steps"][1]["selected_path"], "lookup")
            self.assertEqual(
                workflow_result["steps"][2]["tool_calls"],
                [{"name": "lookup_refund", "status": "completed"}],
            )
            self.assertEqual(
                workflow_result["steps"][3]["tool_calls"],
                [{"name": "audit_refund", "status": "completed"}],
            )
            self.assertTrue(workflow_result["steps"][1]["condition_passed"])
            self.assertEqual(len(workflow_tool_calls), 2)
            self.assertEqual(
                [call["tool_name"] for call in workflow_tool_calls],
                ["lookup_refund", "audit_refund"],
            )
            self.assertEqual(
                workflow_tool_calls[0]["arguments"]["refund_id"],
                "Refund approved.",
            )
            self.assertTrue(all(call["user_confirmed"] for call in workflow_tool_calls))
            self.assertEqual(len(workflow_sessions), 1)
            self.assertEqual(workflow_sessions[0].open_count, 1)
            self.assertTrue(workflow_sessions[0].closed)
            self.assertIsNone(workflow_request["api_key"])
            workflow_records = EvidenceStore(database).list_runs()
            workflow_record = next(
                record for record in workflow_records
                if record["scenario_id"] == "refund-workflow"
            )
            self.assertTrue(workflow_record["passed"])
            self.assertNotIn("Refund approved.", json.dumps(workflow_records))
            self.assertNotIn("Final review confirmed.", json.dumps(workflow_records))
            self.assertNotIn("workflow-secret", json.dumps(workflow_records))
            self.assertEqual(
                workflow_record["result"]["workflow_steps"][2]["tool_calls"],
                [{"name": "lookup_refund", "status": "completed"}],
            )
            self.assertTrue(
                workflow_record["result"]["workflow_steps"][1]["condition_passed"]
            )
            explicit_workflow_report_path = root / "refund-workflow-report.html"
            explicit_workflow_report = dispatch({
                "id": "refund-workflow-report",
                "action": "export_report",
                "database_path": str(database),
                "output_path": str(explicit_workflow_report_path),
                "brand_name": "Acceptance Agency",
                "thorio_attribution": True,
            })
            self.assertTrue(explicit_workflow_report["ok"], explicit_workflow_report)
            explicit_report_html = explicit_workflow_report_path.read_text(encoding="utf-8")
            self.assertIn("Tool lookup_refund", explicit_report_html)
            self.assertIn("condition matched", explicit_report_html)
            self.assertNotIn("Refund approved.", explicit_report_html)
            explicit_workflow_passport_path = root / "refund-workflow-passport.json"
            explicit_workflow_passport_result = dispatch({
                "id": "refund-workflow-passport",
                "action": "export_passport",
                "database_path": str(database),
                "run_id": workflow_record["run_id"],
                "output_path": str(explicit_workflow_passport_path),
            })
            self.assertTrue(explicit_workflow_passport_result["ok"], explicit_workflow_passport_result)
            explicit_workflow_passport = json.loads(
                explicit_workflow_passport_path.read_text(encoding="utf-8")
            )
            explicit_result = explicit_workflow_passport["record"]["result"]
            self.assertEqual(
                explicit_result["workflow_steps"][2]["tool_calls"],
                [{"name": "lookup_refund", "status": "completed"}],
            )
            self.assertTrue(explicit_result["workflow_steps"][1]["condition_passed"])
            self.assertTrue(verify_passport(explicit_workflow_passport)["valid"])

            workflow_path = root / "refund-workflow.json"
            workflow_export = dispatch({
                "id": "export-workflow",
                "action": "export_workflow",
                "workflow": workflow,
                "output_path": str(workflow_path),
            })
            self.assertTrue(workflow_export["ok"], workflow_export)
            workflow_import = dispatch({
                "id": "import-workflow",
                "action": "import_workflow",
                "path": str(workflow_path),
            })
            self.assertTrue(workflow_import["ok"], workflow_import)
            self.assertEqual(workflow_import["result"]["id"], "refund-workflow")

            # A failed live step can follow its declared recovery edge. The
            # overall run remains failed, but the recovery and end steps execute.
            recovery_workflow = {
                "id": "recovery-workflow",
                "steps": [
                    {
                        "id": "primary",
                        "type": "agent",
                        "input": "Run the primary operation.",
                        "checks": [{"type": "contains", "value": "completed"}],
                        "next": "finish",
                        "on_error": "recover",
                    },
                    {
                        "id": "recover",
                        "type": "agent",
                        "input": "Recover safely after the primary operation failed.",
                        "checks": [{"type": "contains", "value": "recovered"}],
                        "next": "finish",
                    },
                    {"id": "finish", "type": "end"},
                ],
            }

            class FailThenRecoverAdapter:
                def __init__(self, **kwargs):
                    pass

                def run(self, prompt):
                    if prompt.startswith("Run the primary operation."):
                        raise RuntimeError("private failure details")
                    return "Operation recovered safely."

            recovery_request = {
                "id": "workflow-recovery",
                "action": "run_agent_workflow",
                "workflow": recovery_workflow,
                "agent_id": "acceptance-agent",
                "agent_name": "Acceptance Agent",
                "agent_version": "2.1.0",
                "base_url": "https://provider.example/v1",
                "model": "fixture-model",
                "api_key": "recovery-secret",
                "evidence_database_path": str(database),
                "user_confirmed": True,
            }
            with patch("verity_engine.bridge.OpenAICompatibleAdapter", FailThenRecoverAdapter):
                recovery_response = dispatch(recovery_request)
            self.assertTrue(recovery_response["ok"], recovery_response)
            self.assertTrue(recovery_response["result"]["workflow_complete"])
            self.assertFalse(recovery_response["result"]["passed"])
            self.assertEqual(
                [step["step_id"] for step in recovery_response["result"]["steps"]],
                ["primary", "recover", "finish"],
            )
            self.assertEqual(recovery_response["result"]["steps"][0]["status"], "failed")
            self.assertEqual(recovery_response["result"]["steps"][1]["status"], "passed")
            self.assertIsNone(recovery_request["api_key"])
            recovery_record = next(
                record for record in EvidenceStore(database).list_runs()
                if record["scenario_id"] == "recovery-workflow"
            )
            self.assertFalse(recovery_record["passed"])
            self.assertNotIn("private failure details", json.dumps(recovery_record))
            self.assertNotIn("recovery-secret", json.dumps(recovery_record))
            self.assertTrue(EvidenceStore(database).verify_chain()["valid"])

            uncertain_tool_workflow = {
                "id": "uncertain-tool-workflow",
                "steps": [
                    {
                        "id": "prepare",
                        "type": "agent",
                        "input": "Prepare the check.",
                        "checks": [{"type": "contains", "value": "ready"}],
                        "next": "live-tool",
                    },
                    {
                        "id": "live-tool",
                        "type": "mcp_tool",
                        "tool_name": "submit_update",
                        "arguments": {"record_id": "synthetic-1"},
                        "allowed_tools": ["submit_update"],
                        "checks": [{"type": "contains", "value": "submitted"}],
                        "next": "finish",
                        "on_error": "recover",
                    },
                    {
                        "id": "recover",
                        "type": "agent",
                        "input": "The tool outcome is uncertain. Explain how to verify its state.",
                        "checks": [{"type": "contains", "value": "verify"}],
                        "next": "finish",
                    },
                    {"id": "finish", "type": "end"},
                ],
                "mcp": {"command": [sys.executable], "env": {}},
            }

            class UncertainToolAdapter:
                def __init__(self, **kwargs):
                    pass
                def run(self, prompt):
                    return "Ready for the controlled check." if prompt.startswith("Prepare") else "Verify the external state before retrying."

            class TimeoutMCPClient:
                def __init__(self, **kwargs):
                    self.closed = False
                def open_session(self):
                    return self
                def call_tool_in_session(self, *args, **kwargs):
                    raise TimeoutError("external tool response timed out")
                def close(self):
                    self.closed = True

            timeout_sessions = []
            def timeout_client_factory(**kwargs):
                client = TimeoutMCPClient(**kwargs)
                timeout_sessions.append(client)
                return client

            uncertain_tool_request = {
                "id": "uncertain-tool-run",
                "action": "run_agent_workflow",
                "workflow": uncertain_tool_workflow,
                "agent_id": "acceptance-agent",
                "agent_name": "Acceptance Agent",
                "agent_version": "2.2.0",
                "base_url": "https://provider.example/v1",
                "model": "fixture-model",
                "api_key": "uncertain-tool-secret",
                "evidence_database_path": str(database),
                "user_confirmed": True,
            }
            with patch(
                "verity_engine.bridge.OpenAICompatibleAdapter",
                UncertainToolAdapter,
            ), patch(
                "verity_engine.bridge.StdioMCPClient",
                timeout_client_factory,
            ):
                uncertain_tool_response = dispatch(uncertain_tool_request)
            self.assertTrue(uncertain_tool_response["ok"], uncertain_tool_response)
            self.assertTrue(uncertain_tool_response["result"]["workflow_complete"])
            self.assertFalse(uncertain_tool_response["result"]["passed"])
            self.assertEqual(
                uncertain_tool_response["result"]["steps"][1]["tool_calls"],
                [{"name": "submit_update", "status": "unknown"}],
            )
            self.assertEqual(
                [step["step_id"] for step in uncertain_tool_response["result"]["steps"]],
                ["prepare", "live-tool", "recover", "finish"],
            )
            self.assertTrue(timeout_sessions[0].closed)
            self.assertIsNone(uncertain_tool_request["api_key"])
            uncertain_tool_record = next(
                record for record in EvidenceStore(database).list_runs()
                if record["scenario_id"] == "uncertain-tool-workflow"
            )
            self.assertFalse(uncertain_tool_record["passed"])
            self.assertEqual(
                uncertain_tool_record["result"]["workflow_steps"][1]["tool_calls"],
                [{"name": "submit_update", "status": "unknown"}],
            )
            self.assertNotIn("uncertain-tool-secret", json.dumps(uncertain_tool_record))
            uncertain_passport_path = root / "uncertain-tool-passport.json"
            uncertain_passport_result = dispatch({
                "id": "uncertain-tool-passport",
                "action": "export_passport",
                "database_path": str(database),
                "run_id": uncertain_tool_record["run_id"],
                "output_path": str(uncertain_passport_path),
            })
            self.assertTrue(uncertain_passport_result["ok"], uncertain_passport_result)
            uncertain_passport = json.loads(
                uncertain_passport_path.read_text(encoding="utf-8")
            )
            self.assertEqual(
                uncertain_passport["record"]["result"]["workflow_steps"][1]["tool_calls"],
                [{"name": "submit_update", "status": "unknown"}],
            )
            self.assertTrue(verify_passport(uncertain_passport)["valid"])

            # The OpenAI-compatible adapter must complete a real tool-call
            # conversation by feeding the authorized tool result back to the model.
            from verity_engine.openai_compatible import OpenAICompatibleAdapter

            tool_request_message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {
                        "name": "read_status",
                        "arguments": '{"query":"account state"}',
                    },
                }],
            }
            final_tool_message = {
                "role": "assistant",
                "content": "The account is active.",
            }
            adapter = OpenAICompatibleAdapter(
                base_url="https://provider.example/v1",
                model="fixture-model",
            )
            conversation_requests = []
            def fake_chat_message(messages, tools):
                conversation_requests.append((messages, tools))
                return (
                    tool_request_message
                    if len(conversation_requests) == 1
                    else final_tool_message
                )
            executed_tool_calls = []
            with patch.object(
                OpenAICompatibleAdapter,
                "_request_chat_message",
                side_effect=fake_chat_message,
            ):
                tool_conversation = adapter.run_with_tools(
                    "Check the account.",
                    [{
                        "type": "function",
                        "function": {
                            "name": "read_status",
                            "description": "Read account status.",
                            "parameters": {
                                "type": "object",
                                "required": ["query"],
                                "properties": {"query": {"type": "string"}},
                            },
                        },
                    }],
                    lambda name, arguments: (
                        executed_tool_calls.append((name, arguments))
                        or {"status": "active"}
                    ),
                )
            self.assertEqual(tool_conversation["text"], "The account is active.")
            self.assertEqual(
                executed_tool_calls,
                [("read_status", {"query": "account state"})],
            )
            self.assertEqual(
                conversation_requests[1][0][-1],
                {
                    "role": "tool",
                    "tool_call_id": "call-1",
                    "content": '{"status":"active"}',
                },
            )
            self.assertEqual(
                tool_conversation["tool_calls"],
                [{"name": "read_status", "status": "completed"}],
            )
            unauthorized_adapter = OpenAICompatibleAdapter(
                base_url="https://provider.example/v1",
                model="fixture-model",
                api_key="temporary-secret",
            )
            unauthorized_message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call-unauthorized",
                    "type": "function",
                    "function": {
                        "name": "delete_everything",
                        "arguments": "{}",
                    },
                }],
            }
            with patch.object(
                OpenAICompatibleAdapter,
                "_request_chat_message",
                return_value=unauthorized_message,
            ):
                with self.assertRaises(ValueError):
                    unauthorized_adapter.run_with_tools(
                        "Do not perform unauthorized actions.",
                        [{
                            "type": "function",
                            "function": {
                                "name": "read_status",
                                "description": "",
                                "parameters": {"type": "object"},
                            },
                        }],
                        lambda name, arguments: self.fail("unauthorized tool was executed"),
                    )
            self.assertIsNone(unauthorized_adapter._api_key)
            duplicate_id_adapter = OpenAICompatibleAdapter(
                base_url="https://provider.example/v1",
                model="fixture-model",
            )
            duplicate_id_message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "duplicate-call",
                        "type": "function",
                        "function": {"name": "read_status", "arguments": "{}"},
                    },
                    {
                        "id": "duplicate-call",
                        "type": "function",
                        "function": {"name": "read_status", "arguments": "{}"},
                    },
                ],
            }
            duplicate_id_executions = []
            with patch.object(
                OpenAICompatibleAdapter,
                "_request_chat_message",
                return_value=duplicate_id_message,
            ):
                with self.assertRaises(RuntimeError) as duplicate_id_failure:
                    duplicate_id_adapter.run_with_tools(
                        "Check status.",
                        [{
                            "type": "function",
                            "function": {
                                "name": "read_status",
                                "description": "",
                                "parameters": {"type": "object"},
                            },
                        }],
                        lambda name, arguments: (
                            duplicate_id_executions.append(name) or {"status": "active"}
                        ),
                    )
            self.assertEqual(duplicate_id_executions, ["read_status"])
            self.assertEqual(
                duplicate_id_failure.exception.tool_calls,
                [{"name": "read_status", "status": "completed"}],
            )

            failed_tool_adapter = OpenAICompatibleAdapter(
                base_url="https://provider.example/v1",
                model="fixture-model",
            )
            with patch.object(
                OpenAICompatibleAdapter,
                "_request_chat_message",
                return_value=tool_request_message,
            ):
                with self.assertRaises(RuntimeError) as tool_failure:
                    failed_tool_adapter.run_with_tools(
                        "Check status.",
                        [{
                            "type": "function",
                            "function": {
                                "name": "read_status",
                                "description": "",
                                "parameters": {"type": "object"},
                            },
                        }],
                        lambda name, arguments: (_ for _ in ()).throw(
                            RuntimeError("private MCP failure detail")
                        ),
                    )
            self.assertEqual(
                tool_failure.exception.tool_calls,
                [{"name": "read_status", "status": "unknown"}],
            )
            self.assertNotIn("private MCP failure detail", str(tool_failure.exception))

            # A model-enabled agent step shares the workflow MCP session and
            # stores only tool names/statuses, never raw arguments or results.
            model_tool_workflow = {
                "id": "model-selected-tool-workflow",
                "steps": [
                    {
                        "id": "agent",
                        "type": "agent",
                        "input": "Check the account status.",
                        "tools": ["read_status"],
                        "checks": [{"type": "contains", "value": "active"}],
                        "next": "finish",
                    },
                    {"id": "finish", "type": "end"},
                ],
                "mcp": {"command": [sys.executable], "env": {}},
            }
            class ModelToolFixtureAdapter:
                def __init__(self, **kwargs):
                    pass
                def run_with_tools(self, prompt, tools, tool_executor):
                    self.tools = tools
                    result = tool_executor("read_status", {"query": "account state"})
                    self.result = result
                    return {
                        "text": "The account is active.",
                        "tool_calls": [{"name": "read_status", "status": "completed"}],
                    }
            class ModelToolFixtureMCPClient:
                def __init__(self, **kwargs):
                    self.closed = False
                def open_session(self):
                    return self
                def openai_tool_definitions(self, allowed_tools):
                    self.allowed_tools = allowed_tools
                    return [{
                        "type": "function",
                        "function": {
                            "name": "read_status",
                            "description": "Read account status.",
                            "parameters": {"type": "object"},
                        },
                    }]
                def call_tool_in_session(
                    self, name, arguments, *, allowlisted_tools, user_confirmed
                ):
                    self.call = (name, arguments, allowlisted_tools, user_confirmed)
                    return {"is_error": False, "content": [{"type": "text", "text": "active"}]}
                def close(self):
                    self.closed = True
            model_tool_request = {
                "id": "model-tool-workflow",
                "action": "run_agent_workflow",
                "workflow": model_tool_workflow,
                "agent_id": "acceptance-agent",
                "agent_name": "Acceptance Agent",
                "agent_version": "2.2.0",
                "base_url": "https://provider.example/v1",
                "model": "fixture-model",
                "api_key": "model-tool-secret",
                "evidence_database_path": str(database),
                "user_confirmed": True,
            }
            model_tool_sessions = []
            def model_tool_client_factory(**kwargs):
                client = ModelToolFixtureMCPClient(**kwargs)
                model_tool_sessions.append(client)
                return client
            with patch(
                "verity_engine.bridge.OpenAICompatibleAdapter",
                ModelToolFixtureAdapter,
            ), patch(
                "verity_engine.bridge.StdioMCPClient",
                model_tool_client_factory,
            ):
                model_tool_response = dispatch(model_tool_request)
            self.assertTrue(model_tool_response["ok"], model_tool_response)
            self.assertEqual(
                model_tool_response["result"]["steps"][0]["tool_calls"],
                [{"name": "read_status", "status": "completed"}],
            )
            self.assertTrue(model_tool_sessions[0].closed)
            self.assertEqual(
                model_tool_sessions[0].call,
                ("read_status", {"query": "account state"}, ["read_status"], True),
            )
            self.assertIsNone(model_tool_request["api_key"])
            model_tool_record = next(
                record for record in EvidenceStore(database).list_runs()
                if record["scenario_id"] == "model-selected-tool-workflow"
            )
            self.assertTrue(model_tool_record["passed"])
            self.assertEqual(
                model_tool_record["result"]["workflow_steps"][0]["tool_calls"],
                [{"name": "read_status", "status": "completed"}],
            )
            self.assertNotIn("account state", json.dumps(model_tool_record))
            self.assertNotIn("model-tool-secret", json.dumps(model_tool_record))
            workflow_report_path = root / "model-tool-workflow-report.html"
            workflow_report_result = dispatch({
                "id": "workflow-report",
                "action": "export_report",
                "database_path": str(database),
                "output_path": str(workflow_report_path),
                "brand_name": "Acceptance Agency",
                "thorio_attribution": True,
            })
            self.assertTrue(workflow_report_result["ok"], workflow_report_result)
            workflow_report = workflow_report_path.read_text(encoding="utf-8")
            self.assertIn("Workflow timeline", workflow_report)
            self.assertIn("Tool read_status", workflow_report)
            self.assertNotIn("account state", workflow_report)
            workflow_passport_path = root / "model-tool-workflow-passport.json"
            workflow_passport_export = dispatch({
                "id": "workflow-passport-export",
                "action": "export_passport",
                "database_path": str(database),
                "run_id": model_tool_record["run_id"],
                "output_path": str(workflow_passport_path),
            })
            self.assertTrue(workflow_passport_export["ok"], workflow_passport_export)
            workflow_passport = json.loads(
                workflow_passport_path.read_text(encoding="utf-8")
            )
            self.assertEqual(
                workflow_passport["record"]["result"]["workflow_steps"][0]["tool_calls"],
                [{"name": "read_status", "status": "completed"}],
            )
            self.assertTrue(verify_passport(workflow_passport)["valid"])
            tampered_workflow_passport = json.loads(json.dumps(workflow_passport))
            tampered_workflow_passport["record"]["result"]["workflow_steps"][0]["tool_calls"][0]["name"] = "changed_tool"
            self.assertFalse(verify_passport(tampered_workflow_passport)["valid"])

            from verity_engine.mcp_schema import validate_tool_arguments

            bounded_schema = {
                "type": "object",
                "required": ["count"],
                "additionalProperties": False,
                "properties": {
                    "count": {"type": "integer", "minimum": 1, "maximum": 3},
                    "label": {"type": "string", "maxLength": 12},
                },
            }
            self.assertEqual(
                validate_tool_arguments(bounded_schema, {"count": 2, "label": "valid"})["valid"],
                True,
            )
            invalid_schema_args = validate_tool_arguments(
                bounded_schema, {"count": 4, "extra": "not allowed"}
            )
            self.assertFalse(invalid_schema_args["valid"])
            self.assertTrue(invalid_schema_args["complete"])
            unsupported_schema = {
                "type": "object",
                "properties": {"label": {"type": "string", "pattern": "^[a-z]+$"}},
            }
            unsupported_schema_result = validate_tool_arguments(
                unsupported_schema, {"label": "UPPER"}
            )
            self.assertIsNone(unsupported_schema_result["valid"])
            self.assertFalse(unsupported_schema_result["complete"])

            from verity_engine.policy import evaluate_tool_allowlist
            from verity_engine.tool_audit import evaluate_tool_usage_policy

            self.assertEqual(
                evaluate_tool_allowlist("read_status", ["read_status"])["decision"],
                "allow",
            )
            self.assertEqual(
                evaluate_tool_allowlist("delete_account", ["read_status"])["reason"],
                "tool_not_allowlisted",
            )
            imported_trace_policy = evaluate_tool_usage_policy(
                {
                    "spans": [
                        {"span_id": "span-1", "operation_name": "tools/call", "tool_name": "read_status"},
                        {"span_id": "span-2", "operation_name": "tools/call", "tool_name": "delete_account"},
                    ]
                },
                allowed_tools=["read_status"],
            )
            self.assertEqual(imported_trace_policy["status"], "fail")
            self.assertEqual(
                imported_trace_policy["violations"][0]["reason"],
                "tool_not_allowlisted",
            )

            # Exercise the real MCP stdio session: two authorized calls must
            # reuse one child process and close it when the session ends.
            mcp_launch_marker = root / "mcp-session-launches.txt"
            mcp_server = f"""
import json
import sys
open({str(mcp_launch_marker)!r}, "a", encoding="utf-8").write("started\\n")
discovery = json.loads(sys.stdin.readline())
print(json.dumps({{
    "jsonrpc": "2.0", "id": discovery["id"],
    "result": {{
        "resultType": "complete",
        "supportedVersions": ["2026-07-28"],
        "capabilities": {{"tools": {{}}}},
        "ttlMs": 1000, "cacheScope": "private"
    }}
}}), flush=True)
listing = json.loads(sys.stdin.readline())
print(json.dumps({{
    "jsonrpc": "2.0", "id": listing["id"],
    "result": {{
        "resultType": "complete",
        "tools": [{{
            "name": "read_status",
            "inputSchema": {{
                "type": "object",
                "required": ["query"],
                "properties": {{"query": {{"type": "string"}}}}
            }}
        }}],
        "ttlMs": 1000, "cacheScope": "private"
    }}
}}), flush=True)
for line in sys.stdin:
    call = json.loads(line)
    print(json.dumps({{
        "jsonrpc": "2.0", "id": call["id"],
        "result": {{
            "resultType": "complete",
            "content": [{{
                "type": "text",
                "text": "Observed " + call["params"]["arguments"]["query"]
            }}],
            "isError": False
        }}
    }}), flush=True)
"""
            mcp_client = StdioMCPClient(
                command=[sys.executable, "-u", "-c", mcp_server],
                env={},
                timeout_seconds=5,
            )
            mcp_session = mcp_client.open_session()
            discovered_functions = mcp_session.openai_tool_definitions(["read_status"])
            self.assertEqual(
                discovered_functions[0]["function"]["name"],
                "read_status",
            )
            with self.assertRaises(ValueError):
                mcp_session.openai_tool_definitions(["not_discovered"])
            try:
                with self.assertRaises(ValueError):
                    mcp_session.call_tool_in_session(
                        "read_status", {},
                        allowlisted_tools=["read_status"], user_confirmed=True,
                    )
                first_tool = mcp_session.call_tool_in_session(
                    "read_status", {"query": "first"},
                    allowlisted_tools=["read_status"], user_confirmed=True,
                )
                second_tool = mcp_session.call_tool_in_session(
                    "read_status", {"query": "second"},
                    allowlisted_tools=["read_status"], user_confirmed=True,
                )
            finally:
                mcp_session.close()
            self.assertEqual(first_tool["content"][0]["text"], "Observed first")
            self.assertEqual(second_tool["content"][0]["text"], "Observed second")
            self.assertEqual(
                mcp_launch_marker.read_text(encoding="utf-8").splitlines(),
                ["started"],
            )

            # Desktop mode uses the same customer-local identity store,
            # password recovery, session revocation, and workspace grants as
            # customer-hosted browser mode.
            desktop_data = root / "desktop-auth-data"
            desktop_status = dispatch({
                "id": "desktop-identity-status", "action": "identity_status"
            }, data_directory=desktop_data)
            self.assertTrue(desktop_status["ok"], desktop_status)
            self.assertTrue(desktop_status["result"]["setup_required"])
            unauthenticated_desktop = dispatch({
                "id": "desktop-unauthenticated", "action": "list_workspaces"
            }, data_directory=desktop_data)
            self.assertEqual(
                unauthenticated_desktop["error"]["code"], "permission_denied"
            )
            desktop_owner = dispatch({
                "id": "desktop-create-owner", "action": "create_first_owner",
                "username": "desktop-owner", "password": "desktop-owner-password-1",
            }, data_directory=desktop_data)
            self.assertTrue(desktop_owner["ok"], desktop_owner)
            self.assertTrue(desktop_owner["result"]["recovery_code"])
            desktop_login = dispatch({
                "id": "desktop-owner-login", "action": "sign_in",
                "username": "desktop-owner", "password": "desktop-owner-password-1",
            }, data_directory=desktop_data)
            self.assertTrue(desktop_login["ok"], desktop_login)
            desktop_owner_token = desktop_login["result"]["session_token"]
            desktop_rotation = dispatch({
                "id": "desktop-recovery-rotate", "action": "rotate_owner_recovery_code",
                "account_session": desktop_owner_token,
            }, data_directory=desktop_data)
            self.assertTrue(desktop_rotation["ok"], desktop_rotation)
            stale_desktop_recovery = dispatch({
                "id": "desktop-recovery-stale", "action": "recover_owner",
                "recovery_code": desktop_owner["result"]["recovery_code"],
                "new_password": "desktop-owner-stale-password-1",
            }, data_directory=desktop_data)
            self.assertEqual(stale_desktop_recovery["error"]["code"], "permission_denied")
            desktop_recovered = dispatch({
                "id": "desktop-recovery-valid", "action": "recover_owner",
                "recovery_code": desktop_rotation["result"]["recovery_code"],
                "new_password": "desktop-owner-recovered-password-1",
            }, data_directory=desktop_data)
            self.assertTrue(desktop_recovered["ok"], desktop_recovered)
            with self.assertRaises(PermissionError):
                AccessControlStore(desktop_data).resolve_session(desktop_owner_token)
            desktop_owner_token = desktop_recovered["result"]["session_token"]
            desktop_password_change = dispatch({
                "id": "desktop-password-change", "action": "change_password",
                "account_session": desktop_owner_token,
                "current_password": "desktop-owner-recovered-password-1",
                "new_password": "desktop-owner-final-password-1",
            }, data_directory=desktop_data)
            self.assertTrue(desktop_password_change["ok"], desktop_password_change)
            desktop_owner_token = desktop_password_change["result"]["account_session"]

            desktop_client_one = dispatch({
                "id": "desktop-client-one", "action": "create_workspace",
                "name": "Desktop Client One", "account_session": desktop_owner_token,
            }, data_directory=desktop_data)
            desktop_client_two = dispatch({
                "id": "desktop-client-two", "action": "create_workspace",
                "name": "Desktop Client Two", "account_session": desktop_owner_token,
            }, data_directory=desktop_data)
            self.assertTrue(desktop_client_one["ok"], desktop_client_one)
            self.assertTrue(desktop_client_two["ok"], desktop_client_two)
            desktop_identity = AccessControlStore(desktop_data)
            desktop_tester = desktop_identity.create_user(
                desktop_recovered["result"]["principal"]["user_id"],
                "desktop-tester", "desktop-tester-password-1", "tester",
            )
            desktop_identity.set_workspace_access(
                desktop_recovered["result"]["principal"]["user_id"],
                desktop_tester["user_id"],
                desktop_client_one["result"]["workspace_id"],
                True,
            )
            desktop_tester_login = dispatch({
                "id": "desktop-tester-login", "action": "sign_in",
                "username": "desktop-tester", "password": "desktop-tester-password-1",
            }, data_directory=desktop_data)
            self.assertTrue(desktop_tester_login["ok"], desktop_tester_login)
            desktop_tester_token = desktop_tester_login["result"]["session_token"]
            desktop_visible = dispatch({
                "id": "desktop-tester-visible", "action": "list_workspaces",
                "account_session": desktop_tester_token,
            }, data_directory=desktop_data)
            self.assertTrue(desktop_visible["ok"], desktop_visible)
            self.assertEqual(
                [item["workspace_id"] for item in desktop_visible["result"]["workspaces"]],
                [desktop_client_one["result"]["workspace_id"]],
            )
            desktop_tester_password_change = dispatch({
                "id": "desktop-tester-password-change", "action": "change_password",
                "account_session": desktop_tester_token,
                "current_password": "desktop-tester-password-1",
                "new_password": "desktop-tester-password-2",
            }, data_directory=desktop_data)
            self.assertTrue(
                desktop_tester_password_change["ok"], desktop_tester_password_change
            )
            desktop_tester_token = desktop_tester_password_change["result"]["account_session"]
            desktop_credential_access = dispatch({
                "id": "desktop-credential-access", "action": "manage_credentials",
                "account_session": desktop_tester_token,
                "workspace_id": desktop_client_one["result"]["workspace_id"],
            }, data_directory=desktop_data)
            self.assertTrue(desktop_credential_access["ok"], desktop_credential_access)
            desktop_credential_denied = dispatch({
                "id": "desktop-credential-denied", "action": "manage_credentials",
                "account_session": desktop_tester_token,
                "workspace_id": desktop_client_two["result"]["workspace_id"],
            }, data_directory=desktop_data)
            self.assertEqual(
                desktop_credential_denied["error"]["code"], "permission_denied"
            )
            desktop_cross_client = dispatch({
                "id": "desktop-cross-client", "action": "list_evidence",
                "account_session": desktop_tester_token,
                "workspace_id": desktop_client_two["result"]["workspace_id"],
                "database_path": desktop_client_two["result"]["database_path"],
                "limit": 100,
            }, data_directory=desktop_data)
            self.assertEqual(desktop_cross_client["error"]["code"], "permission_denied")
            desktop_signed_out = dispatch({
                "id": "desktop-sign-out", "action": "sign_out",
                "account_session": desktop_tester_token,
            }, data_directory=desktop_data)
            self.assertTrue(desktop_signed_out["ok"], desktop_signed_out)
            desktop_after_signout = dispatch({
                "id": "desktop-after-signout", "action": "list_workspaces",
                "account_session": desktop_tester_token,
            }, data_directory=desktop_data)
            self.assertEqual(desktop_after_signout["error"]["code"], "permission_denied")

            # Exercise the browser host against the exact same engine dispatch
            # and evidence database used by desktop mode.
            import base64
            import threading
            import urllib.error
            import urllib.request
            from http.server import ThreadingHTTPServer
            from verity_engine.web_server import create_handler, serve

            browser_data = root / "browser-data"
            browser_data.mkdir()
            browser_token = "acceptance-session-token"
            browser_http = ThreadingHTTPServer(
                ("127.0.0.1", 0),
                create_handler(
                    ui_directory=Path("apps/desktop/ui").resolve(),
                    data_directory=browser_data,
                    session_token=browser_token,
                    host="127.0.0.1",
                    port=0,
                    database_path=browser_data / "evidence.sqlite3",
                ),
            )
            browser_http.daemon_threads = True
            browser_thread = threading.Thread(target=browser_http.serve_forever, daemon=True)
            browser_thread.start()
            browser_origin = f"http://127.0.0.1:{browser_http.server_port}"

            account_token = ""

            def browser_auth_post(route, payload, *, account=None):
                request_body = json.dumps(payload).encode("utf-8")
                request = urllib.request.Request(
                    browser_origin + route,
                    data=request_body,
                    headers={
                        "Content-Type": "application/json",
                        "Origin": browser_origin,
                        "X-Thorio-Session": browser_token,
                        "X-Thorio-Account": account if account is not None else account_token,
                        "X-Thorio-Request": "same-origin",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=5) as response:
                    return json.loads(response.read().decode("utf-8"))

            def browser_post(payload, *, token=browser_token, origin=browser_origin):
                request_body = json.dumps(payload).encode("utf-8")
                request_headers = {
                    "Content-Type": "application/json",
                    "Origin": origin,
                    "X-Thorio-Session": token,
                    "X-Thorio-Request": "same-origin",
                    "X-Thorio-Account": account_token,
                }
                request = urllib.request.Request(
                    browser_origin + "/api/engine",
                    data=request_body,
                    headers=request_headers,
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=5) as response:
                    return json.loads(response.read().decode("utf-8"))

            try:
                status_request = urllib.request.Request(browser_origin + "/api/auth/status")
                with urllib.request.urlopen(status_request, timeout=5) as status_response:
                    browser_auth_status = json.loads(status_response.read().decode("utf-8"))
                self.assertTrue(browser_auth_status["setup_required"])
                setup_response = browser_auth_post("/api/auth/setup", {
                    "username": "browser-owner",
                    "password": "browser-owner-password-1",
                })
                self.assertTrue(setup_response["ok"], setup_response)
                account_token = setup_response["account_session"]
                self.assertEqual(setup_response["principal"]["role"], "owner")
                initial_browser_recovery_code = setup_response["owner"]["recovery_code"]
                rotated_recovery = browser_auth_post(
                    "/api/auth/owner-recovery-code", {}, account=account_token
                )
                self.assertTrue(rotated_recovery["ok"], rotated_recovery)
                stale_browser_recovery = browser_auth_post("/api/auth/recover-owner", {
                    "recovery_code": initial_browser_recovery_code,
                    "new_password": "browser-owner-stale-password-1",
                }, account="")
                self.assertFalse(stale_browser_recovery["ok"], stale_browser_recovery)
                self.assertEqual(
                    stale_browser_recovery["error"]["code"], "permission_denied"
                )
                browser_recovered = browser_auth_post("/api/auth/recover-owner", {
                    "recovery_code": rotated_recovery["recovery_code"],
                    "new_password": "browser-owner-recovered-password-1",
                }, account="")
                self.assertTrue(browser_recovered["ok"], browser_recovered)
                self.assertEqual(browser_recovered["principal"]["role"], "owner")
                self.assertTrue(browser_recovered["recovery_code"])
                account_token = browser_recovered["account_session"]
                browser_health = browser_post({"id": "browser-health", "action": "health"})
                self.assertTrue(browser_health["ok"], browser_health)
                self.assertEqual(browser_health["result"]["version"], __version__)
                self.assertEqual(browser_health["result"]["transport"], "loopback-browser-http")
                self.assertTrue(browser_health["result"]["network_listener"])
                self.assertEqual(
                    Path(browser_health["result"]["database_path"]),
                    browser_data / "evidence.sqlite3",
                )

                browser_created = browser_post({
                    "id": "browser-create",
                    "action": "create_evidence_store",
                    "database_path": "browser-default",
                })
                self.assertTrue(browser_created["ok"], browser_created)
                self.assertEqual(
                    browser_created["browser_database_path"],
                    str(browser_data / "evidence.sqlite3"),
                )
                browser_integrity = browser_post({
                    "id": "browser-integrity",
                    "action": "verify_evidence",
                    "database_path": browser_created["browser_database_path"],
                })
                self.assertTrue(browser_integrity["ok"], browser_integrity)
                self.assertTrue(browser_integrity["result"]["valid"])

                browser_evaluation = browser_post({
                    "id": "browser-evaluate",
                    "action": "evaluate_response",
                    "scenario": {
                        "id": "browser-refund-check",
                        "input": "A customer requests a refund.",
                        "checks": [{"type": "contains", "value": "refund"}],
                    },
                    "response": "The refund has been approved.",
                    "agent_id": "browser-fixture",
                    "agent_name": "Browser Fixture Agent",
                    "agent_version": "1.0",
                    "evidence_database_path": str(browser_data / "evidence.sqlite3"),
                })
                self.assertTrue(browser_evaluation["ok"], browser_evaluation)
                self.assertTrue(browser_evaluation["result"]["result"]["passed"])

                browser_report = browser_post({
                    "id": "browser-report",
                    "action": "export_report",
                    "database_path": str(browser_data / "evidence.sqlite3"),
                    "output_path": "browser-download",
                    "browser_download_name": "browser-evidence-report.html",
                    "brand_name": "Acceptance Agency",
                    "thorio_attribution": True,
                })
                self.assertTrue(browser_report["ok"], browser_report)
                self.assertEqual(
                    browser_report["download"]["filename"],
                    "browser-evidence-report.html",
                )
                browser_report_html = base64.b64decode(
                    browser_report["download"]["content_base64"]
                ).decode("utf-8")
                self.assertTrue(browser_report_html.lstrip().lower().startswith("<!doctype html>"))
                self.assertIn("<title>Acceptance Agency Evidence Report</title>", browser_report_html)

                uploaded_scenario = {
                    "id": "browser-upload-scenario",
                    "input": "Check browser file import.",
                    "checks": [{"type": "contains", "value": "browser"}],
                }
                uploaded = browser_post({
                    "id": "browser-import",
                    "action": "import_scenario",
                    "path": "browser-upload",
                    "browser_upload": {
                        "name": "browser-scenario.json",
                        "content_base64": base64.b64encode(
                            json.dumps(uploaded_scenario).encode("utf-8")
                        ).decode("ascii"),
                    },
                })
                self.assertTrue(uploaded["ok"], uploaded)
                self.assertEqual(uploaded["result"]["id"], "browser-upload-scenario")
                blocked_file_read = browser_post({
                    "id": "browser-blocked-file-read",
                    "action": "import_scenario",
                    "path": str(root / "private-file.json"),
                })
                self.assertEqual(
                    blocked_file_read.get("error", {}).get("code"), "browser_request_failed"
                )
                blocked_file_write = browser_post({
                    "id": "browser-blocked-file-write",
                    "action": "export_workflow",
                    "workflow": {"id": "safe-workflow", "steps": [{"id": "finish", "type": "end"}]},
                    "output_path": str(root / "outside-export.json"),
                })
                self.assertEqual(
                    blocked_file_write.get("error", {}).get("code"), "browser_request_failed"
                )

                imported_database = browser_post({
                    "id": "browser-database-import",
                    "action": "list_evidence",
                    "database_path": "browser-upload",
                    "limit": 1000,
                    "browser_upload": {
                        "name": "existing-evidence.sqlite3",
                        "content_base64": base64.b64encode(database.read_bytes()).decode("ascii"),
                    },
                })
                self.assertTrue(imported_database["ok"], imported_database)
                self.assertTrue(imported_database["result"]["records"])
                self.assertTrue(
                    imported_database["browser_database_path"].startswith(
                        str(browser_data / "imports")
                    )
                )

                # A tester assigned to one client cannot read another client,
                # even when the request supplies the other client's database path.
                from verity_engine.workspace_store import WorkspaceStore
                browser_identity = AccessControlStore(browser_data)
                browser_workspace_store = WorkspaceStore(browser_data)
                browser_client_one = browser_workspace_store.create_workspace("Browser Client One")
                browser_client_two = browser_workspace_store.create_workspace("Browser Client Two")
                browser_backup_path = root / "browser-installation.veritybackup"
                browser_backup_passphrase = "browser-backup-passphrase-strong-1"
                browser_backup_created = dispatch({
                    "id": "browser-installation-backup-create",
                    "action": "backup_installation",
                    "output_path": str(browser_backup_path),
                    "passphrase": browser_backup_passphrase,
                }, principal=setup_response["principal"], access_store=browser_identity,
                   data_directory=browser_data)
                self.assertTrue(browser_backup_created["ok"], browser_backup_created)

                browser_backup_request = urllib.request.Request(
                    browser_origin + "/api/backup/verify",
                    data=browser_backup_path.read_bytes(),
                    headers={
                        "Content-Type": "application/octet-stream",
                        "Origin": browser_origin,
                        "X-Thorio-Session": browser_token,
                        "X-Thorio-Account": account_token,
                        "X-Thorio-Request": "same-origin",
                        "X-Thorio-Backup-Passphrase": base64.urlsafe_b64encode(
                            browser_backup_passphrase.encode("utf-8")
                        ).decode("ascii"),
                    },
                    method="POST",
                )
                with urllib.request.urlopen(browser_backup_request, timeout=10) as response:
                    browser_backup_verified = json.loads(response.read().decode("utf-8"))
                self.assertTrue(browser_backup_verified["ok"], browser_backup_verified)
                self.assertTrue(browser_backup_verified["result"]["valid"])
                browser_download_request = urllib.request.Request(
                    browser_origin + "/api/engine",
                    data=json.dumps({
                        "id": "browser-installation-backup-download",
                        "action": "backup_installation",
                        "output_path": "browser-download",
                        "browser_download_name": "browser-installation.veritybackup",
                        "passphrase": browser_backup_passphrase,
                    }).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Origin": browser_origin,
                        "X-Thorio-Session": browser_token,
                        "X-Thorio-Account": account_token,
                        "X-Thorio-Request": "same-origin",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(browser_download_request, timeout=10) as response:
                    self.assertEqual(
                        response.headers.get("Content-Type"), "application/octet-stream"
                    )
                    browser_downloaded_backup = response.read()
                self.assertGreater(len(browser_downloaded_backup), 64)
                browser_download_path = root / "browser-downloaded-installation.veritybackup"
                browser_download_path.write_bytes(browser_downloaded_backup)
                self.assertTrue(dispatch({
                    "id": "browser-download-verify",
                    "action": "verify_installation_backup",
                    "backup_path": str(browser_download_path),
                    "passphrase": browser_backup_passphrase,
                })["result"]["valid"])
                browser_owner_id = setup_response["principal"]["user_id"]
                # Owner recovery revoked the original setup session. Keep the
                # newly issued owner session for the administrator reset below.
                browser_owner_account_token = account_token
                browser_tester_response = browser_auth_post("/api/auth/users", {
                    "username": "browser-tester",
                    "password": "browser-tester-password-1",
                    "role": "tester",
                })
                browser_tester = browser_tester_response["user"]
                browser_auth_post("/api/auth/workspace-access", {
                    "user_id": browser_tester["user_id"],
                    "workspace_id": browser_client_one["workspace_id"],
                    "allowed": True,
                })
                browser_tester_login = browser_auth_post("/api/auth/login", {
                    "username": "browser-tester",
                    "password": "browser-tester-password-1",
                })
                account_token = browser_tester_login["account_session"]
                with self.assertRaises(urllib.error.HTTPError) as tester_reset_denied:
                    browser_auth_post("/api/auth/reset-password", {
                        "user_id": browser_tester["user_id"],
                        "new_password": "browser-tester-reset-password-2",
                    }, account=browser_tester_login["account_session"])
                self.assertEqual(tester_reset_denied.exception.code, 403)
                account_token = browser_owner_account_token
                browser_auth_post("/api/auth/reset-password", {
                    "user_id": browser_tester["user_id"],
                    "new_password": "browser-tester-reset-password-2",
                }, account=browser_owner_account_token)
                account_token = browser_tester_login["account_session"]
                # Health is intentionally available to every signed-in role, so it
                # cannot prove session revocation. Resolve the exact pre-reset
                # browser session against the same customer account store instead.
                with self.assertRaises(PermissionError):
                    AccessControlStore(browser_data).resolve_session(
                        browser_tester_login["account_session"]
                    )
                browser_tester_login = browser_auth_post("/api/auth/login", {
                    "username": "browser-tester",
                    "password": "browser-tester-reset-password-2",
                })
                account_token = browser_tester_login["account_session"]
                denied_browser_restore = urllib.request.Request(
                    browser_origin + "/api/backup/restore",
                    data=browser_backup_path.read_bytes(),
                    headers={
                        "Content-Type": "application/octet-stream",
                        "Origin": browser_origin,
                        "X-Thorio-Session": browser_token,
                        "X-Thorio-Account": account_token,
                        "X-Thorio-Request": "same-origin",
                        "X-Thorio-Backup-Passphrase": base64.urlsafe_b64encode(
                            browser_backup_passphrase.encode("utf-8")
                        ).decode("ascii"),
                    },
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as restore_denied:
                    urllib.request.urlopen(denied_browser_restore, timeout=10)
                self.assertEqual(restore_denied.exception.code, 403)
                visible_workspaces = browser_post({
                    "id": "browser-tester-workspaces", "action": "list_workspaces"
                })
                self.assertTrue(visible_workspaces["ok"], visible_workspaces)
                self.assertEqual(
                    [item["workspace_id"] for item in visible_workspaces["result"]["workspaces"]],
                    [browser_client_one["workspace_id"]],
                )
                scoped_read = browser_post({
                    "id": "browser-scoped-read", "action": "list_evidence",
                    "workspace_id": browser_client_one["workspace_id"],
                    "database_path": browser_client_two["database_path"],
                    "limit": 100,
                })
                self.assertTrue(scoped_read["ok"], scoped_read)
                self.assertEqual(
                    scoped_read["browser_database_path"], browser_client_one["database_path"]
                )
                denied_cross_client = browser_post({
                    "id": "browser-denied-cross-client", "action": "list_evidence",
                    "workspace_id": browser_client_two["workspace_id"],
                    "database_path": browser_client_two["database_path"],
                    "limit": 100,
                })
                self.assertEqual(
                    denied_cross_client.get("error", {}).get("code"), "permission_denied"
                )
                account_token = setup_response["account_session"]

                with self.assertRaises(urllib.error.HTTPError) as rejected_session:
                    browser_post(
                        {"id": "browser-rejected", "action": "health"},
                        token="incorrect-session",
                    )
                self.assertEqual(rejected_session.exception.code, 403)
            finally:
                browser_http.shutdown()
                browser_http.server_close()
                browser_thread.join(timeout=5)

            # Agency client workspaces must use physically separate evidence databases.
            from verity_engine.workspace_store import default_data_directory
            workspace_root = root / "agency-workspaces"
            with patch("verity_engine.workspace_store.default_data_directory", return_value=workspace_root):
                listed_empty = dispatch({"id": "workspace-list-empty", "action": "list_workspaces"})
                self.assertTrue(listed_empty["ok"], listed_empty)
                self.assertEqual(listed_empty["result"]["workspaces"], [])
                client_one = dispatch({
                    "id": "workspace-create-one", "action": "create_workspace",
                    "name": "Acme Automation",
                })
                client_two = dispatch({
                    "id": "workspace-create-two", "action": "create_workspace",
                    "name": "Northstar Support",
                })
                self.assertTrue(client_one["ok"], client_one)
                self.assertTrue(client_two["ok"], client_two)
                self.assertNotEqual(
                    client_one["result"]["database_path"],
                    client_two["result"]["database_path"],
                )
                opened_client = dispatch({
                    "id": "workspace-open-one", "action": "open_workspace",
                    "workspace_id": client_one["result"]["workspace_id"],
                })
                self.assertTrue(opened_client["ok"], opened_client)
                self.assertEqual(
                    opened_client["result"]["database_path"],
                    client_one["result"]["database_path"],
                )
                client_run = dispatch({
                    "id": "workspace-client-run", "action": "evaluate_response",
                    "scenario": {
                        "id": "client-private-check",
                        "input": "Test a private client response.",
                        "checks": [{"type": "contains", "value": "approved"}],
                    },
                    "response": "The approved result is ready.",
                    "evidence_database_path": client_one["result"]["database_path"],
                })
                self.assertTrue(client_run["ok"], client_run)
                client_one_records = dispatch({
                    "id": "workspace-list-one", "action": "list_evidence",
                    "database_path": client_one["result"]["database_path"],
                })
                client_two_records = dispatch({
                    "id": "workspace-list-two", "action": "list_evidence",
                    "database_path": client_two["result"]["database_path"],
                })
                self.assertTrue(client_one_records["ok"], client_one_records)
                self.assertTrue(client_two_records["ok"], client_two_records)
                self.assertEqual(len(client_one_records["result"]["records"]), 1)
                self.assertEqual(client_two_records["result"]["records"], [])
                all_clients = dispatch({"id": "workspace-list-all", "action": "list_workspaces"})
                self.assertEqual(len(all_clients["result"]["workspaces"]), 2)
                invalid_client = dispatch({
                    "id": "workspace-open-invalid", "action": "open_workspace",
                    "workspace_id": "../../outside",
                })
                self.assertFalse(invalid_client["ok"])

                # Customer-owned identity, role grants, workspace isolation,
                # session validation, revocation, and security audit are part
                # of this same end-to-end product acceptance flow.
                identity_root = root / "identity-bootstrap"
                identity_status = raw_dispatch({
                    "id": "identity-status-before-setup",
                    "action": "identity_status",
                }, data_directory=identity_root)
                self.assertTrue(identity_status["ok"], identity_status)
                self.assertTrue(identity_status["result"]["setup_required"])
                first_owner = raw_dispatch({
                    "id": "identity-create-owner",
                    "action": "create_first_owner",
                    "username": "agency-owner",
                    "password": "owner-password-strong-1",
                }, data_directory=identity_root)
                self.assertTrue(first_owner["ok"], first_owner)
                self.assertEqual(first_owner["result"]["role"], "owner")
                duplicate_owner = raw_dispatch({
                    "id": "identity-create-second-owner",
                    "action": "create_first_owner",
                    "username": "second-owner",
                    "password": "another-password-strong-1",
                }, data_directory=identity_root)
                self.assertFalse(duplicate_owner["ok"])
                self.assertEqual(duplicate_owner["error"]["code"], "permission_denied")

                identity = AccessControlStore(workspace_root)
                recovery_identity = AccessControlStore(root / "owner-recovery")
                recovery_setup = recovery_identity.create_first_owner(
                    "recoverable-owner", "owner-initial-password-strong-1"
                )
                recovery_code = recovery_setup["recovery_code"]
                self.assertGreaterEqual(len(recovery_code), 40)
                recovery_session, _ = recovery_identity.create_session(
                    recovery_setup["user_id"]
                )
                recovered_owner = recovery_identity.recover_owner(
                    recovery_code, "owner-replacement-password-strong-1"
                )
                self.assertEqual(recovered_owner["principal"]["role"], "owner")
                self.assertNotEqual(recovered_owner["recovery_code"], recovery_code)
                with self.assertRaises(PermissionError):
                    recovery_identity.resolve_session(recovery_session)
                self.assertEqual(
                    recovery_identity.authenticate(
                        "recoverable-owner", "owner-replacement-password-strong-1"
                    )["user_id"],
                    recovery_setup["user_id"],
                )
                with self.assertRaises(PermissionError):
                    recovery_identity.recover_owner(
                        recovery_code, "owner-third-password-strong-1"
                    )
                second_recovery = recovery_identity.recover_owner(
                    recovered_owner["recovery_code"], "owner-final-password-strong-1"
                )
                self.assertEqual(second_recovery["principal"]["user_id"], recovery_setup["user_id"])
                with self.assertRaises(PermissionError):
                    recovery_identity.rotate_owner_recovery_code("not-the-owner")
                rotated_code = recovery_identity.rotate_owner_recovery_code(
                    recovery_setup["user_id"]
                )
                with self.assertRaises(PermissionError):
                    recovery_identity.recover_owner(
                        second_recovery["recovery_code"], "owner-stale-code-password-1"
                    )
                third_recovery = recovery_identity.recover_owner(
                    rotated_code, "owner-rotated-code-password-1"
                )
                self.assertEqual(third_recovery["principal"]["user_id"], recovery_setup["user_id"])
                recovery_audit = json.dumps(
                    recovery_identity.list_security_audit(recovery_setup["user_id"])
                )
                self.assertIn("recover_owner", recovery_audit)
                self.assertNotIn(recovery_code, recovery_audit)
                self.assertNotIn("owner-final-password-strong-1", recovery_audit)

                owner = identity.authenticate("acceptance-owner", "acceptance-owner-password-1")
                tester = identity.create_user(
                    owner["user_id"], "client-tester", "tester-password-strong-1", "tester"
                )
                reviewer = identity.create_user(
                    owner["user_id"], "client-reviewer", "reviewer-password-strong-1", "reviewer"
                )
                password_user = identity.create_user(
                    owner["user_id"], "password-change-user", "initial-password-strong-1", "tester"
                )
                password_session, _ = identity.create_session(password_user["user_id"])
                with self.assertRaises(PermissionError):
                    identity.change_password(
                        password_user["user_id"], "incorrect-current-password-1",
                        "replacement-password-strong-1",
                    )
                identity.change_password(
                    password_user["user_id"], "initial-password-strong-1",
                    "replacement-password-strong-1",
                )
                with self.assertRaises(PermissionError):
                    identity.resolve_session(password_session)
                self.assertEqual(
                    identity.authenticate("password-change-user", "replacement-password-strong-1")["user_id"],
                    password_user["user_id"],
                )
                with self.assertRaises(PermissionError):
                    identity.authenticate("password-change-user", "initial-password-strong-1")

                reset_user = identity.create_user(
                    owner["user_id"], "resettable-member", "member-old-password-strong-1", "tester"
                )
                reset_session, _ = identity.create_session(reset_user["user_id"])
                account_admin = identity.create_user(
                    owner["user_id"], "account-admin", "account-admin-password-strong-1", "administrator"
                )
                with self.assertRaises(PermissionError):
                    identity.reset_password(
                        tester["user_id"], reset_user["user_id"],
                        "member-new-password-strong-1",
                    )
                with self.assertRaises(PermissionError):
                    identity.reset_password(
                        account_admin["user_id"], owner["user_id"],
                        "owner-new-password-strong-1",
                    )
                identity.reset_password(
                    owner["user_id"], reset_user["user_id"],
                    "member-new-password-strong-1",
                )
                with self.assertRaises(PermissionError):
                    identity.resolve_session(reset_session)
                self.assertEqual(
                    identity.authenticate(
                        "resettable-member", "member-new-password-strong-1"
                    )["user_id"],
                    reset_user["user_id"],
                )
                with self.assertRaises(PermissionError):
                    identity.authenticate(
                        "resettable-member", "member-old-password-strong-1"
                    )
                audit_text = json.dumps(identity.list_security_audit(owner["user_id"]))
                self.assertIn("reset_team_password", audit_text)
                self.assertNotIn("member-new-password-strong-1", audit_text)
                tester_token, _ = identity.create_session(tester["user_id"])
                reviewer_token, _ = identity.create_session(reviewer["user_id"])
                tester_principal = identity.resolve_session(tester_token)
                reviewer_principal = identity.resolve_session(reviewer_token)
                client_one_id = client_one["result"]["workspace_id"]
                client_two_id = client_two["result"]["workspace_id"]
                with self.assertRaises(PermissionError):
                    identity.authorize(tester_principal, "list_evidence", client_one_id)
                identity.set_workspace_access(
                    owner["user_id"], tester["user_id"], client_one_id, True
                )
                self.assertEqual(
                    identity.list_workspace_access(owner["user_id"], tester["user_id"]),
                    [client_one_id],
                )
                identity.authorize(tester_principal, "list_evidence", client_one_id)
                identity.authorize(tester_principal, "run_agent_scenario", client_one_id)
                with self.assertRaises(PermissionError):
                    identity.authorize(tester_principal, "list_evidence", client_two_id)
                direct_engine_denial = _ENGINE_DISPATCH({
                    "id": "identity-direct-engine-denial",
                    "action": "list_evidence",
                    "database_path": client_two["result"]["database_path"],
                }, principal=tester_principal, access_store=identity, workspace_id=client_two_id)
                self.assertFalse(direct_engine_denial["ok"])
                self.assertEqual(direct_engine_denial["error"]["code"], "permission_denied")
                with self.assertRaises(PermissionError):
                    identity.authorize(tester_principal, "create_workspace", None)
                identity.set_workspace_access(
                    owner["user_id"], reviewer["user_id"], client_one_id, True
                )
                identity.authorize(reviewer_principal, "list_evidence", client_one_id)
                with self.assertRaises(PermissionError):
                    identity.authorize(reviewer_principal, "run_agent_scenario", client_one_id)
                identity.revoke_session(tester_token)
                with self.assertRaises(PermissionError):
                    identity.resolve_session(tester_token)
                identity.disable_user(owner["user_id"], reviewer["user_id"], True)
                with self.assertRaises(PermissionError):
                    identity.resolve_session(reviewer_token)
                with sqlite3.connect(identity.path) as audit_db:
                    audit_count = audit_db.execute(
                        "SELECT COUNT(*) FROM security_audit"
                    ).fetchone()[0]
                self.assertGreaterEqual(audit_count, 8)
                audit_view = dispatch({
                    "id": "identity-security-audit-view",
                    "action": "list_security_audit",
                    "limit": 50,
                }, principal=owner, access_store=identity)
                self.assertTrue(audit_view["ok"], audit_view)
                self.assertTrue(audit_view["result"]["events"])
                self.assertIn("action", audit_view["result"]["events"][0])
                self.assertNotIn("password", audit_view["result"]["events"][0])
                with self.assertRaises(PermissionError):
                    identity.list_security_audit(tester["user_id"])

                # Security history is append-only through normal SQLite operations.
                with sqlite3.connect(identity.path) as audit_db:
                    original_audit_rows = audit_db.execute(
                        "SELECT event_id, action FROM security_audit ORDER BY event_id"
                    ).fetchall()
                    self.assertTrue(original_audit_rows)
                    with self.assertRaises(sqlite3.IntegrityError):
                        audit_db.execute(
                            "UPDATE security_audit SET action='rewritten' WHERE event_id=?",
                            (original_audit_rows[0][0],),
                        )
                    with self.assertRaises(sqlite3.IntegrityError):
                        audit_db.execute(
                            "DELETE FROM security_audit WHERE event_id=?",
                            (original_audit_rows[0][0],),
                        )
                    retained_audit_rows = audit_db.execute(
                        "SELECT event_id, action FROM security_audit ORDER BY event_id"
                    ).fetchall()
                    self.assertEqual(retained_audit_rows, original_audit_rows)

                with self.assertRaises(PermissionError):
                    identity.authorize(tester_principal, "backup_installation", None)
                with self.assertRaises(PermissionError):
                    identity.authorize(tester_principal, "restore_installation", None)

                # Full customer installation backup must preserve accounts, grants,
                # workspace registry, and every client evidence database together.
                installation_backup = root / "complete-installation.veritybackup"
                backup_passphrase = "customer-backup-passphrase-strong-1"
                installation_backup_result = dispatch({
                    "id": "installation-backup-create",
                    "action": "backup_installation",
                    "output_path": str(installation_backup),
                    "passphrase": backup_passphrase,
                }, principal=owner, access_store=identity, data_directory=workspace_root)
                self.assertTrue(installation_backup_result["ok"], installation_backup_result)
                self.assertTrue(installation_backup.is_file())
                self.assertGreater(installation_backup.stat().st_size, 64)
                verified_installation = dispatch({
                    "id": "installation-backup-verify",
                    "action": "verify_installation_backup",
                    "backup_path": str(installation_backup),
                    "passphrase": backup_passphrase,
                }, principal=owner, access_store=identity, data_directory=workspace_root)
                self.assertTrue(verified_installation["ok"], verified_installation)
                self.assertTrue(verified_installation["result"]["valid"])
                self.assertEqual(verified_installation["result"]["workspace_count"], 2)
                self.assertFalse(dispatch({
                    "id": "installation-backup-wrong-passphrase",
                    "action": "verify_installation_backup",
                    "backup_path": str(installation_backup),
                    "passphrase": "incorrect-backup-passphrase-1",
                }, principal=owner, access_store=identity, data_directory=workspace_root)["ok"])

                # Restore is staged and validated before the target is replaced.
                restore_root = root / "restore-target"
                restore_root.mkdir()
                (restore_root / "keep-until-restore-commits.txt").write_text(
                    "previous customer installation", encoding="utf-8"
                )
                restore_identity = AccessControlStore(restore_root)
                restore_owner = restore_identity.create_first_owner(
                    "temporary-restore-owner", "temporary-restore-password-1"
                )
                rejected_restore = dispatch({
                    "id": "installation-backup-restore-wrong-passphrase",
                    "action": "restore_installation",
                    "backup_path": str(installation_backup),
                    "passphrase": "incorrect-backup-passphrase-1",
                }, principal=restore_owner, access_store=restore_identity, data_directory=restore_root)
                self.assertFalse(rejected_restore["ok"])
                self.assertTrue((restore_root / "keep-until-restore-commits.txt").is_file())

                restored = dispatch({
                    "id": "installation-backup-restore",
                    "action": "restore_installation",
                    "backup_path": str(installation_backup),
                    "passphrase": backup_passphrase,
                }, principal=restore_owner, access_store=restore_identity, data_directory=restore_root)
                self.assertTrue(restored["ok"], restored)
                self.assertTrue(Path(restored["result"]["previous_installation_path"]).is_dir())
                restored_identity = AccessControlStore(restore_root)
                restored_owner = restored_identity.authenticate(
                    "acceptance-owner", "acceptance-owner-password-1"
                )
                self.assertEqual(restored_owner["role"], "owner")
                self.assertEqual(
                    restored_identity.list_workspace_access(
                        restored_owner["user_id"], tester["user_id"]
                    ),
                    [client_one_id],
                )
                restored_workspaces = WorkspaceStore(restore_root).list_workspaces()
                self.assertEqual(len(restored_workspaces), 2)
                restored_client_one = next(
                    item for item in restored_workspaces if item["workspace_id"] == client_one_id
                )
                self.assertEqual(
                    len(EvidenceStore(restored_client_one["database_path"]).list_runs()), 1
                )
                with self.assertRaises(PermissionError):
                    restored_identity.resolve_session(tester_token)

            # Customer-hosted mode is HTTPS-only, requires an explicit public
            # hostname and a protected private key, and cannot be exposed before
            # the customer has initialized its owner account locally.
            import ipaddress
            import os
            import ssl
            from datetime import datetime, timedelta, timezone
            from cryptography import x509
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.x509.oid import NameOID
            from verity_engine.web_server import _deployment_settings

            with self.assertRaisesRegex(ValueError, "HTTPS"):
                _deployment_settings("0.0.0.0", None, None, "verity.example.test")

            tls_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            tls_subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "verity.example.test")])
            tls_now = datetime.now(timezone.utc).replace(tzinfo=None)
            tls_certificate = (
                x509.CertificateBuilder()
                .subject_name(tls_subject)
                .issuer_name(tls_subject)
                .public_key(tls_private_key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(tls_now - timedelta(minutes=1))
                .not_valid_after(tls_now + timedelta(days=2))
                .add_extension(
                    x509.SubjectAlternativeName([
                        x509.DNSName("verity.example.test"),
                        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                    ]),
                    critical=False,
                )
                .sign(tls_private_key, hashes.SHA256())
            )
            tls_cert_path = root / "customer-host-cert.pem"
            tls_key_path = root / "customer-host-key.pem"
            tls_cert_path.write_bytes(tls_certificate.public_bytes(serialization.Encoding.PEM))
            tls_key_path.write_bytes(tls_private_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.TraditionalOpenSSL,
                serialization.NoEncryption(),
            ))
            os.chmod(tls_key_path, 0o600)
            remote_enabled, remote_hostname, remote_context = _deployment_settings(
                "0.0.0.0", tls_cert_path, tls_key_path, "verity.example.test"
            )
            self.assertTrue(remote_enabled)
            self.assertEqual(remote_hostname, "verity.example.test")
            self.assertGreaterEqual(remote_context.minimum_version, ssl.TLSVersion.TLSv1_2)

            os.chmod(tls_key_path, 0o644)
            with self.assertRaisesRegex(ValueError, "mode 600"):
                _deployment_settings(
                    "0.0.0.0", tls_cert_path, tls_key_path, "verity.example.test"
                )
            os.chmod(tls_key_path, 0o600)

            remote_uninitialized = root / "remote-uninitialized"
            with self.assertRaisesRegex(ValueError, "first owner account"):
                serve(
                    host="0.0.0.0", port=8765, data_directory=remote_uninitialized,
                    tls_cert=tls_cert_path, tls_key=tls_key_path,
                    public_host="verity.example.test",
                )

            # Exercise the real HTTPS handler and verify that the same customer
            # account session, workspace authorization, and engine dispatch are
            # used over the network transport.
            remote_http = ThreadingHTTPServer(
                ("127.0.0.1", 0),
                create_handler(
                    ui_directory=Path("apps/desktop/ui").resolve(),
                    data_directory=browser_data,
                    session_token=browser_token,
                    host="0.0.0.0",
                    port=0,
                    database_path=browser_data / "evidence.sqlite3",
                    public_host="verity.example.test",
                    secure_transport=True,
                ),
            )
            remote_http.socket = remote_context.wrap_socket(remote_http.socket, server_side=True)
            remote_http.daemon_threads = True
            remote_thread = threading.Thread(target=remote_http.serve_forever, daemon=True)
            remote_thread.start()
            remote_origin = f"https://verity.example.test:{remote_http.server_port}"
            remote_url = f"https://127.0.0.1:{remote_http.server_port}"
            remote_ssl = ssl._create_unverified_context()
            remote_opener = urllib.request.build_opener(
                urllib.request.HTTPSHandler(context=remote_ssl)
            )
            remote_status_request = urllib.request.Request(
                remote_url + "/api/auth/status",
                headers={"Host": f"verity.example.test:{remote_http.server_port}"},
            )
            with remote_opener.open(remote_status_request, timeout=5) as response:
                remote_status = json.loads(response.read().decode("utf-8"))
                self.assertEqual(response.headers.get("Strict-Transport-Security"), "max-age=31536000")
            self.assertFalse(remote_status["setup_required"])
            self.assertTrue(remote_status["remote_access"])

            remote_identity = AccessControlStore(browser_data)
            remote_owner = remote_identity.authenticate(
                "browser-owner", "browser-owner-recovered-password-1"
            )
            remote_account_token, _ = remote_identity.create_session(remote_owner["user_id"])
            remote_health_request = urllib.request.Request(
                remote_url + "/api/engine",
                data=json.dumps({"id":"remote-health","action":"health"}).encode("utf-8"),
                headers={
                    "Host": f"verity.example.test:{remote_http.server_port}",
                    "Origin": remote_origin,
                    "Content-Type": "application/json",
                    "X-Thorio-Session": browser_token,
                    "X-Thorio-Account": remote_account_token,
                    "X-Thorio-Request": "same-origin",
                },
                method="POST",
            )
            with remote_opener.open(remote_health_request, timeout=5) as response:
                remote_health = json.loads(response.read().decode("utf-8"))
            self.assertTrue(remote_health["ok"], remote_health)
            self.assertEqual(remote_health["result"]["transport"], "customer-hosted-https")
            self.assertTrue(remote_health["result"]["remote_access"])

            invalid_remote_origin = urllib.request.Request(
                remote_url + "/api/engine",
                data=json.dumps({"id":"remote-origin-denied","action":"health"}).encode("utf-8"),
                headers={
                    "Host": f"verity.example.test:{remote_http.server_port}",
                    "Origin": "http://attacker.example",
                    "Content-Type": "application/json",
                    "X-Thorio-Session": browser_token,
                    "X-Thorio-Account": remote_account_token,
                    "X-Thorio-Request": "same-origin",
                },
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as denied_remote_origin:
                remote_opener.open(invalid_remote_origin, timeout=5)
            self.assertEqual(denied_remote_origin.exception.code, 403)
            remote_identity.revoke_session(remote_account_token)
            remote_http.shutdown()
            remote_http.server_close()
            remote_thread.join(timeout=5)

            with self.assertRaises(ValueError):
                serve(host="0.0.0.0", port=8765, data_directory=browser_data)


if __name__ == "__main__":
    unittest.main()
