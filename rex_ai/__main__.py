"""Run the local REX-AI shipping investigation."""

import argparse
from dataclasses import asdict, dataclass, replace
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from . import __version__
from .agent import FixtureTools, LMStudio, ModelError, PolicyError, investigate, validate_rule
from .comparison import Result, write_comparison
from .fixture import FIXTURE_FORMAT, Observation, build_fixture, collect_ghidra, verify_fixture
from .gateway import GatewayConfig, ModelGateway, Trace
from .governance import DEFAULT_DB, Governance, GovernanceError, current_sid, run_id
from .ledger import MetadataEvidence, MetadataVerification, collect_metadata, write_ledger
from .providers import Capability, GhidraProvider, LiefProvider, ProviderRouter
from .supervisor import Checkpoint, CheckpointError, Scope, Stage, run_lock, supervise


@dataclass(frozen=True)
class PreparedFixture:
    artifact: str
    version: str
    observations: dict[str, Observation]
    cases: list[dict]
    issue: str | None
    metadata: tuple[MetadataEvidence, ...]
    verification: MetadataVerification


def write_outputs(output: Path, model: str | None, tools: FixtureTools,
                  fixture: PreparedFixture, result: Result, issue: str | None, trace: Trace,
                  governance: dict | None) -> None:
    cases, metadata, verification = fixture.cases, fixture.metadata, fixture.verification
    status, claim = result.status, result.claim
    ledger = {
        "fixture": "shipping",
        "artifact_format": FIXTURE_FORMAT,
        "artifact_sha256": tools.artifact_sha256,
        "provider": "Ghidra",
        "provider_version": tools.version,
        "model": model,
        "status": status,
        "issue": issue,
        "claim": claim,
        "audit": tools.audit,
        "fixture_checks": cases,
        "investigation_id": tools.investigation_id,
        "trace_id": trace.trace_id,
        "governance": governance,
        "inference_budget_used": {"attempts": trace.attempts, "output_tokens_reserved": trace.output_tokens_reserved},
        "workflow": {key: value for key, value in asdict(result).items() if key not in {"claim", "status"}},
    }
    write_ledger(output / "evidence.json", ledger, tools.evidence, metadata, verification)

    lines = ["# Shipping fee investigation", "", f"- Status: {status}",
             f"- Fixture SHA-256: `{tools.artifact_sha256}`", f"- Provider: Ghidra {tools.version}",
             f"- Model: `{model or 'deterministic report'}`", f"- Workflow: {result.mode}",
             f"- Trace: [`{trace.trace_id}`](trace.jsonl)",
             f"- Inference attempts this invocation: {result.backend_attempts} · Cache hits: {result.cache_hits}"]
    if result.checkpoint_stage:
        lines.append(f"- Checkpoint: [{result.checkpoint_stage}](checkpoint.json)")
    lines += ["", "## Finding", ""]
    if status == "paused":
        lines.append("Investigation paused. Resume this run to continue from its saved checkpoint.")
    elif issue:
        lines.append(f"Unresolved. {issue}")
    elif claim:
        references = ", ".join(f"[{item}](#{item.lower()})" for item in claim["evidence_ids"])
        lines.append(f"Orders of at least {claim['minimum_free_cents']} cents ship free. "
                     f"Smaller orders cost {claim['fee_below_minimum_cents']} cents to ship. "
                     f"The rule matched all {len(cases)} reference cases ({references}).")
    else:
        lines.append("The deterministic run records the static observations and measured cases below.")

    lines += ["", "## Fixture checks", "",
              "A separate harness compiled from the bundled source ran these cases. "
              "The executable imported into Ghidra was inspected statically.", "",
              "| Order (cents) | Expected fee | Actual fee | Result |",
              "| ---: | ---: | ---: | --- |"]
    for case in cases:
        result = "Pass" if case["passed"] else "Fail"
        lines.append(f"| {case['order_cents']} | {case['expected_fee_cents']} | "
                     f"{case['actual_fee_cents']} | {result} |")
    lines += ["", "## Cross-provider PE metadata", "", f"Status: **{verification.status}**", ""]
    for record in metadata:
        item = record.observation
        lines.append(f"- `{record.evidence_id}` · {record.provider} {record.provider_version} · "
                     f"{item.architecture}, {item.bits}-bit, image base `0x{item.image_base:x}`")
    if verification.checks:
        lines += ["", "| Field | Observations | Result |", "| --- | --- | --- |"]
        for check in verification.checks:
            values = ", ".join(f"{key} = `{value:#x}`" if check.field == "image_base" else f"{key} = `{value}`"
                               for key, value in check.values.items())
            result = "Agree" if check.matches else "Contradiction"
            lines.append(f"| {check.field} | {values} | {result} |")
        lines += ["", "Ghidra and LIEF compare PE metadata. Shipping behavior is checked by the separate fixture harness."]
    lines.extend(f"- {error}" for error in verification.errors)
    lines += ["", "## Static evidence", ""]
    for record in tools.evidence:
        item = record.observation
        lines += [f"### {record.evidence_id}", "", f"`{item.symbol}` at `0x{item.address}`", "",
                  "```c", item.decompiled_c, "```", ""]
    lines.append("The tool decisions and structured evidence are recorded in [evidence.json](evidence.json).")
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_mode(output: Path, fixture: PreparedFixture, model: LMStudio | None, mode: str,
             trace: Trace, config: GatewayConfig, *, resume: bool = False, pause_after: Stage | None = None,
             governance: dict | None = None, authorize=None) -> Result:
    run_id = trace.trace_id
    scope = Scope(run_id, fixture.artifact)
    tools = FixtureTools(fixture.artifact, fixture.version, fixture.observations, run_id)
    tools.initial_observation()
    issue, claim, paused, checkpoint = fixture.issue, None, False, None
    gateway = ModelGateway(model, config, trace, fixture.artifact, run_id, authorize) if model else None
    start = perf_counter()
    trace.emit("agent_started", mode=mode, max_attempts=config.max_attempts, max_output_tokens=config.max_output_tokens)
    if gateway is None:
        tools.apply_decision({"action": "inspect_threshold"})
    elif issue is None:
        try:
            if authorize:
                authorize()
            if mode == "supervised":
                checkpoint = Checkpoint(output / "checkpoint.json", scope, model.model, tools, resume=resume,
                                        on_save=lambda stage: trace.emit("checkpoint_saved", stage=stage))
                if resume:
                    trace.emit("checkpoint_restored", stage=checkpoint.stage)
                verdict = supervise(gateway, tools, scope, checkpoint, fixture.cases, pause_after=pause_after)
                claim, issue, paused = verdict.claim, verdict.issue, verdict.paused
            else:
                proposed = investigate(gateway, tools)
                issue = validate_rule(proposed, tools.evidence, fixture.cases)
                if issue is None:
                    claim = proposed
            if claim is not None and authorize:
                authorize()
        except (ModelError, PolicyError, GovernanceError) as exc:
            issue = str(exc)
            claim = None
    status = "paused" if paused else "unresolved" if issue else "verified" if claim else "observations_only"
    if status == "verified" and gateway:
        gateway.commit_verified()
    result = Result(mode, status, gateway.calls if gateway else 0, gateway.evidence_items_sent if gateway else 0,
                    round(perf_counter() - start, 6), claim, checkpoint.stage if checkpoint else None,
                    gateway.backend_attempts if gateway else 0, gateway.cache_hits if gateway else 0)
    for decision in tools.audit:
        trace.emit("policy_decision", **decision)
    write_outputs(output, model.model if model else None, tools, fixture, result, issue, trace, governance)
    trace.emit("outputs_written", status=status)
    return result


