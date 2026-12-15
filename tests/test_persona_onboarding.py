"""Tests for Phoenix OpenClaw-style Persona & Conversational Onboarding."""
import os
import tempfile
import unittest
from unittest import mock

from modules.persona import persona_manager as pm


class TestPersonaOnboarding(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.patcher = mock.patch.object(pm, "PERSONA_DIR", self.tmpdir.name)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmpdir.cleanup()

    def test_fresh_seed_and_prompt_block(self):
        pm.ensure_persona_files(seed_bootstrap_if_fresh=True)
        state = pm.get_persona_state()
        self.assertTrue(state["ok"])
        self.assertTrue(state["onboarding_active"])
        self.assertEqual(state["identity_name"], "Phoenix")
        block = pm.get_persona_prompt_block()
        self.assertIn("IDENTITY.md", block)
        self.assertIn("SOUL.md", block)
        self.assertIn("USER.md", block)
        self.assertIn("AKTIVES ONBOARDING-RITUAL", block)

    def test_update_and_complete_onboarding_deletes_bootstrap(self):
        pm.start_onboarding()
        self.assertTrue(os.path.isfile(os.path.join(self.tmpdir.name, "BOOTSTRAP.md")))

        res = pm.update_persona_file("identity", "# IDENTITY\n- **Name:** Nova\n- **Emoji:** ✨")
        self.assertTrue(res["ok"])
        self.assertEqual(pm.get_persona_state()["identity_name"], "Nova")

        done = pm.complete_onboarding()
        self.assertTrue(done["ok"])
        self.assertTrue(done["bootstrap_removed"])
        self.assertFalse(os.path.isfile(os.path.join(self.tmpdir.name, "BOOTSTRAP.md")))
        self.assertTrue(done["archived_to"] and os.path.isfile(done["archived_to"]))
        self.assertIn(".protected_archive", done["archived_to"])
        self.assertFalse(pm.get_persona_state()["onboarding_active"])

        # Verify Phoenix path policy blocks access to .protected_archive
        from modules.llm.tool_calling import _check_path_policy
        allowed, _abs, reason = _check_path_policy(done["archived_to"])
        self.assertFalse(allowed)
        self.assertIn("Security-Policy", reason)

    def test_rejects_invalid_target(self):
        res = pm.update_persona_file("../evil", "nope")
        self.assertFalse(res["ok"])

    def test_plugin_tool_discovery(self):
        from modules.llm.tool_registry import discover_module_tools, get_plugin_tools
        discover_module_tools(force_reload=True)
        tools = get_plugin_tools()
        self.assertIn("update_persona", tools)


if __name__ == "__main__":
    unittest.main()
