# pcc

[![PyPI](https://img.shields.io/pypi/v/python-cc)](https://pypi.org/project/python-cc/)
[![Python](https://img.shields.io/badge/python-3.13%20%7C%203.14%20%7C%203.15-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**A native compiler for Python and C, written in Python.**

pcc compiles Python and C source into native executables. Compiled Python
programs keep Python's syntax and behavior but run on pcc's own runtime and the
platform C library instead of libpython. Source frontends for C++, Rust, Java
and Go are in progress; each already compiles small programs. pcc is experimental; see [Status and scope](#status-and-scope).

## What makes pcc different

- **Its own toolchain.** Python and C go through pcc's own optimizer, code
  generator, object writers and linkers, and the newer frontends emit the same
  PCC IR. The IR uses LLVM syntax, but no external LLVM is involved.
- **Python and C together.** The Python frontend covers type inference,
  classes, closures, generators and `async`. The C frontend covers C99-style
  code, pointers, aggregates, function pointers and multi-file builds.
- **C++, Rust, Java and Go, in progress.** Each frontend parses and checks its
  language itself and emits PCC IR. Each is driven by one unchanged upstream
  project and that project's own tests: TinyXML2, fallible-streaming-iterator,
  Commons Numbers Primes and Go's `math/bits`. None of them builds and passes
  those tests yet, and the Rust frontend still admits some features only after
  a check by an external `rustc`. See
  [multi-language status](docs/multilanguage-status.md).
- **Python semantics, opt-in value types.** Integers keep arbitrary precision
  and ordinary objects keep their identity. `@pcc.valueclass` marks immutable,
  identity-free types whose values can stay unboxed.
- **One garbage collector:** reference counting with a generational cycle
  collector, the model CPython uses. See [Garbage collection](#garbage-collection).
- **Native threads, no GIL.** Every native runtime is threaded, with atomic
  reference counts. `async`/`await` and virtual threads are supported too.
- **Interop.** Call compiled C from CPython with `import pcc`, or declare C
  functions for compiled Python with `pcc.extern`.
- **Self-hosting.** pcc builds itself into a native compiler; the self-host
  fixed point is not reached yet. See [What is pcc1?](#what-is-pcc1)

## Install

With Git and [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/allstoalls/pcc.git
cd pcc
uv sync --locked
uv run pcc --help
```

pcc needs Python 3.13 or newer; uv uses the version pinned in
`.python-version`. If a command reports a locale or encoding error, see
[locale troubleshooting](docs/developer-reference.md#locale-troubleshooting).

A [PyPI release](https://pypi.org/project/python-cc/) is also published. It
can lag behind this source tree; see the
[installation notes](docs/developer-reference.md#pypi-and-native-installation-boundaries).

```bash
python -m pip install python-cc    # installs the `pcc` command
```

## Quick start

Run these from the source checkout on macOS arm64 or Linux x86_64.
`uv run pcc` and `uv run python -m pcc` are the same command.

### Compile Python

```bash
printf 'print("Hello, PCC!")\n' > hello.py
uv run pcc hello.py -o hello
./hello                # Hello, PCC!
```

The first compilation also builds pcc's runtime (about a minute on an
Apple-silicon Mac); later compilations reuse it.

Functions and type annotations use ordinary Python syntax. Save this as
`square.py`:

```python
def square(n: int) -> int:
    return n * n

print(square(7))
```

```bash
uv run pcc square.py -o square
./square               # 49
```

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

### Compile C++, Go, Rust and Java

The same command compiles a single source file in each of the newer
frontends. Each frontend is pcc's own; no other compiler, assembler or linker
runs. Only a small subset of each language works so far (listed below each
example), and these examples have been run on macOS arm64.

`hello.cpp`:

```cpp
#include <cstdio>

int add(int a, int b) { return a + b; }

int main() {
    std::printf("%d\n", add(20, 22));
    return 0;
}
```

`hello.go`:

```go
package main

func add(a, b int) int { return a + b }

func main() {
	println(add(20, 22))
}
```

`hello.rs`:

```rust
fn add(a: i64, b: i64) -> i64 {
    a + b
}

fn main() {
    let sum = add(20, 22);
    println!("{sum}");
}
```

`Hello.java`:

```java
public class Hello {
    static int add(int a, int b) { return a + b; }

    public static void main(String[] args) {
        System.out.println(add(20, 22));
    }
}
```

```bash
uv run pcc hello.cpp -o hello_cpp && ./hello_cpp      # 42
uv run pcc hello.go -o hello_go && ./hello_go         # 42, on standard error as Go's println
uv run pcc hello.rs -o hello_rs && ./hello_rs         # 42
uv run pcc Hello.java -o hello_java && ./hello_java   # 42
```

What each program may use today:

- **Go:** one `package main` file; `print`/`println` of integers, booleans and
  strings; run-time panics exit with status 2.
- **Rust:** one crate root with `fn main()`; `println!`/`eprintln!` with
  `{name}` captures of integers, `bool` and `&str`; no format specifications.
- **Java:** `public static void main(String[] args)` that does not use `args`;
  `System.out.print`/`println` of integers, `boolean` and string literals.
- **C++:** the C++17 subset in [multi-language status](docs/multilanguage-status.md).

The native `pcc1` does not contain the Go, Rust and Java frontends yet and
reports that for such a file. Progress is tracked in
[multi-language status](docs/multilanguage-status.md) and the
[command-line entry plan](docs/multilanguage-roadmap.md#command-line-entry-plan-the-user-2026-11-30-plan-cli-support-first).

## Call C from Python

On macOS arm64, `pcc.module` compiles a C file into a shared library and loads
it into CPython. In the repository root, save `add.c`:

```c
int add(int a, int b) { return a + b; }
```

and `call_c.py`:

```python
import pcc

m = pcc.module("add.c")
print(m.add(3, 4))
```

```bash
uv run python call_c.py    # 7
```

`pcc.build` produces the library without loading it; see the
[API source](pcc/api.py). `pcc.inspect_artifact` (`pcc inspect`) reads a
compiled binary's format and dependencies, and `pcc.generate_bindings`
(`pcc bindgen`) turns C prototypes into `pcc.extern` declarations; see
[inspection and binding tools](docs/developer-reference.md#python-library-and-inspection-tools-in-progress).

## Garbage collection

pcc has one collector: reference counting with a generational cycle collector,
the model CPython uses. An object outside a reference cycle is freed when its
last reference goes. Newly tracked containers are young, and most automatic
cycle collections examine only the young ones. A full collection follows once
the tracked population has grown. It runs in bounded steps with the program
running in between, instead of one stop over the whole heap, and it ends by
returning the pages of empty object slabs to the system. By default, full
collection can run on a background thread when multiple application threads
are registered and the runtime uses atomic reference counts and container
locks. A single application thread normally performs the steps itself.

There is no collector selection. The tracing and relocating collectors that
earlier versions offered as backends `1` to `4` have been removed, and the
runtime no longer reads `PCC_GC_BACKEND`.

## What is pcc1?

The numbers count **compiler generations**, not Python versions:

- **pcc0** is the compiler's Python source running on CPython: the `pcc`
  command above.
- **pcc1** is the native compiler executable that pcc0 builds from that source.
- **pcc2** and **pcc3** are rebuilt from the same source by pcc1 and pcc2. When
  they agree byte for byte under the
  [bootstrap checks](docs/developer-reference.md#bootstrap), the compiler has
  reached a fixed point. pcc has not reached it yet; the Stage2 blockers are
  tracked in [allstoalls/pcc#200](https://github.com/allstoalls/pcc/issues/200).

Build pcc1 from the checkout (about 35 minutes on an Apple-silicon Mac); the
result is `build/bootstrap/pcc1`:

```bash
uv run python scripts/bootstrap.py --stage 1 --out-dir build/bootstrap
```

To install one shared `pcc1` for several projects on macOS arm64, see the
[toolchain guide](docs/developer-reference.md#one-installed-compiler-for-multiple-projects).

## Reproduce the asyncio comparison

[The native handler](benchmarks/handler/native_stats.py) and its
[CPython counterpart](benchmarks/handler/asyncio_stats.py) each start two
child tasks per request, yield once in each child, join both and check the
encoded JSON response. This measures in-process work. For socket throughput
see the separate [HTTP comparison with aiohttp](https://github.com/allstoalls/pcc-gateway/blob/e232f0898fd992973ae1e9dd696b2c6c03dac914/benchmarks/web-frameworks.md).

On an Apple M2 Max (12 cores, 96 GiB, macOS 27.2.1 arm64), four independent
pcc processes outperformed four CPython 3.15.0 asyncio processes in all
10 pairs. One process with four carrier threads still trailed asyncio.

| pcc configuration | asyncio processes | Median requests/s, pcc vs asyncio, run 1 | Run 2 | Paired pcc/asyncio ratios, runs 1 and 2 |
| --- | ---: | ---: | ---: | ---: |
| 1 process, 1 carrier | 1 | 90,370 vs 93,023 | 90,979 vs 91,393 | 0.979×, 0.992× |
| 4 processes, 1 carrier each | 4 | 341,598 vs 297,138 | 343,801 vs 298,877 | 1.145×, 1.148× |
| 1 process, 4 carriers | 4 | 246,496 vs 297,138 | 255,656 vs 298,877 | 0.834×, 0.854× |

The last column gives the median of five within-pair ratios per run.
The highest measured background CPU was 18.82% in
[run 1](docs/performance/handler-2026-12-15/run-1.json) and 19.76% in
[run 2](docs/performance/handler-2026-12-15/run-2.json). Both used the same
native binary built by host pcc0 with the self backend.

To repeat this measurement, use a quiet machine with Git and uv. Start in
a clean checkout of [the measured pcc revision](https://github.com/allstoalls/pcc/commit/d4a71c45dfb5127e43c03c85980ee7411e38d743).
The build uses the pinned gateway sources for structured concurrency.

```sh
export PCC_PERF_HOME="$(mktemp -d)"
git clone --quiet https://github.com/allstoalls/pcc-gateway.git "$PCC_PERF_HOME/gateway"
git -C "$PCC_PERF_HOME/gateway" checkout --quiet e232f0898fd992973ae1e9dd696b2c6c03dac914
export PCC_GATEWAY_PACKAGE="$PCC_PERF_HOME/gateway/pcc_gateway"
uv run --locked python scripts/pcc_perf.py arm local
for run in 1 2
do
    uv run --locked python scripts/pcc_perf.py topology local --rounds 1500 --pairs 5 \
        --max-background-percent 20 > "$PCC_PERF_HOME/run-$run.json"
done
echo "$PCC_PERF_HOME"
```

Each timed sample processes 150,000 requests in batches of 100 after
two warm-up batches. Four processes split the batch evenly. Four carriers
run in one process and share the same heap. Each CPython process has its
own asyncio loop. The order reverses between pairs.

Check `diagnostic_only` in both files before comparing results. The tool
estimates background CPU from system counters minus driver and worker CPU
time. It checks one second before launch and the average across each run.
A missing reading or a window above 20% of total host capacity flags the
entire series. Keep the files and rerun when the machine is quieter.
Compare the paired ratios and wins in `comparisons` across both runs.
Absolute requests per second depend on the machine.

For a source change, use the [controlled trials](docs/development-tools.md#compare-and-replay-performance-trials)
to compare a candidate, two independently built copies of the baseline
and asyncio. The driver waits for low background CPU, checks every arm
and saves enough data to repeat the experiment or audit the choice offline.

## Packages

pcc installs packages into its own environment. Check which one is selected:

```bash
uv run pcc env info --json
```

With `pcc1` on PATH, install a package with `pcc1 -m pip install PACKAGE`.
Install and compile in the same environment. `uv run` or an active virtual
environment can select a different one. See
[package environments](docs/developer-reference.md#install-application-packages-into-one-environment).

### Python package support

Package compatibility is experimental. There is **no verified overall package
support percentage**. Each package needs separate import and execution checks
after installation.

Pure-Python packages still depend on the implemented Python and standard-library
semantics. General compatibility with CPython binary wheels and extension
packages must not be assumed.

The [qualification catalog](docs/compat/pcc1-cpython-replacement-workloads.json)
lists the target workloads. The last two columns show what each compiler
has demonstrated on macOS arm64. **Neither NumPy nor PyTorch has passed
native package qualification with either compiler.**

| Package | Target workload | pcc0 evidence | pcc1 evidence |
|---|---|---|---|
| pproxy 1.9.5 | Pure-Python service | Unverified | Unverified |
| NumPy 2.4.4 | Arrays, dtype behavior, linear algebra and serialization | Import, addition and `polyfit` with a prebuilt core | Same checks with a prebuilt core |
| [PyTorch 2.16.0](https://github.com/pytorch/pytorch/tree/v2.16.0) (`torch`) | CPU tensors, views, autograd and serialization | C entry object and [gradient mode and thread isolation probe](docs/reports/pytorch-claim-policy.md#strict-native-gradient-mode-probe) | C entry object and the same probe |
| simplejson 4.1.1 | Native extension | Unverified | Unverified |

NumPy and PyTorch require **both pcc0 and pcc1** to build and link the
unmodified sources independently, import the native extensions and pass the
same upstream tests. CPython hosts pcc0 and runs the reference tests separately.
The pcc1 build and both compilers' outputs must run without CPython or
libpython. Prebuilt CPython wheels and mixed-toolchain builds cannot qualify
either column. The [PyTorch strict-native checks](docs/reports/pytorch-claim-policy.md)
track CPU execution separately from accelerator support.

### NumPy build progress

On macOS arm64, both compilers at `b967a4097` built native programs that
imported NumPy 2.4.4, added a scalar to an array and fitted a quadratic.
Their output matched CPython. Neither program loaded libpython. Both used
an existing PCC-native `_multiarray_umath`. The [linear algebra check](docs/developer-reference.md#numpy-and-other-packages)
also passed with `_umath_linalg` rebuilt from each compiler's objects by
the host PCC linker. The optional reference-count audit exposed a
static descriptor and an exception export that require further work.
A clean core build and the upstream tests are also required.

With those compilers and the scalar replay at `9d3418272`, pcc0 and
pcc1 each emitted **169 of 177 objects**. All 169 pairs matched
byte for byte, up from 154 at `8b4a33783`. Both compilers failed on
the same eight C++ steps. The [core link check](docs/developer-reference.md#numpy-and-other-packages)
found 129 of 136 inputs and 20 unresolved names in each build.
Neither build produced a loadable core extension.

| NumPy 2.4.4 compile steps | C | C++ |
|---|---|---|
| `_core` targets | 113 of 113 | 17 of 24 |
| Other extensions and tests | 37 of 37 | 2 of 3 |

The count includes all nine `numpy.random` objects. Each compiler built
native Cython 3.2.4 and regenerated the C sources using the existing
Meson rules. All nine sources matched Cython on CPython byte for byte.
Both [Cython executables and the nine object pairs](docs/developer-reference.md#numpy-and-other-packages)
also matched byte for byte.

An [earlier object-code comparison](https://github.com/allstoalls/pcc/blob/b466088c257ccb69962ee9533654da63dd7e448e/README.md#packages)
used CPython 3.11.14, Apple's linker and Apple clang for six sources.
It recorded 46,687 matching test outcomes against an all-clang build.
This mixed build contributes no native package passes.

The C++ files that compiled in the scalar count include `halffloat.cpp`, `clip.cpp`, `tokenize.cpp`,
`einsum.cpp`, `string_ufuncs.cpp`, `stringdtype_ufuncs.cpp`, the string
`casts.cpp`, `special_integer_comparisons.cpp`, `dispatching.cpp`,
`npy_hashtable.cpp`, `selection.cpp`, `binsearch.cpp`, `umath_linalg.cpp` and
the quicksort, mergesort, timsort, heapsort and radixsort sources. Each gave the
same results as an Apple clang build of the same file, without fused
multiply-add for `umath_linalg.cpp`. Of the [eight remaining C++ steps](docs/cpp-frontend.md#numpy-sources-that-do-not-compile),
six use Highway. The others need hash containers, C++ exceptions and
additional standard library support. You can [repeat the
count](docs/developer-reference.md#numpy-and-other-packages) on your own build.

Native support claims must identify the package version, platform, pcc1/runtime
build and workload actually executed. Parsing, host tests and CPython-fallback
results must not be counted as native pcc1 package support.

See the [qualification catalog](docs/compat/pcc1-cpython-replacement-workloads.json),
[claim contract](docs/compat/pcc1-cpython-replacement-matrix.json), and
[package limitations](docs/developer-reference.md#numpy-and-other-packages).

## Related projects

- [pcc-gateway](https://github.com/allstoalls/pcc-gateway): an experimental
  HTTP/1.1 gateway and web framework built on virtual threads.
- [pcc-gui](https://github.com/allstoalls/pcc-gui): an experimental declarative
  GUI framework; native windows need macOS on Apple silicon and Xcode.
- `pcc-llm` provides the local inference engine as a separate package. Install
  it and use `from pcc_llm import engine` in place of `pcc.local_model`.
  The [GPU interface](pcc/gpu.py) and device runtime remain in PCC.

## Experimental work

**GPU.** `@gpu.kernel` and `gpu.launch` compile annotated kernels through
Kernel IR into Metal shader source that pcc generates. On macOS with Apple
silicon, the compiled program hands that source to the system Metal framework
at run time, calling it directly through the Objective-C runtime, without
Xcode's offline Metal tools. Older routes that use Xcode's `metal`/`metallib`
or `xcrun clang` remain only as labeled reference routes. General Python GPU
acceleration is not supported. See the
[GPU scope](docs/design/pcc-gpu-next-work.md) and the
[local-model architecture](docs/design/pcc-local-model-architecture.md).

**Proof checking.** An Agda-class proof checker runs on host CPython; see the
[exploration and implementation state](docs/research/agda-class-proof-checker-exploration.md).

## Status and scope

The examples above run on macOS arm64 and Linux x86_64, except
[calling C from Python](#call-c-from-python), which needs macOS arm64, and the
[C++, Go, Rust and Java examples](#compile-c-go-rust-and-java), which have been
run on macOS arm64 only so far. Python
and standard-library coverage, the C++, Rust, Java and Go frontends,
self-hosting, package compatibility and other platforms are still in progress.

See [current work and blockers](docs/status.md),
[verification results by revision](docs/verification-status.md), and the
[CI runs](https://github.com/allstoalls/pcc/actions/workflows/pcc1-package-parity.yml).

## Documentation

- [Project intent](docs/project-intent.md): goals and semantic commitments
- [Architecture](docs/architecture/01-overview.md): pipeline and source map
- [Developer reference](docs/developer-reference.md): modes, APIs and runtime controls
- [Compiling C](docs/c-howto.md): files, directories, Makefile projects and libpq
- [Multi-language status](docs/multilanguage-status.md): the C++, Rust, Java
  and Go projects and their current first blockers
- [Compiler contracts](docs/compiler-contract.md): dependency and execution ownership
- [Runtime and GC](docs/developer-reference.md#garbage-collection),
  [virtual threads](docs/developer-reference.md#virtual-threads-effects-and-proof-checks),
  and [environment controls](docs/developer-reference.md#environment-controls)
- [GPU scope](docs/design/pcc-gpu-next-work.md) and
  [Kernel IR](docs/design/pcc-kernel-ir.md): experimental accelerator design
- [Contributing](AGENTS.md), the [work order](docs/status.md#work-order) that
  maintainers and agents take work from, the
  [validation workflow](docs/validation-workflow.md) and
  [development tools](docs/development-tools.md): changing and checking pcc
- [Investigation index](docs/investigations/INDEX.md) and
  [knowledge index](docs/knowledge/README.md): dated experiments and corrections

The older [Python tutorial](docs/python-tutorial.md),
[how-to](docs/python-howto.md) and [limitations](docs/python-limitations.md)
describe earlier routes and are kept as history.

## License

[MIT](LICENSE)