def run_investigation(install: Path, output: Path, model: LMStudio | None, *, ghidra_only: bool = False,
                      mode: str = "baseline", resume: bool = False, pause_after: Stage | None = None,
                      gateway_config: GatewayConfig = GatewayConfig(), governance: dict | None = None,
                      authorize=None) -> bool:
    if mode not in {"baseline", "supervised", "compare"}:
        raise ValueError("Unknown investigation workflow.")
    if mode != "baseline" and (model is None or ghidra_only):
        raise ValueError("Supervision and comparisons require a model and cross-provider verification.")
    if (resume or pause_after is not None) and mode != "supervised":
        raise ValueError("Checkpoint controls require the supervised workflow.")
    if resume and not (output / "checkpoint.json").is_file():
        raise CheckpointError("The selected directory has no checkpoint to resume.")
    output.mkdir(parents=True, exist_ok=resume)
    with run_lock(output):
        trace = Trace(output / "trace.jsonl", run_id(output))
        trace.emit("investigation_started", mode=mode, resume=resume, governance=governance)
        try:
            fixture = prepare_fixture(install, ghidra_only)
            trace.emit("fixture_prepared", artifact_sha256=fixture.artifact, metadata_status=fixture.verification.status)
            if mode == "compare":
                results = []
                for lane in ("baseline", "supervised"):
                    destination = output / lane
                    destination.mkdir()
                    with run_lock(destination):
                        branch = Trace(destination / "trace.jsonl", run_id(destination))
                        branch.emit("comparison_branch", parent_trace_id=trace.trace_id, artifact_sha256=fixture.artifact)
                        results.append(run_mode(destination, fixture, model, lane, branch,
                                                replace(gateway_config, cache_path=None), governance=governance,
                                                authorize=authorize))
                resolved = write_comparison(output, fixture.artifact, model.model, *results)
                trace.emit("comparison_written", claims_agree=resolved)
                return resolved
            result = run_mode(output, fixture, model, mode, trace, gateway_config,
                              resume=resume, pause_after=pause_after, governance=governance, authorize=authorize)
            return result.status != "unresolved"
        except (OSError, RuntimeError, ValueError) as exc:
            trace.emit("investigation_failed", error_type=type(exc).__name__)
            raise


