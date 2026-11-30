# REX-AI

**REX-AI is a governed Windows CLI that checks whether an AI explanation of a compiled program holds up against real evidence.** The demo inspects a bundled shipping-fee executable, traces the finding to two Ghidra observations, and checks the result against independently measured behavior.

[Browser demo](https://overhaulk.github.io/rex-ai/) · [Windows release](https://github.com/overhaulk/rex-ai/releases) · [Actions](https://github.com/overhaulk/rex-ai/actions) · [Deployment guide](docs/DEPLOYMENT.md)

## Try it

The browser demo lets you switch between recorded Ghidra observations and compare benchmark policies. For a local test, open the source checkout on Windows with Python 3.12+ and run:

```powershell
.\scripts\demo.ps1 -Mode Replay
```

Replay initializes a local workspace and reproduces the benchmark from the recorded evidence. The live fixture demo adds MinGW GCC, Ghidra, Java, and LIEF. The supervised agent demo uses a separately installed LM Studio model and a time-limited local approval. [Run the live demos](docs/DEPLOYMENT.md).

## What the project verifies

1. Headless Ghidra reads two functions from a compiled C fixture. LIEF independently checks PE metadata.
2. The local LM Studio agent can request the second observation. The supervisor saves checkpoints and keeps retrieval scoped to the run.
3. Python compares the proposed rule with the output of a separate fixture harness. The resulting report links the rule to the evidence IDs.

The verified sample found that orders of **$50.00 or more ship free** and smaller orders cost **$5.99** to ship. The sample includes measurements at $49.99 and $50.00, where an off-by-one mistake would change the result. [Sample report](examples/shipping-v2/report.md) · [Evidence ledger](examples/shipping-v2/evidence.json).

## Evaluation

REX-Bench contains **12 tasks across four self-authored fixture families** and **48 measured input/output cases**. Shipping and booking are training families. Membership and printing are held out. Each policy sees the same initial evidence and can inspect an authorized helper or stop.

| Policy | Verified / answerable | Correct abstentions | Tool calls |
| --- | ---: | ---: | ---: |
| Always stop | 2 / 4 | 2 | 0 |
| Uniform random, expected | 3 / 4 | 2 | 2 |
| Heuristic | 4 / 4 | 2 | 2 |
| Learned table | 4 / 4 | 2 | 2 |

The learned policy tied the heuristic. All families share a threshold-rule pattern, so the result measures tool selection within that pattern. A separate single-fixture experiment found that both agent workflows produced the same verified rule with two model calls each. [Benchmark method and raw results](examples/rex-bench/report.md) · [Environment snapshot](rex_ai/assets/bench_environments.json) · [Agent comparison](examples/workflow-v3/comparison.md).

## Code and deployment

| Path | Contents |
| --- | --- |
| [`rex_ai/`](rex_ai/) | Python package, provider adapters, gateway, supervisor, governance, and bundled fixture sources |
| [`tests/`](tests/) | Unit and integration tests for evidence, policy, recovery, benchmark replay, and Windows worker limits |
| [`scripts/`](scripts/) | PowerShell demos, static site build, source packaging, and release verification |
| [`demo/`](demo/) | Browser explorer for the released evidence and benchmark records |

**Stack:** Python, C, Java, Ghidra, LIEF, SQLite, LM Studio, PowerShell, and GitHub Actions. The Windows release runs locally. GitHub Pages serves the recorded demo and needs no analysis backend. [Architecture](docs/ARCHITECTURE.md) · [Publisher instructions](docs/PUBLISHING.md).

## Scope and next steps

The CLI analyzes the bundled Windows fixture. The benchmark replays its own recorded fixtures. Windows Job Objects limit worker resources while workers retain the host account's filesystem and network permissions. The next research step is to add structurally different fixtures and evaluate the policy on a larger held-out suite.

[Contributing](CONTRIBUTING.md) · [MIT license](LICENSE) · [Third-party licenses](THIRD_PARTY_NOTICES.md) · [Changelog](CHANGELOG.md)

The project credits [morluto/rea](https://github.com/morluto/rea) as an architectural reference.

## Development and verification

Codex assisted with implementation, tests and release documentation. The first public import contains the assembled project. For a review of process limits, follow the [Windows worker implementation](rex_ai/worker.py) from process creation through assignment and cleanup. The [test suite](tests/) and the [recorded demo](https://overhaulk.github.io/rex-ai/) provide separate ways to inspect the behavior.
