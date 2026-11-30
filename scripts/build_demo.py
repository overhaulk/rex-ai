"""Build the static demo from the two recorded public examples."""

import argparse
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_FILES = {
    "index.html": "demo/index.html",
    "style.css": "demo/style.css",
    "demo.js": "demo/demo.js",
    "evidence.json": "examples/shipping-v2/evidence.json",
    "benchmark.json": "examples/rex-bench/results.json",
}


def build(output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    if set(path.name for path in output.iterdir()) - PUBLIC_FILES.keys():
        raise ValueError("Use an empty or previously generated demo output directory.")
    for destination, source in PUBLIC_FILES.items():
        shutil.copyfile(ROOT / source, output / destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "demo")
    output = parser.parse_args().output.resolve()
    build(output)
    print(output / "index.html")
