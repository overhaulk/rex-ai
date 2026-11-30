# Agent workflow comparison

- Fixture SHA-256: `b61ed5f7215c5e1419c18e78202705b54ff8a43b168032af0a4f1415eb72126b`
- Model: `rex-qwen25`

| Workflow | Status | Model calls | Evidence items sent | Agent phase (s) |
| --- | --- | ---: | ---: | ---: |
| [baseline](baseline/report.md) | verified | 2 | 3 | 0.879 |
| [supervised](supervised/report.md) | verified | 2 | 3 | 0.954 |

Both workflows returned the same verified rule.

Both workflows used the same build, provider observations, fixture checks, and model. The baseline ran first. Times exclude fixture preparation and describe one trial on one fixture.
