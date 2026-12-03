"""Checks for GNU readelf rows that need provider-specific classification."""

from pathlib import Path
import runpy
import unittest


CLI = Path(__file__).resolve().parents[1] / "appimage-lib-check"
MODULE = runpy.run_path(str(CLI))
parse_versions = MODULE["parse_versions"]
parse_symbols = MODULE["parse_symbols"]
compare = MODULE["compare"]
Elf = MODULE["Elf"]


class ReadelfTests(unittest.TestCase):
    def test_version_indices_isolate_providers_sharing_a_version_name(self):
        definitions, needs = parse_versions([
            "Version needs section '.gnu.version_r' contains 2 entries:",
            "  000000: Version: 1 File: libother.so.1 Cnt: 1",
            "  0x0010: Name: ABI_2 Flags: none Version: 2",
            "  0x0020: Version: 1 File: libfixture.so.1 Cnt: 2",
            "  0x0030: Name: ABI_2 Flags: none Version: 3",
            "  0x0040: Name: ABI_3 Flags: WEAK Version: 4",
        ])
        imports, exports = parse_symbols([
            "Symbol table '.dynsym' contains 3 entries:",
            "  1: 0000000000000000 0 FUNC GLOBAL DEFAULT UND other@ABI_2 (2)",
            "  2: 0000000000000000 0 FUNC WEAK DEFAULT UND optional@ABI_3 (4)",
            "  3: 0000000000004020 4 OBJECT GLOBAL DEFAULT 24 copied@ABI_2 (3)",
        ], definitions)
        identity = ("ELF64", "little endian", "x86-64")
        consumer = Elf(identity, None, {"libfixture.so.1", "libother.so.1"}, definitions, needs, imports, exports)
        host = Elf(identity, "libfixture.so.1", set(), {"ABI_2"}, {}, set(), {("copied", "ABI_2")})
        bundle = Elf(identity, "libfixture.so.1", set(), {"ABI_2"}, {}, set(), set())

        report = compare(consumer, host, bundle)

        self.assertEqual(report["missing_versions"], [])
        self.assertEqual(report["missing_symbols"], [{"name": "copied", "version": "ABI_2"}])

    def test_available_version_accepts_a_weak_definition(self):
        imports, exports = parse_symbols([
            "Symbol table '.dynsym' contains 2 entries:",
            "  1: 0000000000001100 11 FUNC WEAK DEFAULT 12 defined@@ABI_2",
            "  2: 0000000000001110 11 FUNC GLOBAL HIDDEN 12 hidden@ABI_2",
        ], {"ABI_2"})

        self.assertEqual(imports, set())
        self.assertEqual(exports, {("defined", "ABI_2")})

    def test_incomplete_tables_are_unverifiable(self):
        with self.assertRaisesRegex(ValueError, "incomplete ELF version"):
            parse_versions(["Version needs section '.gnu.version_r' contains 1 entry:"])
        with self.assertRaisesRegex(ValueError, "incomplete ELF dynamic symbol table"):
            parse_symbols(["Symbol table '.dynsym' contains 1 entry:"], set())
