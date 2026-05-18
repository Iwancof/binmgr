# binmgr

`binmgr` は CTF pwn/rev 用のローカル runtime 準備ツールです。challenge binary に合う loader/libc/shared library を集め、コピーしたバイナリを patch してそのまま実行できる状態にし、必要なら debuginfo/source/GDB 設定や exploit 向け symbol report まで作ります。

主な用途は次の通りです。

- Dockerfile や既知 Ubuntu image から matched runtime を作る
- 既に持っている `ld-linux` / `libc.so.6` pair を `libs/` に取り込む
- コピーした challenge binary に interpreter/RPATH を設定する
- patch せずに loader invocation を run script として保存する
- glibc/ld の debuginfo、source map、symbol offset JSON を作る
- ローカル再現用に固定長 string path を patch する

## Quick Start

まず PATH と依存コマンドを確認します。

```bash
binmgr self-check
```

`binmgr` が PATH にない場合は repo-local executable を直接使えます。

```bash
/home/iwancof/WorkSpace/CTF/tools/binmgr/binmgr self-check
```

よく使う最短ルートは、runtime を抽出して patch 済みバイナリを作る流れです。

```bash
binmgr get-from-image \
  --image ubuntu:16.04 \
  --platform linux/amd64 \
  --binary ./chall \
  --patch-output work/chall.patched

./work/chall.patched
```

`get-from-image` / `get-from-container` は `libs/binmgr-runtime.json` を出力します。どの image/Dockerfile から何をコピーしたか、binary/loader/libc の architecture が合っているかを後で確認できます。

## Runtime の作り方

### 既知 image から抽出する

Dockerfile がなく、問題文や writeup に Ubuntu version だけがある場合は `get-from-image` を使います。

```bash
binmgr get-from-image \
  --image ubuntu:18.04 \
  --platform linux/amd64 \
  --binary ./chall \
  --libs ./libs \
  --patch-output work/chall.patched
```

32-bit challenge では platform を変えます。

```bash
binmgr get-from-image \
  --image ubuntu:16.04 \
  --platform linux/i386 \
  --binary ./chall \
  --patch-output work/chall.patched
```

`ldd` に出ない companion library が必要な場合は `--extra-path` を追加します。

```bash
binmgr get-from-image \
  --image ubuntu:16.04 \
  --platform linux/amd64 \
  --binary ./chall \
  --extra-path /usr/lib/x86_64-linux-gnu/libstdc++.so.6 \
  --patch-output work/chall.patched
```

### Dockerfile から抽出する

challenge に Dockerfile が付いている場合はこちらを使います。

```bash
binmgr get-from-container \
  --container docker \
  --dockerfile ./Dockerfile \
  --binary ./deploy/prob \
  --libs ./libs
```

抽出時は container 内 symlink を dereference します。抽出後に absolute symlink や dangling symlink が残った場合は runtime が不完全なので、エラーとして表示されます。

### 既存 loader/libc pair を取り込む

手元の別 challenge や corpus に正しい `ld-linux` / `libc` がある場合は `import-runtime` を使います。

```bash
binmgr import-runtime \
  --ld ./ld-linux-x86-64.so.2 \
  --libc ./libc.so.6 \
  --binary ./chall \
  --libs ./libs \
  --patch-output work/chall.patched
```

`libstdc++` なども同時に入れる場合:

```bash
binmgr import-runtime \
  --ld ./ld-linux-x86-64.so.2 \
  --libc ./libc.so.6 \
  --extra ./libstdc++.so.6 \
  --binary ./chall \
  --patch-output work/chall.patched
```

## Patch と実行

既に `libs/` がある場合は、元バイナリをコピーしてから patch します。

```bash
cp ./chall work/chall.patched
binmgr patchelf --binary work/chall.patched --lib ./libs
```

shared library 側の RPATH を変えたくない場合:

```bash
binmgr patchelf --binary work/chall.patched --lib ./libs --target-only
```

patch せず loader invocation で実行したい場合:

```bash
binmgr run-local --libs ./libs --binary ./chall
binmgr run-local --libs ./libs --binary ./chall --script work/run-local.sh
```

引数を渡してそのまま実行する場合:

```bash
binmgr run-local --libs ./libs --binary ./chall --run -- AAAA
```

## Debug Info と Source

glibc 内部 symbol を GDB で見たい場合は debuginfo を取得します。

