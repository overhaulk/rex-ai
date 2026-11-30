# REX-AI

REX-AI is a local Windows CLI that explains the shipping-fee rule in a bundled C fixture. Ghidra and LIEF independently inspect the Portable Executable (PE) metadata. An optional local LM Studio agent proposes the shipping rule from Ghidra evidence, and a separate fixture harness checks the proposed behavior.

**Release 0.1.0** · [Windows deployment and demos](docs/DEPLOYMENT.md) · [Release notes and package build](docs/RELEASE.md) · [License inventory](THIRD_PARTY_NOTICES.md)

See the [V2 sample report](examples/shipping-v2/report.md) and its [evidence ledger](examples/shipping-v2/evidence.json), or the [original V1 report](examples/shipping/report.md).

## V6 REX-Bench

REX-Bench replays 12 tasks drawn from four bundled threshold-rule families. The fixture is compiled and inspected with Ghidra. A separately compiled harness measures four input/output cases per task. The [snapshot](rex_ai/assets/bench_environments.json) records the executable hash, source hash, compiler, Ghidra version, scoped observations, and measured cases.

Initialize workspace governance once, then run the offline experiment. It uses the recorded environment and does not require LM Studio or a live analysis tool:

```powershell
python -m rex_ai bench run --seed 42 --learned --output runs/research-demo
```

Omit `--learned` to run the always-stop, seeded-random, and heuristic baselines. The optional learner fits a table of mean rewards for each action from the shipping and booking families, then chooses actions on held-out membership and printing tasks. Each policy gets the same initial evidence and sees whether a helper observation is allowed. Inspecting an unnecessary helper costs reward, and the task can remain unresolved when the helper is withheld. All policies use the same rule extractor and measured checks. [Recorded results](examples/rex-bench/report.md).

To regenerate the snapshot with MinGW GCC and Ghidra, run the following. Use fresh output directories for capture and replay:

```powershell
python -m rex_ai bench capture --output runs/research-capture
python -m rex_ai bench run --dataset runs/research-capture/environments.json --seed 42 --learned --output runs/research-replay
```

Replay writes `report.md` and `results.json`, including per-task actions, outcomes, tool calls, and rewards. Alongside the seeded random run, the report gives the exact expected random result over the valid actions. The benchmark uses one rule pattern across all four families. Its results describe tool selection on these controlled tasks.

## V5 workspace governance

Initialize the policy once from the Windows account that will own this workspace:

```powershell
python -m rex_ai governance init
```

| Role | Allowed actions |
| --- | --- |
| Owner | Run investigations, request and review approvals, inspect the audit, assign roles, and apply retention. |
| Analyst | Run investigations and request approval for local model use. |
| Reviewer | Approve or revoke model access and inspect the audit. |

The CLI reads the current Windows account SID from its process token. An owner can use `python -m rex_ai governance role SID analyst` or `reviewer` to enroll another Windows account, and `governance role SID none` to remove its role. `governance whoami` shows the SID for the current account. A solo owner can request and approve their own run. An analyst needs a reviewer or owner to approve their request.

For each model-enabled investigation, reserve a new output directory directly under `runs` and get a time-limited approval before starting:

```powershell
$Run = 'runs/shipping-demo'
$Approval = python -m rex_ai governance request --model rex-qwen25 --output $Run
python -m rex_ai governance approve $Approval --minutes 60
.\.venv\Scripts\python.exe -m rex_ai --model rex-qwen25 --workflow supervised --output $Run --approval $Approval
```

The record binds approval to that account, run, model identifier, and loopback port. For a custom port, pass `--lm-port` to both the request and the run. Use the same approval for resume while it is valid, or request a fresh one for the same directory. `governance revoke ID` blocks subsequent model requests, including retries and cache hits. The evidence ledger records the approval ID and role. `governance audit` shows approvals, role changes, and allowed or denied run decisions.

To preview report retention, run `python -m rex_ai governance retention --days 30`. An owner can add `--apply` to remove eligible registered runs and old expired or pending approvals. The operation skips active runs, links, and junctions. Unregistered folders and the audit are preserved.

GCC, Ghidra, LIEF, and the fixture harness run in Windows Job Objects with a per-tool timeout, a 4 GiB process-tree commit limit, and a 24-process ceiling. Each worker gets a temporary profile and an allowlisted environment. These are resource controls for the bundled fixture. Worker filesystem and network access still follow the Windows account, so protect the workspace and governance database with Windows permissions when sharing it.

## V4 model gateway

The gateway sends model requests to LM Studio on `127.0.0.1`. It writes `trace.jsonl` for each investigation. The report and evidence ledger carry the same trace ID. Each model request has a span ID, and every backend attempt has an ID sent to LM Studio in `X-REX-Attempt-ID` along with `X-REX-Trace-ID`. Trace events record timing, cache activity, policy decisions, checkpoint transitions, and quota reservations. Prompts and model response bodies stay out of the trace.

The local SQLite cache defaults to `runs/.model-cache.sqlite3`. It keys responses on the exact request, the loaded model identity and configuration returned by LM Studio, and the fixture and provider evidence. A run adds its new responses to the cache after verification. Entries expire after 24 hours, and the database keeps up to 512 entries. Use `--no-cache` to bypass it, `--cache-db` for a different file, and `--model-revision` to distinguish model weights replaced in place under the same server identifier. If LM Studio cannot identify the loaded instance, the gateway proceeds without caching. The baseline comparison always bypasses the cache.

