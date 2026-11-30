"""Local model routing, exact response caching, and durable inference budgets."""

from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from time import perf_counter, sleep, time
from uuid import uuid4

from .agent import Evidence, LMStudio, ModelError, TransportError


def canonical(data: object) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class Trace:
    def __init__(self, path: Path, trace_id: str):
        self.path = path
        self.trace_id = trace_id
        self.attempts = 0
        self.output_tokens_reserved = 0
        if path.exists():
            try:
                with path.open("r+b") as source:
                    offset = 0
                    while line := source.readline():
                        if not line.endswith(b"\n"):
                            # Dispatch happens only after a complete reservation is flushed to disk.
                            source.truncate(offset)
                            break
                        offset += len(line)
                        event = json.loads(line)
                        if event["trace_id"] != self.trace_id:
                            raise ValueError("mixed trace IDs")
                        if event["event"] == "backend_attempt":
                            tokens = event["output_tokens_reserved"]
                            if type(tokens) is not int or tokens <= 0:
                                raise ValueError("invalid token reservation")
                            self.attempts += 1
                            self.output_tokens_reserved += tokens
            except (OSError, KeyError, TypeError, ValueError) as exc:
                raise RuntimeError("Could not restore the inference budget from this run's trace.") from exc

    def emit(self, event: str, *, durable: bool = False, **data) -> None:
        record = {"trace_id": self.trace_id, "timestamp": datetime.now(timezone.utc).isoformat(),
                  "event": event, **data}
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(record, separators=(",", ":")) + "\n")
            if durable:
                output.flush()
                os.fsync(output.fileno())

    def reserve(self, tokens: int, **data) -> None:
        self.emit("backend_attempt", durable=True, output_tokens_reserved=tokens, **data)
        self.attempts += 1
        self.output_tokens_reserved += tokens


class ExactCache:
    def __init__(self, path: Path):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=2)
        try:
            connection.execute("CREATE TABLE IF NOT EXISTS responses (key TEXT PRIMARY KEY, body TEXT, saved INTEGER)")
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    def lookup(self, key: str) -> tuple[bool, object]:
        with closing(self._connect()) as db:
            row = db.execute("SELECT body FROM responses WHERE key = ? AND saved >= ?",
                             (key, int(time()) - 86400)).fetchone()
        return (True, json.loads(row[0])) if row else (False, None)

    def store(self, pending: dict[str, object]) -> None:
        now = int(time())
        with closing(self._connect()) as db, db:
            db.executemany("INSERT OR REPLACE INTO responses VALUES (?, ?, ?)",
                           ((key, canonical(value).decode(), now) for key, value in pending.items()))
            db.execute("DELETE FROM responses WHERE saved < ? OR key IN "
                       "(SELECT key FROM responses ORDER BY saved DESC, key LIMIT -1 OFFSET 512)", (now - 86400,))


@dataclass(frozen=True)
class GatewayConfig:
    cache_path: Path | None = None
    max_attempts: int = 4
    max_output_tokens: int = 2048
    retries: int = 1
    timeout: float = 30
    model_revision: str = ""

    def __post_init__(self):
        if not (0 <= self.max_attempts <= 64 and 0 <= self.max_output_tokens <= 32768
                and 0 <= self.retries <= 2 and 0 < self.timeout <= 120):
            raise ValueError("Invalid gateway limits. Attempts must be 0–64, tokens 0–32768, "
                             "retries 0–2, and timeout above 0 and at most 120 seconds.")


