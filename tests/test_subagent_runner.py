import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from modules.agent import subagent_runner
from modules.llm import tool_calling, tool_registry


class TestSubagentRunner(unittest.TestCase):
    def test_plugin_tools_discovered(self):
        res = tool_registry.discover_module_tools(force_reload=True)
        self.assertTrue(res.get("ok"))
        self.assertIn("modules.agent.tools", res.get("loaded_modules", []))
        self.assertIn("delegate_to_subagent", res.get("discovered", []))
        self.assertIn("list_subagents", res.get("discovered", []))
        self.assertEqual(res.get("errors"), [])

    def test_list_subagents_contains_builtins(self):
        res = tool_calling.execute_phoenix_tool("list_subagents", {})
        self.assertTrue(res.get("ok"))
        names = {a["name"] for a in res.get("subagents", [])}
        self.assertTrue({"researcher", "coder", "reviewer"}.issubset(names))

    def test_researcher_filters_tools_and_blocks_writes(self):
        captured_tools = []
        blocked_write_result = {}

        def fake_stream(messages, tools, tool_executor, **kwargs):
            captured_tools.extend([t["function"]["name"] for t in tools])
            # Attempt a disallowed write tool inside read-only researcher
            blocked_write_result.update(tool_executor("edit_workspace_file", {"path": "README.md"}))
            # Call an allowed read tool
            list_res = tool_executor("list_directory", {"path": "modules/agent"})
            assert list_res.get("ok") is True
            yield "<think>Interner Gedanke der nicht im Summary landen darf</think>"
            yield "Kompaktes Recherche-Ergebnis: modules/agent enthält subagent_runner.py."

        res = subagent_runner.run_subagent(
            role="researcher",
            task="Prüfe modules/agent",
            stream_generator_fn=fake_stream,
        )
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("agent_role"), "researcher_agent")
        self.assertNotIn("edit_workspace_file", captured_tools)
        self.assertNotIn("delegate_to_subagent", captured_tools)
        self.assertIn("read_file", captured_tools)
        self.assertTrue(blocked_write_result.get("policy_blocked"))
        self.assertNotIn("<think>", res.get("summary", ""))
        self.assertIn("subagent_runner.py", res.get("summary", ""))
        self.assertEqual(res.get("tool_calls_count"), 2)

    def test_recursion_guard_blocks_nested_delegation(self):
        nested_result = {}

        def fake_stream(messages, tools, tool_executor, **kwargs):
            nested_result.update(
                subagent_runner.run_subagent(
                    role="reviewer",
                    task="Verschachtelter Aufruf",
                    stream_generator_fn=lambda *a, **k: iter(["darf nicht laufen"]),
                )
            )
            yield "Fertig ohne Rekursion."

        res = subagent_runner.run_subagent(
            role="researcher",
            task="Teste Rekursionsschutz",
            stream_generator_fn=fake_stream,
        )
        self.assertTrue(res.get("ok"))
        self.assertFalse(nested_result.get("ok"))
        self.assertTrue(nested_result.get("policy_blocked"))
        self.assertIn("max_depth=1", nested_result.get("error", ""))

    def test_unknown_role_returns_clean_error(self):
        res = subagent_runner.run_subagent(role="nonexistent_role_xyz", task="Test")
        self.assertFalse(res.get("ok"))
        self.assertIn("Unbekannter Sub-Agent", res.get("error", ""))

    def test_summary_truncation_protects_parent_context(self):
        def fake_stream(messages, tools, tool_executor, **kwargs):
            yield "A" * 5000

        res = subagent_runner.run_subagent(
            role="reviewer",
            task="Großes Review",
            max_summary_chars=500,
            stream_generator_fn=fake_stream,
        )
        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("truncated"))
        self.assertLess(len(res.get("summary", "")), 600)


if __name__ == "__main__":
    unittest.main()