Each run defaults to four inference attempts, 2,048 reserved output tokens, and one retry per request for transient failures. Every dispatched attempt, including a retry or timeout, reserves 512 output tokens. Exact cache hits spend zero inference attempts or output tokens. The gateway also limits the serialized request to 32 KiB. Change the limits with `--max-attempts`, `--max-output-tokens`, `--model-retries`, or `--model-timeout`.

The supervisor retains its last completed checkpoint if a request fails or the quota is exhausted. Resume the same output folder after the server recovers or after raising the configured ceiling. The prior attempts still count toward the run's limit. For example, get an approval for a fresh `$Run` and start with a one-attempt budget:

```powershell
.\.venv\Scripts\python.exe -m rex_ai --model rex-qwen25 --workflow supervised --no-cache --max-attempts 1 --output $Run --approval $Approval
.\.venv\Scripts\python.exe -m rex_ai --model rex-qwen25 --workflow supervised --no-cache --max-attempts 2 --output $Run --approval $Approval --resume
```

## V3 supervisor and baseline comparison

Run both agent workflows on one fixture build with a loaded LM Studio model and an approval for a fresh `$Run`:

```powershell
.\.venv\Scripts\python.exe -m rex_ai --model rex-qwen25 --workflow compare --output $Run --approval $Approval
```

The comparison runs the original single-agent workflow first, then the supervisor with the same model, Ghidra evidence, and fixture tests. It saves `comparison.md`, `comparison.json`, and both investigation reports. It compares the verified rule, model calls, evidence items sent, and agent-phase time. See the [recorded V3 comparison](examples/workflow-v3/comparison.md). One fixture run is a functional comparison. Timings are descriptive because the runs are sequential and the model may already be warm.

Run the supervisor by itself, or pause it after `decision` or `draft` to inspect and resume the checkpoint:

```powershell
.\.venv\Scripts\python.exe -m rex_ai --model rex-qwen25 --workflow supervised --output $Run --approval $Approval --pause-after decision
.\.venv\Scripts\python.exe -m rex_ai --model rex-qwen25 --workflow supervised --output $Run --approval $Approval --resume
```

Use a new `--output` folder for the first command and the same folder for the resume command. The supervisor saves `checkpoint.json` before the first model call and after the decision, draft, and review. On resume, it rebuilds the fixture and rechecks provider metadata and reference cases. It then checks that the fixture hash, Ghidra observations, investigation, and model match the checkpoint before reusing saved model output. The checkpoint included with the sample is a record of that run.

The retriever serves only observations released by policy for the current investigation and artifact. The deterministic verifier checks the claim against that scoped evidence and the measured cases. A checkpoint at `draft` can be reviewed without another model call. The baseline remains the default when `--workflow` is omitted.

## Requirements

- Windows x64 and 64-bit Python 3.12 or newer for the pinned LIEF wheel. The Ghidra-only mode also supports Python 3.11.
- MinGW GCC on `PATH`, with `gcc --version` working. The fixture uses the target architecture of the installed Windows compiler.
- Ghidra and its required JDK. Set `GHIDRA_INSTALL_DIR` to the extracted Ghidra directory or pass `--ghidra` to the CLI.
- For model mode, LM Studio with a model that supports structured JSON. The API must listen on Windows loopback. Ghidra, the JDK, GCC, LM Studio, and model weights are installed separately.

[Ghidra installation](https://github.com/NationalSecurityAgency/ghidra#install) · [LM Studio structured output](https://lmstudio.ai/docs/developer/openai-compat/structured-output)

## Run the investigation

From the project directory in PowerShell, create a virtual environment, install the V2 dependency, and run the deterministic demo after initializing workspace governance:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m rex_ai
```

For the full agent demo, download [Qwen2.5-1.5B-Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF) in LM Studio. Load it with the identifier `rex-qwen25`, then start the local server. If using the CLI, pass the model key shown by `lms ls`:

```powershell
lms load YOUR_MODEL_KEY --identifier rex-qwen25 --context-length 4096
lms server start --bind 127.0.0.1 --port 1234
```

Run the model-enabled command in the V5 instructions after loading the model.

Use `lms ps` to check your loaded model identifier, `--lm-port` for a different loopback port, and `--output` to choose a new report directory. The CLI prints the report's location and writes `report.md` and `evidence.json` there. An unresolved run exits with code `1`. Use `python -m rex_ai --ghidra-only` to run the V1 path without installing LIEF.

## How V2 works

1. Build and hash the bundled Windows PE fixture. The router selects Ghidra for decompilation and both Ghidra and LIEF for PE metadata. Both providers inspect the same file. Ghidra's first pass collects function and metadata observations together.
2. Compare CPU family, bitness, and image base. Agreement is recorded as corroboration. Disagreement or provider failure leaves the V2 run unresolved and preserves the available evidence.
3. When the checks pass, the model gets the fee observation and can request the threshold observation once. Python checks the request, and the model returns the fee, threshold, and evidence IDs. A separate harness compiled from the bundled source measures the reference cases. Python checks the proposed rule against those cases and validates the citations.
4. Export the Markdown report and versioned JSON ledger. The ledger records the artifact hash, provider versions, observations, field comparisons, and policy decisions. Deterministic mode records the comparisons and fixture results without a model claim.

The analysis executable is inspected statically. Only the separate harness built from the bundled fixture code is run. V1 covers this fixture and these reference cases.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The automated tests cover provider routing, evidence verification, approvals, role separation, retention, worker timeouts, and benchmark replay. Run the governed CLI with Ghidra, LIEF and LM Studio to reproduce the live investigation check.

## Credit

[morluto/rea](https://github.com/morluto/rea) inspired this independent implementation. The project source uses the MIT license.
