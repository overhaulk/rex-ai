from pathlib import Path
from unittest import TestCase

from rex_ai.ledger import MetadataEvidence, compare_metadata
from rex_ai.providers import BinaryMetadata, Capability, GhidraProvider, LiefProvider, ProviderError, ProviderRouter


class RoutingTests(TestCase):
    def setUp(self):
        self.ghidra = GhidraProvider(lambda: self.fail("Routing must not start providers"))
        self.lief = LiefProvider(Path("fixture.exe"))
        self.router = ProviderRouter((self.ghidra, self.lief))

    def test_selects_by_operation_and_binary_format(self):
        self.assertEqual(self.router.select(Capability.DECOMPILE_FIXTURE, "PE"), (self.ghidra,))
        self.assertEqual(self.router.select(Capability.INSPECT_PE_METADATA, "PE"), (self.ghidra, self.lief))

    def test_unsupported_format_has_no_fallback(self):
        with self.assertRaises(ProviderError):
            self.router.select(Capability.INSPECT_PE_METADATA, "ELF")

    def test_only_distinct_providers_for_the_same_artifact_can_corroborate(self):
        metadata = BinaryMetadata("x86", 32, 0x400000)
        original = MetadataEvidence("M1", "a" * 64, "Ghidra", "1", metadata)
        different_artifact = MetadataEvidence("M2", "b" * 64, "LIEF", "1", metadata)
        same_provider = MetadataEvidence("M2", "a" * 64, "Ghidra", "2", metadata)
        for other in (different_artifact, same_provider):
            with self.subTest(other=other):
                self.assertEqual(compare_metadata((original, other)).status, "unavailable")
