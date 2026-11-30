from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rex_ai.agent import FixtureTools, ModelError, PolicyError
from rex_ai.fixture import EXPECTED_CASES, FEE_FUNCTION, THRESHOLD_FUNCTION, Observation
from rex_ai.supervisor import Checkpoint, CheckpointError, Scope, ScopedRetrieval, Stage, run_lock, supervise


class ScriptedModel:
    def __init__(self, *answers):
        self.answers = iter(answers)
        self.calls = []

    def complete(self, name, prompt, schema, evidence):
        self.calls.append((name, [record.evidence_id for record in evidence]))
        answer = next(self.answers)
        if isinstance(answer, Exception):
            raise answer
        return answer


class SupervisorTests(TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.directory / "checkpoint.json"
        self.scope = Scope("test-investigation", "a" * 64)
        self.observations = {
            FEE_FUNCTION: Observation(FEE_FUNCTION, "401000", "return fee;"),
            THRESHOLD_FUNCTION: Observation(THRESHOLD_FUNCTION, "401100", "return 5000;"),
        }
        self.cases = [{"order_cents": total, "actual_fee_cents": fee, "passed": True}
                      for total, fee in EXPECTED_CASES]
        self.decision = {"action": "inspect_threshold"}
        self.claim = {"minimum_free_cents": 5000, "fee_below_minimum_cents": 599, "evidence_ids": ["E1", "E2"]}

    def tools(self, scope=None):
        scope = scope or self.scope
        tools = FixtureTools(scope.artifact_sha256, "test-version", self.observations, scope.investigation_id)
        tools.initial_observation()
        return tools

    def test_resumes_after_model_failure_without_repeating_the_saved_decision(self):
        tools = self.tools()
        checkpoint = Checkpoint(self.path, self.scope, "model", tools, resume=False)
        first = ScriptedModel(self.decision, ModelError("temporary failure"))
        with self.assertRaises(ModelError):
            supervise(first, tools, self.scope, checkpoint, self.cases)
        self.assertEqual(checkpoint.stage, Stage.DECISION)

        restored_tools = self.tools()
        recovered = Checkpoint(self.path, self.scope, "model", restored_tools, resume=True)
        second = ScriptedModel(self.claim)
        verdict = supervise(second, restored_tools, self.scope, recovered, self.cases)
        self.assertEqual(verdict.claim, self.claim)
        self.assertEqual(second.calls, [("shipping_rule", ["E1", "E2"])])
        self.assertEqual(json.loads(self.path.read_text())["stage"], Stage.REVIEWED)

    def test_resuming_a_draft_rechecks_it_without_calling_the_model(self):
        tools = self.tools()
        checkpoint = Checkpoint(self.path, self.scope, "model", tools, resume=False)
        wrong = dict(self.claim, minimum_free_cents=4999)
        paused = supervise(ScriptedModel(self.decision, wrong), tools, self.scope, checkpoint,
                           self.cases, pause_after=Stage.DRAFT)
        self.assertTrue(paused.paused)

        restored_tools = self.tools()
        restored = Checkpoint(self.path, self.scope, "model", restored_tools, resume=True)
        model = ScriptedModel()
        verdict = supervise(model, restored_tools, self.scope, restored, self.cases)
        self.assertIn("conflicts", verdict.issue)
        self.assertIsNone(verdict.claim)
        self.assertEqual(model.calls, [])

    def test_checkpoint_rejects_another_investigation_artifact_or_model(self):
        Checkpoint(self.path, self.scope, "model", self.tools(), resume=False)
        for scope, model in ((replace(self.scope, investigation_id="other"), "model"),
                             (replace(self.scope, artifact_sha256="b" * 64), "model"), (self.scope, "other")):
            with self.subTest(scope=scope, model=model), self.assertRaises(CheckpointError):
                Checkpoint(self.path, scope, model, self.tools(scope), resume=True)

    def test_scoped_retrieval_rejects_wrong_scope_and_unreleased_records(self):
        tools = self.tools()
        retrieval = ScopedRetrieval(self.scope, tools)
        self.assertEqual(retrieval.fetch(self.scope, ("E1",)), tools.evidence)
        with self.assertRaises(PolicyError):
            retrieval.fetch(replace(self.scope, investigation_id="other"), ("E1",))
        with self.assertRaises(PolicyError):
            retrieval.fetch(self.scope, ("E2",))

        tools.apply_decision(self.decision)
        tools.evidence[1] = replace(tools.evidence[1], artifact_sha256="b" * 64)
        with self.assertRaises(PolicyError):
            retrieval.fetch(self.scope, ("E2",))

    def test_writer_lock_excludes_a_second_writer_and_can_be_reacquired(self):
        with run_lock(self.directory):
            with self.assertRaises(CheckpointError):
                with run_lock(self.directory):
                    self.fail("Second writer acquired the same lock")
        with run_lock(self.directory):
            pass