```bash
binmgr get-debuginfo --libs ./libs --verify
```

`--verify` は既定で `_int_malloc` を確認します。追加 symbol を見たい場合:

```bash
binmgr get-debuginfo --libs ./libs --verify --verify-symbol main_arena
```

source path を先に確認する:

```bash
binmgr get-source --libs ./libs --library libc.so.6 --list-sources
```

source を取得し、`malloc/malloc.c` が実際に取れていることまで確認する:

```bash
binmgr get-source \
  --libs ./libs \
  --library libc.so.6 \
  --out work/glibc-src \
  --verify-file malloc/malloc.c
```

source download が長い場合は timeout を調整します。

```bash
binmgr get-source --libs ./libs --library libc.so.6 --timeout 900
binmgr get-source --libs ./libs --library libc.so.6 --timeout 0
```

`--timeout 0` は timeout 無効です。

## GDB Setup

`libs/`、source map、patch 済み binary をまとめて読む GDB command file を生成します。

```bash
binmgr gdb-setup \
  --libs ./libs \
  --sources work/glibc-src \
  --binary work/chall.patched \
  --disable-randomization \
  --follow-fork-mode child \
  --symbol-var main_arena \
  --symbol-var _IO_list_all \
  --out work/binmgr-gdb.gdb
```

使う側:

```bash
gdb -q -nx -x work/binmgr-gdb.gdb
```

`--symbol-var main_arena` は GDB 内で `$binmgr_main_arena = &main_arena` のような convenience variable を作ります。

## Symbol Report

exploit script から使う offset を JSON にしたい場合:

```bash
binmgr symbol-report \
  --libs ./libs \
  --json-out work/binmgr-symbols.json
```

既定では libc 側の `main_arena`, `_IO_2_1_stderr_`, `_IO_list_all`, `_IO_wfile_jumps`, `system`, `setcontext` と、ld 側の `_rtld_global`, `_dl_load_lock`, `_dl_rtld_lock_recursive` を試します。

必須 symbol が欠けたら失敗させる場合:

```bash
binmgr symbol-report \
  --libs ./libs \
  --require libc:main_arena \
  --require ld:_rtld_global \
  --json-out work/binmgr-symbols.json
```

追加 symbol:

```bash
binmgr symbol-report --libs ./libs --symbol libc:__malloc_hook
```

## 固定長 String Patch

ローカル再現時だけ hard-coded path を変えたい場合に使います。元バイナリは変更せず、`--out` にコピーしたものだけを書き換えます。

```bash
binmgr patch-string \
  --binary ./chall \
  --out work/chall.local \
  --from /sandbox/ \
  --to ./local/
```

replacement は元 string より長くできません。短い場合は `NUL` padding され、offset が表示されます。全 occurrence を置換する場合:

```bash
binmgr patch-string \
  --binary ./chall \
  --out work/chall.local \
  --from /sandbox/ \
  --to ./local/ \
  --all \
  --json-out work/patch-string.json
```

## 出力物

- `libs/`: 抽出・import された loader/libc/shared libraries
- `libs/binmgr-runtime.json`: runtime の manifest
- `work/*.patched`: patch 済み challenge binary
- `work/run-local.sh`: loader invocation の再現用 script
- `work/glibc-src/`: `get-source` の出力
- `work/binmgr-gdb.gdb`: GDB setup file
- `work/binmgr-symbols.json`: exploit 向け symbol report

## Troubleshooting

- `binmgr` が見つからない: `binmgr self-check` または repo-local executable を直接実行してください。PATH 問題と runtime 抽出失敗は別物です。
- `get-from-image` で architecture mismatch: `--platform linux/amd64` / `--platform linux/i386` と challenge binary の architecture を確認してください。
- patch 済み binary が起動しない: `readelf -l work/chall.patched | rg interpreter` と `ldd work/chall.patched` を確認してください。
- GDB で `_int_malloc` などが見えない: `binmgr get-debuginfo --libs libs --verify` を再実行し、`.gnu_debuglink` alias が作られているか確認してください。
- `malloc.c` が開けない: `binmgr get-source --list-sources` で DWARF source path を確認し、`--verify-file malloc/malloc.c` 付きで source を取り直してください。
- `patch-string` が replacement too long で失敗する: ELF の file size と layout を変えない helper なので、元 string 以下の長さの path を選んでください。
