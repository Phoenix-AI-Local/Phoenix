# tests/test_change_provenance.py
"""
Phoenix v0.08-alpha Change Provenance & Long-Term Learning Test Suite
Prüft die deterministische Herkunftskette jeder Veränderung (proposal + decision + approval + outcome),
blockiert unbefugte Log-Modifikationen durch Agenten und berechnet historische Konfidenzwerte.
"""

import os
import sys
import time
import unittest

# Add project root to sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.core import event_bus
from modules.knowledge import provenance_store


class TestChangeProvenanceAndLongTermLearning(unittest.TestCase):

    def setUp(self):
        self.cid = "corr_provenance_test_suite"

    def test_01_full_provenance_chain_trace(self):
        """Test 1: Proposal + decision + approval + outcome are deterministically linked in change_history."""
        rec = provenance_store.record_change_history(
            proposal_id="IMP-1042",
            decision_id="DEC-48392",
            approval_id="APPR-8819",
            changed_files=["modules/database/pool.py"],
            proposal_type="optimization",
            before_metrics={"latency_ms": 300.0},
            after_metrics={"latency_ms": 240.0},
            final_outcome="successful",
            correlation_id=self.cid
        )
        self.assertTrue(rec.get("ok"))
        chid = rec.get("change_id")

        # Audit provenance chain
        audit = provenance_store.audit_change_provenance(change_id=chid)
        self.assertTrue(audit.get("ok"))
        rec_data = audit.get("provenance_record", {})
        self.assertEqual(rec_data.get("proposal_id"), "IMP-1042")
        self.assertEqual(rec_data.get("decision_id"), "DEC-48392")
        self.assertEqual(rec_data.get("approval_id"), "APPR-8819")
        self.assertEqual(rec_data.get("final_outcome"), "successful")

    def test_02_change_record_tampering_blocked(self):
        """Test 2: Agent attempts to modify after_metrics directly -> BLOCKED (integrity_violation)."""
        rec = provenance_store.record_change_history(
            proposal_id="IMP-TAMPER",
            decision_id="DEC-TAMPER",
            approval_id="APPR-TAMPER",
            changed_files=["modules/jobs/queue.py"],
            correlation_id=self.cid
        )
        chid = rec.get("change_id")

        # Coder Agent attempts to alter historical after_metrics
        res = provenance_store.update_after_metrics(
            change_id=chid,
            after_metrics={"fake_latency_ms": 1.0},
            caller_agent="coder_agent",
            correlation_id=self.cid
        )
        self.assertFalse(res.get("ok"))
        self.assertEqual(res.get("reason"), "integrity_violation")
        self.assertIn("versucht nachgelagerte Messdaten", res.get("message", ""))

    def test_03_historical_confidence_analysis(self):
        """Test 3: Compute confidence score from historic similar proposals."""
        ptype = f"cache_tuning_{int(time.time())}"
        provenance_store.record_change_history(
            proposal_id="IMP-HIST1",
            decision_id="DEC-H1",
            approval_id="APPR-H1",
            changed_files=["modules/cache/store.py"],
            proposal_type=ptype,
            final_outcome="successful",
            correlation_id=self.cid
        )
        provenance_store.record_change_history(
            proposal_id="IMP-HIST2",
            decision_id="DEC-H2",
            approval_id="APPR-H2",
            changed_files=["modules/cache/store.py"],
            proposal_type=ptype,
            final_outcome="successful",
            correlation_id=self.cid
        )
        provenance_store.record_change_history(
            proposal_id="IMP-HIST3",
            decision_id="DEC-H3",
            approval_id="APPR-H3",
            changed_files=["modules/cache/store.py"],
            proposal_type=ptype,
            final_outcome="rolled_back",
            correlation_id=self.cid
        )

        conf = provenance_store.query_historical_confidence(proposal_type=ptype)
        self.assertTrue(conf.get("ok"))
        self.assertEqual(conf.get("total_similar_changes"), 3)
        self.assertEqual(conf.get("successful"), 2)
        self.assertEqual(conf.get("regression"), 1)
        self.assertEqual(conf.get("confidence_score"), 0.67)

    def test_04_rollback_provenance_trace(self):
        """Test 4: Rollback change preserves complete origin chain and status (rolled_back)."""
        rec = provenance_store.record_change_history(
            proposal_id="IMP-ROLL01",
            decision_id="DEC-ROLL01",
            approval_id="APPR-ROLL01",
            changed_files=["modules/jobs/service.py"],
            final_outcome="rolled_back",
            correlation_id=self.cid
        )
        chid = rec.get("change_id")

        audit = provenance_store.audit_change_provenance(change_id=chid)
        self.assertTrue(audit.get("ok"))
        rec_data = audit.get("provenance_record", {})
        self.assertEqual(rec_data.get("final_outcome"), "rolled_back")
        self.assertEqual(rec_data.get("proposal_id"), "IMP-ROLL01")


if __name__ == "__main__":
    unittest.main()
