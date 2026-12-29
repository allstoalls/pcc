# WebAssembly programs

`--target wasm64-unknown-unknown` compiles a program for a browser, Node or
Deno. The backend, the linker, the runtime and the JavaScript host are pcc's
own; no other compiler, assembler or linker runs.

```sh
pcc --target wasm64-unknown-unknown hello.c -o hello.html
pcc --target wasm64-unknown-unknown hello.py -o hello.mjs
```

The suffix of the output chooses its form:

| Output | What it is |
| --- | --- |
| `.html` | One page. It runs the program in a worker when it opens, and shows what the program writes. |
| `.mjs`, `.js` | One script for Node or Deno. Arguments, environment and standard input are those of the process. |
| any other | The WebAssembly module, for a page that loads it with [`host.mjs`](../pcc/runtime/wasm64/host.mjs) (`instantiate`, `run`). |

Addresses are 64 bits wide, as on pcc's other targets. That needs the 64-bit
memories and tables of WebAssembly 3.0: Chrome 133, Firefox 134, Safari 27.3,
Node 24 or Deno 2.2. A program that uses C++ exceptions also needs `try_table`:
Chrome 137, Firefox 131, Safari 18.4 or Node 25. There is no 32-bit form.

## Languages

| Source | What runs |
| --- | --- |
| C, C++ | Programs with the owned C library; C++ exceptions, static and `thread_local` objects. |
| Python | Compiled programs with the runtime: exceptions, reference counts and the cycle collector, `asyncio` and [virtual threads](virtual-threads.md). |
| TypeScript, Scheme, OCaml, Haskell, Prolog | What their frontends compile. |
| Go, Rust, Java, Scala | Numbers, structures, the strings that a program prints, and the objects of Java and Scala and the slices of Go, which the shared collector keeps, as on every target. |

The [status page](multilanguage-status.md#webassembly) has the results of each
language's tests on this target.

## How it works

The frontends and the passes over the IR are those of the other targets. What
is new starts at the optimized IR:

1. `pcc/backend/wasm64_cfg.py` turns each function's control flow into nested
   blocks and loops. A flow graph that has no such form gets a dispatch loop.
2. `wasm64_select.py` and `wasm64_intrinsics.py` choose instructions.
   Scalars live in locals; memory that the program addresses is on a stack in
   linear memory.
3. `wasm64_object.py` writes a relocatable object, and `wasm64_link.py` links
   objects and archives into one module.
4. `wasm64_program.py` packs the module into the page or the script.

The runtime is the Linux runtime. It enters its kernel through one function,
`pcc_host_syscall`, with the numbers and structures of x86-64 Linux, and
`host.mjs` answers: memory, clocks, random bytes, standard streams, files in
memory, and signals that the program sends to itself. Any other call fails
with `ENOSYS`. `sys.platform` is therefore `"linux"`, and
`platform.machine()` is `"wasm64"`.

`freestanding_wasm64_libc.py` has what is particular to one thread. The C library's
portable ones are in `freestanding_c_library.py` and `freestanding_c_math.py`,
which all five targets share, and those of the system in
`freestanding_linux_c_system.py`, which the two Linux runtimes share.

## Differences from other targets

- **One thread.** `Thread.start()` raises `RuntimeError: can't start new
  thread`. Virtual threads and `asyncio` run on the program's thread.
- **Files** are in memory and start empty, except for those that the page
  passes in `files`. There are no processes and no network, and a program
  cannot reach the page's document.
- **`zlib`**, `gzip` and `zipfile` use pcc's own implementation, as on Windows
  and on a Linux without the library. The compressed bytes can differ from those
  of another zlib; every library reads them.
- **Waiting** blocks the worker or the process. A program that waits for
  something that cannot happen stops with an error that says so.
- **Calls through a pointer** must use the type of the function. WebAssembly
  checks it: a call that C leaves undefined ends the program here.
- **Division** of integers by zero, or of the least integer by -1, ends the
  program, as on x86-64.
- **`long double`** is `double`.
- **Exceptions of C++** also pass through C functions between `throw` and
  `catch`, without running anything there.
- **`setjmp`** and `longjmp` do not exist. Neither do `lgamma`, `tgamma`,
  `wprintf`, recursive mutexes or `backtrace`. A missing function is an error
  of the linker, by name.
