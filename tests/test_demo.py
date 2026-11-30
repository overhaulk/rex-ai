import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from unittest import TestCase


ROOT = Path(__file__).resolve().parents[1]
BUILD = runpy.run_path(str(ROOT / "scripts" / "build_demo.py"))["build"]


class DemoBuildTests(TestCase):
    def test_only_public_snapshots_ship_with_demo(self):
        with TemporaryDirectory() as folder:
            output = Path(folder)
            BUILD(output)
            self.assertEqual({path.name for path in output.iterdir()},
                             {"index.html", "style.css", "demo.js", "evidence.json", "benchmark.json"})
            evidence = json.loads((output / "evidence.json").read_text(encoding="utf-8"))
            results = json.loads((output / "benchmark.json").read_text(encoding="utf-8"))
            self.assertEqual(evidence["status"], "verified")
            self.assertEqual(set(evidence["claim"]["evidence_ids"]), {"E1", "E2"})
            self.assertEqual(results["holdout_tasks"], 6)

    def test_existing_unrelated_files_are_preserved(self):
        with TemporaryDirectory() as folder:
            output = Path(folder)
            original = output / "unexpected.json"
            original.write_text("{\"example\": true}")
            with self.assertRaises(ValueError):
                BUILD(output)
            self.assertTrue(original.is_file())
