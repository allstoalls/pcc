# pcc

[![PyPI](https://img.shields.io/pypi/v/python-cc)](https://pypi.org/project/python-cc/)
[![Python](https://img.shields.io/badge/python-3.15.3-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A Python compiler, written in Python, built to replace CPython.**

pcc compiles Python programs to native executables that run without CPython
or libpython. **pcc0** is the compiler running on CPython, invoked as `pcc`
from a checkout. **pcc1** is the native compiler that pcc0 builds from the
same source. Both use pcc's own code generator, linker and runtime by default.

- **Get started** · [Install](#install) · [Quick start](#quick-start) · [Compile C](#compile-c)
- **Check support** · [Current status](#where-pcc-stands) · [Python semantics](#python-semantics) · [Packages](#packages) · [Performance](#performance)
- **Inside pcc** · [How it works](#how-it-works) · [Self-hosting](#self-hosting) · [Threads without a GIL](#garbage-collection)
- **[Beyond CPython](#beyond-cpython)** · [Virtual threads](#virtual-threads) · [Value types](#value-types) · [Metal kernels](#gpu-kernels) · [Proofs](#proofs)

## Native NumPy example

**pcc1 can compile programs that use NumPy 2.4.4 on macOS arm64.**
In the tested scalar configuration, pcc1 built all 19 native extensions.
Programs compiled by pcc1 imported NumPy and ran array operations, linear
algebra, FFTs and random number generation without libpython.

This example uses the same two linear equations as the
[comparison with CPython](tests/integration/numpy_behavior.py).

```python
import numpy as np

a = np.array([[4.0, 1.0], [2.0, 3.0]])
x = np.linalg.solve(a, [1.0, 2.0])
print([round(float(v), 10) for v in np.ravel(x)])  # [0.1, 0.6]
```

**Can I use `pcc1 -m pip install numpy` today?** The default build ships
without NumPy. That command worked in a local test distribution that
bundled a pcc-native NumPy wheel. The next step, compiling an application
against the installed package, timed out. See
[what passed and what remains open](#numpy-244-with-pcc1).

## Where pcc stands

pcc is experimental. The results below come from separate builds. No release
has met all the [CPython replacement criteria](#what-replacing-cpython-takes).

| Area | Verified result | Still open |
|---|---|---|
| [Python](#python-semantics) | The quick-start programs run on macOS arm64 and Linux x86_64. | Language and standard-library coverage |
| [NumPy 2.4.4](#numpy-244-with-pcc1) | On macOS arm64, both compilers matched 99 lines of reference output and passed nine upstream tests. | Building NumPy from scratch with pcc1, running after installation, Linux and the full suite |
| [pproxy 1.9.5](#other-packages) | An installed pcc1 ran the HTTP and SOCKS5 service on macOS arm64, including reload and shutdown. | The 30-minute resource test and Linux |
| [PyTorch 2.16.0](#other-packages) | On macOS arm64, all 56 c10 test programs built by pcc0 passed with stand-ins for three dependencies. | Building and importing `torch` and running its CPU tests |
| [Self-hosting](#self-hosting) | Local builds reproduced the compiler byte for byte on macOS arm64 and Linux arm64. | Four-platform validation and Stage2 build time |
| [Distribution](#install) | Candidate wheels passed [installed Stage1 checks](https://github.com/allstoalls/pcc/actions/runs/50995554003) on four platforms. | [Release qualification and publication](https://github.com/allstoalls/pcc/issues/186) |

pcc also supports [virtual threads](#virtual-threads), [value types](#value-types),
[Metal kernels](#gpu-kernels) and [machine-checked proofs](#proofs).
See [how it works](#how-it-works) for C and the other source languages,
[current status](docs/status.md) for blockers and
[CI runs](https://github.com/allstoalls/pcc/actions/workflows/pcc1-package-parity.yml)
for results by revision.

## Install

[PyPI](https://pypi.org/project/python-cc/#files) lists `python-cc 0.1.7`
as a source distribution only. `uv tool install python-cc` therefore
requires a local build. The [0.1.8 candidate](docs/status.md#release-candidate)
has test wheels for macOS arm64, Linux x86_64, Linux arm64 and Windows
x86_64. They include the runtime, the `pcc` launcher and native `pcc1`.
These wheels have not been published to PyPI.

### From a checkout

Use a checkout for the examples and recent compiler changes. Install Git and
[uv](https://docs.astral.sh/uv/), then run these commands.

```bash
git clone https://github.com/allstoalls/pcc.git
cd pcc
uv sync --locked
uv run pcc --help
```

The checkout requires CPython 3.15.3 to run pcc0. uv reads that version
from `.python-version` and downloads it if needed. For locale or encoding
errors, see [locale troubleshooting](docs/developer-reference.md#locale-troubleshooting).

### Install pcc1 from source

On macOS and Linux, the following command builds `pcc1`, has it rebuild
itself and compiles a test program before installing `~/.local/bin/pcc1`.

```bash
uv run python scripts/install_pcc1_toolchain.py --from-source .
```

The installer refuses to replace an existing command. To upgrade, stage
the new toolchain first. Replace `INSTALLATION` in the second command
with the path printed by the first.

```bash
uv run python scripts/install_pcc1_toolchain.py --from-source . --stage-only
uv run python scripts/install_pcc1_toolchain.py --activate INSTALLATION
```

The switch is atomic and keeps the previous version. Use the printed
transaction with `--rollback` to switch back. Use `--promote` to require
complete validation results before switching. See the
[toolchain guide](docs/developer-reference.md#one-installed-compiler-for-multiple-projects).

## Quick start

These examples use pcc0 from a checkout. With a matching
[installed native compiler](#install-pcc1-from-source), replace
`uv run pcc` with `pcc1` in the compile commands.

### Compile Python

Save the following program as `square.py`.

```python
def square(n: int) -> int:
    return n * n

print(square(7))
```

```bash
uv run pcc square.py -o square
./square               # 49
```

From a checkout, the first compilation also builds pcc's runtime, which takes
several minutes on a busy or slower machine. Later compilations reuse it.

Without `-o`, pcc compiles and runs the program in one step. `--emit-llvm=PATH`
writes the IR instead of an executable. See
[command modes](docs/developer-reference.md#command-modes) and the
[Python frontend scope](docs/developer-reference.md#python-frontend).

### Compile C

Save the following program as `hello.c`.

```c
#include <stdio.h>

int add(int a, int b) { return a + b; }

int main(void) {
    printf("%d\n", add(20, 22));
    return 0;
}
```

```bash
uv run pcc hello.c -o hello_c
./hello_c              # 42
```

For multi-file programs, Makefile projects and libraries such as PostgreSQL's
`libpq`, see [Compiling C with pcc](docs/c-howto.md).

## Packages

To claim support, both compilers must build the unmodified package and
pass its own tests. Fixes belong in the language, runtime or C API so that
every package benefits. CPython wheels supply reference results only.
Each compiler must build the extensions its own programs load.

### NumPy 2.4.4 with pcc1

On macOS arm64, pcc0 and pcc1 each built NumPy using the same scalar
configuration. Each compiler built Cython 3.2.4, regenerated the nine
`numpy.random` C files and compiled NumPy's C and C++ sources.
All 177 object files and 19 linked extensions
[matched byte for byte](docs/developer-reference.md#configured-scalar-builds-of-numpy-244)
between compilers. This run used a pcc1 relinked after a
[compiler fix](https://github.com/allstoalls/pcc/commit/cbe8519bab04ac0e5b2e7d56b592064291005bb4).

Both compilers built the same Python programs against their own extensions.
The [test driver](tests/integration/numpy_native_import.py) checked which
libraries the programs loaded, including `_multiarray_umath` and
`_umath_linalg`, and verified that they ran without libpython.

| Check | Result for both compilers |
|---|---|
| [Import](tests/integration/test_numpy_l4_pcc1_gate.py) and [array arithmetic](tests/integration/test_numpy_l5_pcc1_gate.py) | NumPy reported 2.4.4. Adding 1 to `[1, 2, 3]` produced `[2, 3, 4]`. A quadratic fit recovered all three coefficients within `1e-10`. |
| [Behavior across 19 areas](tests/integration/test_numpy_behavior_gate.py) | All [99 output lines](tests/integration/numpy_behavior.json) matched CPython 3.14.7 with NumPy 2.4.4. Cases include dtypes, indexing, broadcasting, reductions, linear algebra, FFTs, random numbers and serialization. The program rounds selected floating-point results before printing. |
| [Unmodified NumPy tests](tests/integration/test_numpy_upstream_checks.py) | Nine tests from four upstream files passed. They check exports, versions, error handling and matrix diagonals. |

#### From source to an installed application

The builds above used a configured Meson target list. Separate macOS arm64
runs tested two steps that matter for a fresh installation.

- **Building from an unconfigured source tree.** After a fix for compiling
  Meson, [pcc0 built all 177 objects and 19 extensions](https://github.com/allstoalls/pcc/issues/386#issuecomment-8158868591)
  and produced a local wheel that installed successfully. A repeat with a
  fresh pcc1 containing that fix is still pending.
- **Installing by name.** A [local 0.1.8 test distribution](https://github.com/allstoalls/pcc/issues/166#issuecomment-8153464419)
  included a pcc-native NumPy wheel. In a fresh environment,
  `pcc1 -m pip install numpy` installed all 19 extensions from that wheel.
  A second install left them unchanged. Compiling the [matrix program](tests/integration/test_bundled_native_numpy.py)
  hit the 720-second limit before execution. The default build bundles
  [no third-party wheels](docs/developer-reference.md#install-application-packages-into-one-environment).

The full upstream test suite and the Linux x86_64 package run remain open.
For the build inputs, commands and isolated package directory, see
[source compilation and linking](docs/developer-reference.md#source-compilation-and-linking).
The [NumPy workload](docs/compat/pcc1-cpython-replacement-workloads.json)
also requires a fully offline source build, resource measurements and
cleanup checks.

### Other packages

- **pproxy 1.9.5.** On macOS arm64, pcc1 from a local 0.1.8 wheel
  installed and ran the [unmodified service](https://github.com/allstoalls/pcc/issues/307#issuecomment-8141867393)
  with host tools blocked. The [test](tests/integration/test_pcc1_pure_python_service_replacement.py)
  matched CPython 3.15.3 for 16 concurrent requests, HTTP and SOCKS5 before
  and after reload, status and shutdown. The [30-minute load test](https://github.com/allstoalls/pcc/issues/168)
  remains open.
- **PyTorch 2.16.0, strict-native.** On macOS arm64, pcc0 compiled
  [86 of 90 c10 sources](docs/reports/pytorch-claim-policy.md#strict-native-c10-census).
  With stand-ins for GoogleTest, fmt and cpuinfo, all
  [56 test programs](docs/reports/pytorch-claim-policy.md#c10s-own-tests)
  passed. pcc1 passed a [gradient-mode check](docs/reports/pytorch-claim-policy.md#strict-native-gradient-mode-probe)
  using two c10 sources. Neither compiler has completed a `torch` import.
- **simplejson 4.1.1.** The [extension test](tests/integration/test_pcc1_generic_package_abi_matrix.py)
  checks the native `_speedups` module. A complete pcc1 build and test run
  remains unverified.

### Install a package

Check the package directory and install with the same compiler in the
same shell. Replace `PACKAGE` with the package name or local path.

```bash
pcc1 env info --json
pcc1 -m pip install PACKAGE
```

An active virtual environment or `uv run` can change the selected directory.
Compile in that same environment and run a program that imports the package
to verify it. See [package environments](docs/developer-reference.md#install-application-packages-into-one-environment)
and [package status](docs/compat/package-status.md).

## What replacing CPython takes

pcc aims to run ordinary Python programs and packages with the same behavior
as CPython, from arbitrary-precision integers to finalizers. The native
compiler must build, install and run them without a host Python installation
and must reproduce itself.

The [replacement contract](docs/compat/pcc1-cpython-replacement-matrix.json)
sets three levels. Each includes the ones before it.

| Level | pcc1 replaces CPython for | State |
|---|---|---|
| [1](https://github.com/allstoalls/pcc/issues/168) | A pure-Python network service, from installation to a 30-minute run | Not reached |
| [2](https://github.com/allstoalls/pcc/issues/169) | NumPy, PyTorch, other native extensions and build tools | Not reached |
| [3](https://github.com/allstoalls/pcc/issues/170) | The `python3` command, language, standard library and packages | Not reached |

## Python semantics

A program compiled by pcc should print, raise and clean up exactly as it does
on CPython. [CPython 3.15.3](docs/compat/pcc1-cpython-replacement-matrix.json)
is the reference. Save the following program as `lifetime.py`.

```python
import weakref


class Node:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("freed", self.name)


node = Node("a")
ref = weakref.ref(node)
print(2 ** 100)
print(ref() is node)
del node
print(ref())
```

```bash
uv run pcc lifetime.py -o lifetime
./lifetime
```

On macOS arm64 the compiled program and CPython printed the same output.

```text
1267650600228229401496703205376
True
freed a
None
```

Optimizations must preserve Python behavior.

- **Python integers have arbitrary precision.** Small values use a fast
  path. Explicit types such as `pcc.i64` and [value fields](#value-types)
  have fixed widths.
- **Objects keep their identity and lifetime.** This covers `is`, `id`, weak
  references, `__del__`, resurrection and suspended generators and coroutines.
- **Unsupported code needs a diagnostic.** pcc must report what it cannot
  compile without handing the work to CPython.

Compiled programs run without a GIL. The native runtime counts references
atomically.

The [feature inventory](specs/features/python.json) records the scope of
each implementation. It covers generic annotation scopes, lazy type aliases
and subclasses of `bytearray` in specific cases. Subclasses of `complex`,
`enumerate` and `zip` still lack native layouts. Implementation status and
verification with pcc1 are tracked separately. See the
[semantics evidence](docs/python-scorecard.md) and
[language checks](https://github.com/allstoalls/pcc/issues/164) for the
remaining CPython comparisons.

## Self-hosting

Each stage compiles the same compiler source.

```text
pcc0 (on CPython)  ->  pcc1  ->  pcc2  ->  pcc3
```

By default the [bootstrap driver](scripts/bootstrap.py) stops when two successive
compiler binaries match byte for byte. If pcc2 differs from pcc1, pcc2
must build an identical pcc3. [Local runs](docs/status.md#release-candidate)
on macOS arm64 and Linux arm64 reproduced pcc1 at Stage2.

In a [macOS arm64 run at `c8bfcece5`](https://github.com/allstoalls/pcc/issues/200#issuecomment-8157579936),
Stage1 took 682.028 seconds and Stage2 took 722.779 seconds. The two
binaries matched and linked only libSystem. Stage3 did not run. The
[performance target](https://github.com/allstoalls/pcc/issues/200) is for
Stage2 to take no longer than Stage1. Four-platform validation is still open.

[PCC Tune](docs/design/pcc-self-optimization.md) is PCC's optimization
framework (M1–M7). It uses compiler builds and ordinary Python programs
to find expensive work. Offline experiments can
feed a verified choice into the next round of slot promotion, pass selection
or task scheduling. A smaller test program or a shorter modeled schedule
still needs a separate check on a full build.

To build just Stage1 from a checkout, run the following command. It writes
`build/bootstrap/pcc1` on macOS and Linux.

```bash
uv run python scripts/bootstrap.py --stage 1 --out-dir build/bootstrap
```

For a compiler on your `PATH`, use the [source installer](#install-pcc1-from-source).

## Garbage collection

pcc uses one collector, written in Python. Work on object ownership and
finalization continues.

- **Reference counting** normally frees an object when its last reference
  goes away. The [lifetime example](#python-semantics) checks the order of
  finalization and weak-reference cleanup.
- **A generational cycle collector** handles objects that refer to each other.
  Most automatic collections examine only young containers.
- **Full collections run in bounded steps** with the program running in
  between, instead of one stop over the whole heap. In a multithreaded program
  they can run on a background thread.
- **Threads need no GIL.** Reference counts are atomic and containers are
  locked, so native threads can run Python code at the same time.

See the [collector reference](docs/developer-reference.md#garbage-collection).

## Beyond CPython

These optional features extend Python. The table shows which parts of the
same source can also run under CPython.

| Feature | How a program uses it | On CPython |
|---|---|---|
| [Virtual threads](#virtual-threads) | Calls to `pcc.virtual_thread` | Not available |
| [Value types](#value-types) | The `@pcc.valueclass` decorator | Runs as a frozen dataclass |
| [GPU kernels](#gpu-kernels) | The `@gpu.kernel` decorator and `gpu.launch` | Not available |
| [Proofs](#proofs) | Types from `pcc.proof` | The checker itself runs there |

### Virtual threads

A virtual thread is a task that pcc's scheduler runs on a small pool of OS
threads. Waiting for a timer, channel or socket parks only that task. Save the
following program as `sleepers.py`. It uses ordinary function calls without
`async` or `await`.

```python
import pcc.virtual_thread as vt


def worker(number: int) -> int:
    vt.sleep_current(100)          # milliseconds; parks only this virtual thread
    return number


with vt.scope() as s:
    tasks = [s.spawn(worker, number) for number in range(10_000)]

print(sum(task.result() for task in tasks))
```

```bash
uv run pcc sleepers.py -o sleepers
./sleepers             # 49995000
```

The block ends when every task it started has ended. If a task fails, the others
are cancelled and the block raises that error. `vt.scope(timeout=5)` cancels the
tasks still running after five seconds and raises `TimeoutError`.

The 10,000 tasks each sleep for 100 ms, and the whole program finished in about
half a second on an M2 Max that was busy with other builds.
The [virtual thread API](docs/virtual-threads.md)
works only in compiled programs. [pcc-gateway](https://github.com/allstoalls/pcc-gateway)
uses it for its HTTP server.

`async`/`await` and `asyncio` are supported too, with incomplete coverage.

One [request-handling comparison](docs/performance/handler-asyncio-comparison.md)
used a pcc0-compiled program and asyncio on CPython 3.15.0. It measured
in-process request handling without network I/O.

| pcc | asyncio | pcc requests per second |
|---|---|---|
| 4 processes | 4 processes | About 15% more |
| 1 process | 1 process | 1–2% fewer |
| 1 process with 4 OS threads | 4 processes | 15–17% fewer |

### Value types

The `@pcc.valueclass` decorator defines an immutable class whose values
have no object identity. The compiler can keep their fields in registers.
Save this example as `points.py`.

```python
import pcc


@pcc.valueclass
class Point:
    x: int
    y: int


def walk(steps: int) -> Point:
    p = Point(0, 0)
    for i in range(steps):
        p = Point(p.x + i, p.y + 1)
    return p


end = walk(1_000_000)
print(end.x, end.y)
print(end == Point(499999500000, 1000000))
```

```bash
uv run pcc points.py -o points
./points
```

```text
499999500000 1000000
True
```

The loop in `walk` can create a million `Point` values without allocating
an object for each one. On CPython the decorator makes `Point` a frozen
dataclass, so the same file runs there with the same output.

Value types cannot be compared with `is`, define `__del__` or inherit from
another class. pcc reports such code as an error. A value that reaches
dynamically typed code is boxed into an object. Some conversions are
[incomplete](docs/design/v-p1-val-contract.md). An `int` field is 64
bits wide, and storing a larger value raises `OverflowError`.

### GPU kernels

A function marked `@gpu.kernel` runs on the GPU, once per thread. pcc translates
it to Metal shader code, and the compiled program launches it through the system
Metal framework. The following program shows how the caller receives a
division error. Save it as `gpu_divide.py`.

```python
import struct

from pcc import gpu


@gpu.kernel
def divide(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32):
    i = gpu.thread_id_x()
    out[i] = a[i] / b[i]


a = struct.pack("<4f", 1.0, 2.0, 3.0, 4.0)
b = struct.pack("<4f", 2.0, 4.0, 8.0, 16.0)
out = bytearray(16)
gpu.launch(divide, a, b, out, count=4)
print(struct.unpack("<4f", out))

try:
    gpu.launch(divide, a, bytes(16), out, count=4)
except ZeroDivisionError as error:
    print("ZeroDivisionError:", error)
print(struct.unpack("<4f", out))
```

```bash
uv run pcc --gpu-backend=metal gpu_divide.py -o gpu_divide
./gpu_divide
```

```text
(0.5, 0.5, 0.375, 0.25)
ZeroDivisionError: division by zero
(0.5, 0.5, 0.375, 0.25)
```

The second launch divides by zero on the GPU. The program gets a Python
exception, and `out` keeps its earlier contents.

- **Kernel code** can use loops, integer and float arithmetic, `math.sqrt`,
  `math.exp`, and thread groups with shared memory and barriers.
- **Tensors** stay on the GPU between launches. Model weights can be used
  directly from a mapped file, without a copy.
- **Inference** is the first real use. [pcc-llm](https://github.com/allstoalls/pcc-llm)
  runs a small language model this way. In a test, 20 generated tokens and all
  their scores matched a CPU reference bit for bit.

Kernels need a Mac with Apple silicon and have been checked only in programs
compiled by pcc0. pcc does not move ordinary Python code to the GPU. See the
[interface](pcc/gpu.py) and the
[design and results](docs/design/pcc-local-model-architecture.md).

### Proofs

A proof can cover every input allowed by its assumptions. pcc includes a proof
checker whose definitions, statements and proofs are written in Python syntax.
Save the following example as `addition.py`.

```python
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat, suc


def cong_suc[a: Nat, b: Nat](e: Eq[a, b]) -> Eq[suc(a), suc(b)]:
    match e:
        case Refl():
            return Refl()


def zero_plus(n: Nat) -> Eq[0 + n, n]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong_suc(zero_plus(n - 1))
```

```bash
uv run python -m pcc.proof check addition.py
```

The return type of `zero_plus` is the claim that `0 + n` equals `n` for every
natural number, and its body is the proof by induction. If you change the claim
to `Eq[0 + n, n + 1]`, the checker rejects it. A small kernel rechecks every
step.

pcc uses the checker on its own garbage collector. In the
[collector model](pcc/proof/handover.py), rechecking a group of objects
keeps everything reachable from a live reference. The checker also proves
properties of [functions extracted from the runtime source](docs/research/agda-class-proof-checker-exploration.md#what-is-proved-about-the-source),
including how `_recheck_batch` marks objects after finalizers run.

The checker also [runs as a native program](docs/research/agda-class-proof-checker-exploration.md#the-checker-as-a-native-program).
On macOS arm64, pcc0 compiled it with the self backend. All 426 tests in
the 2026-12-22 run passed with the native checker and CPython. A build
of the checker by pcc1 remains open. See the
[design and current state](docs/research/agda-class-proof-checker-exploration.md)
for the scope of the proofs.

## Performance

A typed integer loop can run on machine integers and switch to arbitrary
precision before a result overflows. Other workloads still cost more
than on CPython.

These measurements compare the CPU time of **programs compiled by pcc0**
with the same programs running on CPython 3.15.0. They were taken on an
M2 Max running macOS arm64 on 2026-12-23. They exclude compilation and
do not measure pcc1 or NumPy performance.

| Program | CPU time relative to CPython |
|---|---|
| Starting and exiting | 0.22 |
| Loop over annotated integers | 0.35 |
| Loop over annotated floats | 0.40 |
| Recursive function calls | 1.13 |
| Dictionary insertions | 1.53 |
| Calling closures from a list | 1.83 |
| Text formatting, splitting and sorting | 2.19 |
| Creating objects and calling methods | 3.53 |

Below 1, pcc is faster. The [full results](docs/performance/python-programs-2026-12-23.md)
list the programs, the conditions and the command to repeat the run. The goal
includes long-running programs, where pauses, memory use and throughput over
time matter more than one fast run.

## How it works

```text
Python, C, C++, Go, Rust, Java
        |  parse, check types, lower
     PCC IR (LLVM syntax, no LLVM libraries)
        |  optimizer, code generator, object writer, linker
   native executable + pcc runtime
```

- **C frontend.** pcc has its own C preprocessor, parser and code generator. The
  tests build SQLite, zlib and PCRE with pcc's own linker. The tested builds of
  PostgreSQL's `libpq` and Lua use the host C compiler to link. See
  [Compiling C with pcc](docs/c-howto.md).
- **C interop.** Compiled Python calls C functions through `pcc.extern`.
  CPython programs can use pcc as a library. On macOS arm64,
  `pcc.module("add.c")` compiles a C file and returns it as a module. See
  [calling C from CPython](docs/developer-reference.md#call-c-from-cpython) and
  the [API source](pcc/api.py).
- **More languages.** Python extensions are written in more than C, so pcc has
  its own C++, Rust, Go and Java frontends. See the
  [examples](docs/multilanguage-examples.md) and
  [their status](docs/multilanguage-status.md). On macOS arm64, the C++ frontend
  builds TinyXML2 and passes its tests. See the [c10 results](#other-packages)
  for the dependencies used with PyTorch. Go, Rust and Java compile small
  programs on macOS arm64. Their target projects remain open, and some
  Rust programs still need an external `rustc` check.
- **WebAssembly.** `--target wasm64-unknown-unknown` compiles a C, C++ or Python
  program to one page for a browser or one script for Node or Deno, with pcc's
  own backend, linker and runtime. The other frontends reach it too. See
  [WebAssembly programs](docs/wasm64.md) for browser versions and limits.
- **Tools.** `--emit-llvm=PATH` writes the IR, `-g` adds line information and
  `--diagnostic-format=json` or `sarif` makes errors machine-readable. Commands
  to inspect binaries and generate C bindings are
  [in progress](docs/developer-reference.md#python-library-and-inspection-tools-in-progress).

The [architecture overview](docs/architecture/01-overview.md) maps these parts
to the source tree.

## Related projects

These experimental projects develop applications for pcc and the libraries
those applications need. One goal is an offline coding agent with a native
interface, network services and local model inference.

| Project | What it provides |
|---|---|
| [pcc-llm](https://github.com/allstoalls/pcc-llm) | Local inference for llama2.c models on Apple silicon GPUs |
| [pcc-gateway](https://github.com/allstoalls/pcc-gateway) | HTTP/1.1 gateway and web framework built on virtual threads |
| [pcc-gui](https://github.com/allstoalls/pcc-gui) | Declarative desktop GUI framework for macOS on Apple silicon |
| [harness](https://github.com/allstoalls/harness) | Python translation of DeepSeek Harness, currently a preview of its welcome screen |
| [pcc-js](https://github.com/allstoalls/pcc-js), [pcc-node](https://github.com/allstoalls/pcc-node), [pcc-web](https://github.com/allstoalls/pcc-web), [pcc-electron](https://github.com/allstoalls/pcc-electron) | JavaScript, Node, browser and Electron behavior in Python, used by harness |

## Documentation

- [Project intent](docs/project-intent.md) and the
  [compiler contract](docs/compiler-contract.md) define the goals and what
  pcc must do without outside tools.
- [Current status](docs/status.md) lists results, blockers and the
  [work order](docs/status.md#work-order).
- [Package status](docs/compat/package-status.md) and
  [semantics evidence](docs/python-scorecard.md) track progress toward
  replacing CPython.
- The [developer reference](docs/developer-reference.md) covers command
  modes, APIs, [environment controls](docs/developer-reference.md#environment-controls)
  and [virtual threads](docs/developer-reference.md#virtual-threads-effects-and-proof-checks).
- [Kernels in Python](docs/kernel-images.md) explains how to build bootable
  AArch64 images.
- Start with [contributing](AGENTS.md), the [validation workflow](docs/validation-workflow.md)
  and [development tools](docs/development-tools.md) when changing pcc.
- The [investigation index](docs/investigations/INDEX.md) and
  [knowledge index](docs/knowledge/README.md) collect experiments and corrections.

The older [Python tutorial](docs/python-tutorial.md),
[how-to](docs/python-howto.md) and [limitations](docs/python-limitations.md)
describe earlier designs and are kept as history.

## License

[MIT](LICENSE)
