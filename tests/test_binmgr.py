import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
binmgr = SourceFileLoader("binmgr_under_test", str(ROOT / "binmgr")).load_module()


class BinmgrHelperTests(unittest.TestCase):
    def test_parse_gnu_debuglink_extracts_debug_basename(self):
        output = """
String dump of section '.gnu_debuglink':
  [     0]  9fd827446c24067541ac5390e6f527fb5947bb.debug
  [    33]  p
"""
        self.assertEqual(
            binmgr.parse_gnu_debuglink(output),
            "9fd827446c24067541ac5390e6f527fb5947bb.debug",
        )

    def test_parse_gnu_debuglink_returns_none_without_debug_name(self):
        self.assertIsNone(binmgr.parse_gnu_debuglink("Section '.gnu_debuglink' has no data"))

    def test_safe_zip_path_strips_absolute_and_dot_components(self):
        self.assertEqual(
            binmgr.safe_zip_path("/build/glibc/./malloc/malloc.c"),
            Path("build/glibc/malloc/malloc.c"),
        )

    def test_compute_substitute_rules_for_relative_and_absolute_sources(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            (source_dir / "nptl").mkdir()
            rules = binmgr.compute_substitute_rules(
                [
                    "./malloc/malloc.c",
                    "/build/glibc/source/malloc/arena.c",
                    "/build/glibc/source/string/memcpy.c",
                    "nptl/pthread_create.c",
                ],
                source_dir,
            )

        self.assertIn(("./", str(source_dir)), rules)
        self.assertIn(("/build/glibc/source", str(source_dir)), rules)
        self.assertIn(("nptl", str(source_dir / "nptl")), rules)

    def test_patchable_shared_object_filter_skips_loader_and_debug_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            libc = tmp / "libc.so.6"
            loader = tmp / "ld-linux-x86-64.so.2"
            debug = tmp / "libc.so.6.debug"
            for path in (libc, loader, debug):
                path.write_bytes(b"x")

            self.assertTrue(binmgr.is_patchable_shared_object(libc))
            self.assertFalse(binmgr.is_patchable_shared_object(loader))
            self.assertFalse(binmgr.is_patchable_shared_object(debug))

    def test_ldd_parsers_extract_libraries_and_loader(self):
        self.assertEqual(
            binmgr.parse_ldd_library("libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x1)"),
            ("libc.so.6", "/lib/x86_64-linux-gnu/libc.so.6"),
        )
        self.assertEqual(
            binmgr.parse_ldd_loader("/lib64/ld-linux-x86-64.so.2 (0x7f)"),
            ("ld-linux-x86-64.so.2", "/lib64/ld-linux-x86-64.so.2"),
        )
        self.assertIsNone(
            binmgr.parse_ldd_library(
                "/lib64/ld-linux-x86-64.so.2 => /usr/lib64/ld-linux-x86-64.so.2 (0x7f)"
            )
        )
        self.assertEqual(
            binmgr.parse_ldd_loader(
                "/lib64/ld-linux-x86-64.so.2 => /usr/lib64/ld-linux-x86-64.so.2 (0x7f)"
            ),
            ("ld-linux-x86-64.so.2", "/usr/lib64/ld-linux-x86-64.so.2"),
        )


if __name__ == "__main__":
    unittest.main()
