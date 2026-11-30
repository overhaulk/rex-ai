# REX-Bench tool-selection results

- Seed: 42
- Training families: booking, shipping
- Held-out families: membership, printing
- Held-out tasks: 6

| Policy | Verified / answerable | Correct abstentions | Tool calls | Mean reward |
| --- | ---: | ---: | ---: | ---: |
| always_stop | 2 / 4 | 2 | 0 | 0.2500 |
| random | 2 / 4 | 2 | 0 | 0.2500 |
| heuristic | 4 / 4 | 2 | 2 | 0.7167 |
| learned | 4 / 4 | 2 | 2 | 0.7167 |
| uniform random (expected) | 3 / 4 | 2 | 2 | 0.4667 |

Each policy uses the same rule extractor and measured reference cases. Uniform random expectation averages over every valid action for each held-out task. Four families cover the same threshold-rule pattern, so this experiment measures tool selection within that pattern.

See [results.json](results.json) for per-task outcomes and reward values.
