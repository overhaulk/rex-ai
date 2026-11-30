"""Read-only providers and capability routing for the bundled fixture."""

from dataclasses import dataclass
from enum import StrEnum
from functools import cached_property
import json
from pathlib import Path
import subprocess
import sys

from .worker import run_isolated


class Capability(StrEnum):
    DECOMPILE_FIXTURE = "decompile_fixture"
    INSPECT_PE_METADATA = "inspect_pe_metadata"


@dataclass(frozen=True)
class BinaryMetadata:
    architecture: str
    bits: int
    image_base: int

    def __post_init__(self):
        if not self.architecture or self.bits not in (32, 64) or self.image_base < 0:
            raise ValueError("Invalid PE metadata.")


class ProviderError(RuntimeError):
    pass


class GhidraProvider:
    name = "Ghidra"
    formats = frozenset({"PE"})
    capabilities = frozenset({Capability.DECOMPILE_FIXTURE, Capability.INSPECT_PE_METADATA})

    def __init__(self, collect):
        self._collect = collect

    @cached_property
    def result(self):
        return self._collect()

    def decompile(self):
        version, observations, _ = self.result
        return version, observations

    def metadata(self) -> tuple[str, BinaryMetadata]:
        version, _, metadata = self.result
        return version, metadata


class LiefProvider:
    name = "LIEF"
    formats = frozenset({"PE"})
    capabilities = frozenset({Capability.INSPECT_PE_METADATA})

    def __init__(self, binary: Path):
        self.binary = binary

    def metadata(self) -> tuple[str, BinaryMetadata]:
        try:
            work = self.binary.parent
            if self.binary.name != "shipping.exe":
                raise ValueError("LIEF is scoped to the bundled fixture")
            with (work / "lief.log").open("wb") as log:
                run_isolated([sys.executable, "-I", str(Path(__file__).with_name("lief_worker.py").resolve())],
                             work, log, 15)
            data = json.loads((work / "lief-result.json").read_text(encoding="utf-8"))
            if "error" in data:
                raise ProviderError(data["error"])
            machine = data["machine"]
            architecture = {"I386": "x86", "AMD64": "x86", "ARM64": "aarch64"}.get(machine, machine.lower())
            bits = {"PE32": 32, "PE32_PLUS": 64}[data["magic"]]
            return data["version"], BinaryMetadata(architecture, bits, data["image_base"])
        except ProviderError:
            raise
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            raise ProviderError(f"LIEF metadata failed: {exc}.") from exc


class ProviderRouter:
    def __init__(self, providers: tuple[GhidraProvider | LiefProvider, ...]):
        self.providers = providers

    def select(self, capability: Capability, file_format: str):
        providers = tuple(provider for provider in self.providers
                          if file_format in provider.formats and capability in provider.capabilities)
        if not providers:
            raise ProviderError(f"No provider supports {capability} for {file_format}.")
        return providers
