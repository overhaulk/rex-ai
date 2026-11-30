from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep
from unittest import TestCase, skipUnless
from unittest.mock import patch

from rex_ai.worker import run_isolated


@skipUnless(os.name == "nt", "Windows Job Objects are required")
class WorkerTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()

    def test_worker_has_scoped_working_directory_and_scrubbed_environment(self):
        code = ("import os; from pathlib import Path; "
                "Path('observed.txt').write_text(str(Path.cwd()) + '\\n' + os.environ['TEMP'] + '\\n' "
                "+ str('REX_TEST_SECRET' in os.environ))")
        with patch.dict(os.environ, {"REX_TEST_SECRET": "private fixture credential"}), (self.root / "worker.log").open("wb") as log:
            run_isolated([sys.executable, "-I", "-c", code], self.root, log, 5)
        cwd, temp, saw_secret = (self.root / "observed.txt").read_text().splitlines()
        self.assertEqual(Path(cwd), self.root)
        self.assertEqual(Path(temp).parent.parent, self.root)
        self.assertEqual(saw_secret, "False")

    def test_timeout_terminates_grandchildren(self):
        descendant = ("import time; from pathlib import Path; "
                      "Path('started').touch(); time.sleep(3); Path('escaped').touch()")
        parent = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-I', '-c', {descendant!r}]); time.sleep(30)"
        with (self.root / "worker.log").open("wb") as log, self.assertRaises(subprocess.TimeoutExpired):
            run_isolated([sys.executable, "-I", "-c", parent], self.root, log, 2)
        self.assertTrue((self.root / "started").exists())
        sleep(2)
        self.assertFalse((self.root / "escaped").exists())
