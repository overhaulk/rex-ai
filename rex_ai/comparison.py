"""Measure and compare the two agent workflows on the same fixture."""

from dataclasses import asdict, dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class Result:
    mode: str
    status: str
    model_calls: int
    evidence_items_sent: int
    agent_seconds: float
    claim: dict | None
    checkpoint_stage: str | None = None
    backend_attempts: int = 0
    cache_hits: int = 0


def write_comparison(directory: Path, artifact: str, model: str, baseline: Result, supervised: Result) -> bool:
    both_verified = baseline.status == supervised.status == "verified"
    amounts = ("minimum_free_cents", "fee_below_minimum_cents")
    agree = None
    if both_verified and baseline.claim is not None and supervised.claim is not None:
        agree = all(baseline.claim[key] == supervised.claim[key] for key in amounts)
    data = {"fixture": "shipping", "artifact_sha256": artifact, "model": model,
            "claims_agree": agree, "results": [asdict(baseline), asdict(supervised)]}
    (directory / "comparison.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    lines = ["# Agent workflow comparison", "", f"- Fixture SHA-256: `{artifact}`", f"- Model: `{model}`", "",
             "| Workflow | Status | Model requests | Inference attempts | Evidence items sent | Agent phase (s) |",
             "| --- | --- | ---: | ---: | ---: | ---: |"]
    for item in (baseline, supervised):
        lines.append(f"| [{item.mode}]({item.mode}/report.md) | {item.status} | {item.model_calls} | "
                     f"{item.backend_attempts} | {item.evidence_items_sent} | {item.agent_seconds:.3f} |")
    comparison = {True: "Both workflows returned the same verified rule.",
                  False: "The verified rules differed.", None: "One or both workflows could not verify a rule."}
    lines += ["", comparison[agree], "",
              "Both workflows used the same build, provider observations, fixture checks, and model. "
              "The baseline ran first with response caching disabled for both workflows. "
              "Times exclude fixture preparation and describe one trial on one fixture."]
    (directory / "comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return agree is True
