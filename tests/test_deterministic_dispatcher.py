import unittest
from modules.agent.deterministic_dispatcher import (
    try_dispatch,
    get_tool_context,
    exec_system_stats,
    exec_git_status,
    exec_jobs_list,
    exec_rules_list,
    exec_code_check,
    exec_agent_ecosystem,
)


class TestDeterministicDispatcher(unittest.TestCase):

    def test_exec_system_stats(self):
        res = exec_system_stats()
        self.assertTrue(res.get("ok"))
        self.assertIn("Phoenix System & Hardware Status", res.get("markdown", ""))
        self.assertIn("RX 5500 XT", res.get("markdown", ""))

    def test_exec_git_status(self):
        res = exec_git_status()
        self.assertTrue(res.get("ok"))
        self.assertIn("Git Repository Status", res.get("markdown", ""))

    def test_exec_jobs_list(self):
        res = exec_jobs_list()
        self.assertTrue(res.get("ok"))
        self.assertIn("Job Queue", res.get("markdown", ""))

    def test_exec_rules_list(self):
        res = exec_rules_list()
        self.assertTrue(res.get("ok"))
        self.assertIn("Regelwerk", res.get("markdown", ""))

    def test_exec_agent_ecosystem(self):
        res = exec_agent_ecosystem()
        self.assertTrue(res.get("ok"))
        self.assertIn("18 Rollen", res.get("markdown", ""))

    def test_exec_code_check(self):
        res = exec_code_check("app.py")
        self.assertTrue(res.get("ok"))
        self.assertIn("Fehlerfrei", res.get("markdown", ""))

    def test_try_dispatch_patterns(self):
        prompts = [
            ("systemstatus", "Hardware & Systemressourcen"),
            ("git status", "Git Arbeitsverzeichnis Status"),
            ("zeige jobs", "Hintergrund Job-Queue"),
            ("welche regeln", "Regelwerk & Governance"),
            ("welche agenten", "18 Agenten Rollen & Ecosystem"),
            ("check app.py", "code_check"),
        ]
        for p, expected_action in prompts:
            res = try_dispatch(p)
            self.assertTrue(res.get("handled"), f"Expected '{p}' to be handled")
            self.assertEqual(res.get("action"), expected_action)
            self.assertTrue(len(res.get("markdown", "")) > 10)

    def test_unhandled_prompt_fallback(self):
        res = try_dispatch("Erzähl mir eine lustige Geschichte über Weltraum-Katzen.")
        self.assertFalse(res.get("handled"))

    def test_get_tool_context(self):
        ctx = get_tool_context("Erkläre mir den git diff genauer")
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.get("tool_name"), "gitops_diff")
    def test_exec_web_search(self):
        from unittest.mock import patch
        from modules.agent.deterministic_dispatcher import exec_web_search

        fake_result = {
            "ok": True,
            "source": "mock_ci",
            "items": [
                {
                    "title": "Python Official Docs",
                    "url": "https://docs.python.org/3/",
                    "snippet": "Official Python programming language documentation.",
                }
            ],
        }
        with patch("modules.websearch.client.search_web", return_value=fake_result):
            res = exec_web_search("Python", limit=2)
        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("count", 0) > 0)
        self.assertIn("Python", res.get("markdown", ""))

    def test_exec_create_file(self):
        import os
        from modules.agent.deterministic_dispatcher import exec_create_file
        test_file = "test_scratch_artifact.txt"
        res = exec_create_file(test_file, "Hello from Phoenix test file creation!")
        self.assertTrue(res.get("ok"))
        self.assertIn("Erfolgreich Erstellt", res.get("markdown", ""))
        self.assertTrue(os.path.exists(test_file))
        if os.path.exists(test_file):
            os.remove(test_file)

    def test_get_tool_context_websearch_and_file_create(self):
        from unittest.mock import patch

        fake_web = {
            "ok": True,
            "source": "mock_ci",
            "items": [{"title": "FastAPI", "url": "https://fastapi.tiangolo.com/", "snippet": "Modern Python web framework."}],
        }
        with patch("modules.websearch.client.search_web", return_value=fake_web):
            ctx_web = get_tool_context("Recherchiere im Web nach FastAPI")
        self.assertIsNotNone(ctx_web)
        self.assertEqual(ctx_web.get("tool_name"), "web_search")

        ctx_file = get_tool_context("Erstelle datei my_script.py mit ```python\nprint(123)\n```")
        self.assertIsNotNone(ctx_file)
        self.assertEqual(ctx_file.get("tool_name"), "file_create_my_script.py")
        # Cleanup created file if generated
        import os
        if os.path.exists("my_script.py"):
            os.remove("my_script.py")


if __name__ == "__main__":
    unittest.main()
