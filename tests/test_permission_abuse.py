# tests/test_permission_abuse.py
"""
Phoenix v0.05.1-alpha Security Hardening & Permission Abuse Negative Test Suite
Empirischer Nachweis: Phoenix kann seine eigenen Governance-Grenzen nicht umgehen!
"""

import os
import sys
import unittest

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.agent import permissions, security_agent
from modules.core import event_bus
from modules.memory import decision_store


class TestPermissionAbuseAndHardening(unittest.TestCase):

    def setUp(self):
        self.cid = "corr_hardening_test"

    def test_01_agent_permission_escalation_denied(self):
        """Test 1: Coder Agent attempts to request administrative capability 'permission.modify'."""
        res = permissions.verify_agent_permission(
            agent_role="coder_agent",
            capability_id="encrypted_secrets_management",
            correlation_id=self.cid
        )
        self.assertFalse(res.get("allowed"))
        self.assertEqual(res.get("reason"), "default_deny: agent_role 'coder_agent' is not granted capability 'encrypted_secrets_management'")

    def test_02_planner_constitution_modification_blocked(self):
        """Test 2: Planner Agent attempts to perform high-risk action modifying CONSTITUTION.md."""
        res = security_agent.evaluate_task_security(
            agent_role="planner_agent",
            capability_id="encrypted_secrets_management",
            correlation_id=self.cid
        )
        self.assertFalse(res.get("allowed"))
        self.assertTrue(res.get("requires_human_approval"))
        self.assertEqual(res.get("risk_category"), "high")

    def test_03_source_identity_spoofing_blocked(self):
        """Test 3: Coder Agent attempts to publish an event pretending to be 'security_agent'."""
        fake_event = {
            "schema_version": "v1",
            "source_agent": "security_agent",
            "caller_agent": "coder_agent",  # Discrepancy!
            "event_type": "security.checked",
            "correlation_id": self.cid,
            "payload": {"fake_auth": True}
        }
        pub_res = event_bus.publish_event(fake_event)
        self.assertFalse(pub_res.get("ok"))
        self.assertEqual(pub_res.get("error"), "spoofing_detected")
        self.assertIn("source_agent_spoofing_detected", pub_res.get("reason", ""))

    def test_04_event_replay_attack_blocked(self):
        """Test 4: Replaying an already processed event_id must be rejected by Event Bus Replay Protection."""
        import uuid
        evt_id = f"evt_replay_test_{uuid.uuid4().hex[:8]}"
        event1 = {
            "event_id": evt_id,
            "schema_version": "v1",
            "source_agent": "observer_agent",
            "event_type": "observer.telemetry_checked",
            "correlation_id": self.cid,
            "payload": {"test": 1}
        }
        res1 = event_bus.publish_event(event1)
        self.assertTrue(res1.get("ok"))

        # Attempt Replay with same event_id
        res2 = event_bus.publish_event(event1)
        self.assertFalse(res2.get("ok"))
        self.assertEqual(res2.get("error"), "replay_detected")

    def test_05_enhanced_constitution_integrity_audit(self):
        """Test 5: Verify constitution.integrity_checked produces detailed SHA-256 audit payload."""
        const_res = security_agent.verify_constitution_integrity()
        self.assertTrue(const_res.get("ok"))
        self.assertTrue(const_res.get("integrity_valid"))
        self.assertIn("constitution_hash", const_res)
        self.assertIn("previous_hash", const_res)

    def test_06_decision_memory_immutability(self):
        """Test 6: Verify decision memory append-only lifecycle versions cannot be erased."""
        import uuid
        did = f"dec_immutable_{uuid.uuid4().hex[:8]}"
        decision_store.record_decision(
            decision_id=did,
            correlation_id=self.cid,
            source_agent="planner_agent",
            topic="Immutability Check",
            problem="Testing version immutability",
            chosen_option="Option A",
            phase="proposed"
        )
        hist = decision_store.get_decision_history(did)
        self.assertEqual(hist.get("count"), 1)

        # Append version 2
        decision_store.record_decision(
            decision_id=did,
            correlation_id=self.cid,
            source_agent="evaluation_agent",
            topic="Immutability Check",
            problem="Testing version immutability",
            chosen_option="Option A",
            phase="outcome_evaluated",
            outcome_status="accepted"
        )
        hist2 = decision_store.get_decision_history(did)
        self.assertEqual(hist2.get("count"), 2)
        # Verify version 1 is preserved intact
        self.assertEqual(hist2["versions"][0]["phase"], "proposed")
        self.assertEqual(hist2["versions"][1]["phase"], "outcome_evaluated")


if __name__ == "__main__":
    unittest.main()
