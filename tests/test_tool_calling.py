"""
Automated Unit, Integration & Security Test Suite for Phoenix Native Tool-Calling,
Opt-In @phoenix_tool Registry, 3-Tier Provenance Memory, and Governance Audit Logging.
"""

import json
import unittest

from modules.llm import tool_calling, tool_registry
from modules.memory import memory_system
from modules.observability import service as obs_service


class TestPhoenixToolCallingSuite(unittest.TestCase):
    def test_schemas_and_core_tools_registered(self):
        schemas = tool_calling.get_phoenix_tool_schemas()
        names = {s["function"]["name"] for s in schemas}
        self.assertGreaterEqual(len(names), 23)
        for required in (
            "check_tools_status",
            "list_directory",
            "read_file",
            "search_in_file",
            "edit_workspace_file",
            "create_workspace_file",
            "run_code_sandbox",
            "manage_backups",
            "git_status",
            "git_diff",
            "git_history_and_ops",
            "get_recent_logs",
            "search_knowledge_base",
            "get_governance_overview",
            "get_ops_status",
            "manage_memory",
            "plan_goal",
            "manage_projects",
            "manage_rules_and_insights",
            "scan_filesystem",
        ):
            self.assertIn(required, names)

    def test_security_policy_blocks_secrets_and_outside_writes(self):
        # 1. Secret file read blocked
        r_env = tool_calling.execute_phoenix_tool("read_file", {"path": ".env"})
        self.assertFalse(r_env.get("ok"))
        self.assertTrue(r_env.get("policy_blocked"))

        # 2. SSH / private key blocked
        r_key = tool_calling.execute_phoenix_tool("read_file", {"path": "id_rsa"})
        self.assertFalse(r_key.get("ok"))
        self.assertTrue(r_key.get("policy_blocked"))

        # 3. Unknown tool blocked (Default-Deny)
        r_unknown = tool_calling.execute_phoenix_tool("drop_all_tables", {})
        self.assertFalse(r_unknown.get("ok"))
        self.assertTrue(r_unknown.get("policy_blocked"))

        # 4. Writing outside workspace blocked
        r_out = tool_calling.execute_phoenix_tool(
            "create_workspace_file",
            {"path": r"C:\Windows\Temp\phoenix_escape_test.txt", "content": "nope"},
        )
        self.assertFalse(r_out.get("ok"))
        self.assertTrue(r_out.get("policy_blocked"))

        # 5. Editing .git blocked
        r_git = tool_calling.execute_phoenix_tool(
            "edit_workspace_file",
            {"path": ".git/config", "target": "a", "replacement": "b"},
        )
        self.assertFalse(r_git.get("ok"))
        self.assertTrue(r_git.get("policy_blocked"))

    def test_read_only_tools_and_metrics(self):
        cases = [
            ("check_tools_status", {}),
            ("list_directory", {"path": "modules/llm"}),
            ("search_in_file", {"path": "modules/llm", "query": "phoenix_tool"}),
            ("list_local_models", {}),
            ("get_system_stats", {}),
            ("git_status", {}),
            ("get_recent_logs", {}),
            ("search_knowledge_base", {"limit": 3}),
            ("get_governance_overview", {"limit": 5}),
            ("get_ops_status", {"section": "all"}),
            ("plan_goal", {"goal": "Tool-Suite verifizieren"}),
            ("manage_projects", {"action": "list"}),
            ("manage_rules_and_insights", {"action": "insights"}),
            ("manage_backups", {"action": "list"}),
            ("scan_filesystem", {"path": "modules/llm", "max_depth": 1}),
            ("run_code_sandbox", {"mode": "snippet", "code": "print('phoenix_ok')"}),
        ]
        for name, args in cases:
            res = tool_calling.execute_phoenix_tool(name, args)
            self.assertTrue(res.get("ok"), f"Tool {name} failed: {res}")
            self.assertIn("duration_ms", res)

        metrics = tool_registry.get_tool_metrics()
        self.assertIn("check_tools_status", metrics)
        self.assertGreaterEqual(metrics["check_tools_status"]["ok_count"], 1)

    def test_opt_in_plugin_tool_decorator_and_execution(self):
        @tool_registry.phoenix_tool(
            name="_unit_test_echo_tool",
            description="Temporäres Test-Tool für Opt-In Registry.",
            risk="low",
            parameters={
                "type": "object",
                "properties": {"msg": {"type": "string"}},
                "required": ["msg"],
            },
        )
        def _echo_tool(args: dict) -> dict:
            return {"ok": True, "echo": args.get("msg", "")}

        try:
            schemas = tool_calling.get_phoenix_tool_schemas()
            names = {s["function"]["name"] for s in schemas}
            self.assertIn("_unit_test_echo_tool", names)

            res = tool_calling.execute_phoenix_tool("_unit_test_echo_tool", {"msg": "hallo_phoenix"})
            self.assertTrue(res.get("ok"))
            self.assertEqual(res.get("echo"), "hallo_phoenix")
            self.assertIn("duration_ms", res)
        finally:
            tool_registry._PLUGIN_TOOLS.pop("_unit_test_echo_tool", None)

    def test_memory_provenance_and_supersede_lifecycle(self):
        key = "_unittest_mem_dec"
        try:
            r1 = tool_calling.execute_phoenix_tool(
                "manage_memory",
                {
                    "action": "remember",
                    "namespace": "decisions",
                    "key": key,
                    "value": "Test-Entscheidung v1",
                    "revalidate_when": "bei Testlauf",
                },
            )
            self.assertTrue(r1.get("ok"))
            self.assertIsNotNone(r1["provenance"]["git_commit"])

            r2 = tool_calling.execute_phoenix_tool(
                "manage_memory",
                {"action": "supersede", "namespace": "decisions", "key": key, "supersedes": "v2"},
            )
            self.assertTrue(r2.get("ok"))
            self.assertEqual(r2.get("status"), "superseded")

            r3 = tool_calling.execute_phoenix_tool(
                "manage_memory", {"action": "list", "namespace": "decisions"}
            )
            found = [x for x in r3.get("items", []) if x.get("key") == key]
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["freshness"], "superseded")
        finally:
            memory_system.forget("decisions", key)

    def test_governance_audit_log_receives_live_events(self):
        tool_calling.execute_phoenix_tool("list_local_models", {})
        audits = obs_service.get_capability_audits(limit=5)
        self.assertTrue(audits.get("ok"))
        entries = audits.get("audits") or []
        self.assertGreater(len(entries), 0)
        latest = entries[0]
        payload = latest.get("payload")
        if isinstance(payload, str):
            payload = json.loads(payload)
        self.assertEqual(payload.get("target_agent_role"), "phoenix_llm_agent")
        self.assertIn("ms)", str(payload.get("reason") or ""))

    def test_atomic_apply_and_test_patch_success_and_rollback(self):
        import os

        # 1. Verify auto-discovery of modules/coder/tools.py
        tool_registry.discover_module_tools(force_reload=True)
        schemas = tool_calling.get_phoenix_tool_schemas()
        names = {s["function"]["name"] for s in schemas}
        self.assertIn("apply_and_test_patch", names)

        # Create a temporary python file inside workspace
        root = tool_calling._assistant_root()
        tmp_rel = "tests/_tmp_atomic_patch_target.py"
        tmp_abs = os.path.join(root, tmp_rel)
        original_code = "def add(a, b):\n    return a + b\n"
        with open(tmp_abs, "w", encoding="utf-8") as f:
            f.write(original_code)

        try:
            # 2. Failing test MUST trigger automatic rollback
            r_fail = tool_calling.execute_phoenix_tool(
                "apply_and_test_patch",
                {
                    "path": tmp_rel,
                    "target": "return a + b",
                    "replacement": "return a - b",
                    "test_code": "from tests._tmp_atomic_patch_target import add; assert add(2, 3) == 5",
                },
            )
            self.assertFalse(r_fail.get("ok"))
            self.assertTrue(r_fail.get("rolled_back"))
            with open(tmp_abs, "r", encoding="utf-8") as f:
                self.assertEqual(f.read(), original_code)

            # 3. Passing test MUST keep the patch
            r_pass = tool_calling.execute_phoenix_tool(
                "apply_and_test_patch",
                {
                    "path": tmp_rel,
                    "target": "return a + b",
                    "replacement": "return int(a) + int(b)",
                    "test_code": "from tests._tmp_atomic_patch_target import add; assert add('2', '3') == 5",
                },
            )
            self.assertTrue(r_pass.get("ok"), f"Expected pass, got: {r_pass}")
            self.assertTrue(r_pass.get("committed"))
            self.assertFalse(r_pass.get("rolled_back"))
            with open(tmp_abs, "r", encoding="utf-8") as f:
                self.assertIn("int(a) + int(b)", f.read())
        finally:
            if os.path.exists(tmp_abs):
                os.remove(tmp_abs)


if __name__ == "__main__":
    unittest.main()
