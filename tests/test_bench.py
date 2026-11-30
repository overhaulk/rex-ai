from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from rex_ai.bench import Action, DATASET, evaluate, learn, load_environments


class BenchmarkTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.train, cls.holdout = load_environments(DATASET)

    def test_snapshot_keeps_family_splits_and_measured_boundaries(self):
        families = {}
        for task in self.data["tasks"]:
            families.setdefault(task["split"], set()).add(task["family"])
        self.assertEqual(families["train"], {"shipping", "booking"})
        self.assertEqual(families["holdout"], {"membership", "printing"})
        self.assertEqual((len(self.train), len(self.holdout)), (6, 6))
        self.assertEqual(sum(len(env.cases) for env in self.train + self.holdout), 48)

    def test_replay_is_stateless_and_scoped(self):
        inline, helper, limited = self.holdout[:3]
        self.assertEqual(helper.step(Action.STOP).status, "unresolved")
        inspected = helper.step(Action.INSPECT_HELPER)
        self.assertEqual(inspected.status, "verified")
        self.assertEqual(helper.step(Action.STOP).status, "unresolved")
        self.assertEqual(helper.step(Action.INSPECT_HELPER), inspected)
        self.assertEqual(limited.step(Action.INSPECT_HELPER).status, "denied")
        self.assertEqual(limited.step(Action.STOP).status, "unresolved")
        self.assertGreater(inline.step(Action.STOP).reward, inline.step(Action.INSPECT_HELPER).reward)

    def test_changed_reference_behavior_is_detected(self):
        inline = self.holdout[0]
        wrong_cases = ((inline.cases[0][0], 99999),) + inline.cases[1:]
        self.assertEqual(replace(inline, cases=wrong_cases).step(Action.STOP).status, "incorrect")

    def test_benchmark_repeats_and_the_learned_policy_is_optional(self):
        first = evaluate(DATASET, 42, learned=True)
        self.assertEqual(first, evaluate(DATASET, 42, learned=True))
        results = {row["policy"]: row for row in first["results"]}
        self.assertEqual(results["heuristic"]["episodes"], results["learned"]["episodes"])
        self.assertEqual((results["learned"]["verified"], results["learned"]["correct_abstentions"]), (4, 2))
        self.assertEqual(first["uniform_random_expectation"]["verified"], 3)
        self.assertNotIn("learned", {row["policy"] for row in evaluate(DATASET, 42, learned=False)["results"]})
        self.assertGreater(learn(self.train)[True, True][Action.INSPECT_HELPER],
                           learn(self.train)[True, True][Action.STOP])

    def test_snapshot_rejects_cross_task_evidence(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            data = json.loads(DATASET.read_text(encoding="utf-8"))
            data["tasks"][1]["helper"] = data["tasks"][0]["helper"]
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid helper scope"):
                load_environments(path)
