---
name: binmgr
description: Use binmgr to prepare matched CTF binary runtimes from Dockerfiles, known images, or existing loader/libc pairs; patch and run binaries directly; install debuginfo/source files; and emit GDB/symbol reports for libc or ld internals such as _int_malloc and main_arena.
---

# binmgr Runtime Setup

Use this skill when a pwn/rev challenge binary needs a reproducible local runtime that can be patched and executed directly with the matched loader/libs, plus glibc debuginfo, source files, or a GDB command file for local debugging.

The two primary outcomes are:

- A patched binary that runs as-is against the extracted runtime.
- Debug-ready libraries with debuginfo/source mapping so GDB can inspect libc internals.

Start with:

```bash
binmgr self-check
```

If `binmgr` is not on `PATH`, run the repo-local executable directly or add its directory to `PATH`; do not treat PATH setup failure as runtime extraction failure.

## Runtime Extraction

1. Extract libraries from a challenge Dockerfile:

```bash
binmgr get-from-container --container=docker --dockerfile ./Dockerfile --binary ./prob
```

`get-from-container` dereferences container symlinks when copying runtime files. If extraction still leaves absolute or dangling symlinks in `libs`, treat the runtime as incomplete and rerun extraction before patching.

For BUU-style challenges that only identify an Ubuntu image, use the image path directly:

```bash
binmgr get-from-image \
  --image ubuntu:16.04 \
  --platform linux/amd64 \
  --binary ./prob \
  --patch-output work/prob.patched
```

Use `--platform linux/i386` for 32-bit challenges and `--extra-path /path/in/container/libfoo.so` for companion libraries not shown by `ldd`. The command verifies binary/loader/libc architecture and writes `libs/binmgr-runtime.json`.

If the correct loader/libc pair already exists locally, import it:

```bash
binmgr import-runtime \
  --ld ./ld-linux-x86-64.so.2 \
  --libc ./libc.so.6 \
  --binary ./prob \
  --patch-output work/prob.patched
```

2. Patch a copied binary, not the original:

```bash
cp deploy/prob work/prob.patched
binmgr patchelf --binary work/prob.patched --lib libs
```

Use `--target-only` when you only want the target binary patched and do not want copied shared libraries to receive an RPATH change.

3. Confirm the patched binary uses the intended loader and libraries:

```bash
ldd work/prob.patched
readelf -l work/prob.patched | rg interpreter
```

At this point, `work/prob.patched` should be directly runnable in the local workspace while preserving the challenge's matched runtime.

If patching is unnecessary, emit or save the loader invocation:

```bash
binmgr run-local --libs libs --binary ./prob --script work/run-local.sh
```

If a copied binary has a local-only hard-coded path problem, patch the copy with fixed-width padding:

```bash
binmgr patch-string --binary ./prob --out work/prob.local --from /sandbox/ --to ./local/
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

For exploit scripts, emit offsets as JSON:

```bash
binmgr symbol-report --libs libs --json-out work/binmgr-symbols.json --require libc:main_arena
```

## Source Files

After debuginfo is installed, fetch source files referenced by DWARF. For glibc, this can be large; use a smaller library first if you only need to validate the workflow.

```bash
binmgr get-source --libs libs --library libc.so.6 --out work/glibc-src
```

This prints the current download/unpack step, uses a default timeout for the source zip download, extracts the returned archive, and writes a `gdb-source-map.gdb` file containing `set substitute-path` commands. Pass `--timeout 0` to disable the timeout, `--list-sources` to inspect DWARF source paths first, and `--verify-file malloc/malloc.c` to prove allocator sources are present.

## GDB Setup

Generate a reusable GDB command file:

```bash
binmgr gdb-setup \
  --libs libs \
  --sources work/glibc-src \
  --binary work/prob.patched \
  --disable-randomization \
  --follow-fork-mode child \
  --symbol-var main_arena \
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
- If `patch-string` says the replacement is too long, choose a shorter local path because the helper keeps file size and string layout unchanged.
