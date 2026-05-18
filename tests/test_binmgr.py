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

    def test_runtime_symlink_problems_flags_dangling_and_absolute_links(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / "ok-target.so").write_bytes(b"x")
            (tmp / "ok.so").symlink_to("ok-target.so")
            (tmp / "dangling.so").symlink_to("missing.so")
            (tmp / "absolute.so").symlink_to("/container/lib/libx.so")

            problems = binmgr.runtime_symlink_problems(tmp)

        self.assertEqual(
            [(path.name, target, reason) for path, target, reason in problems],
            [
                ("absolute.so", "/container/lib/libx.so", "absolute symlink"),
                ("dangling.so", "missing.so", "dangling symlink"),
            ],
        )

    def test_command_timeout_accepts_zero_as_disabled(self):
        self.assertIsNone(binmgr.command_timeout(0))
        self.assertIsNone(binmgr.command_timeout(-1))
        self.assertEqual(binmgr.command_timeout(12), 12)

    def test_parser_accepts_target_only_and_source_timeout(self):
        parser = binmgr.create_parser()

        patchelf_args = parser.parse_args(
            ["patchelf", "--binary", "prob", "--lib", "libs", "--target-only"]
        )
        source_args = parser.parse_args(["get-source", "--libs", "libs", "--timeout", "7"])

        self.assertTrue(patchelf_args.target_only)
        self.assertEqual(source_args.timeout, 7)

    def test_parser_accepts_new_runtime_workflow_commands(self):
        parser = binmgr.create_parser()

        image_args = parser.parse_args(
            [
                "get-from-image",
                "--image",
                "ubuntu:16.04",
                "--platform",
                "linux/i386",
                "--binary",
                "chall",
                "--extra-path",
                "/usr/lib/i386-linux-gnu/libstdc++.so.6",
                "--patch-output",
                "work/chall.patched",
            ]
        )
        import_args = parser.parse_args(
            [
                "import-runtime",
                "--ld",
                "ld-linux-x86-64.so.2",
                "--libc",
                "libc.so.6",
                "--binary",
                "chall",
            ]
        )
        run_args = parser.parse_args(["run-local", "--libs", "libs", "--binary", "chall", "--", "A"])

        self.assertEqual(image_args.platform, "linux/i386")
        self.assertEqual(image_args.extra_path, ["/usr/lib/i386-linux-gnu/libstdc++.so.6"])
        self.assertEqual(import_args.ld, "ld-linux-x86-64.so.2")
        self.assertEqual(run_args.program_args, ["--", "A"])

    def test_arch_and_symbol_helpers(self):
        self.assertEqual(binmgr.normalize_arch("Advanced Micro Devices X86-64"), "amd64")
        self.assertEqual(binmgr.normalize_arch("Intel 80386"), "i386")
        self.assertEqual(binmgr.platform_arch("linux/amd64"), "amd64")
        self.assertEqual(binmgr.gdb_var_name("_IO_list_all"), "binmgr_IO_list_all")
        self.assertEqual(binmgr.normalize_program_args(["--", "A"]), ["A"])

        plan = binmgr.symbol_plan(["ld:_rtld_global", "libc:__malloc_hook"])
        self.assertIn("_rtld_global", plan["ld"])
        self.assertIn("__malloc_hook", plan["libc"])

    def test_verify_source_files_matches_suffix(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            malloc = source_dir / "build" / "glibc" / "malloc" / "malloc.c"
            malloc.parent.mkdir(parents=True)
            malloc.write_text("/* test */", encoding="utf-8")

            verified = binmgr.verify_source_files(source_dir, ["malloc/malloc.c"])

        self.assertEqual(verified, [str(malloc)])

    def test_build_run_local_command_uses_loader_and_library_path(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            libs = tmp / "libs"
            libs.mkdir()
            loader = libs / "ld-linux-x86-64.so.2"
            binary = tmp / "chall"
            loader.write_bytes(binmgr.ELF_MAGIC + b"loader")
            binary.write_bytes(b"not checked by run-local")

            command = binmgr.build_run_local_command(libs, binary, ["--", "arg"])

        self.assertEqual(
            command,
            [str(loader), "--library-path", str(libs), str(binary), "arg"],
        )

    def test_patch_fixed_width_bytes_pads_and_reports_offsets(self):
        patched, offsets, replacement = binmgr.patch_fixed_width_bytes(
            b"AA/sandbox/BB/sandbox/CC",
            b"/sandbox/",
            b"./local/",
            replace_all=False,
        )

        self.assertEqual(offsets, [2])
        self.assertEqual(replacement, b"./local/" + b"\x00")
        self.assertEqual(patched, b"AA./local/\x00BB/sandbox/CC")

    def test_patch_fixed_width_bytes_rejects_long_replacement(self):
        with self.assertRaises(ValueError):
            binmgr.patch_fixed_width_bytes(b"abc", b"ab", b"abcd")


if __name__ == "__main__":
    unittest.main()
