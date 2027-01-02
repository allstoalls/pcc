# Start here

## Install

```sh
curl -fsSL https://ftlc.sh | bash
```

If the script prints an `export PATH=...` line, add it to `~/.bashrc` or `~/.zshrc`.

## First compile

```
$ cat hello.c
#include <stdio.h>
int main(void) { printf("hello\n"); }
$ ftlc hello.c
$ ./a.out
hello
```

C++ is the same: `ftlc -o app main.cpp util.cpp`.

## Run a file directly

```sh
ftlc run prog.c arg1 arg2
```

This compiles and runs it; an unchanged file is not compiled again. A file whose first line is
`#!/usr/bin/env -S ftlc run` runs as a script.

## Four things to know

- `ftlc` optimizes by default (as `-O3`). Use `-O0` (or `-g` alone) for a debug build.
- The output is a static executable with FTLC's C and C++ libraries built in. FTLC does not link prebuilt
  libraries: compile a dependency from its sources on the same command line (`-lm` and `-lpthread` need nothing).
- On x86-64 the programs it builds target Haswell (2013) by default: add `-march=x86-64` to run them on any
  x86-64 CPU.
- FTLC can be extended: a [plugin](plugins.md) turns a data file, a query or a small language into C++ while
  your program builds. Worth knowing before you pick libraries.

## Tools

Tools come with each release and are installed beside `ftlc`, at its version:

```sh
ftlc install ts   # FTL TS (ftl-ts): a TypeScript compiler and type checker
```

`ftlc install` lists them; `ftlc upgrade` upgrades them with the compiler. See [tools](command-line.md#tools).

## Next

- [Command line](command-line.md)
- [How FTLC differs from GCC and Clang](differences.md): read before porting a project.
- [Diagnostics, warnings and fixes](diagnostics.md)
- [Library additions](library.md): FTLC's own headers and names, beyond the standard.
- [FTL libraries](ftl-libraries.md): cryptography, TLS, HTTP, compression, JSON and run-time compiling that come with the compiler (experimental).
- [CUDA](cuda.md): `ftlc install cuda` adds a build of the compiler for NVIDIA GPUs (experimental, x86-64 Linux).
- [Shared libraries](shared-libraries.md): `dlopen` (experimental).
- [Targets](targets.md), [plugins](plugins.md), [install, upgrade, remove](install.md), [build from source](build.md)
- [For coding agents](agents.md), [changes](changes/)
