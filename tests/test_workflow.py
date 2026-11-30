import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from rex_ai.__main__ import run_investigation
from rex_ai.agent import LMStudio
from rex_ai.fixture import EXPECTED_CASES, FEE_FUNCTION, THRESHOLD_FUNCTION, Observation
from rex_ai.providers import BinaryMetadata, ProviderError


class WorkflowTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.output = Path(folder) / "run"
        observations = {
            FEE_FUNCTION: Observation(FEE_FUNCTION, "401000", "return fee;"),
            THRESHOLD_FUNCTION: Observation(THRESHOLD_FUNCTION, "401100", "return 5000;"),
        }
        cases = [{"order_cents": total, "expected_fee_cents": fee, "actual_fee_cents": fee, "passed": True}
                 for total, fee in EXPECTED_CASES]
        self.enterContext(patch("rex_ai.__main__.build_fixture", return_value="a" * 64))
        self.metadata = BinaryMetadata("x86", 32, 0x400000)
        self.ghidra = self.enterContext(patch("rex_ai.__main__.collect_ghidra",
                                              return_value=("test-version", observations, self.metadata)))
        self.lief = self.enterContext(patch("rex_ai.providers.LiefProvider.metadata",
                                            return_value=("test-version", self.metadata)))
        self.enterContext(patch("rex_ai.__main__.verify_fixture", return_value=cases))

    def read_evidence(self):
        return json.loads((self.output / "evidence.json").read_text(encoding="utf-8"))

    def test_deterministic_run_saves_observations_and_checks_without_model(self):
        self.assertTrue(run_investigation(Path("ghidra"), self.output, None))
        evidence = self.read_evidence()
        self.assertEqual(evidence["status"], "observations_only")
        self.assertEqual([row["evidence_id"] for row in evidence["evidence"]], ["E1", "E2", "M1", "M2"])
        self.assertEqual(evidence["schema_version"], 2)
        self.assertEqual(evidence["metadata_verification"]["status"], "corroborated")
        self.assertEqual(len(evidence["fixture_checks"]), len(EXPECTED_CASES))
        self.assertIsNone(evidence["claim"])
        self.ghidra.assert_called_once()
        self.lief.assert_called_once()

    def test_policy_denial_is_visible_in_partial_outputs(self):
        model = LMStudio("test-model", 1234)
        with patch.object(model, "complete", return_value={"action": "execute"}) as calls:
            self.assertFalse(run_investigation(Path("ghidra"), self.output, model))
        calls.assert_called_once()
        evidence = self.read_evidence()
        self.assertEqual(evidence["status"], "unresolved")
        self.assertEqual(evidence["audit"][-1], {"operation": "execute", "decision": "denied"})
        self.assertIsNone(evidence["claim"])
        report = (self.output / "report.md").read_text(encoding="utf-8")
        self.assertIn("Unresolved.", report)

    def test_provider_contradiction_blocks_the_model_and_preserves_both_records(self):
        self.lief.return_value = ("test-version", BinaryMetadata("x86", 64, 0x400000))
        model = LMStudio("test-model", 1234)
        with patch.object(model, "complete") as calls:
            self.assertFalse(run_investigation(Path("ghidra"), self.output, model))
        calls.assert_not_called()
        evidence = self.read_evidence()
        self.assertIsNone(evidence["claim"])
        self.assertEqual(evidence["status"], "unresolved")
        comparison = evidence["metadata_verification"]
        self.assertEqual(comparison["status"], "contradiction")
        conflicts = [check for check in comparison["checks"] if not check["matches"]]
        self.assertEqual(conflicts, [{"field": "bits", "values": {"M1": 32, "M2": 64}, "matches": False}])

    def test_provider_failure_is_reported_as_unavailable(self):
        self.lief.side_effect = ProviderError("parser unavailable")
        self.assertFalse(run_investigation(Path("ghidra"), self.output, None))
        evidence = self.read_evidence()
        self.assertEqual(evidence["metadata_verification"]["status"], "unavailable")
        self.assertEqual(evidence["metadata_verification"]["errors"], ["LIEF: parser unavailable"])
        self.assertEqual([row["evidence_id"] for row in evidence["evidence"]], ["E1", "E2", "M1"])

    def test_ghidra_only_does_not_invoke_lief(self):
        self.assertTrue(run_investigation(Path("ghidra"), self.output, None, ghidra_only=True))
        self.lief.assert_not_called()
        self.assertEqual(self.read_evidence()["metadata_verification"]["status"], "skipped")

    def test_compare_uses_one_fixture_build_with_independent_investigations(self):
        model = LMStudio("test-model", 1234)
        action = {"action": "inspect_threshold"}
        claim = {"minimum_free_cents": 5000, "fee_below_minimum_cents": 599, "evidence_ids": ["E1", "E2"]}
        with patch.object(model, "complete", side_effect=[action, claim, action, claim]) as calls:
            self.assertTrue(run_investigation(Path("ghidra"), self.output, model, mode="compare"))
        self.ghidra.assert_called_once()
        self.lief.assert_called_once()
        self.assertEqual(calls.call_count, 4)
        data = json.loads((self.output / "comparison.json").read_text(encoding="utf-8"))
        self.assertTrue(data["claims_agree"])
        self.assertEqual([row["model_calls"] for row in data["results"]], [2, 2])
        logs = [json.loads((self.output / mode / "evidence.json").read_text(encoding="utf-8"))
                for mode in ("baseline", "supervised")]
        self.assertEqual(logs[0]["artifact_sha256"], logs[1]["artifact_sha256"])
        self.assertNotEqual(logs[0]["investigation_id"], logs[1]["investigation_id"])
