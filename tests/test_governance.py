from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from rex_ai.governance import DAY, Governance, GovernanceError


class GovernanceTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.db = self.root / "policy.sqlite3"
        self.owner = Governance(self.db, "S-1-5-21-1")
        self.analyst = Governance(self.db, "S-1-5-21-2")
        self.reviewer = Governance(self.db, "S-1-5-21-3")
        self.unlisted = Governance(self.db, "S-1-5-21-4")
        self.owner.initialize()
        self.owner.grant(self.analyst.actor, "analyst")
        self.owner.grant(self.reviewer.actor, "reviewer")
        self.output = self.root / "shipping-run"

    def test_roles_are_distinct_and_policy_initialization_cannot_be_replaced(self):
        with self.assertRaisesRegex(GovernanceError, "already initialized"):
            self.unlisted.initialize()
        with self.assertRaisesRegex(GovernanceError, "retain at least one owner"):
            self.owner.grant(self.owner.actor, "none")
        with self.assertRaises(GovernanceError):
            self.analyst.grant(self.unlisted.actor, "owner")
        for restricted in (self.reviewer, self.unlisted):
            with self.subTest(account=restricted.actor), self.assertRaises(GovernanceError):
                with restricted.run(self.output, None, 1234, None, resume=False):
                    self.fail("Denied role entered the investigation")
        self.assertFalse(self.output.exists())
        self.assertIn("denied", {record["result"] for record in self.reviewer.audit()})

    def test_approval_binds_account_run_model_port_and_expiry(self):
        with patch("rex_ai.governance.time", return_value=1000):
            identifier = self.analyst.request(self.output, "model", 1234)
            with self.assertRaises(GovernanceError):
                self.analyst.review(identifier, 1)
            with self.assertRaises(GovernanceError):
                with self.analyst.run(self.output, "model", 1234, identifier, resume=False):
                    self.fail("Pending approval entered the investigation")
            self.reviewer.review(identifier, 1)
        for actor, output, model, port, moment in (
            (self.owner, self.output, "model", 1234, 1001),
            (self.analyst, self.root / "other-run", "model", 1234, 1001),
            (self.analyst, self.output, "other-model", 1234, 1001),
            (self.analyst, self.output, "model", 4321, 1001),
            (self.analyst, self.output, "model", 1234, 1060),
        ):
            with self.subTest(output=output, model=model, port=port, moment=moment), \
                    patch("rex_ai.governance.time", return_value=moment), self.assertRaises(GovernanceError):
                with actor.run(output, model, port, identifier, resume=False):
                    self.fail("Approval granted outside its scope")

        with patch("rex_ai.governance.time", return_value=1001):
            with self.analyst.run(self.output, "model", 1234, identifier, resume=False) as (_, details, check):
                self.assertEqual(details, {"role": "analyst", "approval_id": identifier})
                check()
                self.reviewer.review(identifier, None)
                with self.assertRaises(GovernanceError):
                    check()

    def test_retention_preview_and_apply_are_limited_to_expired_registered_runs(self):
        with patch("rex_ai.governance.time", return_value=1000):
            with self.analyst.run(self.output, None, 1234, None, resume=False):
                self.output.mkdir()
                (self.output / "report.md").write_text("fixture result")
        unregistered = self.root / "keep-me"
        unregistered.mkdir()
        with patch("rex_ai.governance.time", return_value=1000 + 3 * DAY):
            recent = self.root / "recent"
            with self.analyst.run(recent, None, 1234, None, resume=False):
                recent.mkdir()
            with self.assertRaises(GovernanceError):
                self.analyst.retention(2, apply=True)
            self.assertEqual(self.owner.retention(2, apply=False), [{"name": self.output.name, "status": "eligible"}])
            self.assertTrue(self.output.is_dir())
            self.assertEqual(self.owner.retention(2, apply=True), [{"name": self.output.name, "status": "retired"}])
        self.assertFalse(self.output.exists())
        self.assertTrue(unregistered.is_dir())
        self.assertTrue(recent.is_dir())

    def test_run_paths_reject_nested_external_and_redirected_targets(self):
        for path in (self.root / ".private", self.root / "nested" / "run", self.root.parent / "outside"):
            with self.subTest(path=path), self.assertRaises(GovernanceError):
                self.owner.request(path, "model", 1234)
        with patch("rex_ai.governance.is_redirect", return_value=True), self.assertRaises(GovernanceError):
            self.owner.request(self.output, "model", 1234)

    def test_retention_skips_an_expired_run_with_an_active_writer(self):
        with patch("rex_ai.governance.time", return_value=1000):
            with self.analyst.run(self.output, None, 1234, None, resume=False):
                self.output.mkdir()
                with patch("rex_ai.governance.time", return_value=1000 + 3 * DAY):
                    self.assertEqual(self.owner.retention(2, apply=True),
                                     [{"name": self.output.name, "status": "skipped"}])
                    self.assertTrue(self.output.is_dir())
