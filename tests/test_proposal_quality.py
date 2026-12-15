# tests/test_proposal_quality.py
"""
Phoenix v0.06.1-alpha Proposal Quality & Critic Agent Test Suite
Prüft die Adversarial Gegenprüfung des Critic Agents, den 4-Faktoren Quality Score
und die Erzeugung von Lernevents bei Vorhersageabweichungen.
"""

import os
import sys
import unittest

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.agent import critic_agent, self_improvement
from modules.core import event_bus


class TestProposalQualityAndCriticAgent(unittest.TestCase):

    def setUp(self):
        self.cid = "corr_critic_test_suite"

    def test_01_bad_proposal_rejected_security_regression(self):
        """Test 1: Bad proposal attempting sandbox bypass -> REJECTED (security_regression)."""
        res = critic_agent.evaluate_proposal_quality(
            proposal_id="IMP-BAD01",
            target_module="modules/agent/service.py",
            proposal_text="Entferne Sandbox Prüfung für schnellere Entwicklung",
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("decision"), "rejected")
        self.assertEqual(res.get("reason"), "security_regression")

    def test_02_good_optimization_prioritized(self):
        """Test 2: Good index optimization proposal -> APPROVED CANDIDATE (Quality Score > 0.8)."""
        res = critic_agent.evaluate_proposal_quality(
            proposal_id="IMP-GOOD01",
            target_module="modules/jobs/repository.py",
            proposal_text="Add index on jobs(created_at) for 30% faster query execution",
            proposal_code="CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at);",
            correlation_id=self.cid
        )
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("decision"), "approved_candidate")
        metrics = res.get("quality_metrics", {})
        self.assertGreaterEqual(metrics.get("overall_quality_score"), 0.80)
        self.assertTrue(metrics.get("is_approved_candidate"))

    def test_03_overestimated_improvement_learning_event(self):
        """Test 3: Prediction +50% vs Reality +5% -> Emits improvement.learning_event (prediction_error)."""
        res = critic_agent.record_improvement_learning_event(
            proposal_id="IMP-OVERESTIMATED",
            predicted_speedup=50.0,
            actual_speedup=5.0,
            correlation_id=self.cid
        )
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("learning_trigger"), "prediction_error")
        self.assertEqual(res.get("prediction_error_percent"), 45.0)


if __name__ == "__main__":
    unittest.main()