class ModelGateway:
    def __init__(self, backend: LMStudio, config: GatewayConfig, trace: Trace, artifact: str, scope: str,
                 authorize=None):
        self.backend = backend
        self.config = config
        self.trace = trace
        self.artifact = artifact
        self.scope = scope
        self.authorize = authorize
        self.cache = ExactCache(config.cache_path) if config.cache_path else None
        self.pending: dict[str, object] = {}
        self.calls = 0
        self.evidence_items_sent = 0
        self.cache_hits = 0
        self._starting_attempts = trace.attempts

    @property
    def backend_attempts(self) -> int:
        return self.trace.attempts - self._starting_attempts

    def _key(self, body: dict, evidence: list[Evidence], span_id: str) -> str | None:
        if self.cache is None:
            return None
        try:
            identity = self.backend.cache_identity(self.trace.trace_id)
        except ModelError:
            identity = None
        if identity is None:
            self.trace.emit("cache_bypassed", span_id=span_id, reason="model_identity_unavailable")
            return None
        data = {"version": 1, "route": "lm-studio-loopback", "port": self.backend.port,
                "model_revision": self.config.model_revision, "model": identity, "request": body,
                "authorization_scope": "bundled-shipping-fixture", "artifact_sha256": self.artifact,
                "evidence": [{key: value for key, value in asdict(item).items() if key != "investigation_id"}
                             for item in evidence]}
        return sha256(canonical(data)).hexdigest()

    def complete(self, name, prompt, schema, evidence):
        if self.authorize:
            self.authorize()
        if any(item.artifact_sha256 != self.artifact or item.investigation_id != self.scope for item in evidence):
            raise ModelError("Model gateway refused evidence outside the current investigation.")
        self.calls += 1
        span_id = uuid4().hex
        self.trace.emit("model_request", span_id=span_id, operation=name, evidence_count=len(evidence))
        body = self.backend.request_body(name, prompt, schema, evidence)
        if len(canonical(body)) > 32768:
            self.trace.emit("quota_denied", span_id=span_id, reason="request_size")
            raise ModelError("Model request exceeded the 32 KiB gateway limit.")
        key = self._key(body, evidence, span_id)
        if key is not None:
            try:
                hit, cached = self.cache.lookup(key)
                self.trace.emit("cache_hit" if hit else "cache_miss", span_id=span_id, cache_key=key)
                if hit:
                    self.cache_hits += 1
                    return cached
            except (OSError, sqlite3.Error, ValueError):
                self.trace.emit("cache_bypassed", span_id=span_id, reason="cache_read_failed")

        tokens = self.backend.max_output_tokens
        for index in range(self.config.retries + 1):
            if self.authorize:
                self.authorize()
            if (self.trace.attempts >= self.config.max_attempts
                    or self.trace.output_tokens_reserved + tokens > self.config.max_output_tokens):
                self.trace.emit("quota_denied", span_id=span_id, reason="inference_budget")
                raise ModelError("Model inference quota exhausted. Increase the run limits to resume.")
            attempt_id = uuid4().hex
            self.trace.reserve(tokens, span_id=span_id, attempt_id=attempt_id, route="lm-studio-loopback")
            self.evidence_items_sent += len(evidence)
            start = perf_counter()
            try:
                answer = self.backend.complete(name, prompt, schema, evidence, timeout=self.config.timeout,
                                               trace_id=self.trace.trace_id, attempt_id=attempt_id)
            except ModelError as exc:
                retryable = isinstance(exc, TransportError) and exc.retryable
                self.trace.emit("backend_error", span_id=span_id, attempt_id=attempt_id,
                                retryable=retryable, http_status=getattr(exc, "status", None),
                                elapsed_ms=round((perf_counter() - start) * 1000))
                if not retryable or index == self.config.retries:
                    raise
                self.trace.emit("retry_scheduled", span_id=span_id, attempt_id=attempt_id)
                sleep(0.2 * (2 ** index))
                continue

            self.trace.emit("backend_success", span_id=span_id, attempt_id=attempt_id,
                            elapsed_ms=round((perf_counter() - start) * 1000))
            if key is not None:
                self.pending[key] = answer
            return answer
        raise AssertionError("Model attempt loop did not produce a result")

    def commit_verified(self) -> None:
        if self.cache is None or not self.pending:
            return
        try:
            self.cache.store(self.pending)
            self.trace.emit("cache_committed", entries=len(self.pending))
        except (OSError, sqlite3.Error, ValueError):
            self.trace.emit("cache_bypassed", reason="cache_write_failed")
        finally:
            self.pending.clear()
