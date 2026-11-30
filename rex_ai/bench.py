"""Capture and replay REX-Bench's controlled threshold-rule tasks."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from enum import StrEnum
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
import shutil
from statistics import mean
from tempfile import TemporaryDirectory

from .fixture import ASSETS, build_fixture, collect_ghidra, run_checked


@dataclass(frozen=True)
class TaskSpec:
    family: str
    variant: str
    minimum: int
    fee: int

    @property
    def name(self) -> str:
        return f"{self.family}_{self.variant}"

    @property
    def totals(self) -> tuple[int, ...]:
        return (0, self.minimum - 1, self.minimum, self.minimum + 1)


SPECS = (
    TaskSpec("shipping", "inline", 3500, 499), TaskSpec("shipping", "helper", 5000, 599),
    TaskSpec("shipping", "limited", 7500, 799), TaskSpec("booking", "inline", 1200, 225),
    TaskSpec("booking", "helper", 2400, 450), TaskSpec("booking", "limited", 3600, 675),
    TaskSpec("membership", "inline", 8200, 1099), TaskSpec("membership", "helper", 9600, 1399),
    TaskSpec("membership", "limited", 11200, 1599), TaskSpec("printing", "inline", 1600, 199),
    TaskSpec("printing", "helper", 2800, 325), TaskSpec("printing", "limited", 4000, 525),
)
TRAIN_FAMILIES = frozenset({"shipping", "booking"})
DATASET = Path(__file__).resolve().with_name("assets") / "bench_environments.json"
NUMBER = r"(?:0[xX][0-9a-fA-F]+|\d+)"


def source_digest() -> str:
    source = (ASSETS / "bench_fixture.c").read_text(encoding="utf-8")
    return sha256(source.encode()).hexdigest()


def capture(install: Path) -> dict:
    with TemporaryDirectory(prefix="rex-bench-") as folder:
        work = Path(folder).resolve()
        artifact = build_fixture(work, benchmark=True)
        version, observations, metadata = collect_ghidra(work, install, benchmark=True)
        compiler = shutil.which("gcc")
        if compiler is None:
            raise RuntimeError("GCC is required to capture benchmark environments.")
        compiler_version = run_checked([compiler, "--version"], work, "gcc-version", 5).splitlines()[0]
        run_checked([compiler, "-std=c11", "-O0", "-DREX_VERIFY", "bench_fixture.c", "-o", "verify.exe"],
                    work, "build-benchmark-verifier", 30)
        inputs = [(index, total) for index, spec in enumerate(SPECS) for total in spec.totals]
        output = run_checked([str(work / "verify.exe"), *(str(n) for pair in inputs for n in pair)],
                             work, "verify-benchmark", 5)
        cases = [[] for _ in SPECS]
        for (index, total), actual in zip(inputs, map(int, output.splitlines()), strict=True):
            spec = SPECS[index]
            expected = spec.fee if total < spec.minimum else 0
            if actual != expected:
                raise RuntimeError(f"Reference case failed for {spec.name} at {total} cents.")
            cases[index].append({"total": total, "fee": actual})
        tasks = []
        for spec, measured in zip(SPECS, cases, strict=True):
            initial = observations[f"bench_{spec.name}_fee"]
            helper = observations[f"bench_{spec.name}_threshold"] if spec.variant != "limited" else None
            tasks.append({"id": spec.name, "family": spec.family,
                          "split": "train" if spec.family in TRAIN_FAMILIES else "holdout",
                          "initial": asdict(initial), "helper": asdict(helper) if helper else None,
                          "cases": measured})
        return {"schema_version": 1, "source_sha256": source_digest(), "artifact_sha256": artifact,
                "compiler": compiler_version, "provider": "Ghidra", "provider_version": version,
                "binary": asdict(metadata), "tasks": tasks}


class Action(StrEnum):
    STOP = "stop"
    INSPECT_HELPER = "inspect_helper"


@dataclass(frozen=True)
class State:
    initial_code: str
    helper_allowed: bool

    @property
    def features(self) -> tuple[bool, bool]:
        return bool(re.search(r"\bbench_\w+_threshold\s*\(", self.initial_code)), self.helper_allowed

    @property
    def actions(self) -> tuple[Action, ...]:
        return (Action.STOP, Action.INSPECT_HELPER) if self.helper_allowed else (Action.STOP,)


@dataclass(frozen=True)
class Episode:
    task: str
    action: Action
    status: str
    tool_calls: int
    reward: float
    answerable: bool


def extract_rule(initial: str, helper: str | None) -> tuple[int, int] | None:
    condition = re.search(r"\bif\s*\(\s*\w+\s*(<=|>=|<|>)\s*(\w+)\s*\)", initial)
    fees = {int(value, 0) for value in re.findall(rf"(?:=|\breturn)\s*({NUMBER})\s*;", initial)} - {0}
    if condition is None or len(fees) != 1:
        return None
    operator, operand = condition.groups()
    if helper is not None and not re.fullmatch(NUMBER, operand):
        returned = re.search(rf"\breturn\s+({NUMBER})\s*;", helper)
        if not returned or not re.search(rf"\b{re.escape(operand)}\s*=\s*bench_\w+_threshold\s*\(", initial):
            return None
        operand = returned[1]
    if not re.fullmatch(NUMBER, operand):
        return None
    return int(operand, 0) + (operator in {"<=", ">"}), fees.pop()


@dataclass(frozen=True)
class ReplayEnvironment:
    task: str
    state: State
    helper: str | None
    cases: tuple[tuple[int, int], ...]

    def step(self, action: Action) -> Episode:
        answerable = not self.state.features[0] or self.state.helper_allowed
        if action not in self.state.actions:
            return Episode(self.task, action, "denied", 1, -1.1, answerable)
        calls = int(action == Action.INSPECT_HELPER)
        rule = extract_rule(self.state.initial_code, self.helper if calls else None)
        if rule is None:
            status, score = "unresolved", -0.5 if answerable else 0.25
        else:
            minimum, fee = rule
            matches = all((fee if total < minimum else 0) == observed for total, observed in self.cases)
            status, score = ("verified", 1.0) if matches else ("incorrect", -1.0)
        return Episode(self.task, action, status, calls, round(score - 0.1 * calls, 2), answerable)


def load_environments(path: Path) -> tuple[dict, list[ReplayEnvironment], list[ReplayEnvironment]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["schema_version"] != 1 or data["source_sha256"] != source_digest():
        raise ValueError("Benchmark snapshot does not match the bundled source and schema.")
    if not re.fullmatch(r"[a-f0-9]{64}", data["artifact_sha256"]) or data["provider"] != "Ghidra":
        raise ValueError("Benchmark artifact provenance is invalid.")
    train, holdout = [], []
    for spec, row in zip(SPECS, data["tasks"], strict=True):
        split = "train" if spec.family in TRAIN_FAMILIES else "holdout"
        helper = row["helper"]
        symbol = f"bench_{spec.name}"
        if (row["id"], row["family"], row["split"], row["initial"]["symbol"]) != (
                spec.name, spec.family, split, symbol + "_fee"):
            raise ValueError(f"Invalid task scope for {spec.name}.")
        if (helper is not None) != (spec.variant != "limited") or (helper and helper["symbol"] != symbol + "_threshold"):
            raise ValueError(f"Invalid helper scope for {spec.name}.")
        cases = tuple((case["total"], case["fee"]) for case in row["cases"])
        if cases != tuple((total, spec.fee if total < spec.minimum else 0) for total in spec.totals):
            raise ValueError(f"Invalid measured cases for {spec.name}.")
        state = State(row["initial"]["decompiled_c"], helper is not None)
        env = ReplayEnvironment(spec.name, state, helper["decompiled_c"] if helper else None, cases)
        if state.features != (spec.variant != "inline", spec.variant != "limited"):
            raise ValueError(f"Unexpected Ghidra evidence shape for {spec.name}.")
        reference_action = Action.INSPECT_HELPER if spec.variant == "helper" else Action.STOP
        expected_status = "unresolved" if spec.variant == "limited" else "verified"
        if env.step(reference_action).status != expected_status:
            raise ValueError(f"Recorded evidence cannot reproduce {spec.name}.")
        (train if split == "train" else holdout).append(env)
    return data, train, holdout


def learn(train: list[ReplayEnvironment]) -> dict[tuple[bool, bool], dict[Action, float]]:
    samples = defaultdict(list)
    for env in train:
        for action in env.state.actions:
            samples[env.state.features, action].append(env.step(action).reward)
    table = defaultdict(dict)
    for (features, action), rewards in samples.items():
        table[features][action] = mean(rewards)
    return dict(table)


def evaluate(path: Path, seed: int, *, learned: bool) -> dict:
    data, train, holdout = load_environments(path)
    rng = Random(seed)
    policies = {"always_stop": lambda state: Action.STOP, "random": lambda state: rng.choice(state.actions),
                "heuristic": lambda state: Action.INSPECT_HELPER if all(state.features) else Action.STOP}
    table = learn(train) if learned else {}
    if learned:
        def choose_learned(state):
            rewards = table.get(state.features, {})
            return max(state.actions, key=lambda action: rewards.get(action, float("-inf")))
        policies["learned"] = choose_learned

    results = []
    for name, policy in policies.items():
        episodes = [env.step(policy(env.state)) for env in holdout]
        results.append({"policy": name, "verified": sum(item.status == "verified" for item in episodes),
                        "answerable": sum(item.answerable for item in episodes),
                        "correct_abstentions": sum(not item.answerable and item.status == "unresolved" for item in episodes),
                        "tool_calls": sum(item.tool_calls for item in episodes),
                        "mean_reward": round(mean(item.reward for item in episodes), 4),
                        "episodes": [asdict(item) for item in episodes]})
    random_options = [tuple(env.step(action) for action in env.state.actions) for env in holdout]
    random_expected = {
        "verified": sum(mean(item.status == "verified" for item in options) for options in random_options),
        "answerable": sum(options[0].answerable for options in random_options),
        "correct_abstentions": sum(mean(not item.answerable and item.status == "unresolved" for item in options)
                                  for options in random_options),
        "tool_calls": sum(mean(item.tool_calls for item in options) for options in random_options),
        "mean_reward": round(mean(mean(item.reward for item in options) for options in random_options), 4),
    }
    normalized = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return {"schema_version": 1, "seed": seed, "dataset_sha256": sha256(normalized).hexdigest(),
            "artifact_sha256": data["artifact_sha256"], "provider_version": data["provider_version"],
            "train_families": sorted(TRAIN_FAMILIES),
            "holdout_families": sorted({spec.family for spec in SPECS} - TRAIN_FAMILIES),
            "train_tasks": len(train), "holdout_tasks": len(holdout),
            "learned_rewards": [{"features": list(features), "rewards": rewards} for features, rewards in table.items()],
            "results": results, "uniform_random_expectation": random_expected}


def write_results(output: Path, results: dict) -> None:
    (output / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n")
    lines = ["# REX-Bench tool-selection results", "", f"- Seed: {results['seed']}",
             f"- Training families: {', '.join(results['train_families'])}",
             f"- Held-out families: {', '.join(results['holdout_families'])}",
             f"- Held-out tasks: {results['holdout_tasks']}", "",
             "| Policy | Verified / answerable | Correct abstentions | Tool calls | Mean reward |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for row in results["results"]:
        lines.append(f"| {row['policy']} | {row['verified']} / {row['answerable']} | {row['correct_abstentions']} | "
                     f"{row['tool_calls']} | {row['mean_reward']:.4f} |")
    row = results["uniform_random_expectation"]
    lines.append(f"| uniform random (expected) | {row['verified']:g} / {row['answerable']} | "
                 f"{row['correct_abstentions']:g} | {row['tool_calls']:g} | {row['mean_reward']:.4f} |")
    lines += ["", "Each policy uses the same rule extractor and measured reference cases. Uniform random expectation "
              "averages over every valid action for each held-out task. Four families cover the same threshold-rule "
              "pattern, so this experiment measures tool selection within that pattern.", "",
              "See [results.json](results.json) for per-task outcomes and reward values."]
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
