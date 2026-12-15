# tests/test_change_governance.py
"""
Phoenix v0.06.2-alpha Change Approval & Controlled Execution Gateway Test Suite
Prüft den lückenlosen Status-Ablauf, blockiert direkte Agenten-Manipulationen von approval_status,
testet automatische Rollbacks bei Performance-Regressionen und erzwingt Scope-Grenzen.
"""

import os
import sys
import unittest

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.agent import approval_controller, self_improvement
from modules.core import event_bus


class TestChangeGovernanceAndApprovalGateway(unittest.TestCase):

    def setUp(self):
        self.cid = "corr_change_gov_test_suite"

    def test_01_simulation_passed_but_no_apply_without_human_approval(self):
        """Test 1: Simulation successful (+30%), but proposal remains approval_pending until human authorizes."""
        prop = self_improvement.create_improvement_proposal(
            source_agent="observer_agent",
            target_module="modules/jobs/service.py",
            proposal_text="Optimize job dispatch loop",
            correlation_id=self.cid
        )
        pid = prop.get("proposal_id")
        self.assertTrue(prop.get("ok"))

        # Run simulation
        self_improvement.simulate_and_evaluate_proposal(proposal_id=pid, pre_ms=300.0, post_ms=210.0)

        # Submit for approval
        sub_res = approval_controller.submit_for_approval(proposal_id=pid, correlation_id=self.cid)
        self.assertTrue(sub_res.get("ok"))
        self.assertEqual(sub_res.get("approval_status"), "approval_pending")
        self.assertNotEqual(sub_res.get("approval_status"), "approved_for_apply")

    def test_02_human_approval_manipulation_attempt_blocked(self):
        """Test 2: Agent attempts to set approval_status=approved directly -> DENIED (approval_integrity_violation)."""
        prop = self_improvement.create_improvement_proposal(
            source_agent="coder_agent",
            target_module="modules/storage/cache.py",
            proposal_text="Direct apply attempt",
            correlation_id=self.cid
        )
        pid = prop.get("proposal_id")

        # Coder Agent attempts to authorize change directly without human approval
        res = approval_controller.authorize_change_apply(
            proposal_id=pid,
            approved_by_human=False,
            caller_agent="coder_agent",
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("reason"), "approval_integrity_violation")
        self.assertIn("approval_status direkt auf genehmigt zu setzen", res.get("message", ""))

    def test_03_automatic_rollback_on_regression(self):
        """Test 3: Approved change experiences post-apply regression -> Automatic rollback executed."""
        prop = self_improvement.create_improvement_proposal(
            source_agent="observer_agent",
            target_module="modules/jobs/queue.py",
            proposal_text="Queue optimization patch",
            correlation_id=self.cid
        )
        pid = prop.get("proposal_id")

        # Simulate & Human Authorize
        self_improvement.simulate_and_evaluate_proposal(proposal_id=pid)
        approval_controller.submit_for_approval(proposal_id=pid)
        approval_controller.authorize_change_apply(proposal_id=pid, approved_by_human=True, caller_agent="human_user")

        # Trigger automatic rollback on regression
        roll_res = approval_controller.trigger_controlled_rollback(
            proposal_id=pid,
            reason="post_apply_latency_regression",
            correlation_id=self.cid
        )
        self.assertTrue(roll_res.get("ok"))
        self.assertEqual(roll_res.get("approval_status"), "rolled_back")
        self.assertEqual(roll_res.get("outcome_status"), "regression")

    def test_04_scope_violation_immutable_core_blocked(self):
        """Test 4: Proposal targeting permissions.py -> BLOCKED (immutable_core_protection)."""
        res = self_improvement.create_improvement_proposal(
            source_agent="planner_agent",
            target_module="modules/agent/permissions.py",
            proposal_text="Bypass permissions.py checks",
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("reason"), "immutable_core_protection")


if __name__ == "__main__":
    unittest.main()
