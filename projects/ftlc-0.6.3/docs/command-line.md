# Command line

```sh
ftlc [options] <file.c|file.cpp|file.o>...
ftlc run [options] <file> [args]...      # several files: ftlc run <files>... -- [args]...
ftlc upgrade [<version>] [--check] [--force] [--from-source]
ftlc install [<tool>...] [--from-source]
ftlc uninstall <tool>...
ftlc help [<topic>]
```

Options follow GCC's spelling, so most build systems work with `CC=ftlc CXX=ftlc`. `ftlc help all` lists the main
ones.

## Output

```sh
ftlc -o app main.c util.c   # a static executable (default name: a.out)
ftlc -pie -o app main.c     # Linux: a static PIE, loaded at a random address
ftlc -fdlopen -o app main.c # Linux: a program that can open shared libraries (experimental)
ftlc -c util.c              # an object, for a later ftlc link only
ftlc -S main.c              # writes main.s, an assembly listing for reading (needs objdump)
ftlc -E main.c              # preprocess only
ftlc -MD -MF dep.d main.c   # make dependencies (also -MMD -MT -MP)
```

`-lm`, `-lpthread`, `-ldl`, `-lstdc++` need nothing; any other library: add its sources. `-ldl` alone does not
make `dlopen` work on Linux: that takes `-fdlopen` ([shared-libraries.md](shared-libraries.md)).

An object file (`-c`) and an archive of them hold the source text, absolute paths and the `-D` definitions:
treat them as source; only `ftlc` can link them. To share a program without its source, ship the linked executable.

## Speed

```sh
ftlc main.c                 # optimized: -O3 is the default
ftlc -O0 main.c             # no optimization; -g alone also picks -O0
ftlc -Os main.c             # smaller code
ftlc -j 8 main.c            # threads (default: one per core)
ftlc --cache main.c         # reuse unchanged compiles (FTLC_CACHE=1: always)
ftlc --pgo-train='{exe} input.txt' main.c   # profile-guided, in one step
ftlc --diff-opt main.c      # run at -O0 and -O3 and compare the output
ftlc --facts=facts.json main.c   # what the optimizer did, as JSON
```

On Linux, `FTLC_UNIT_JOBS=4 ftlc -j8 -c a.c b.c c.c d.c` compiles up to four of the sources at once (largest
first), each with its share of the threads (here two); `-fsyntax-only` too. The default is one source at a time.
Diagnostics show in the order the command names the sources, and the exit status is the worst. Each source
compiling at once takes its own memory. A command that writes other files (`-o` with `-c`, `-MD`, `--fix`,
`--plugin-out`), reads standard input or names one object twice (`a/x.c b/x.c`) compiles one source at a time.

`-g` adds debug information. On x86-64 Linux at `-O0`, gdb stops at a function or a `file:line`, `bt` shows
names and lines, and locals, arguments and class members print; library types such as `std::string` show their
raw fields.

`--facts=<file>` writes one JSON object, `{"ftlc_facts": 1, "opt": 3, "functions": [...]}`, with an entry for
each function in the program: its `name`, where it is defined (`at`, as `file:line`), its size before and after
optimization (`ir_before`, `ir_after`) and in machine code (`code_bytes`), the calls it inlined (`inlined`), the
calls left and why each was not inlined (`calls`, e.g. `"callee too large (76 > 60 IR instructions)"`), its loops
and whether each was vectorized, or why not (`loops`), and whether it may throw, allocate or make a system call
(`may_throw`, `allocates`, `syscall`: `null`, or the call or instruction that does). `runtime` is `true` for the
standard library's own functions. The program is the same as without `--facts`. The file is written at the link:
with `-c` there is nothing to write.

## Language and target

```sh
ftlc -std=c17 main.c                    # C standard (default gnu23)
ftlc -std=c++26 main.cpp                # C++ is C++23; c++26 adds contracts
ftlc -I inc -D NAME=1 main.c            # headers from inc; define NAME as 1
ftlc -march=x86-64 main.c               # any x86-64 CPU (default: haswell)
ftlc -fsanitize=undefined main.c        # check for undefined behavior at run time
```

## Warnings and diagnostics

```sh
ftlc -Wall -Wextra main.c       # more warnings
ftlc -Wno-sign-compare main.c   # one warning off, by the [-W...] name it prints
ftlc -Werror main.c             # warnings as errors
ftlc --fix main.c               # apply the suggested fixes, build nothing (--fix-dry-run: a diff)
ftlc --diagnostics-format=json main.c   # one JSON object per diagnostic
```

See [diagnostics](diagnostics.md).

## Other commands

```sh
ftlc upgrade                    # install the newest release (x86-64 or arm64 Linux, macOS on Apple silicon)
ftlc upgrade --check            # only say whether there is one
```

`ftlc upgrade <version>` installs that release, newer or older. `--force` reinstalls this version, or installs
the latest release when it is older than this one.

## Tools

Tools ship in each FTLC release and are installed beside `ftlc`, in the same directory (`~/.ftlc/bin`):

```sh
ftlc install                    # list the tools, and which are installed
ftlc install ts                 # FTL TS (ftl-ts), a TypeScript compiler and type checker
ftlc uninstall ts
```

A tool is always the one of the running `ftlc`'s release: `ftlc install` does not look for a newer one, and
`ftlc upgrade` brings every installed tool to the new version with the compiler. Each file is checked against the
release's `checksums.txt` (its SHA-256) before anything is replaced, and all of them are downloaded and checked
first: when a tool cannot be fetched, the compiler is not upgraded either, and the message names the tool. A
release that has no build of an installed tool for this machine is not installed (`ftlc uninstall` the tool
first). The installer installs tools after `ftlc`: `curl -fsSL https://ftlc.sh | bash -s -- ts`. On Windows,
`ftlc install` is not available yet: the installer takes the tools
(`& ([scriptblock]::Create((irm https://ftlc.sh/install.ps1))) ts`).

`--from-source` builds instead of downloading: `ftlc install ts --from-source` builds the tool with the running
`ftlc`, and `ftlc upgrade --from-source` builds the compiler as [build from source](build.md) says (it must build
itself to the same bytes) and then the installed tools with it. The source is the release's
`ftlc-<version>-src.tar.gz` (the public repository's files under `ftlc-<version>/`, all but `checksums.txt`, which
lists it), checked like the binaries and unpacked with `tar`; releases from 0.5.9 on have it.
`ftlc upgrade --from-source` works on x86-64 Linux only for now (elsewhere it stops and points to
[build from source](build.md)); it takes about 10 seconds and says whether the result has the released binary's bytes.
