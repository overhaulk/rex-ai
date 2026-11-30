from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from rex_ai.agent import DECISION_SCHEMA, Evidence, LMStudio, ModelError, Operation, TransportError
from rex_ai.fixture import Observation
from rex_ai.gateway import GatewayConfig, ModelGateway, Trace


class GatewayTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.config = GatewayConfig(cache_path=self.root / "cache.sqlite3")
        self.model = LMStudio("fixture-model", 1234)
        self.identity = self.enterContext(patch.object(self.model, "cache_identity", return_value={"key": "model-a"}))
        self.complete = self.enterContext(patch.object(self.model, "complete", return_value={"action": "finish"}))
        self.evidence = Evidence("E1", "a" * 64, "Ghidra", "1", Operation.INSPECT_FEE,
                                 Observation("fee", "401000", "return fee;"), "run-a")

    def gateway(self, run="run-a", config=None):
        trace = Trace(self.root / f"{run}.jsonl", run)
        return ModelGateway(self.model, config or self.config, trace, self.evidence.artifact_sha256, run)

    def request(self, gateway, prompt="Read the fixture", evidence=None):
        selected = evidence or replace(self.evidence, investigation_id=gateway.scope)
        return gateway.complete("inspection_decision", prompt, DECISION_SCHEMA, [selected])

    def events(self, run="run-a"):
        return [json.loads(line) for line in (self.root / f"{run}.jsonl").read_text().splitlines()]

    def test_only_verified_responses_are_shared_across_investigations(self):
        cold = self.gateway()
        self.request(cold)
        self.request(self.gateway("run-b"))
        self.assertEqual(self.complete.call_count, 2)
        cold.commit_verified()

        warm = self.gateway("run-c", replace(self.config, max_attempts=0, max_output_tokens=0))
        self.assertEqual(self.request(warm), {"action": "finish"})
        self.assertEqual((warm.calls, warm.cache_hits, warm.backend_attempts), (1, 1, 0))
        self.assertEqual(self.complete.call_count, 2)

    def test_cache_key_changes_with_prompt_provider_model_and_model_revision(self):
        cold = self.gateway()
        self.request(cold)
        cold.commit_verified()

        variations = (("prompt-modified", self.evidence, self.config, "model-a"),
                      ("Read the fixture", replace(self.evidence, provider_version="2"), self.config, "model-a"),
                      ("Read the fixture", self.evidence, self.config, "model-b"),
                      ("Read the fixture", self.evidence, replace(self.config, model_revision="rev-2"), "model-a"))
        for index, (prompt, evidence, config, model_key) in enumerate(variations):
            with self.subTest(index=index):
                run = f"variant-{index}"
                self.identity.return_value = {"key": model_key}
                gateway = self.gateway(run, config)
                self.request(gateway, prompt, replace(evidence, investigation_id=run))
                self.assertEqual((gateway.cache_hits, gateway.backend_attempts), (0, 1))

    def test_transient_error_retries_and_preserves_trace_and_budget(self):
        self.complete.side_effect = [TransportError("busy", retryable=True, status=503), {"action": "finish"}]
        config = replace(self.config, cache_path=None, max_attempts=2)
        gateway = self.gateway(config=config)
        with patch("rex_ai.gateway.sleep"):
            self.request(gateway)
        events = self.events()
        attempts = [event for event in events if event["event"] == "backend_attempt"]
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len({event["attempt_id"] for event in attempts}), 2)
        self.assertEqual(len({event["span_id"] for event in attempts}), 1)
        self.assertEqual({event["trace_id"] for event in events}, {"run-a"})
        for call, attempt in zip(self.complete.call_args_list, attempts, strict=True):
            self.assertEqual(call.kwargs["attempt_id"], attempt["attempt_id"])
            self.assertEqual(call.kwargs["trace_id"], attempt["trace_id"])
        self.assertNotIn("Read the fixture", (self.root / "run-a.jsonl").read_text())
        restored = self.gateway(config=config)
        self.assertEqual(restored.trace.output_tokens_reserved, 1024)
        with self.assertRaisesRegex(ModelError, "quota exhausted"):
            self.request(restored)
        self.assertEqual(self.complete.call_count, 2)

    def test_non_transient_failures_and_output_budget(self):
        self.complete.side_effect = TransportError("invalid request", retryable=False, status=400)
        with self.assertRaisesRegex(ModelError, "invalid request"):
            self.request(self.gateway(config=replace(self.config, cache_path=None)))
        self.assertEqual(self.complete.call_count, 1)
        config = replace(self.config, cache_path=None, max_output_tokens=511)
        with self.assertRaisesRegex(ModelError, "quota exhausted"):
            self.request(self.gateway("run-b", config))
        self.assertEqual(self.complete.call_count, 1)

    def test_foreign_evidence_is_rejected_before_cache_lookup(self):
        with self.assertRaisesRegex(ModelError, "outside"):
            self.request(self.gateway("run-b"), evidence=self.evidence)
        self.identity.assert_not_called()
        self.complete.assert_not_called()

    def test_resume_discards_only_an_unterminated_trace_tail(self):
        trace = self.gateway().trace
        trace.reserve(512, attempt_id="persisted")
        with trace.path.open("ab") as output:
            output.write(b'{"event":"backend_attempt"')
        restored = self.gateway().trace
        restored.emit("investigation_resumed")
        self.assertEqual((restored.attempts, restored.output_tokens_reserved), (1, 512))
        self.assertEqual([record["event"] for record in self.events()], ["backend_attempt", "investigation_resumed"])

    def test_revoked_approval_blocks_an_inference_retry(self):
        from rex_ai.governance import GovernanceError

        gateway = self.gateway(config=replace(self.config, cache_path=None))
        gateway.authorize = Mock(side_effect=[None, None, GovernanceError("revoked")])
        self.complete.side_effect = TransportError("busy", retryable=True, status=503)
        with patch("rex_ai.gateway.sleep"):
            with self.assertRaisesRegex(GovernanceError, "revoked"):
                self.request(gateway)
        self.assertEqual(self.complete.call_count, 1)
