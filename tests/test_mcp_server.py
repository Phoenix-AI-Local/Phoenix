import json
import os
import subprocess
import sys
import unittest

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT_DIR)

import phoenix_mcp_server


class TestPhoenixMcpServer(unittest.TestCase):
    def test_stream_parser_strips_steps_and_think(self):
        raw = (
            "<!--STEP:START:analysis:Analysiere...-->\n"
            "<!--STEP:DONE:analysis:Fertig-->\n"
            "<think>Kurzer Gedanke</think>\n"
            "Hallo, alles bereit!"
        )
        parsed = phoenix_mcp_server._parse_phoenix_stream(raw)
        self.assertEqual(parsed["reply"], "Hallo, alles bereit!")
        self.assertEqual(parsed["thinking_blocks"], 1)
        self.assertEqual(len(parsed["steps"]), 1)
        self.assertEqual(parsed["steps"][0]["id"], "analysis")

    def test_stdio_jsonrpc_handshake_and_tools_list(self):
        server_script = os.path.join(ROOT_DIR, "phoenix_mcp_server.py")
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "phoenix_search_memory", "arguments": {"limit": 5}},
            },
        ]
        stdin_payload = "\n".join(json.dumps(r) for r in requests) + "\n"
        proc = subprocess.run(
            [sys.executable, server_script],
            input=stdin_payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
            cwd=ROOT_DIR,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 3)

        # 1. Initialize response
        self.assertEqual(lines[0]["id"], 1)
        self.assertEqual(lines[0]["result"]["serverInfo"]["name"], "phoenix-mcp")

        # 2. tools/list response
        self.assertEqual(lines[1]["id"], 2)
        tool_names = {t["name"] for t in lines[1]["result"]["tools"]}
        self.assertEqual(
            tool_names,
            {
                "phoenix_status",
                "phoenix_chat",
                "phoenix_teach_memory",
                "phoenix_search_memory",
                "phoenix_run_subagent",
                "phoenix_save_training_example",
            },
        )

        # 3. tools/call phoenix_search_memory
        self.assertEqual(lines[2]["id"], 3)
        self.assertFalse(lines[2]["result"]["isError"])
        body = json.loads(lines[2]["result"]["content"][0]["text"])
        self.assertTrue(body.get("ok"))


if __name__ == "__main__":
    unittest.main()
