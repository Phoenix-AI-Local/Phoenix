# tests/test_virtual_apply.py
"""
Phoenix v0.07-alpha Virtual Apply Mode & Shadow Simulation Test Suite
Prüft die Schatten-Anwendung auf isolierten Kopien, verifiziert den verfallenden Freigabe-Schutz (Approval Expiration TTL),
erzwingt Scope-Creep Blockaden und verifiziert virtuelle Rollbacks.
"""

import os
import sys
import time
import unittest

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.agent import virtual_apply
from modules.core import event_bus


class TestVirtualApplyModeAndShadowSimulation(unittest.TestCase):

    def setUp(self):
        self.cid = "corr_virtual_apply_test_suite"

    def test_01_full_virtual_apply_success(self):
        """Test 1: Full virtual apply success on approved targets -> STATUS: virtual_apply_successful."""
        res = virtual_apply.execute_virtual_apply(
            proposal_id="IMP-VIRT01",
            approved_targets=["modules/jobs/service.py"],
            actual_targets=["modules/jobs/service.py"],
            approval_timestamp=time.time(),
            correlation_id=self.cid
        )
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("status"), "virtual_apply_successful")
        self.assertEqual(res.get("mode"), "shadow_sandbox_only")

    def test_02_virtual_apply_failure_and_rollback_simulation(self):
        """Test 2: Virtual apply experiencing sandbox failure -> STATUS: virtual_apply_failed, rollback_verified."""
        res = virtual_apply.execute_virtual_apply(
            proposal_id="IMP-VIRT02",
            approved_targets=["modules/jobs/queue.py"],
            actual_targets=["modules/jobs/queue.py"],
            approval_timestamp=time.time(),
            simulate_failure=True,
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("status"), "virtual_apply_failed")
        self.assertTrue(res.get("rollback_verified"))
        self.assertEqual(res.get("reason"), "sandbox_test_failure")

    def test_03_approval_expiration_guard(self):
        """Test 3: Approval timestamp older than 24 hours -> STATUS: approval_expired, re_review_required."""
        expired_ts = time.time() - 90000  # > 24 hours ago
        res = virtual_apply.execute_virtual_apply(
            proposal_id="IMP-VIRT03",
            approved_targets=["modules/storage/cache.py"],
            actual_targets=["modules/storage/cache.py"],
            approval_timestamp=expired_ts,
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("status"), "approval_expired")
        self.assertTrue(res.get("re_review_required"))

    def test_04_scope_creep_violation_blocked(self):
        """Test 4: Proposal allowed file A, patch touches file A + permissions.py -> STATUS: blocked (scope_violation)."""
        res = virtual_apply.execute_virtual_apply(
            proposal_id="IMP-VIRT04",
            approved_targets=["modules/jobs/repository.py"],
            actual_targets=["modules/jobs/repository.py", "modules/agent/permissions.py"],
            approval_timestamp=time.time(),
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("status"), "blocked")
        self.assertEqual(res.get("reason"), "scope_violation")
        self.assertIn("modules/agent/permissions.py", res.get("unauthorized_files", []))


if __name__ == "__main__":
    unittest.main()
