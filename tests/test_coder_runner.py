import unittest
from modules.coder.runner import run_python_code, run_script_file
from modules.agent.deterministic_dispatcher import get_tool_context, exec_python_snippet


class TestCoderRunner(unittest.TestCase):

    def test_run_simple_python_snippet_success(self):
        res = run_python_code("print('Hello from Phoenix venv')")
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("exit_code"), 0)
        self.assertEqual(res.get("stdout"), "Hello from Phoenix venv")
        self.assertEqual(res.get("stderr"), "")
        self.assertTrue(res.get("duration_ms") > 0)

    def test_run_python_snippet_error_capture(self):
        res = run_python_code("raise ValueError('Test intentional exception')")
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("exit_code"), 1)
        self.assertIn("ValueError: Test intentional exception", res.get("stderr"))

    def test_run_python_snippet_timeout(self):
        # 1-second timeout test with 2-second sleep
        res = run_python_code("import time; time.sleep(3)", timeout_s=1)
        self.assertFalse(res.get("ok"))
        self.assertTrue(res.get("timeout"))
        self.assertIn("Timeout", res.get("stderr"))

    def test_exec_python_snippet_markdown(self):
        res = exec_python_snippet("print(sum([1, 2, 3, 4]))")
        self.assertTrue(res.get("ok"))
        self.assertIn("Python-Ausführung Erfolgreich", res.get("markdown"))
        self.assertIn("10", res.get("markdown"))

    def test_get_tool_context_executes_snippet(self):
        prompt = "Führe folgenden Python-Code aus:\n```python\nprint(40 + 2)\n```"
        ctx = get_tool_context(prompt)
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.get("tool_name"), "python_sandbox_run")
        self.assertIn("42", ctx.get("condensed_context"))


if __name__ == "__main__":
    unittest.main()
