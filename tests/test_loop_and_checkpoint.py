"""Tests for Phoenix Task Auto-Checkpointing and Loop-Breaker helpers."""
import os
import tempfile
import unittest
from unittest import mock

from modules.llm import native_engine as ne


class TestTaskCheckpoint(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.cp_file = os.path.join(self.tmpdir.name, "last_task_checkpoint.json")
        self.patcher = mock.patch.object(ne, "_TASK_CHECKPOINT_PATH", self.cp_file)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmpdir.cleanup()

    def test_save_load_and_clear_checkpoint(self):
        self.assertEqual(ne._load_recent_task_checkpoint(), "")
        ne._save_task_checkpoint(
            "Analysiere Architektur",
            ["PHOENIX_ROADMAP.md", "modules/agent/service.py"],
            ["read_file(PHOENIX_ROADMAP.md):ok", "list_directory(modules):ok"],
            reason="context_or_loop_brake",
        )
        self.assertTrue(os.path.isfile(self.cp_file))
        hint = ne._load_recent_task_checkpoint(max_age_minutes=60)
        self.assertIn("LETZTER TASK-CHECKPOINT", hint)
        self.assertIn("PHOENIX_ROADMAP.md", hint)
        self.assertIn("context_or_loop_brake", hint)

        ne._clear_task_checkpoint()
        self.assertFalse(os.path.isfile(self.cp_file))
        self.assertEqual(ne._load_recent_task_checkpoint(), "")


if __name__ == "__main__":
    unittest.main()
