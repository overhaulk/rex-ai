"""Local Windows-account authorization, approvals, and run retention."""

from contextlib import closing, contextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
from time import time
from uuid import uuid4

from .supervisor import CheckpointError, run_lock


DEFAULT_DB = Path("runs/.governance.sqlite3")
DAY = 86400
SID_PATTERN = re.compile(r"S-1-(?:[0-9]+-)*[0-9]+", re.IGNORECASE)
ROLES = {"owner", "analyst", "reviewer"}
OPERATORS = {"owner", "analyst"}
REVIEWERS = {"owner", "reviewer"}


class GovernanceError(RuntimeError):
    pass


def current_sid() -> str:
    if os.name != "nt":
        raise GovernanceError("Governed investigations require a Windows account token.")
    windows = ctypes.WinDLL("kernel32", use_last_error=True)
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    windows.GetCurrentProcess.restype = wintypes.HANDLE
    windows.CloseHandle.argtypes = (wintypes.HANDLE,)
    windows.LocalFree.argtypes = (ctypes.c_void_p,)
    windows.LocalFree.restype = ctypes.c_void_p
    security.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    security.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD))
    security.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR))
    token = wintypes.HANDLE()
    if not security.OpenProcessToken(windows.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = wintypes.DWORD()
        security.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        if not size.value:
            raise ctypes.WinError(ctypes.get_last_error())
        buffer = ctypes.create_string_buffer(size.value)
        if not security.GetTokenInformation(token, 1, buffer, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p)).contents
        converted = wintypes.LPWSTR()
        if not security.ConvertSidToStringSidW(sid, ctypes.byref(converted)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return converted.value
        finally:
            windows.LocalFree(ctypes.cast(converted, ctypes.c_void_p))
    finally:
        windows.CloseHandle(token)


def run_id(path: Path) -> str:
    return sha256(os.fsencode(os.path.normcase(str(path.resolve())))).hexdigest()


def is_redirect(path: Path) -> bool:
    try:
        attributes = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(attributes.st_mode) or bool(getattr(attributes, "st_file_attributes", 0) & 0x400)


class Governance:
    def __init__(self, database: Path, actor: str):
        self.path = database.resolve()
        self.root = self.path.parent
        self.actor = actor.upper()

    def initialize(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        # Exclusive creation avoids replacing the owner of an existing policy.
        try:
            with self.path.open("xb"):
                pass
        except FileExistsError as exc:
            raise GovernanceError("Governance is already initialized.") from exc
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE roles (sid TEXT PRIMARY KEY, role TEXT NOT NULL);
                CREATE TABLE approvals (
                    id TEXT PRIMARY KEY, subject TEXT NOT NULL, scope TEXT NOT NULL, model TEXT NOT NULL,
                    port INTEGER NOT NULL, requested INTEGER NOT NULL, reviewer TEXT, expires INTEGER,
                    revoked INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE runs (id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL,
                                   updated INTEGER NOT NULL, status TEXT NOT NULL);
                CREATE TABLE audit (id INTEGER PRIMARY KEY, at INTEGER NOT NULL, actor TEXT NOT NULL,
                                    action TEXT NOT NULL, result TEXT NOT NULL, detail TEXT NOT NULL);
            """)
            db.execute("INSERT INTO roles VALUES (?, 'owner')", (self.actor,))
            self._audit(db, "initialize", "allowed")

    def _connect(self):
        if not self.path.is_file():
            raise GovernanceError("Run `python -m rex_ai governance init` to provision this workspace.")
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def _audit(self, db, action: str, result: str, **detail) -> None:
        db.execute("INSERT INTO audit (at, actor, action, result, detail) VALUES (?, ?, ?, ?, ?)",
                   (int(time()), self.actor, action, result, json.dumps(detail)))

    @contextmanager
    def transaction(self, action: str, allowed: set[str]):
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                record = db.execute("SELECT role FROM roles WHERE sid = ?", (self.actor,)).fetchone()
                role = record["role"] if record else None
                if role not in allowed:
                    raise GovernanceError(f"Your Windows account role cannot perform {action}.")
                yield db, role
            except GovernanceError as exc:
                db.rollback()
                with db:
                    self._audit(db, action, "denied", reason=str(exc))
                raise
            else:
                db.commit()

    def safe_output(self, output: Path) -> Path:
        # Managed results are direct, non-hidden children of this workspace's run directory.
        path = Path(os.path.abspath(output))
        if path.name.startswith(".") or path.parent.resolve() != self.root or is_redirect(path):
            raise GovernanceError(f"Choose a direct run directory inside {self.root} without links or junctions.")
        return self.root / path.name

    def grant(self, subject: str, role: str) -> None:
        subject = subject.upper()
        with self.transaction("change_role", {"owner"}) as (db, _):
            if not SID_PATTERN.fullmatch(subject) or role not in ROLES | {"none"}:
                raise GovernanceError("Enter a Windows SID and an available role.")
            owner = db.execute("SELECT role FROM roles WHERE sid = ?", (subject,)).fetchone()
            owners = db.execute("SELECT COUNT(*) FROM roles WHERE role = 'owner'").fetchone()[0]
            if owner and owner["role"] == "owner" and role != "owner" and owners == 1:
                raise GovernanceError("The workspace must retain at least one owner.")
            if role == "none":
                db.execute("DELETE FROM roles WHERE sid = ?", (subject,))
            else:
                db.execute("INSERT OR REPLACE INTO roles VALUES (?, ?)", (subject, role))
            self._audit(db, "change_role", "allowed", subject=subject, role=role)

    def request(self, output: Path, model: str, port: int) -> str:
        with self.transaction("request_approval", OPERATORS) as (db, _):
            scope = run_id(self.safe_output(output))
            if not model or not 1 <= port <= 65535:
                raise GovernanceError("A local model identifier and valid port are required.")
            approval = uuid4().hex
            db.execute("INSERT INTO approvals (id, subject, scope, model, port, requested) VALUES (?, ?, ?, ?, ?, ?)",
                       (approval, self.actor, scope, model, port, int(time())))
            self._audit(db, "request_approval", "allowed", approval_id=approval, investigation_id=scope)
            return approval

    def review(self, approval: str, minutes: int | None) -> None:
        action = "approve" if minutes is not None else "revoke_approval"
        with self.transaction(action, REVIEWERS) as (db, _):
            record = db.execute("SELECT reviewer, revoked FROM approvals WHERE id = ?", (approval,)).fetchone()
            if not record or record["revoked"]:
                raise GovernanceError("Approval record is unavailable or already revoked.")
            if minutes is None:
                db.execute("UPDATE approvals SET revoked = 1 WHERE id = ?", (approval,))
            else:
                if record["reviewer"] is not None or not 1 <= minutes <= 1440:
                    raise GovernanceError("Approve a pending request for 1–1,440 minutes.")
                db.execute("UPDATE approvals SET reviewer = ?, expires = ? WHERE id = ?",
                           (self.actor, int(time()) + minutes * 60, approval))
            self._audit(db, action, "allowed", approval_id=approval)

    def _check_approval(self, db, approval, scope, model, port):
        if model is None:
            return
        record = db.execute("SELECT * FROM approvals WHERE id = ?", (approval,)).fetchone()
        if (not record or record["subject"] != self.actor or record["scope"] != scope or record["model"] != model
                or record["port"] != port or record["revoked"] or record["expires"] is None
                or record["expires"] <= int(time())):
            raise GovernanceError("Model use requires a current approval for this account, run, model, and local port.")

    @contextmanager
    def run(self, output: Path, model: str | None, port: int, approval: str | None, *, resume: bool):
        with self.transaction("authorize_investigation", OPERATORS) as (db, _):
            target = self.safe_output(output)
            scope = run_id(target)
            self._check_approval(db, approval, scope, model, port)
        lock = self.root / ".governance-locks" / scope
        if is_redirect(lock.parent) or is_redirect(lock):
            raise GovernanceError("The governance lock directory cannot be a link or junction.")
        lock.mkdir(parents=True, exist_ok=True)
        with run_lock(lock):
            with self.transaction("start_investigation", OPERATORS) as (db, role):
                self._check_approval(db, approval, scope, model, port)
                prior = db.execute("SELECT owner, status FROM runs WHERE id = ?", (scope,)).fetchone()
                if resume:
                    if not prior or prior["owner"] != self.actor or prior["status"] == "retired":
                        raise GovernanceError("Resume an active record belonging to your Windows account.")
                elif prior or target.exists():
                    raise GovernanceError("Choose a new run directory or resume a governed checkpoint.")
                db.execute("INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?, 'running')",
                           (scope, target.name, self.actor, int(time())))
                self._audit(db, "start_investigation", "allowed", investigation_id=scope, approval_id=approval)
            status = "interrupted"
            try:
                yield target, {"role": role, "approval_id": approval}, lambda: self.recheck(scope, model, port, approval)
                status = "finished"
            finally:
                with closing(self._connect()) as db, db:
                    db.execute("UPDATE runs SET updated = ?, status = ? WHERE id = ?", (int(time()), status, scope))
                    self._audit(db, "finish_investigation", status, investigation_id=scope)

    def recheck(self, scope: str, model: str | None, port: int, approval: str | None) -> None:
        with self.transaction("model_policy_check", OPERATORS) as (db, _):
            self._check_approval(db, approval, scope, model, port)

    def audit(self, limit: int = 20) -> list[dict]:
        with self.transaction("read_audit", REVIEWERS) as (db, _):
            return [{**dict(row), "detail": json.loads(row["detail"])}
                    for row in db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (min(max(limit, 1), 500),))]

    def retention(self, days: int, *, apply: bool) -> list[dict]:
        with self.transaction("retention", {"owner"}) as (db, _):
            if not 1 <= days <= 3650:
                raise GovernanceError("Retention must be between 1 and 3,650 days.")
            deadline = int(time()) - days * DAY
            rows = db.execute("SELECT id, name FROM runs WHERE status <> 'retired' AND updated <= ?", (deadline,)).fetchall()
            result = []
            for row in rows:
                disposition = "eligible"
                try:
                    target = self.safe_output(self.root / row["name"])
                    if run_id(target) != row["id"]:
                        raise GovernanceError("Retention target has changed.")
                    if apply:
                        lock = self.root / ".governance-locks" / row["id"]
                        if is_redirect(lock.parent) or is_redirect(lock):
                            raise GovernanceError("Unsafe governance lock path.")
                        lock.mkdir(parents=True, exist_ok=True)
                        with run_lock(lock):
                            target = self.safe_output(target)
                            if target.exists():
                                for directory, folders, files in os.walk(target, followlinks=False):
                                    if any(is_redirect(Path(directory) / child) for child in folders + files):
                                        raise GovernanceError("Retention skipped a run containing a link or junction.")
                                shutil.rmtree(target)
                            db.execute("UPDATE runs SET status = 'retired' WHERE id = ?", (row["id"],))
                            disposition = "retired"
                except (GovernanceError, CheckpointError, OSError):
                    disposition = "skipped"
                result.append({"name": row["name"], "status": disposition})
            if apply:
                db.execute("DELETE FROM approvals WHERE requested <= ? AND (expires IS NULL OR expires <= ?)",
                           (deadline, int(time())))
                self._audit(db, "retention", "allowed", runs=result, days=days)
            return result
