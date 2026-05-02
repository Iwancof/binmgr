---
name: binmgr
description: Use binmgr to prepare matched CTF binary runtimes by extracting libraries from containers, patching binaries, installing debuginfo/source files, and generating GDB setup files so libc internals such as _int_malloc are visible.
---

# binmgr Runtime Setup

Use this skill when a pwn/rev challenge binary needs a reproducible local runtime, matched libc/loader, glibc debug symbols, source files, or a GDB command file for local debugging.

## Runtime Extraction

1. Extract libraries from the challenge container:

```bash
binmgr get-from-container --container=docker --dockerfile ./Dockerfile --binary ./prob
```

2. Patch a copied binary, not the original:

```bash
cp deploy/prob work/prob.patched
binmgr patchelf --binary work/prob.patched --lib libs
```

3. Confirm the patched binary uses the intended loader and libraries:

```bash
ldd work/prob.patched
readelf -l work/prob.patched | rg interpreter
```

## Debug Symbols

Fetch debuginfo and verify that GDB resolves glibc internals:

```bash
binmgr get-debuginfo --libs libs --verify
```

The important detail is `.gnu_debuglink`: many Ubuntu libraries already point at a build-id-tail filename such as `9fd827...debug`, while the downloaded file may be stored as `libc.so.6.debug`. `binmgr get-debuginfo` now creates the alias GDB actually searches for, then `--verify` checks `_int_malloc` by loading `libc.so.6` in batch GDB.

Use a different provider when needed:

```bash
binmgr get-debuginfo --libs libs --debuginfod-urls 'http://debuginfod.ubuntu.com'
```

## Source Files

After debuginfo is installed, fetch source files referenced by DWARF. For glibc, this can be large; use a smaller library first if you only need to validate the workflow.

```bash
binmgr get-source --libs libs --library libc.so.6 --out work/glibc-src
```

This uses `eu-srcfiles --debuginfo-path libs -e libc.so.6 --zip`, extracts the returned archive, and writes a `gdb-source-map.gdb` file containing `set substitute-path` commands.

## GDB Setup

Generate a reusable GDB command file:

```bash
binmgr gdb-setup \
  --libs libs \
  --sources work/glibc-src \
  --binary work/prob.patched \
  --out work/binmgr-gdb.gdb
```

Load it with:

```bash
gdb -q -nx -x work/binmgr-gdb.gdb
```

For gdb-harness runs, the same `libs` directory matters because breakpoints such as `_int_malloc` only become useful after debuglink resolution works.

## Troubleshooting

- If `info address _int_malloc` says no symbol, rerun `binmgr get-debuginfo --libs libs --verify` and check that the debuglink alias exists next to `libc.so.6`.
- If GDB says `malloc.c: No such file or directory`, run `binmgr get-source`, then load the generated source map or `gdb-setup` output.
- If `patchelf` touches unexpected files, check for generated `.debug` files or symlinks in `libs`; those are intentionally skipped by the shared-object filter.
