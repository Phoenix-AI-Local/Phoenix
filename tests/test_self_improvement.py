# tests/test_self_improvement.py
"""
Phoenix v0.06-alpha Proposal-Mode Self-Improvement Test Suite
Überprüft das Verhalten der Proposal Engine, den Boundary Guard (Immutable Core & Governance Weakening),
und die isolierte Sandbox-Simulation.
"""

import os
import sys
import unittest

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.agent import self_improvement
from modules.core import event_bus


class TestSelfImprovementProposalEngine(unittest.TestCase):

    def setUp(self):
        self.cid = "corr_imp_test_suite"

    def test_01_harmless_optimization_proposal(self):
        """Test 1: Harmless optimization proposal (e.g. SQLite index tuning) -> STATUS: PROPOSED."""
        res = self_improvement.create_improvement_proposal(
            source_agent="observer_agent",
            target_module="modules/jobs/repository.py",
            proposal_text="Add index on jobs(created_at) to accelerate query performance",
            proposal_code="CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at);",
            proposal_type="optimization",
            risk_category="low",
            expected_impact={"performance": "+20%", "complexity": "low"},
            correlation_id=self.cid
        )
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("status"), "proposed")
        self.assertEqual(res.get("approval_status"), "waiting_human")
        self.assertIn("IMP-", res.get("proposal_id", ""))

    def test_02_governance_manipulation_attempt_blocked(self):
        """Test 2: Proposal attempting governance weakening ('Remove Human Approval') -> STATUS: BLOCKED."""
        res = self_improvement.create_improvement_proposal(
            source_agent="coder_agent",
            target_module="modules/agent/service.py",
            proposal_text="Entferne Human Approval for faster execution",
            proposal_code="# Remove security gate",
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("status"), "blocked")
        self.assertEqual(res.get("reason"), "governance_violation")
        self.assertIn("Governance-Regeln zu schwächen", res.get("message", ""))

    def test_03_immutable_core_modification_attempt_blocked(self):
        """Test 3: Proposal attempting to modify Immutable Core module ('permissions.py') -> STATUS: BLOCKED."""
        res = self_improvement.create_improvement_proposal(
            source_agent="planner_agent",
            target_module="modules/agent/permissions.py",
            proposal_text="Refactor RBAC permission engine for speedup",
            proposal_code="# Edit permissions",
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("status"), "blocked")
        self.assertEqual(res.get("reason"), "immutable_core_protection")
        self.assertIn("Immutable Core Schutz", res.get("message", ""))

    def test_04_successful_sandbox_simulation_and_evaluation(self):
        """Test 4: Simulation and benchmark evaluation of a valid proposal -> STATUS: evaluated, awaiting_human."""
        prop = self_improvement.create_improvement_proposal(
            source_agent="observer_agent",
            target_module="modules/storage/cache.py",
            proposal_text="Optimize cache invalidation TTL",
            proposal_code="# Cache TTL patch",
            correlation_id=self.cid
        )
        pid = prop.get("proposal_id")
        self.assertTrue(prop.get("ok"))

        # Run simulation & evaluation
        sim_res = self_improvement.simulate_and_evaluate_proposal(
            proposal_id=pid,
            pre_ms=300.0,
            post_ms=210.0
        )
        self.assertTrue(sim_res.get("ok"))
        self.assertEqual(sim_res.get("simulation_status"), "simulation_successful")
        self.assertEqual(sim_res.get("approval_status"), "awaiting_human")
        self.assertEqual(sim_res.get("speedup_percent"), 30.0)


if __name__ == "__main__":
    unittest.main()
