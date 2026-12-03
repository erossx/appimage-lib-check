"""End-to-end Linux ELF tests; all generated objects stay in a temporary directory.

Run: python3 -m unittest discover -s tests -v
Linux requires a C compiler, GNU readelf, and the native dynamic loader. On
other operating systems the ELF integration suite is explicitly skipped.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "appimage-lib-check"


@unittest.skipUnless(sys.platform.startswith("linux"), "requires native Linux ELF tooling")
class ELFCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cc = shutil.which("gcc") or shutil.which("cc")
        if not cls.cc or not shutil.which("readelf"):
            raise RuntimeError("Linux integration tests require cc/gcc and GNU readelf")
        cls.temp = tempfile.TemporaryDirectory(prefix="appimage-elf-tests-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.base = Path(cls.temp.name)
        cls.old = cls.provider("old", "int abi_one(void) { return 1; }\n",
                               "ABI_1 { global: abi_one; local: *; };\n")
        cls.good = cls.provider("good", "int abi_one(void) { return 1; }\n"
                                "int abi_two(void) { return 2; }\n",
                                "ABI_1 { global: abi_one; local: *; };\n"
                                "ABI_2 { global: abi_two; } ABI_1;\n")
        cls.missing_symbol = cls.provider("missing-symbol",
                                          "int abi_one(void) { return 1; }\n"
                                          "int unrelated_two(void) { return 2; }\n",
                                          "ABI_1 { global: abi_one; local: *; };\n"
                                          "ABI_2 { global: unrelated_two; } ABI_1;\n")
        cls.wrong_soname = cls.provider("wrong-soname",
                                        "int abi_two(void) { return 2; }\n",
                                        "ABI_2 { global: abi_two; local: *; };\n",
                                        soname="libdifferent.so")
        consumer_source = cls.base / "consumer.c"
        consumer_source.write_text("extern int abi_two(void);\n"
                                   "int consumer(void) { return abi_two(); }\n")
        cls.consumer = cls.base / "libconsumer.so"
        cls.build("-shared", "-fPIC", str(consumer_source),
                  "-L" + str(cls.good.parent), "-lfixture", "-o", str(cls.consumer))
        # No RPATH: LD_LIBRARY_PATH selects only our synthetic provider per process.
        loader_source = cls.base / "loader.c"
        loader_source.write_text("#include <dlfcn.h>\n#include <stdio.h>\n"
                                 "int main(int argc, char **argv) {\n"
                                 "  if (argc != 2) return 3;\n"
                                 "  void *h = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);\n"
                                 "  if (!h) { fprintf(stderr, \"%s\\n\", dlerror()); return 1; }\n"
                                 "  int (*f)(void) = (int (*)(void))dlsym(h, \"consumer\");\n"
                                 "  int result = f && f() == 2 ? 0 : 2;\n"
                                 "  dlclose(h); return result;\n}\n")
        cls.loader = cls.base / "loader"
        cls.build(str(loader_source), "-ldl", "-o", str(cls.loader))
        cls.unrelated = cls.provider("unrelated", "int unrelated(void) { return 0; }\n",
                                     "OTHER_1 { global: unrelated; local: *; };\n",
                                     soname="libunrelated.so")

    @classmethod
    def build(cls, *args):
        subprocess.run([cls.cc, *args], check=True, capture_output=True, text=True)

    @classmethod
    def provider(cls, directory, source, version_map, soname="libfixture.so"):
        folder = cls.base / directory
        folder.mkdir()
        cfile = folder / "provider.c"
        mapfile = folder / "versions.map"
        library = folder / "libfixture.so"
        cfile.write_text(source)
        mapfile.write_text(version_map)
        cls.build("-shared", "-fPIC", str(cfile), "-Wl,-soname," + soname,
                  "-Wl,--version-script=" + str(mapfile), "-o", str(library))
        return library

    def invoke(self, bundle=None, host=None, consumer=None, as_json=True):
        command = [str(CLI), "--consumer", str(consumer or self.consumer),
                   "--host-library", str(host or self.good),
                   "--bundle-library", str(bundle or self.good)]
        if as_json:
            command.append("--json")
        return subprocess.run(command, capture_output=True, text=True, timeout=30)

    def report(self, result, expected_code):
        self.assertEqual(result.returncode, expected_code,
                         "stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr)
        if expected_code == 2:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr.startswith("appimage-lib-check:"))
            return None
        report = json.loads(result.stdout)
        self.assertEqual(report["schema_version"], 1)
        return report

    def test_compatible_provider(self):
        report = self.report(self.invoke(), 0)
        self.assertEqual(report["soname"], "libfixture.so")
        self.assertEqual(report["missing_versions"], [])
        self.assertEqual(report["missing_symbols"], [])

    def test_old_provider_missing_required_version(self):
        report = self.report(self.invoke(bundle=self.old), 1)
        self.assertEqual(report["soname"], "libfixture.so")
        self.assertIn("ABI_2", report["missing_versions"])
        self.assertTrue(all(isinstance(v, str) for v in report["missing_versions"]))
        self.assertIn({"name": "abi_two", "version": "ABI_2"}, report["missing_symbols"])

    def test_version_node_alone_does_not_supply_required_symbol(self):
        report = self.report(self.invoke(bundle=self.missing_symbol), 1)
        self.assertEqual(report["missing_versions"], [])
        self.assertIn({"name": "abi_two", "version": "ABI_2"}, report["missing_symbols"])

    def test_incompatible_host_is_unverifiable(self):
        self.report(self.invoke(host=self.old), 2)

    def test_different_provider_soname_is_unverifiable(self):
        self.report(self.invoke(bundle=self.wrong_soname), 2)

    def test_consumer_without_matching_dependency_is_unverifiable(self):
        self.report(self.invoke(consumer=self.unrelated), 2)

    def test_non_elf_input_is_invalid(self):
        invalid = self.base / "not-elf.txt"
        invalid.write_text("This is deliberately not an ELF binary.\n")
        self.report(self.invoke(bundle=invalid), 2)

    def test_missing_input_is_invalid(self):
        self.report(self.invoke(consumer=self.base / "does-not-exist"), 2)

    def test_human_output_matches_exit_status(self):
        for provider, code in ((self.good, 0), (self.old, 1)):
            with self.subTest(provider=provider.parent.name):
                result = self.invoke(bundle=provider, as_json=False)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertTrue(result.stdout.strip())

    def test_real_loader_confirms_fixture_behavior(self):
        for provider, expected in ((self.good, 0), (self.old, 1), (self.missing_symbol, 1)):
            with self.subTest(provider=provider.parent.name):
                env = os.environ.copy()
                for key in list(env):
                    if key.startswith("LD_"):
                        env.pop(key)
                env["LD_LIBRARY_PATH"] = str(provider.parent)
                result = subprocess.run([str(self.loader), str(self.consumer)], env=env,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                if provider == self.old:
                    self.assertIn("ABI_2", result.stderr)
                elif provider == self.missing_symbol:
                    self.assertIn("abi_two", result.stderr)


if __name__ == "__main__":
    unittest.main()