def prepare_fixture(install: Path, ghidra_only: bool) -> PreparedFixture:
    # Keep work files private to the run. Reports contain the evidence needed after cleanup.
    with TemporaryDirectory(prefix="rex-ai-") as folder:
        work = Path(folder).resolve()
        artifact = build_fixture(work)
        ghidra = GhidraProvider(lambda: collect_ghidra(work, install))
        router = ProviderRouter((ghidra, LiefProvider(work / "shipping.exe")))
        analysis_provider = router.select(Capability.DECOMPILE_FIXTURE, FIXTURE_FORMAT)[0]
        version, observations = analysis_provider.decompile()
        cases = verify_fixture(work)
        issue = None if all(row["passed"] for row in cases) else "Fixture verification failed."
        metadata = ()
        verification = MetadataVerification("skipped")
        if not ghidra_only:
            metadata, verification = collect_metadata(router, FIXTURE_FORMAT, artifact)
            if verification.status != "corroborated" and issue is None:
                issue = ("The providers reported contradictory PE metadata."
                         if verification.status == "contradiction" else "Cross-provider PE verification is unavailable.")
        return PreparedFixture(artifact, version, observations, cases, issue, metadata, verification)


def main() -> int:
    if sys.argv[1:2] == ["bench"]:
        from .bench_cli import main as bench_main
        return bench_main(sys.argv[2:])
    if sys.argv[1:2] == ["governance"]:
        from .governance_cli import main as governance_main
        return governance_main(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"REX-AI {__version__}")
    parser.add_argument("--ghidra", type=Path, help="Ghidra installation directory; defaults to GHIDRA_INSTALL_DIR")
    parser.add_argument("--model", help="Loaded LM Studio model identifier. Omit for deterministic reporting.")
    parser.add_argument("--lm-port", type=int, default=1234, help="Loopback LM Studio port (default: 1234)")
    parser.add_argument("--output", type=Path, help="New report directory; defaults to runs/<unique identifier>")
    parser.add_argument("--ghidra-only", action="store_true", help="Run the V1 analysis without LIEF corroboration.")
    parser.add_argument("--workflow", choices=("baseline", "supervised", "compare"), default="baseline",
                        help="Use the single-agent baseline, resume-capable supervisor, or both on one fixture build.")
    parser.add_argument("--resume", action="store_true", help="Resume the supervisor in an existing --output directory.")
    parser.add_argument("--pause-after", type=Stage, choices=(Stage.DECISION, Stage.DRAFT),
                        help="Pause the supervisor after persisting this stage.")
    cache = parser.add_mutually_exclusive_group()
    cache.add_argument("--cache-db", type=Path, default=Path("runs/.model-cache.sqlite3"),
                       help="SQLite response cache (default: runs/.model-cache.sqlite3).")
    cache.add_argument("--no-cache", action="store_true", help="Bypass the model response cache.")
    parser.add_argument("--max-attempts", type=int, default=4, help="Total inference attempts per run, including retries.")
    parser.add_argument("--max-output-tokens", type=int, default=2048, help="Total reserved output tokens per run.")
    parser.add_argument("--model-retries", type=int, default=1, help="Retries per model request for transient failures.")
    parser.add_argument("--model-timeout", type=float, default=30, help="Timeout in seconds for each inference attempt.")
    parser.add_argument("--model-revision", default="", help="Cache namespace for an in-place model replacement.")
    parser.add_argument("--governance-db", type=Path, default=DEFAULT_DB, help="Local governance policy database.")
    parser.add_argument("--approval", help="Approved governance record for this model and output directory.")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("The live fixture workflow currently runs on Windows.")
    if not 1 <= args.lm_port <= 65535:
        parser.error("--lm-port must be between 1 and 65535.")
    if (args.resume or args.model) and args.output is None:
        parser.error("Model use and checkpoint resume require an explicit --output directory.")
    installed = os.environ.get("GHIDRA_INSTALL_DIR")
    install = args.ghidra or (Path(installed) if installed else None)
    if install is None:
        parser.error("Set GHIDRA_INSTALL_DIR or pass --ghidra.")
    output = args.output or args.governance_db.resolve().parent / uuid4().hex[:12]
    model = LMStudio(args.model, args.lm_port) if args.model else None
    try:
        config = GatewayConfig(None if args.no_cache else args.cache_db, args.max_attempts,
                               args.max_output_tokens, args.model_retries, args.model_timeout, args.model_revision)
        policy = Governance(args.governance_db, current_sid())
        with policy.run(output, args.model, args.lm_port, args.approval, resume=args.resume) as (output, details, check):
            resolved = run_investigation(install, output, model, ghidra_only=args.ghidra_only,
                                         mode=args.workflow, resume=args.resume, pause_after=args.pause_after,
                                         gateway_config=config, governance=details, authorize=check)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        print(f"Investigation could not finish: {exc}", file=sys.stderr)
        return 1
    print(output / ("comparison.md" if args.workflow == "compare" else "report.md"))
    return 0 if resolved else 1


if __name__ == "__main__":
    raise SystemExit(main())
