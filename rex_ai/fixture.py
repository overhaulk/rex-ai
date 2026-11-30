"""Build the bundled fixture and collect fixed Ghidra observations."""

from dataclasses import dataclass
from pathlib import Path
import hashlib
import os
import shutil
import subprocess

from .providers import BinaryMetadata
from .worker import run_isolated

ASSETS = Path(__file__).resolve().with_name("assets")
FIXTURE_FORMAT = "PE"
FEE_FUNCTION = "shipping_fee_cents"
THRESHOLD_FUNCTION = "free_shipping_min_cents"
EXPECTED_CASES = ((0, 599), (4999, 599), (5000, 0), (5001, 0))


@dataclass(frozen=True)
class Observation:
    symbol: str
    address: str
    decompiled_c: str


def run_checked(command: list[str] | str, work: Path, label: str, timeout: int) -> str:
    log = work / f"{label}.log"
    try:
        with log.open("wb") as output:
            run_isolated(command, work, output, timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        detail = log.read_text(encoding="utf-8", errors="replace").strip()[-2400:] if log.exists() else ""
        raise RuntimeError(f"{label} failed ({exc}).\n{detail}") from exc
    return log.read_text(encoding="utf-8", errors="replace")


def build_fixture(work: Path, *, benchmark: bool = False) -> str:
    compiler = shutil.which("gcc")
    if compiler is None:
        raise RuntimeError("GCC is required. Put a MinGW GCC toolchain on PATH.")
    source = "bench_fixture.c" if benchmark else "shipping.c"
    shutil.copyfile(ASSETS / source, work / source)
    run_checked([compiler, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O0", "-fno-inline",
                 "-Wl,--no-insert-timestamp", source, "-o", "shipping.exe"], work, "build-fixture", 30)
    image = (work / "shipping.exe").read_bytes()
    pe_offset = int.from_bytes(image[60:64], "little")
    if image[:2] != b"MZ" or pe_offset < 64 or image[pe_offset:pe_offset + 4] != b"PE\0\0":
        raise RuntimeError("GCC did not produce a Windows PE fixture. Check the MinGW toolchain on PATH.")
    return hashlib.sha256(image).hexdigest()


def collect_ghidra(work: Path, install: Path, *, benchmark: bool = False
                   ) -> tuple[str, dict[str, Observation], BinaryMetadata]:
    launcher = install.resolve() / "support" / "analyzeHeadless.bat"
    if not launcher.is_file():
        raise RuntimeError(f"Ghidra headless launcher was not found at {launcher}.")
    if "%" in str(launcher):
        raise RuntimeError("Use a Ghidra installation path without percent signs on Windows.")

    shutil.copyfile(ASSETS / "ExportShippingEvidence.java", work / "ExportShippingEvidence.java")
    (work / "export").mkdir()
    (work / "project").mkdir()
    # Use fixed batch arguments. The user and model cannot contribute shell arguments.
    comspec = os.environ.get("ComSpec", r"C:\Windows\System32\cmd.exe")
    script_args = "export benchmark" if benchmark else "export"
    command = (f'"{comspec}" /d /v:off /s /c '
               f'""{launcher}" project shipping -import shipping.exe -readOnly '
               '-analysisTimeoutPerFile 45 -max-cpu 2 -scriptPath . '
               f'-postScript ExportShippingEvidence.java {script_args}"')
    run_checked(command, work, "ghidra", 100)

    try:
        export = work / "export"
        version = (export / "provider-version.txt").read_text(encoding="utf-8").strip()
        observations = {}
        symbols = sorted(path.stem for path in export.glob("bench_*.txt")) if benchmark else (FEE_FUNCTION, THRESHOLD_FUNCTION)
        for symbol in symbols:
            address, decompiled_c = (export / f"{symbol}.txt").read_text(encoding="utf-8").split("\n", 1)
            if not address or not decompiled_c.strip() or len(decompiled_c) > 4000:
                raise ValueError(f"Unexpected observation size for {symbol}")
            source = "\n".join(line.rstrip() for line in decompiled_c.strip().splitlines())
            observations[symbol] = Observation(symbol, address, source)
        if not version:
            raise ValueError("Missing provider version")
        architecture, bits, image_base = (export / "pe-metadata.txt").read_text(encoding="utf-8").splitlines()
        metadata = BinaryMetadata(architecture.lower(), int(bits), int(image_base, 16))
    except (OSError, ValueError) as exc:
        log = (work / "ghidra.log").read_text(encoding="utf-8", errors="replace")
        raise RuntimeError(f"Ghidra did not export usable evidence ({exc}).\n{log[-2400:]}") from exc
    return version, observations, metadata


def verify_fixture(work: Path) -> list[dict[str, int | bool]]:
    compiler = shutil.which("gcc")
    if compiler is None:
        raise RuntimeError("GCC is required to build the fixture verification harness.")
    run_checked([compiler, "-std=c11", "-O0", "-fno-inline", "-DREX_VERIFY", "shipping.c",
                 "-o", "verify-shipping.exe"], work, "build-verifier", 30)
    output = run_checked([str(work / "verify-shipping.exe"),
                          *(str(total) for total, _ in EXPECTED_CASES)], work, "verify-fixture", 5)
    try:
        return [
            {"order_cents": total, "expected_fee_cents": expected, "actual_fee_cents": actual,
             "passed": actual == expected}
            for (total, expected), actual in zip(EXPECTED_CASES, map(int, output.splitlines()), strict=True)
        ]
    except ValueError as exc:
        raise RuntimeError("Fixture verification harness returned invalid results.") from exc
