# Contributing to REX-AI

Open an issue or pull request in this repository for a bug, documentation change, or reproducibility improvement. For a bug report, include the command, Python version, provider version, expected behavior, and the smallest relevant error or test result. Use the bundled fixtures when sharing evidence or logs.

## Development checks

From the repository root on Windows:

```powershell
python -m unittest discover -s tests -v
python scripts/build_demo.py
python scripts/build_release.py
python scripts/verify_release.py dist/rex-ai-0.1.0.zip
```

See the [deployment guide](docs/DEPLOYMENT.md) for live provider and model tests. If you change the benchmark, keep training and held-out families separate, record the seed, and report regressions and ties alongside improvements.

Keep commits focused on changes a reviewer can understand independently. Use the actual development dates and explain the reason for the change in the commit or pull request. Link generated results to the code and fixture that produced them.
