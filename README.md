# pcc

[![PyPI](https://img.shields.io/pypi/v/python-cc)](https://pypi.org/project/python-cc/)
[![Python](https://img.shields.io/badge/python-3.15.3-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A Python compiler, written in Python, built to replace CPython.**

pcc compiles Python programs and the packages they use into native executables
that run without CPython or libpython. The goal is to take over the `python3`
role: the same language behavior and the same packages, on a compiler that can
rebuild itself.

pcc owns every step from source to machine code: the frontends, optimizer,
code generator, linker and runtime. It uses no external LLVM or C compiler, so
each layer can be read, changed and rebuilt. Compiled programs need only the
operating system's own libraries.

pcc is experimental and does not replace CPython yet.
[Where pcc stands](#where-pcc-stands) says what works today.

## What replacing CPython takes

- **Python semantics.** A compiled program must behave as it does on CPython,
  from arbitrary-precision integers to finalizers. Speed never justifies a
  change in behavior. See [Python semantics](#python-semantics).
- **Packages.** NumPy, PyTorch and other packages must build from their
  unmodified sources and pass their own tests. See [Packages](#packages).
- **Independence.** The compiler must build, install and run programs with no
  CPython on the machine, and must reproduce itself.
  See [Self-hosting](#self-hosting).

pcc also adds features that Python does not have:
[virtual threads](#virtual-threads), [value types](#value-types) that need no
heap allocation, [GPU kernels](#gpu-kernels) and machine-checked
[proofs](#proofs). They are optional. See [Beyond CPython](#beyond-cpython).

Two compilers appear throughout this page. **pcc0** is the compiler's Python
source running on CPython, which is the `pcc` command you install below.
**pcc1** is the native compiler that pcc0 builds from the same source. Replacing
CPython means pcc1 does all the work on its own.

The [replacement contract](docs/compat/pcc1-cpython-replacement-matrix.json)
sets three levels. Each includes the ones before it.

| Level | pcc1 replaces CPython for | State |
|---|---|---|
| [1](https://github.com/allstoalls/pcc/issues/168) | A pure-Python network service, from installation to a 30-minute run | Not reached |
| [2](https://github.com/allstoalls/pcc/issues/169) | NumPy, PyTorch, other native extensions and build tools | Not reached |
| [3](https://github.com/allstoalls/pcc/issues/170) | `python3` itself: language, standard library, command line and packages | Not reached |

## Where pcc stands

| Area | Today |
|---|---|
| Python programs | The quick-start examples compile and run on macOS arm64 and Linux x86_64. Language and standard-library coverage is incomplete. |
| Packages | On macOS arm64, pcc0 and pcc1 each build and link all 19 scalar NumPy extensions and pass nine upstream checks. End-to-end package builds and test suites remain open. |
| Self-hosting | In a local run on 2026-12-20, pcc1 rebuilt itself byte for byte on macOS arm64 and Linux arm64. CI has not confirmed this yet. |
| Platforms | pcc1 builds for macOS arm64, Linux x86_64, Linux arm64 and Windows x86_64 passed their [installation checks](https://github.com/allstoalls/pcc/actions/runs/49009133085). The wheels are not published yet. |
| Garbage collection | One collector, with reference counting and generational cycle collection, in every compiled program. Work on ownership and finalization bugs continues. |
| Virtual threads | Compiled programs can wait on timers, channels and sockets. The [example](#virtual-threads) was run on macOS arm64. |
| Value types | Local variables, arguments and return values can stay unboxed. An `int` field is 64 bits wide. Some conversions to objects are incomplete. |
| GPU | Python kernels run on Apple silicon through Metal, in programs compiled by pcc0. |
| Proofs | The checker accepts proofs about models of the collector. Host pcc compiles it to a native program that gives the same verdicts as on CPython. |
| Performance | Annotated number loops run 2–3 times faster than on CPython. Dictionaries, closures, text and objects run about 1.5–3.5 times slower. See the [measurements](#performance). |
| C | Single files, multi-file programs and Makefile projects compile. The tests build SQLite, zlib and PCRE. |
| C++ | On macOS arm64, pcc0 builds PyTorch's c10 library and its 56 test programs, and [all of them pass](docs/reports/pytorch-claim-policy.md#c10s-own-tests). GoogleTest, fmt and cpuinfo are replaced by small stand-ins. The [language guide](docs/cpp-frontend.md) lists what is missing. |
| Go, Rust and Java | Small single-file programs compile on macOS arm64. |

[Current status](docs/status.md) lists the open blockers, and the
[CI runs](https://github.com/allstoalls/pcc/actions/workflows/pcc1-package-parity.yml)
show the latest validation.

## Install

Install the released compilers with [uv](https://docs.astral.sh/uv/):

```bash
uv tool install python-cc
```

This puts two commands on your `PATH`: `pcc`, which runs on CPython, and
`pcc1`, the native compiler. There are wheels for macOS arm64, Linux x86_64,
Linux arm64 and Windows x86_64. Each one contains the compiled runtime, so the
first compilation does not have to build it. `uv tool upgrade python-cc`
installs a later release.

### From a checkout

To work on pcc or use the latest source, install Git and uv, then run:

```bash
git clone https://github.com/allstoalls/pcc.git
cd pcc
uv sync --locked
uv run pcc --help
```

pcc supports Python 3.15.3 only. uv reads that version from
`.python-version` and downloads it if needed. If a command reports a locale or encoding error, see
[locale troubleshooting](docs/developer-reference.md#locale-troubleshooting).

On macOS and Linux, one more command builds `pcc1` from the checkout and
installs it as `~/.local/bin/pcc1`:

```bash
uv run python scripts/install_pcc1_toolchain.py --from-source .
```

It builds the compiler, has that compiler build itself, and compiles a test
program before it installs anything. An existing command is never replaced.
To upgrade, prepare the new version first, then switch to it with the
`installation` path that the first command prints:

```bash
uv run python scripts/install_pcc1_toolchain.py --from-source . --stage-only
uv run python scripts/install_pcc1_toolchain.py --activate INSTALLATION
```

The switch is atomic and keeps the previous version. It prints a transaction
that `--rollback` takes to go back. `--promote` also switches, but it refuses a
version without a complete set of test results. The
[toolchain guide](docs/developer-reference.md#one-installed-compiler-for-multiple-projects)
explains both.

## Quick start

These commands use the source checkout. With the released package, leave out
`uv run`; `pcc1` takes the same arguments as `pcc`.

### Compile Python

Save this as `square.py`:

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

Save this as `hello.c`:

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

## Python semantics

A program compiled by pcc should print, raise and clean up exactly as it does
on CPython. [CPython 3.15.3](docs/compat/pcc1-cpython-replacement-matrix.json)
is the reference. Save this as `lifetime.py`:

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

The compiled program, checked on macOS arm64, and CPython both print:

```text
1267650600228229401496703205376
True
freed a
None
```

The commitments behind this example:

- **Integers never overflow.** Small values use a fast path and grow into
  arbitrary precision. Fixed-width integers exist only as explicit types such
  as `pcc.i64`, which Python does not have.
- **Objects keep their identity and lifetime.** This covers `is`, `id`, weak
  references, `__del__`, resurrection and suspended generators and coroutines.
- **Missing features are reported.** pcc must reject what it cannot compile
  yet, with a diagnostic. It must not hand the work to CPython.

One difference is deliberate: compiled programs have no GIL. Every native
runtime is threaded and counts references atomically.

The [feature inventory](specs/features/python.json) records the behavior that
has been checked and the known gaps. The gaps include annotation scopes, lazy
type aliases and classes that derive from `bytearray`. CPython's own `Lib/test`
suite has no native pcc results yet. The
[semantics evidence](docs/python-scorecard.md) and
[issue 164](https://github.com/allstoalls/pcc/issues/164) track the rest.

## Packages

Without its packages, a Python implementation cannot replace CPython. pcc
builds packages from their original sources, including C, C++ and Cython
extensions, with its own toolchain. Two rules apply:

- **No special cases.** The compiler must contain no code for a particular
  package. A failure in NumPy is fixed in the language, runtime or C API
  support, so other packages benefit too.
- **No borrowed binaries.** Wheels built for CPython do not count. pcc0 and
  pcc1 must each build the package and pass its own tests.

These are the target packages and the results so far on macOS arm64.
**No package meets the second rule yet.**

| Package | Target workload | pcc0 | pcc1 |
|---|---|---|---|
| pproxy 1.9.5 | Pure-Python service | Not tested | Not tested |
| NumPy 2.4.4 | Arrays, dtypes, linear algebra and serialization | Import, addition and `polyfit` with its own core | Same checks with its own core |
| PyTorch 2.16.0 | CPU tensors, views, autograd and serialization | [86 of the 90 c10 core sources](docs/reports/pytorch-claim-policy.md#strict-native-c10-census) compile, the others need submodules; with stand-ins for these, [c10's 56 test programs](docs/reports/pytorch-claim-policy.md#c10s-own-tests) pass on macOS arm64 | Two c10 sources pass a [gradient-mode probe](docs/reports/pytorch-claim-policy.md#strict-native-gradient-mode-probe) |
| simplejson 4.1.1 | Native extension | Not tested | Not tested |

Both compilers used the same configured NumPy sources on macOS arm64.
All 177 C and C++ objects and all 19 extensions matched byte for byte.
Each program loaded its own core and linear algebra libraries without
libpython. Both passed [nine unchanged NumPy tests](tests/integration/test_numpy_upstream_checks.py).
The build reused generated files from Meson. Separately,
both compilers built Cython 3.2.4 and reproduced the nine `numpy.random`
C sources generated by Cython on CPython.
[Package status](docs/compat/package-status.md) has the measurements and the
rules for claiming support.

### Install a package

pcc installs packages into its own environment. Check which one is selected:

```bash
uv run pcc env info --json
```

With [pcc1](#self-hosting) on your `PATH`, run `pcc1 -m pip install PACKAGE`.
Install and compile in the same environment, because `uv run` or an active
virtual environment can select a different one. An installed package may still
fail to compile or run. See
[package environments](docs/developer-reference.md#install-application-packages-into-one-environment).

## Self-hosting

A compiler that needs CPython to build itself cannot replace CPython. pcc is
compiled in stages:

```text
pcc0 (on CPython)  ->  pcc1  ->  pcc2  ->  pcc3
```

When a stage reproduces its own compiler byte for byte, pcc has reached a
[fixed point](docs/developer-reference.md#bootstrap) and no longer needs CPython
to build itself. Local runs on 2026-12-20 reached that point on macOS arm64 and
Linux arm64. The remaining work is to finish within the time and memory limits
on all four platforms, tracked in
[issue 200](https://github.com/allstoalls/pcc/issues/200).

Build pcc1 from the checkout. The result is `build/bootstrap/pcc1`:

```bash
uv run python scripts/bootstrap.py --stage 1 --out-dir build/bootstrap
```

A measured run of this stage took about 8 minutes on an M2 Max with ten
workers. A small machine can need over an hour. To install one `pcc1` on your `PATH` on macOS arm64,
see the [toolchain guide](docs/developer-reference.md#one-installed-compiler-for-multiple-projects).

## Performance

pcc takes a faster path only where Python's behavior stays the same. A typed
integer loop, for example, runs on machine integers and switches to arbitrary
precision before a result could overflow.

Most Python code does not have such a path yet and runs slower than on CPython.
These are small programs, each stressing one thing, compared with
CPython 3.15.0 on 2026-12-23 on an M2 Max:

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

## Garbage collection

pcc has its own collector, written in Python like the rest of the runtime. It
keeps the object lifetimes Python programs rely on:

- **Reference counting** frees an object as soon as its last reference goes, so
  `__del__` runs at the same point as on CPython.
- **A generational cycle collector** handles objects that refer to each other.
  Most automatic collections examine only young containers.
- **Full collections run in bounded steps** with the program running in
  between, instead of one stop over the whole heap. In a multithreaded program
  they can run on a background thread.
- **Threads need no GIL.** Reference counts are atomic and containers are
  locked, so native threads can run Python code at the same time.

See the [collector reference](docs/developer-reference.md#garbage-collection).

## Beyond CPython

Everything above is about running Python as it is. The features in this part are
pcc's own additions. Python does not have them, and programs that do not use
them behave as before.

| Feature | How a program uses it | On CPython |
|---|---|---|
| [Virtual threads](#virtual-threads) | Calls to `pcc.virtual_thread` | Not available |
| [Value types](#value-types) | The `@pcc.valueclass` decorator | Runs as a frozen dataclass |
| [GPU kernels](#gpu-kernels) | The `@gpu.kernel` decorator and `gpu.launch` | Not available |
| [Proofs](#proofs) | Types from `pcc.proof` | The checker itself runs there |

### Virtual threads

A virtual thread is a task that pcc's scheduler runs on a small pool of OS
threads. Waiting for a timer, channel or socket parks only that task. The code
is ordinary Python, without `async` or `await`. Save this as `sleepers.py`:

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
half a second on an M2 Max that was busy with other builds. `pcc.virtual_thread`
works only in compiled programs; [Virtual threads](docs/virtual-threads.md)
describes the rest of it.
[pcc-gateway](https://github.com/allstoalls/pcc-gateway) builds its HTTP server
on them.

`async`/`await` and `asyncio` are supported too, with incomplete coverage.

One [request-handling comparison](docs/performance/handler-asyncio-comparison.md)
measured virtual threads against asyncio on CPython 3.15.0:

| pcc | asyncio | pcc requests per second |
|---|---|---|
| 4 processes | 4 processes | About 15% more |
| 1 process | 1 process | 1–2% fewer |
| 1 process with 4 OS threads | 4 processes | 15–17% fewer |

### Value types

Python has no value types: every object has an identity, which usually costs a
heap allocation. pcc adds the `@pcc.valueclass` decorator for immutable classes
that give up identity, so their fields can stay in registers. Save this as
`points.py`:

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

The loop in `walk` creates a million `Point` values and allocates none of them
as objects. On CPython the decorator makes `Point` a frozen dataclass, so the
same file runs there with the same output.

Value types cannot be compared with `is`, define `__del__` or inherit from
another class. pcc reports such code as an error. A value that reaches
dynamically typed code is boxed into an object; some of these conversions are
[incomplete](docs/design/v-p1-val-contract.md). An `int` field is 64
bits wide, and storing a larger value raises `OverflowError`.

### GPU kernels

A function marked `@gpu.kernel` runs on the GPU, once per thread. pcc translates
it to Metal shader code, and the compiled program launches it through the system
Metal framework. Kernels keep Python's rules, including its exceptions. Save
this as `gpu_divide.py`:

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

Tests check some inputs. A proof covers all of them. pcc includes a proof
checker whose definitions, statements and proofs are written in Python syntax.
Save this as `addition.py`:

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

pcc uses the checker on itself. One set of proofs covers a
[model of the collector](pcc/proof/handover.py): when it rechecks a group of
objects, everything reachable from a live reference is kept. The proofs cover
the model. Native tests compare the model with the real collector.

The aim is the reach of a full proof assistant, applied to pcc itself and to
the programs its users write. Today the checker runs on CPython and handles a
limited part of the language. See the
[design and current state](docs/research/agda-class-proof-checker-exploration.md).

## How it works

```text
Python, C, C++, Go, Rust, Java
        |  frontends: parse, check types, lower
     PCC IR (LLVM syntax, no LLVM libraries)
        |  optimizer, code generator, object writer, linker
   native executable + pcc runtime
```

- **C frontend.** pcc has its own C preprocessor, parser and code generator. The
  tests build SQLite, zlib and PCRE with pcc's own linker. PostgreSQL's `libpq`
  and Lua still need the host C compiler to link. See
  [Compiling C with pcc](docs/c-howto.md).
- **C interop.** Compiled Python calls C functions through `pcc.extern`.
  CPython programs can use pcc as a library: on macOS arm64,
  `pcc.module("add.c")` compiles a C file and returns it as a module. See
  [calling C from CPython](docs/developer-reference.md#call-c-from-cpython) and
  the [API source](pcc/api.py).
- **More languages.** Python extensions are written in more than C, so pcc has
  its own C++, Rust, Go and Java frontends. See the
  [examples](docs/multilanguage-examples.md) and
  [their status](docs/multilanguage-status.md). On macOS arm64, the C++ frontend
  builds TinyXML2 and PyTorch's c10, and both pass their own tests. The other three
  do not build their target projects yet, and the Rust frontend still needs an
  external `rustc` check for some programs.
- **Tools.** `--emit-llvm=PATH` writes the IR, `-g` adds line information and
  `--diagnostic-format=json` or `sarif` makes errors machine-readable. Commands
  to inspect binaries and generate C bindings are
  [in progress](docs/developer-reference.md#python-library-and-inspection-tools-in-progress).

The [architecture overview](docs/architecture/01-overview.md) maps these parts
to the source tree.

## Related projects

These projects develop applications for pcc and the libraries they need. An
offline coding agent is one example: pcc would compile its interface, network
services and model inference. All of these projects are experimental.

| Project | What it provides |
|---|---|
| [pcc-llm](https://github.com/allstoalls/pcc-llm) | Local inference for llama2.c models on Apple silicon GPUs |
| [pcc-gateway](https://github.com/allstoalls/pcc-gateway) | HTTP/1.1 gateway and web framework built on virtual threads |
| [pcc-gui](https://github.com/allstoalls/pcc-gui) | Declarative desktop GUI framework for macOS on Apple silicon |
| [harness](https://github.com/allstoalls/harness) | Python translation of DeepSeek Harness, currently a preview of its welcome screen |
| [pcc-js](https://github.com/allstoalls/pcc-js), [pcc-node](https://github.com/allstoalls/pcc-node), [pcc-web](https://github.com/allstoalls/pcc-web), [pcc-electron](https://github.com/allstoalls/pcc-electron) | JavaScript, Node, browser and Electron behavior in Python, used by harness |

## Documentation

- [Project intent](docs/project-intent.md): goals and commitments
- [Current status](docs/status.md): priorities, blockers, latest results and the
  [work order](docs/status.md#work-order)
- [Package status](docs/compat/package-status.md) and
  [semantics evidence](docs/python-scorecard.md): progress toward replacing CPython
- [Developer reference](docs/developer-reference.md): command modes, APIs,
  [environment controls](docs/developer-reference.md#environment-controls) and
  [virtual threads](docs/developer-reference.md#virtual-threads-effects-and-proof-checks)
- [Compiler contract](docs/compiler-contract.md): what pcc must do without
  outside tools
- [Kernels in Python](docs/kernel-images.md): bootable AArch64 images, a pcc
  extension
- [Contributing](AGENTS.md), the [validation workflow](docs/validation-workflow.md)
  and [development tools](docs/development-tools.md)
- [Investigation index](docs/investigations/INDEX.md) and
  [knowledge index](docs/knowledge/README.md): dated experiments and corrections

The older [Python tutorial](docs/python-tutorial.md),
[how-to](docs/python-howto.md) and [limitations](docs/python-limitations.md)
describe earlier designs and are kept as history.

## License

[MIT](LICENSE)
