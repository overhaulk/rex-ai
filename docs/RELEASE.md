# REX-AI 0.1.0 Release

This release packages the Windows CLI and the V1–V6 work in a source archive. The interface is PowerShell and the human-readable outputs are Markdown reports.

| Deliverable | Location |
| --- | --- |
| Windows setup, offline replay, and live model demo | [Deployment guide](DEPLOYMENT.md) |
| Evidence-backed shipping demo | [Sample report](../examples/shipping-v2/report.md) and [evidence ledger](../examples/shipping-v2/evidence.json) |
| Baseline versus supervisor demo | [Workflow comparison](../examples/workflow-v3/comparison.md) |
| Benchmark methodology and results | [Benchmark report](../examples/rex-bench/report.md) and [per-task results](../examples/rex-bench/results.json) |
| Source and runtime license inventory | [Third-party notices](../THIRD_PARTY_NOTICES.md) |

## Build and verify the release

Run the local tests and build the archive from the repository root:

```powershell
python -m unittest discover -s tests -v
python .\scripts\build_release.py
```

The build writes `dist/rex-ai-0.1.0.zip` and its SHA-256 sidecar. The archive includes a per-file SHA-256 manifest. The builder uses fixed entry timestamps and sorted paths. The archive excludes local runtime state and dependencies, including policy databases, credentials, model weights, and compiled fixture executables.

For distribution, verify the checksum, run the deployment guide from a fresh extraction, and attach the archive and checksum to the same release. Use `v0.1.0` for a Git tag when publishing from a committed repository.
