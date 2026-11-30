"""Start trusted fixture tools inside a bounded Windows process tree."""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys


class _BasicLimits(ctypes.Structure):
    _fields_ = [("per_process_time", ctypes.c_int64), ("per_job_time", ctypes.c_int64),
                ("flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
                ("max_working_set", ctypes.c_size_t), ("active_process_limit", wintypes.DWORD),
                ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", _BasicLimits), ("io", ctypes.c_uint64 * 6),
                ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]


class WindowsJob:
    def __init__(self, memory_bytes: int):
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        self.api.CreateJobObjectW.restype = wintypes.HANDLE
        self.api.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        self.api.SetInformationJobObject.restype = wintypes.BOOL
        self.api.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        self.api.AssignProcessToJobObject.restype = wintypes.BOOL
        self.api.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.api.CloseHandle.restype = wintypes.BOOL

        job_object_extended_limit_information = 9
        limit_kill_on_close = 0x2000
        limit_job_memory = 0x0200
        limit_active_process = 0x0008
        self.handle = self.api.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _ExtendedLimits()
        limits.basic.flags = limit_kill_on_close | limit_job_memory | limit_active_process
        limits.basic.active_process_limit = 24
        limits.job_memory = memory_bytes
        if not self.api.SetInformationJobObject(self.handle, job_object_extended_limit_information,
                                               ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def assign(self, process: subprocess.Popen) -> None:
        if not self.api.AssignProcessToJobObject(self.handle, int(process._handle)):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self) -> None:
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def worker_environment(work: Path) -> dict[str, str]:
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "JAVA_HOME", "SYSTEMDRIVE",
               "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "OS"}
    environment = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    profile = work / "worker-profile"
    paths = {"USERPROFILE": profile, "APPDATA": profile / "roaming", "LOCALAPPDATA": profile / "local",
             "TEMP": profile / "temp", "TMP": profile / "temp"}
    for key, path in paths.items():
        path.mkdir(parents=True, exist_ok=True)
        environment[key] = str(path)
    environment["JAVA_TOOL_OPTIONS"] = f'-Duser.home="{profile}"'
    return environment


def run_isolated(command: list[str] | str, work: Path, output, timeout: float) -> None:
    if os.name != "nt":
        raise RuntimeError("Fixture process isolation requires Windows Job Objects.")
    job = WindowsJob(memory_bytes=4 * 1024**3)
    try:
        with subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve())], cwd=work,
                              env=worker_environment(work), stdin=subprocess.PIPE, stdout=output,
                              stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW) as gate:
            try:
                job.assign(gate)
                # The gate launches the tool only after receiving its command from the parent.
                gate.communicate(json.dumps(command).encode(), timeout=timeout)
            except BaseException:
                job.close()
                if gate.poll() is None:
                    gate.kill()
                raise
            if gate.returncode:
                raise subprocess.CalledProcessError(gate.returncode, command)
    finally:
        job.close()


if __name__ == "__main__":
    data = sys.stdin.buffer.read()
    if not data:
        raise SystemExit(1)
    raise SystemExit(subprocess.run(json.loads(data), stdin=subprocess.DEVNULL).returncode)
