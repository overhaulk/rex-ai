"""Record and compare independent PE observations for one fixture build."""

from dataclasses import asdict, dataclass, fields
from pathlib import Path
import json

from .providers import BinaryMetadata, Capability, ProviderError, ProviderRouter


@dataclass(frozen=True)
class MetadataEvidence:
    evidence_id: str
    artifact_sha256: str
    provider: str
    provider_version: str
    observation: BinaryMetadata
    operation: Capability = Capability.INSPECT_PE_METADATA


@dataclass(frozen=True)
class MetadataCheck:
    field: str
    values: dict[str, str | int]
    matches: bool


@dataclass(frozen=True)
class MetadataVerification:
    status: str
    checks: tuple[MetadataCheck, ...] = ()
    errors: tuple[str, ...] = ()


def compare_metadata(records: tuple[MetadataEvidence, ...]) -> MetadataVerification:
    if len(records) < 2 or len({record.provider for record in records}) != len(records):
        return MetadataVerification("unavailable", errors=("Need observations from distinct providers.",))
    if len({record.artifact_sha256 for record in records}) != 1:
        return MetadataVerification("unavailable", errors=("Observations refer to different fixture builds.",))

    checks = []
    for field in fields(BinaryMetadata):
        values = {record.evidence_id: getattr(record.observation, field.name) for record in records}
        checks.append(MetadataCheck(field.name, values, len(set(values.values())) == 1))
    status = "corroborated" if all(check.matches for check in checks) else "contradiction"
    return MetadataVerification(status, tuple(checks))


def collect_metadata(router: ProviderRouter, file_format: str, artifact: str) -> tuple[
    tuple[MetadataEvidence, ...], MetadataVerification
]:
    records = []
    errors = []
    providers = router.select(Capability.INSPECT_PE_METADATA, file_format)
    for index, provider in enumerate(providers, start=1):
        try:
            version, observation = provider.metadata()
            records.append(MetadataEvidence(f"M{index}", artifact, provider.name, version, observation))
        except ProviderError as exc:
            errors.append(f"{provider.name}: {exc}")
    captured = tuple(records)
    verification = MetadataVerification("unavailable", errors=tuple(errors)) if errors else compare_metadata(captured)
    return captured, verification


def write_ledger(path: Path, summary: dict, function_records: list, metadata_records: tuple[MetadataEvidence, ...],
                 verification: MetadataVerification) -> None:
    data = {"schema_version": 2, **summary,
            "evidence": [asdict(record) for record in (*function_records, *metadata_records)],
            "metadata_verification": asdict(verification)}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)
