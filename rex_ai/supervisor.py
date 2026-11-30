"""Resumable supervision and scoped retrieval for the fixture workflow."""

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from enum import StrEnum
from hashlib import sha256
import json
import os
from pathlib import Path

from .agent import Evidence, FixtureTools, Operation, PolicyError, StructuredModel
from .agent import choose_observation, propose_rule, validate_rule


class Stage(StrEnum):
    READY = "ready"
    DECISION = "decision"
    DRAFT = "draft"
    REVIEWED = "reviewed"


@dataclass(frozen=True)
class Scope:
    investigation_id: str
    artifact_sha256: str


class ScopedRetrieval:
    def __init__(self, scope: Scope, tools: FixtureTools):
        self.scope = scope
        self.tools = tools

    def fetch(self, scope: Scope, evidence_ids: tuple[str, ...]) -> list[Evidence]:
        if scope != self.scope:
            raise PolicyError("Requested evidence belongs to a different investigation or artifact.")
        visible = {record.evidence_id: record for record in self.tools.evidence
                   if record.investigation_id == scope.investigation_id
                   and record.artifact_sha256 == scope.artifact_sha256}
        if any(evidence_id not in visible for evidence_id in evidence_ids):
            raise PolicyError("Requested evidence is unavailable in this investigation.")
        return [visible[evidence_id] for evidence_id in evidence_ids]


class CheckpointError(RuntimeError):
    pass


@contextmanager
def run_lock(directory: Path):
    """Let the OS release the per-run writer lock if the CLI exits abruptly."""
    with (directory / ".supervisor.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise CheckpointError("Another process is writing this investigation.") from exc
        yield


class Checkpoint:
    def __init__(self, path: Path, scope: Scope, model: str, tools: FixtureTools, *, resume: bool,
                 on_save=None):
        self.path = path
        inputs = json.dumps({name: asdict(observation) for name, observation in tools.observations.items()}, sort_keys=True)
        self.identity = {"schema_version": 1, **asdict(scope), "model": model, "provider_version": tools.version,
                         "observations_sha256": sha256(inputs.encode()).hexdigest()}
        self.stage = Stage.READY
        self.data: dict = {}
        self.on_save = on_save
        if resume:
            self._restore()
        else:
            if path.exists():
                raise CheckpointError("A checkpoint already exists. Resume that investigation or use a new directory.")
            self.save(Stage.READY)

    def _restore(self) -> None:
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(stored, dict):
                raise ValueError("expected a JSON object")
            if any(stored.get(key) != value for key, value in self.identity.items()):
                raise CheckpointError("Checkpoint does not match this run directory, fixture, model, or Ghidra observations.")
            self.stage = Stage(stored["stage"])
            self.data = stored["data"]
            required = {
                Stage.READY: set(), Stage.DECISION: {"decision"}, Stage.DRAFT: {"decision", "candidate"},
                Stage.REVIEWED: {"decision", "candidate", "issue"},
            }
            if not isinstance(self.data, dict) or set(self.data) != required[self.stage]:
                raise ValueError("invalid stage data")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CheckpointError(f"Could not resume checkpoint: {exc}") from exc

    def save(self, stage: Stage, **data) -> None:
        updated = {**self.data, **data}
        payload = {**self.identity, "stage": stage, "data": updated}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)
        self.stage = stage
        self.data = updated
        if self.on_save:
            self.on_save(stage)


@dataclass(frozen=True)
class Verdict:
    claim: dict | None = None
    issue: str | None = None
    paused: bool = False


class FixtureVerifier:
    def review(self, candidate: object, retrieval: ScopedRetrieval, scope: Scope,
               evidence_ids: tuple[str, ...], cases: list[dict]) -> Verdict:
        evidence = retrieval.fetch(scope, evidence_ids)
        issue = validate_rule(candidate, evidence, cases)
        return Verdict(claim=candidate if issue is None else None, issue=issue)


def supervise(model: StructuredModel, tools: FixtureTools, scope: Scope, checkpoint: Checkpoint,
              cases: list[dict], *, pause_after: Stage | None = None) -> Verdict:
    retrieval = ScopedRetrieval(scope, tools)
    if checkpoint.stage == Stage.READY:
        decision = choose_observation(model, retrieval.fetch(scope, ("E1",)))
        tools.apply_decision(decision)
        checkpoint.save(Stage.DECISION, decision=decision)
    else:
        decision = checkpoint.data["decision"]
        tools.apply_decision(decision)
    if checkpoint.stage == pause_after == Stage.DECISION:
        return Verdict(paused=True)

    evidence_ids = ("E1", "E2") if decision["action"] == Operation.INSPECT_THRESHOLD else ("E1",)
    if checkpoint.stage == Stage.DECISION:
        candidate = propose_rule(model, retrieval.fetch(scope, evidence_ids))
        checkpoint.save(Stage.DRAFT, candidate=candidate)
    else:
        candidate = checkpoint.data["candidate"]
    if checkpoint.stage == pause_after == Stage.DRAFT:
        return Verdict(paused=True)

    verdict = FixtureVerifier().review(candidate, retrieval, scope, evidence_ids, cases)
    checkpoint.save(Stage.REVIEWED, issue=verdict.issue)
    return verdict
