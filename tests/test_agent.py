from unittest import TestCase

from rex_ai.agent import FixtureTools, Operation, PolicyError, investigate, validate_rule
from rex_ai.fixture import EXPECTED_CASES, FEE_FUNCTION, THRESHOLD_FUNCTION, Observation


class ScriptedModel:
    def __init__(self, *answers):
        self.answers = iter(answers)
        self.visible_evidence = []

    def complete(self, name, prompt, schema, evidence):
        self.visible_evidence.append((name, [record.evidence_id for record in evidence]))
        return next(self.answers)


class InvestigationTests(TestCase):
    def setUp(self):
        observations = {
            FEE_FUNCTION: Observation(FEE_FUNCTION, "401000", "return fee;"),
            THRESHOLD_FUNCTION: Observation(THRESHOLD_FUNCTION, "401100", "return 5000;"),
        }
        self.tools = FixtureTools("a" * 64, "test-version", observations)
        self.tools.initial_observation()
        self.cases = [
            {"order_cents": total, "actual_fee_cents": fee, "passed": True}
            for total, fee in EXPECTED_CASES
        ]
        self.claim = {
            "minimum_free_cents": 5000,
            "fee_below_minimum_cents": 599,
            "evidence_ids": ["E1", "E2"],
        }

    def test_agent_gathers_evidence_then_returns_verified_claim(self):
        model = ScriptedModel({"action": "inspect_threshold"}, self.claim)
        candidate = investigate(model, self.tools)
        self.assertEqual(model.visible_evidence, [
            ("inspection_decision", ["E1"]), ("shipping_rule", ["E1", "E2"]),
        ])
        self.assertIsNone(validate_rule(candidate, self.tools.evidence, self.cases))
        self.assertEqual(self.tools.evidence[1].artifact_sha256, "a" * 64)
        self.assertEqual(self.tools.evidence[1].provider_version, "test-version")

    def test_unknown_operation_is_denied_before_additional_evidence(self):
        model = ScriptedModel({"action": "read_file"}, self.claim)
        with self.assertRaises(PolicyError):
            investigate(model, self.tools)
        self.assertEqual(len(model.visible_evidence), 1)
        self.assertEqual(len(self.tools.evidence), 1)
        self.assertEqual(self.tools.audit[-1], {"operation": "read_file", "decision": "denied"})

    def test_target_override_is_denied(self):
        with self.assertRaises(PolicyError):
            self.tools.apply_decision({"action": "inspect_threshold", "path": "other.exe"})
        self.assertEqual(len(self.tools.evidence), 1)

    def test_second_optional_request_is_denied(self):
        self.tools.apply_decision({"action": "inspect_threshold"})
        with self.assertRaises(PolicyError):
            self.tools.apply_decision({"action": "inspect_threshold"})
        self.assertEqual(len(self.tools.evidence), 2)
        self.assertEqual(self.tools.audit[-1]["decision"], "denied")

    def test_finish_without_threshold_leaves_claim_unresolved(self):
        model = ScriptedModel({"action": "finish"}, dict(self.claim, evidence_ids=["E1"]))
        candidate = investigate(model, self.tools)
        self.assertIn("both", validate_rule(candidate, self.tools.evidence, self.cases))
        self.assertEqual(self.tools.audit[-1]["operation"], Operation.FINISH)

    def test_claim_referencing_unknown_evidence_is_rejected(self):
        self.tools.apply_decision({"action": "inspect_threshold"})
        candidate = dict(self.claim, evidence_ids=["E1", "E2", "other-run-E3"])
        self.assertIn("outside", validate_rule(candidate, self.tools.evidence, self.cases))

    def test_wrong_boundary_conflicts_with_measured_behavior(self):
        self.tools.apply_decision({"action": "inspect_threshold"})
        candidate = dict(self.claim, minimum_free_cents=4999)
        self.assertIn("conflicts", validate_rule(candidate, self.tools.evidence, self.cases))

    def test_invalid_claim_values_are_rejected(self):
        self.tools.apply_decision({"action": "inspect_threshold"})
        for value in (None, "5000", False, -1):
            with self.subTest(value=value):
                candidate = dict(self.claim, minimum_free_cents=value)
                self.assertIn("integer", validate_rule(candidate, self.tools.evidence, self.cases))

    def test_failed_reference_checks_block_verified_claim(self):
        self.tools.apply_decision({"action": "inspect_threshold"})
        self.cases[0]["passed"] = False
        self.assertIn("reference checks", validate_rule(self.claim, self.tools.evidence, self.cases))
