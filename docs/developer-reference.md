# Developer reference

Compiler modes, packages, runtime controls and subsystem notes.
For the introductory example, start with the [README](../README.md).

## Installation and packages

### PyPI and native installation boundaries

`python-cc` is the distribution name; `pcc` is its host-Python command, while
`pcc1` is a separately built native compiler. Installing a distribution does
not by itself establish either native self-hosting or full compatibility.
The current source's release wheel hook requires both a matching runtime
archive and a native `pcc1`; failure is fatal. It defaults to owned construction
and does **not** retry LLVM/clang. Editable development installation skips those
release-only builds. There is no `python-cc[no-libpython]` extra.

Release wheels are tagged `py3-none-<platform>` (`macosx_12_0_arm64`,
`manylinux_2_17_x86_64`, `manylinux_2_17_aarch64`, `win_amd64`); each bundles
the `pcc1` its release job built in Stage1 and passed through the installed-wheel
gate (`.github/workflows/workflow.yml`). A platform without a published wheel
falls back to the sdist, whose build fails within hatch's 10-minute pcc1
self-compile unless `PCC_BUILD_PCC1` names an already verified pcc1.

The source installer in
[`scripts/install_pcc1_toolchain.py`](../scripts/install_pcc1_toolchain.py) builds,
stages and validates a toolchain on macOS and Linux before it activates one. On
Windows, install the wheel. An installation receipt describes the source it was
built from, not the current checkout.

### One installed compiler for multiple projects

`pcc-gateway` and `pcc-gui` use **`~/.local/bin/pcc1` through PATH**. This is the
stable installation entry; a core checkout's `build/bootstrap/pcc1` is a
development artifact and must not be used as the shared installation.

Versioned toolchains live under `~/.local/share/pcc/toolchains/`. Each candidate
contains its native compiler, matching runtime and helper sources, and
validation receipts. Build and test a candidate in its own directory; only
after qualification may the stable entry switch atomically. Keep the previous
toolchain for rollback. Rebuilding the core or another application must not
overwrite the installed toolchain in place.

Only use this shared entry after its source, runtime and native execution
have been qualified. An arbitrary existing `pcc1` on PATH is not evidence of
a current installation. The source-based quick start below does not use it.

`scripts/install_pcc1_toolchain.py` implements staged initial installation and
refuses to replace an
existing entry. Use `--stage-only` to prepare a later candidate. The same tool's
`--qualify`, `--promote` and `--rollback` commands bind validation receipts to a
versioned installation and preserve the previous version during atomic
switching. `--activate` makes a staged, verified baseline the default command
without those gates, so `pcc1` on PATH stays current; it records no
qualification claim and `--rollback` reverses it; `--help` documents the receipt protocol. Qualification requires the
default and integration suites, fresh pcc1/bootstrap checks and clean package
installation. New application features may need that newer compiler.

The native command surface is inspectable through its help once a matching
compiler is available. Interactive REPL support remains unimplemented; the
source emits an explicit unsupported-capability diagnostic.

### Install application packages into one environment

The compiler installation and third-party packages have different lifetimes.
Use the same package command for local framework checkouts and registry
packages; manually copying folders into site-packages is not the normal
installation workflow.

A successful install alone does not qualify an application: acquiring a package,
installing it and running a native program that imports it are separate checks.
The environment is selected by these rules:

| Environment | Package installation and import location |
|---|---|
| Ordinary shell, no virtual environment | `~/.local/share/pcc/environments/<compatibility-tag>/site-packages` |
| Active `VIRTUAL_ENV` | That virtual environment's pcc overlay; inspect `selected_site_packages` with `pcc1 env info --json`. |
| Explicit `PCC_ENVIRONMENT` / data-root override | The explicitly selected pcc environment, reported by `env info`. |

Run installation and compilation in the same environment. `uv run` or an
activated Python virtual environment can change `VIRTUAL_ENV`, so it can
select a different pcc package site. Local-directory installation and registry
installation must obey this equally. `PCC_PACKAGE_SITE` supplies extra source
directories for development. At execution the native program reads this
variable for its initial `sys.path` and for native extension discovery. Use
the platform path separator. Empty entries are ignored and the script
directory comes first. For `importlib.metadata` keep the corresponding
`.dist-info` directories on the running program's path. The compiler does
not bake that environment variable into the executable.

Local wheel installs read the archive in process and preserve top-level
modules, namespace directories and distribution metadata. The site also
receives the wheel's purelib and platlib files. Other relocation schemes
produce an explicit error. Local resolution follows available dependencies,
ignores a simple optional extra on a base install and reports unsupported
markers or version constraints. Installation and import have separate
results. The installer checks linkage for the wheel's own files, including
members of shared namespaces. A missing member invalidates the reinstall
shortcut. The cache retains the exact wheel. Installing from that cache
checks the archive digest before reading dependencies and importing its
contents into a new site. See the [offline wheel checks](../tests/python/test_owned_wheel_install.py).

A distributor can set `PCC_BUILD_WHEELHOUSE` to a directory with one
PCC-native wheel per project when building the binary distribution.
The default build includes none. The build verifies each archive's
metadata, target and RECORD and packages it under its SHA-256. The
outer package installs no third-party import tree. Both `pcc -m pip`
and `pcc1 -m pip` resolve a name or exact pin against this collection
after local paths and cache entries, before contacting the default index.
Explicit index and find-links options bypass the collection. A missing
version or incompatible platform continues through normal resolution.
A digest mismatch aborts installation.

The install report uses `resolved_from="bundled-wheel"` and
`cache_record=null`. The archive already lives with the installed
compiler. Only the selected PCC environment receives its unpacked files.
The installer still checks extension linkage and keeps the site receipt.
Running the package is a separate check.

The native wheel tag describes the code PCC emits. On macOS arm64 it is
`pcc3-pcc_native-macosx_12_0_arm64`, matching the linker's minimum system
version. On Linux the extension platform names the actual architecture.
The host driver and the native compiler select the same platform when
resolving a package by name without an explicit platform override.
A wheel that depends on a newer system framework can require a higher
deployment target than the extension suffix. The native installers check
that requirement against the running macOS version, including cached
artifacts. An explicit `PCC_PLATFORM_TAG` selects an exact target. The
Darwin NumPy build uses the macOS 13.3 Accelerate LAPACK interface, so
its wheel targets `macosx_14_0_arm64`, the next major release allowed by
the [wheel tag specification](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/).

The default native environment is identified by pcc's ABI and target platform,
without a Python version in the directory name. For example,
`pcc_native_v1-arm64_apple_darwin-pcc_native` means:

| Component | Meaning |
|---|---|
| `pcc_native_v1` | Version 1 of pcc's native runtime ABI |
| `arm64_apple_darwin` | macOS on arm64 |
| `pcc_native` | Native package ABI mode |

The source reports **Python 3.15** as its semantic target; it is reported separately
as compatibility metadata and its qualification is still in progress. A later
Python target such as 3.16 can retain the native package path when pcc's ABI
and platform remain compatible. Python-dependent lock selections are refreshed
when the target changes. Explicit CPython compatibility modes keep versioned
environment identities because their extension ABI is version-sensitive.

The build host's Python version is separate. Users normally use pcc's default;
`PCC_PACKAGE_TARGET_PYTHON` is an explicit package-selection override, not a
switch that implements another Python runtime. Existing `py311` environments
remain untouched and can be selected explicitly with `PCC_ENVIRONMENT`; use
the matching package-install command surface for the selected environment.
A target version does not claim that
every Python feature or CPython extension ABI is implemented.

`python3.15 -m pcc env info` is authoritative for the actual path. Current GUI/gateway
source-install and NumPy native integration remain under qualification. Installation success alone does not prove application execution or full
NumPy compatibility; see their separate validation boundaries below.

## Compiler modes and tools

### Command modes

- `python3.15 -m pcc` runs the compiler on host CPython (`pcc0`). An installed
  `pcc` launcher enters the same dispatcher.
- `pcc1` is a native build of the compiler. It requires its own matching build
  and execution receipts. Creating a Stage1 binary does not establish a
  self-hosted fixed point.
- For Python inputs, `-o PATH` writes an executable for explicit execution.
  Prefer this form while compile-and-run and module-runner boundaries are
  still being qualified.
- `--backend self` is the public backend selection. `--backend llvm` is invalid.
  `--emit-llvm=PATH` emits IR only; it proves neither linking nor execution.
- Both compilers use the owned C and Python parsers. Their Python output
  runs on PCC's runtime. There is no libpython fallback switch.
- `--ir-scaffold on` is the default compiler-IR lowering path. It does not mean
  that all Python behavior is supported. Capability gaps should produce an
  explanatory diagnostic; silent fallback is outside the intended contract.

### iOS arm64 library objects

The self backend accepts an explicit iOS deployment version for a device
or an Apple silicon simulator. The two use different Mach-O platforms even
on the same CPU ([#401](https://github.com/allstoalls/pcc/issues/401)).
For a minimal C-callable library, save the following code as `add.py`.

```python
from pcc import i64
from pcc.extern import c_abi_typed_export

__pcc_freestanding__ = True

@c_abi_typed_export("pcc_ios_add", "i64", ("i64", "i64"))
def add(a: i64, b: i64) -> i64:
    return a + b
```

```sh
python -m pcc --python-library --target arm64-apple-ios17.0 --emit-obj device.o add.py
python -m pcc --python-library --target arm64-apple-ios17.0-simulator --emit-obj simulator.o add.py
```

| Boundary | Status | Check |
| --- | --- | --- |
| Single Python library module or C translation unit to arm64 Mach-O | supported | Inspect the exported symbol and the platform and minimum OS in `LC_BUILD_VERSION`. For C omit `--python-library`. |
| C host calling the freestanding Python function | supported on the simulator with an external Xcode host | [Simulator test](../tests/python/test_ios_objects.py) calls `long long pcc_ios_add(long long, long long)`. |
| Owned arm64 simulator executable | supported | Check platform 7, deployment version, chained fixups, signature and exit status under `simctl`. |
| Ordinary Python on the simulator | supported for the [tested programs](https://github.com/allstoalls/pcc/issues/402) with host pcc0 | Compare output and identity with CPython and verify that the executable imports only libSystem. |
| Device executable | supported for Mach-O emission | [#403](https://github.com/allstoalls/pcc/issues/403) tracks device runtime, provisioning and execution separately. |
| Metal and explicit arm64 object inputs | supported for object emission and owned linking | [#404](https://github.com/allstoalls/pcc/issues/404) tracks kernel execution separately. Inputs must match the platform and require no newer deployment version than the program. |
| Final iOS C link | explicitly_unimplemented | The CLI requires object output for C. |
| Device execution, UIKit application packaging and signing | missing | Require separate on-device and app checks. |

The deployment version is part of the triple, for example `17.2.1`.
Object emission uses PCC's assembler and writer. The external host test uses
Xcode to link the object and `simctl` to run the result. It exercises no
device, app lifecycle or self-hosting stage.

### Python programs on the iOS Simulator

Use a versioned simulator target with an explicit output path. The owned
linker uses chained fixups and requires iOS Simulator 15 or later. Select
an installed simulator with a runtime at least as new as the deployment
target. The example below uses an Apple silicon Mac with Xcode and iOS 17
or later. Run the archive step in your session with logs outside the checkout.
The script takes the shared lock and reuses a matching archive.

```sh
target=arm64-apple-ios17.0-simulator
uv run --frozen python scripts/build_runtime_archive.py --out "$LOG_DIR" --target "$target"
```

Export `PCC_RUNTIME_ARCHIVE` with the archive path printed by that command.
Keep the adjacent provenance and symbol files. Save a regular Python
program such as `print(sum([4, 8, 30]))` in `example.py`. Select `UDID`
from `xcrun simctl list devices available` before running the example.

```sh
uv run --frozen python -m pcc --target "$target" -o example example.py
xcrun simctl spawn --standalone "$UDID" "$PWD/example"
```

The compiler checks the runtime target, configuration and code generation inputs before
linking. A device or macOS archive cannot supply the simulator runtime.
The program runs ahead-of-time compiled code. Python sees `sys.platform`
as `ios`. Process creation is unavailable.

With that archive exported, run
`tests/python/test_ios_objects.py::test_ordinary_python_on_simulator`
with `-m integration`. The test checks list operations, identity,
exceptions and output against CPython, verifies the target platform and
checks that the only linked library is libSystem. A deselected test
leaves execution unverified.

At `8174cb8cf`, the host self backend on macOS arm64 compiled the test
against a matching 233-member runtime and linked the executable with PCC.
It ran on iOS Simulator 17.2 with a 17.0 deployment target. The same CLI
also ran a script with a Python class, a shared instance and UTF-8 output.
Native pcc1, dynamic execution, UIKit and device builds need separate checks.

For a device build use `arm64-apple-ios17.0` for both the runtime and
the Python program. The owned linker stamps platform 2 and rejects simulator
objects, even when they use the same processor. The embedded signature
establishes code integrity only. Provisioning and signing the complete app
for an iPhone are separate steps. A device executable cannot run via
`simctl` or on the build host.

### Runtime archive

The first native Python compilation builds pcc's runtime library and caches it
at `pcc/runtime/build_owned/<target>/<configuration>/libpy_runtime_pcc_py.a`.
`<configuration>` is `threads-atomic`. Every native runtime is threaded, and
pcc rejects `PCC_WITH_THREADS=0`. A matching packaged runtime, when installed,
is used first. To build the archive ahead of time at a chosen path:

```bash
uv run python -m pcc.frontends.python.owned_runtime_build \
  --output build/runtime/libpy_runtime_pcc_py.a
PCC_RUNTIME_ARCHIVE="$PWD/build/runtime/libpy_runtime_pcc_py.a" \
  uv run pcc hello.py -o hello
```

Keep the provenance sidecar files next to the archive. pcc rejects an explicit
archive whose source, codegen, target or configuration (`PCC_WITH_THREADS`,
`PCC_REFCOUNT_KIND`) does not match the compile. This builds the runtime
library only, not `pcc1`.

A build into the same path compiles only what an edit can change. The
`<archive>.objects` directory next to the archive holds each module's
optimized IR, its object and a record of the inputs of both steps
([`runtime_step_records.py`](../pcc/frontends/python/runtime_step_records.py)):

| Edit | Compiled again |
| --- | --- |
| One runtime module | Its IR. If that changed, its object and the objects of modules that inline one of its changed functions or use a global whose defining archive member appeared or disappeared |
| `py_abi_constants.py` | The IR of the modules that import it, then every changed object |
| A compiler file that no runtime compile can load, such as the compile caches | Nothing |
| `runtime_abi.py`, to declare another runtime function | The IR of every module, then the objects of modules that call it |
| A Python frontend file | The IR of every module, then every changed object |
| A backend, IR or optimizer file | Everything it can reach: normally both steps of every module |

Which compiler files count is read from their import statements, including
imports inside functions
([`source_closure.py`](../pcc/driver/source_closure.py)). Host build workers
check this against the modules and files they really used, and fail the build
on a difference. If a build reports that a runtime module `used compiler files
outside its build identity`, remove that module from `RUNTIME_OUTSIDE` in
[`bootstrap_cache_identity.py`](../pcc/driver/bootstrap_cache_identity.py).

Checkouts share finished steps
([`runtime_step_store.py`](../pcc/frontends/python/runtime_step_store.py)). A
runtime module records `pcc/runtime/py/<module>.py` as its file, not the path of
the checkout, so equal inputs give equal bytes anywhere. A new worktree copies
from `~/.cache/pcc/runtime-steps` what another one compiled and compiles the rest.
The directory holds at most 6 GiB and loses what was unused for longest.
`PCC_RUNTIME_STEP_CACHE_DIR` names another one, and `off` turns sharing off.
Under the memory guard only a named directory is used:
`scripts/build_runtime_archive.py` names it. PCC Tune and pytest turn it off.

A missing or changed record, output or `PCC_*` setting also compiles the
module again. Deleting `<archive>.objects` with sharing off forces a complete
build, and `PCC_RUNTIME_BUILD_JOBS=1` always does one, in a single process. Do not edit
sources during a build: it stops with an error instead of recording objects
of mixed sources.

Tests that ask for a cached runtime
([`tests/runtime_build_cache.py`](../tests/runtime_build_cache.py)) get a
snapshot of the runtime sources with their archive, below
`~/.cache/pcc/test-artifacts/runtime-builds` or `PCC_TEST_RUNTIME_CACHE_ROOT`.
A snapshot never changes, so test runs at the same time do not disturb each
other. A new one takes over the compiled modules of the checkout's previous
snapshot and compiles what the table above says. To force a complete build,
delete the checkout's `work-*/last-build` file there; it names the snapshot
that the next build starts from.

### Diagnose a tracing collector's pause phases

A normal executable has only count, sum and maximum (telemetry 119–121).
To find which phase dominates a particular maximum, build a separate,
instrumented tracing runtime. This affects **only the new copy**: no clock
calls, TLS state or extra branches are added to an ordinary build. Do not use
the diagnostic executable for a throughput A/B.

From the checkout with `uv` configured, under the usual process-tree guards:

```sh
repo=$PWD
py=$(uv run python -c 'import sys; print(sys.executable)')
work=$(mktemp -d)
"$py" scripts/pcc_perf.py pause prepare "$repo" "$work/source"
(
  cd "$work/source" || exit
  export PYTHONPATH=$PWD PCC_SOURCE_ROOT=$PWD PCC_REPO_ROOT=$PWD
  export PCC_NO_AUTO_PCC1=1 PCC_WITH_THREADS=1 PCC_THREADS=1 PCC_REFCOUNT_KIND=atomic
  export PCC_RUNTIME_ARCHIVE="$work/libpy_runtime_pcc_py.a"
  export PCC_THREADED_RUNTIME_ARCHIVE="$PCC_RUNTIME_ARCHIVE"
  "$py" -m pcc.frontends.python.owned_runtime_build --output "$PCC_RUNTIME_ARCHIVE"
  "$py" -m pcc "$repo/benchmarks/python/gc_phase_sample.py" -o "$work/sample"
  "$work/sample" > "$work/counters.txt"
)
"$py" scripts/pcc_perf.py pause report "$work/counters.txt"
```

For an application replace the sample with the same workload and add just its
final counter-reading loop. Read all phase slots (until the reader returns
`-1`) and 119–121 together **after**
workers have stopped and automatic collection is disabled. The phase ledger is
per-process: use a fresh process, not telemetry reset between runs. It covers
explicit/automatic **tracing GC** windows; it does not instrument GC0. Initial
stop rendezvous is outside 119–121. Time between a temporary world release for
a callback and reacquisition is a separate phase, not necessarily mutator stop
time. A phase is exclusive of nested timed phases; `mark_other` also includes
unseparated work inside a tracing step. The report checks conservation of
both the accumulated vector and the vector from the *same longest event*.
A window whose two clock readings are equal contributes zero measured
microseconds to every phase. The report separately exposes
`zero_us_windows` and `public_telemetry`: counters 119–121 still floor each
window at 1 µs, and the report reconciles that exact difference. Snapshots
from older 32-slot probes lack this information and are rejected. A report
cannot be generated retroactively from ordinary aggregate counters.

### Call C from CPython

On macOS arm64 and on Linux (x86-64 and arm64), `pcc.module` compiles a C file
into a shared library and loads it into CPython. In the repository root, save `add.c`:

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
[API source](../pcc/api.py).

### Python library and inspection tools (in progress)

Native self-hosting and collector correctness remain the primary qualification
work. Host APIs, package tooling and embedding have their own execution
boundaries. `import pcc` alone is not evidence that those capabilities run.

The direct host binding generator was executed on this source using the
following small LP64 prototype. Run from the source checkout; the output
folder is fresh so no existing file is overwritten:

```bash
work="$(mktemp -d "${TMPDIR:-/tmp}/pcc-bindgen.XXXXXX")"
printf 'int abs(int value);\n' > "$work/api.h"
python3.15 -B -m pcc.frontends.c.bindgen \
    "$work/api.h" -o "$work/bindings.py" --target x86_64-unknown-linux-gnu
cat "$work/bindings.py"
```

This generates `pcc.extern` declarations for compilation. It does not load C
functions into CPython or prove native `pcc1 bindgen` execution. The public
`pcc bindgen` and `pcc inspect` commands route through the native module runner;
they are not interchangeable with directly calling their host modules.

`pcc.inspect_artifact` reads thin little-endian Mach-O64 and the supported
ELF64 x86-64 object/static-executable subset without executing the artifact.
It reports declared load dependencies, not transitive dependencies, runtime
`dlopen`, or build ownership. Dynamic ELF/PIE and universal Mach-O remain
unsupported. `pcc.generate_bindings` accepts expanded LP64 scalar/pointer
prototypes; preprocessing, aggregate values and callbacks need other support.
See [inspect #195](https://github.com/allstoalls/pcc/issues/195),
[bindgen #196](https://github.com/allstoalls/pcc/issues/196), and
[embedding #197](https://github.com/allstoalls/pcc/issues/197).

### C compilation and ownership boundaries

The C frontend, C build/module APIs, object writers and explicit host-link
routes are present in source. Their tests and historical real-project runs
are separate from the Python quick start. C input examples require actual C
sources and their project-specific corpus/build prerequisites. The repository includes
the Lua, PCRE and SQLite sources used by historical examples; their corpus
commands have not been revalidated for this revision.

The current dispatcher enters the C frontend in process. This source route is
not yet proof that a freshly built native `pcc1` executes the entire C closure.
An explicit host-link or compatibility route cannot satisfy an owned/native
claim. No current-source external LLVM backend is offered by the CLI.

The default owned runtime builder, emitter and linker must be evaluated as a
complete path. A matching runtime manifest verifies source, codegen, target and
configuration; the absence of `libpython` says nothing by itself about libc,
OS APIs, compiler ownership or performance. Read
[compiler contracts](compiler-contract.md) for the required boundaries.

Import search starts at an entry file's directory and walks to a recognized
project root (`pcc-package.json`, `pyproject.toml`, `setup.py`, or `.git`).
`PCC_PACKAGE_SITE` and the selected package environment are additional source
locations. For a selected `site-packages` or `dist-packages` directory, PCC
reads static directory entries in visible `.pth` files in filename order.
Existing directories follow the site that lists them. Relative paths start at
that site. Repeated directories keep their first position. PCC ignores
executable import lines and does not read more `.pth` files from a directory
added this way. Both `pcc -m package` and ordinary imports search those paths.
The script cache tracks their order and source files, so editing a dependency
in a separate source tree invalidates the old executable. Compiling the
selected package still requires support for its Python semantics and any
native extension ABI.

`PCC_LAZY_MODULES` holds module names with commas between them. Every module of
the application then imports these modules and their submodules on the first
use of a name, as if each had listed them in `__lazy_modules__` (PEP 810).
Imports inside `try`, functions and classes stay as they are, and so do star
imports. A module that cannot be found is reported at that first use, so a
service can start without a package that only some of its requests need.
Under CPython 3.15 `sys.set_lazy_imports("all")` with a filter makes the same
choice.

`PCC_ANNOTATIONS` chooses what an annotation with a builtin type means in the
modules of the application: `hints` compiles them as CPython runs them, and
`contracts` checks the arguments of every function. Without it the modules of
a package site have hints and all others contracts
([how-to](python-howto.md#1-run-a-typed-function-fast)).

The executable holds the entry, every module that the entry imports anywhere,
and every module that those modules import at module scope. Inside a function of
a dependency, relative imports count and most absolute ones do not. One case has
no such statement to follow: a package can define its own `__getattr__`
([PEP 562](https://peps.python.org/pep-0562/)) and import a submodule on the
first read of `package.name`. When a compiled module binds such a package with
`import` and reads `package.name`, the submodule of that name is included if
its source exists. A submodule that no compiled module names this way is left
out, and importing it at run time raises `ModuleNotFoundError`.

For a program that imports source modules named only in templates or other
data, set `PCC_PYTHON_INCLUDE_MODULES` at build time to a comma-separated
list of absolute dotted module names. For example,
`PCC_PYTHON_INCLUDE_MODULES=widgets.formatters,widgets.rules pcc start.py -o app`
includes those sources and their dependencies in the executable. The names
use normal project and package search paths. A missing source or malformed
name fails the build. The declaration does not execute an import. The
program chooses when to import each provider. This setting bypasses the
script run cache because its source walk can omit an external provider.

### NumPy and other packages

#### Configured scalar builds of NumPy 2.4.4

On macOS arm64, pcc0 and pcc1 each built
[Cython 3.2.4 from source](https://github.com/allstoalls/pcc/issues/246).
The [paired check](https://github.com/allstoalls/pcc/issues/278) used compiler sources at
`34a8242b6` with the [context manager export fix](https://github.com/allstoalls/pcc/commit/cbe8519bab04ac0e5b2e7d56b592064291005bb4)
and census scripts from `312145887`. Rebuilding four of the original 1,154
compiler objects and relinking pcc1 isolated the fix. A fresh bootstrap
remains unverified.

The two Cython executables matched byte for byte. Each driver also built the
[Meson CPU renderer](../scripts/numpy_meson_renderer.py),
[Tempita driver](../scripts/numpy_cython_inputs.py) and
[source template processor](../scripts/numpy_source_templates.py).
Each [scalar build](../scripts/numpy_compile_census.py) regenerated the CPU header,
[two Tempita files](https://github.com/allstoalls/pcc/issues/264), nine Cython C files
and 77 destinations from 38 C and C++ templates. Four [C API and ufunc generators](../scripts/numpy_api_targets.py)
produced six files. The original Meson rules produced [24 dispatch headers](../scripts/numpy_meson_dispatch.py).
Each driver measured [16 type sizes and the target ABI](../scripts/numpy_public_abi.py)
for its public configuration header. Each generated the same
[private `numpy/_core/config.h`](../scripts/numpy_private_abi.py) from 145 probe
attempts, including ten expected negative results. On each site,
`np.show_config(mode="dicts")` reported the [build information](../scripts/numpy_build_info.py)
for its own compiler and linked extensions.
The [independent comparison](../scripts/numpy_census_parity.py)
checked 199 Cython dependency entries per build. All
[177 objects](cpp-frontend.md#numpy-scalar-compilation) and
[19 extensions](https://github.com/allstoalls/pcc/issues/239)
matched byte for byte.

Each compiler's own site passed [import](../tests/integration/test_numpy_l4_pcc1_gate.py),
the [array and polynomial fit program](../tests/integration/test_numpy_l5_pcc1_gate.py),
[99 lines of CPython output across 19 areas](../tests/integration/test_numpy_behavior_gate.py)
and [nine unmodified upstream tests](../tests/integration/test_numpy_upstream_checks.py)
without libpython. Both array programs also passed the reference-count audit
covering [static objects](https://github.com/allstoalls/pcc/issues/243)
and [capsule callbacks](https://github.com/allstoalls/pcc/issues/245).
That run used a configured target inventory. The
[census](../scripts/numpy_compile_census.py) now derives the installed extension
names, generator actions and ordered object inputs from source. The Darwin
source build also derives compiler flags from the original Meson rules
and SDK metadata. Repeat both complete builds and the application checks
to qualify that path. The full upstream suite remains open.

On Linux x86-64, the independent source check covers stock inputs, translation
unit flags, public configuration, API and template outputs. The private
configuration and runtime from a matching Stage1 build are required for object
checks. Stage1 [compiled unchanged `alloc.c`](https://github.com/allstoalls/pcc/actions/runs/49109097974)
at `5c2884209`. Host pcc [compiled `halffloat.cpp`](https://github.com/allstoalls/pcc/actions/runs/51754916067)
at `e29b75987`. Repeat both with native pcc1 and test the installed package.

Retain the [earlier results](https://github.com/allstoalls/pcc/blob/249260e48b4d647595fd15100d8aab6256910277/docs/status.md#L104-L170)
as regression checks, including [real optimizer replay](../tests/integration/test_numpy_optimizer_parity.py),
[bytearray growth](../tests/python/test_bytearray_alias_growth.py), [reversal](../tests/python/test_bytearray_reverse.py),
[exception exports](../tests/python/test_capi_exception_exports.py),
[handled exceptions](../tests/python/test_capi_set_handled_exception.py),
[Unicode predicates](../tests/python/test_str_unicode_predicates.py) and
[complex math](../tests/c/test_owned_linux_x87_complex.py).

#### Native application checks with NumPy 2.4.4

On macOS arm64 at `b967a4097`, pcc0 and native pcc1 each compiled two
uncached self-backend programs. The first printed `2.4.4` after
`import numpy`. The second included 105 NumPy modules, added one to
`[1, 2, 3]` and fitted a quadratic at five points. The coefficients
matched `[3, 2, 1]` within `1e-10` and the covariance shape was `(3, 3)`.
This repeats the macOS startup calculation outside NumPy's exception
handler. Both programs matched an independent CPython 3.11.14 run with
NumPy 2.4.4. Each ran again with an empty package search path and no
host tools on PATH. The loader trace confirmed both extension paths
and no libpython. The programs emitted no warnings.

These checks require the NumPy source in `projects/numpy-2.4.4`, the
configured Meson build below, and a PCC-native site at
`build/head-truth/numpy-core/site`. Both initial imports reused existing
extensions. Their SHA-256 values identify the tested artifacts.

| Artifact | SHA-256 |
| --- | --- |
| pcc1 | `0e985bb1dee2a2b64c18d2f9d1effbc9e5e74ac41961595e92bc418ee53afc7f` |
| Runtime archive | `3d6263bf4a12dbb01eb49ee87ae5445cbdeca81a4a394833468b08453be00995` |
| Prebuilt `_multiarray_umath` | `a87e8bfddaa3d4eff608ef8ab54f52cc8bd80d103fddf872efca634f9eb92bbc` |
| Prebuilt `_umath_linalg` | `2cb1c88385f905657e81d74e684d92cbaafab32b653fa17aec82e77919b6dd61` |
| Rebuilt `_umath_linalg` | `e7af569097bdef645ff6da164386415d0de0e3966860f0250c1cb8f15ff9f3c5` |

Run the [version](../tests/integration/test_numpy_l4_pcc1_gate.py),
[array and fit](../tests/integration/test_numpy_l5_pcc1_gate.py) and
[optimizer](../tests/integration/test_numpy_optimizer_parity.py) checks
with matching compiler and runtime artifacts.

```bash
PCC1_BINARY=/path/to/pcc1 PCC_RUNTIME_ARCHIVE=/path/to/libpy_runtime_pcc_py.a \
PCC_RUN_NUMPY_L4_INTEGRATION=1 PCC_RUN_NUMPY_L5_ARRAY_INTEGRATION=1 \
uv run python -m pytest -x -n0 -vv -m integration \
  tests/integration/test_numpy_l4_pcc1_gate.py \
  tests/integration/test_numpy_l5_pcc1_gate.py \
  tests/integration/test_numpy_optimizer_parity.py
```

For a separate run, pcc0 and pcc1 compiled the six Meson inputs for
`_umath_linalg`. All six object pairs matched byte for byte. The host
PCC linker resolved 35 Accelerate imports and 29 host C API imports
and emitted identical libraries. Each array program also passed with
its newly linked library selected via `DYLD_LIBRARY_PATH`. The loader
trace verified that the original linear algebra library was absent.
This earlier check still used a prebuilt core. The [subsequent builds](#source-compilation-and-linking)
used each compiler's own core and linear algebra extensions.

An additional audit with `PCC_GC_REFCOUNT_PROVENANCE_PROBE=2` failed
on both programs. `PyArray_DescrFromType` retained the extension's static
`DOUBLE_Descr`, whose address was unknown to the managed-pointer index.
The audit later aborted when a dictionary slot contained the raw
`PyExc_Exception` token. The core publishes this value under `error`.
The successful runs above used the default reference-count settings.

At `a96a111a0`, the extension loader publishes the cached builtin exception
classes before running library constructors. The [exception export test](../tests/python/test_capi_exception_exports.py)
checks all 38 declared names from both C and Python, including the
`IOError` alias. Both pcc0 and the previously built pcc1 passed with
the rebuilt runtime archive (SHA-256
`a27ac13661c245777f671c49e940d8273f40e1ce20858846d8223deab396120d`).
Relinking a pcc0 NumPy application with this runtime eliminated the
dictionary abort. The audit still reported the static descriptor and
the application printed the expected results. With the [static header fix](https://github.com/allstoalls/pcc/issues/243),
pcc0 rebuilt all 177 scalar objects,
linked all 19 libraries and passed the array and fit check. The audit
passed the static descriptor. Its first report now identifies the address
of `pcc_capi_capsule_del_runtime` in `py_class_own_attribute`.

The PCC C header initializes a static object's immortal flag before the
first `Py_TYPE` or `Py_INCREF`. Its unused count word holds the [relocated
address of the header](c-howto.md#static-object-addresses) until the typed
C API registers that address. The runtime then stores its usual internal
count of one. `Py_REFCNT` returns the immortal value in both states.
Copying the bytes does not register another address. The [lifetime
check](../tests/python/test_capi_static_instance.py) covers an array of
statics, a subclass made ready before its base, an ordinary heap instance
and both newly inserted and caller-owned keys when type initialization
fails. Recompile extension objects against the new header to exercise this
path. It has been checked with the C frontend on macOS arm64.

#### Source compilation and linking

[`numpy_compile_census.py`](../scripts/numpy_compile_census.py) counts the
NumPy C and C++ compile steps for which host pcc writes an object for the
machine it runs on. It needs a NumPy source tree that Meson has configured
there and a new output directory. The default object check reads previously
generated files from that build.

```bash
uv run python scripts/numpy_compile_census.py --build-dir projects/numpy-2.4.4/build/pcc-package/meson-build --out /tmp/numpy-census
```

`census.json` lists every step with its error. A source that calls a
function without a prototype is listed as `implicit` and not counted, because
the call would lose a floating or pointer result. The default count covers
object emission only. `--compiler PCC1` selects a native compiler.

For a full Darwin arm64 build from an unconfigured NumPy 2.4.4 tree,
use a new output directory outside the source and a native Cython 3.2.4.
Set `SDKROOT` for an SDK outside the standard Xcode or Command Line Tools
locations. The [source configuration](../scripts/numpy_darwin_source.py)
reads the SDK version and checks for Accelerate. It runs no SDK tools.

```bash
uv run --frozen python -m scripts.numpy_compile_census \
  --source "$NUMPY" --out "$OUT" --compiler "$PCC1" \
  --link-runtime "$PCC_RUNTIME_ARCHIVE" --cython "$NATIVE_CYTHON" \
  --cython-zstd "$ZSTD" --cython-reference "$CYTHON_REFERENCE" \
  --cython-limited-api 0x030e0000
```

Omit `--compiler` and use a separate Cython built by pcc0 for the host
run. The reference is optional during generation and required for paired
qualification. The selected limited API version names the private object
directories for comparison with the historical graph. The linked extensions
use the PCC native suffix. The independent comparison still reads the
configured Meson graph and checks all 177 C/C++ inputs. Keep the original
source directories and SDK available during that comparison.

To prepare one application site, use the completed source census and the
same runtime archive. For a native build set `PCC1_BINARY` to the compiler
that produced it. The [installer](../scripts/numpy_install_site.py) expands
the sdist's installation rules, includes its licenses and adds the generated
configuration, public headers and 19 freshly linked PCC extensions. The host
packages those files into a temporary local wheel. The building compiler's
`-m pip install --no-index` populates an empty directory. This step does
not exercise pip's source builder or establish import success.

```bash
PCC1_BINARY="$PCC1" PCC_RUNTIME_ARCHIVE="$PCC_RUNTIME_ARCHIVE" \
  gtimeout 360s uv run --frozen python -m scripts.numpy_install_site "$OUT"
```

Add `--wheel-dir "$WHEELS"` to keep the verified wheel for distribution.
Use separate directories for each compiler. Repeating the export from
an intact installation checks the original inputs and receipts and never
overwrites an existing archive.

Set `PCC_NUMPY_SITE="$OUT/installed"` for the application checks. Only that
directory is on the package search path at compile time. The gate verifies
the installed files against the census and installation receipts next to
the site. It runs the compiled program with an empty package search path.

For the scalar CPU header, the selected compiler builds the
[stock renderer](../scripts/numpy_meson_renderer.py) with NumPy's vendored
Meson package. The census runs that native program on the original template
and installs its verified output in each copy of `npy_cpu_dispatch_config.h`.
The source tree stays untouched. The `cpu_renderer` record names the compiler
and records the Meson package, renderer, inputs and header digests. The
[integration test](../tests/integration/test_numpy_meson_scalar_header.py)
also regenerates the reference independently. Other configured inputs still
come from the supplied Meson directory unless explicitly regenerated.

A complete census with `--link-runtime` or `--cython` also
[expands the stock source templates](../scripts/numpy_source_templates.py).
PCC builds NumPy's `process_src_template.py` with its original
`conv_template.py` processor. The renderer reads each of the 38 templates
once under the original relative name. The complete Darwin replay derives
all 77 destinations from the original Meson declarations. The independent
comparison and partial replays read the configured Ninja graph. Each
target gets a separate copy. The
[template test](../tests/c/test_numpy_meson_templates.py) compares each
result with a separate CPython rendering. A partial `--only` check retains
the configured C and C++ templates.

The full census also [runs four C API generators](../scripts/numpy_api_targets.py)
using the selected compiler. It checks the upstream generator package, 54
scanned sources and nested templates, then creates the umath code, docstrings
and both multiarray and ufunc tables. The six outputs must be fresh. The
two core consumers must resolve them in the generated include directory.
The [generator test](../tests/c/test_numpy_api_targets.py) compares them with
a separate CPython run.

For a Darwin arm64 link, [the dispatch generator](../scripts/numpy_meson_dispatch.py)
runs the original Meson features module under the selected PCC. It checks
the object paths, sources and name macros for all 22 selected variants
against the configured build. The [independent test](../tests/c/test_numpy_meson_dispatch.py)
checks all 24 headers, including three targets with no implementation in
this configuration. The ASIMD and ASIMDHP names select symbols. They
do not assert that PCC emitted vector instructions.

With both `--link-runtime` and `--cython` the Darwin census
[starts in an empty directory](../scripts/numpy_configured_headers.py).
The selected compiler generates the CPU, public and private headers. The
[comparison](../scripts/numpy_census_parity.py) checks their contents, include
order and the full generated file inventory. Partial compilation checks
can still use the configured tree's generated files.

The complete Darwin replay [expands the extension declarations](../scripts/numpy_meson_extensions.py)
in source order, including the two Meson foreach tables. The
[object plan](../scripts/numpy_meson_objects.py) expands ordinary and
generated sources, static archives and the arm64 dispatch groups. With
`--build-dir` the configured Python dependency supplies the reference ABI suffix. Only
modules that depend on BLAS or LAPACK get the Accelerate framework. Their
direct objects must select the matching interface. The
[tests](../tests/c/test_numpy_meson_extensions.py) cover 177 distinct
objects and their 236 ordered uses across 19 extensions. The independent
comparison checks both builds against Ninja and Meson's target inventory.
The core input check reads newly rendered C and C++ sources from each
replay directory, even when old files are present in the reference build.

For the [private header](../scripts/numpy_private_abi.py) each driver runs
NumPy's checks and the conditional C99 macro and `Python.h` queries.
When `npy_config.h` includes an optional header, the C++ compiler must
also see it. On Darwin the C compatibility headers supply `features.h`
but the C++ frontend does not. The private header leaves `HAVE_FEATURES_H`
undefined. The C-only locale checks still use `xlocale.h`.
The [object checks](../scripts/numpy_macho_probes.py) require the function
address relocations and thread-local storage descriptors. The linked
programs must use the expected provider. Separate programs exercise builtin
operations with valid operands and identify the long double format.
The renderer fills the original `numpy/_core/config.h.in`. A negative C
header check requires the corresponding compiler diagnostic. The C++ check
records header availability in the probe object. An accepted attribute
spelling alone cannot enable an optimization. The final linear algebra
extensions must import the LAPACK functions from Accelerate.

For [the public header](../scripts/numpy_public_abi.py), the selected PCC
emits C and C++ probe objects. The census reads all 16 size fields and
the visibility of Meson's test function from the actual Mach-O object.
The C compatibility headers provide `endian.h` on Darwin arm64 and the
C++ frontend omits it. The census records both results and declares
that optional header only when both consumers can include it. NumPy's
own [byte-order selection](../tests/c/test_numpy_public_abi.py) works in
both languages. The same compiled Meson renderer writes `_numpyconfig.h`
using the original template and the measured fields.

After all Darwin arm64 links succeed, the same Meson renderer writes
[`numpy/__config__.py`](../scripts/numpy_build_info.py) from NumPy's
original template. `np.show_config(mode="dicts")` reports the producing
driver, linker and Python target. The Python path names the build driver,
so a host build records its host interpreter and a native build records
`pcc1`. The Cython version comes from fresh C outputs and Accelerate
dependencies from the actual linked symbols. Unknown fields such as an
unverified PCC release number stay empty. The
[site check](../tests/integration/test_numpy_upstream_checks.py) exercises
the public function in a compiled application.

On Linux x86-64, `--linux-config-runtime /path/to/libpy_runtime_pcc_py.a`
replaces the copied Meson public and private headers with PCC-proved
headers from the same source and runtime. The reference Meson build must
use the stock scalar/no-BLAS options (`-Dblas=none -Dlapack=none
-Dcpu-baseline=none -Dcpu-dispatch=none -Dcpu-baseline-detect=disabled
-Ddisable-svml=true`); mismatched options or failed proofs stop the census.
The proof directory and census record the runtime and header hashes. This
does not make the reference Meson or Cython steps native, or verify links.
Qualify current `pcc0` and `pcc1` independently on the same
checkout, inputs and flags. Use a separate output directory for each.
Both compilers diagnose implicit declarations by default.
The census verifies the diagnostic with a declared call and a call
without a prototype before accepting any objects. Rebuild an older
`pcc1` that cannot report the missing prototype.

To regenerate the configured Cython inputs, add the following arguments
to a census. Use the native Cython executable built by the compiler under
test. The reference directory must come from a separate Cython run.

```bash
--only .pyx.c.o \
--cython /path/to/native-cython \
--cython-zstd /path/to/libzstd.1.dylib \
--cython-reference /path/to/reference/build/pcc-package/meson-build \
--cython-limited-api 0x030e0000
```

The replay rebuilds the Cython package tree from NumPy 2.4.4 sources.
The selected PCC compiles the stock Tempita driver and runs it on the
two `_bounded_integers` templates. Ten files come directly from the source
package. The complete Darwin replay derives the nine commands from the
original source declarations and vendored Meson Cython compiler. Partial
replays still use the recorded commands. Both run with external tools
disabled. The replay ignores old Cython inputs and C products
in the build directory. The independent reference directory must contain
the rendered `.pxd` and `.pyx` files, the nine C outputs and their `.dep`
files. The comparison resolves every dependency relative to its build,
including the declarations shipped with Cython 3.2.4. Keep those original
source trees available. `--cython-zstd` stages one native libzstd for
`compression.zstd` in the generator process. The report records the native
tool and library hashes, generation status and C output hashes. Failed
generation or a reference mismatch blocks that object and fails the replay.
`--cython-limited-api` defines `Py_LIMITED_API` in every Cython unit, regenerated or not.
Without it the generated C includes headers of CPython's own implementation.
Omit `--only` for a full census. A successful replay measures generation and
object emission separately from the extension link, import and upstream tests.

`--define NAME=VALUE` defines a macro in every unit and can be repeated. Use it
for diagnostic probes only. The [scalar census](cpp-frontend.md#numpy-scalar-compilation)
keeps the original Highway compiler check and uses no extra definitions.
`census.json` records overrides, source hashes and object hashes.

On macOS arm64, add `--link-runtime /path/to/libpy_runtime_pcc_py.a` to the
full command to link every extension module separately.
With `--compiler /path/to/pcc1`, the [native driver](../pcc/driver/cli_core.py)
links its own object files and the host checks the bytes independently.
Only the native driver's own output can enter the site. An older compiler
without this link path fails the check. Build the archive with
`uv run python scripts/build_runtime_archive.py --out /path/to/output`
from the same checkout. Keep its provenance and C API files alongside it.
The check follows Meson's link order, resolves against the archive and
separately checks which imports the host can provide to a shared extension.
The scalar build keeps Meson's BLAS macros, including the symbol suffix.
When the command identifies a macOS SDK through its sysroot or framework
path, the replay reads the SDK version from `SDKSettings.json` to supply
`__MAC_OS_X_VERSION_MAX_ALLOWED` to the owned headers. Without that SDK
ceiling, NumPy could request `dgelsd$NEWLAPACK_` instead of Accelerate's
`dgelsd$NEWLAPACK`. An explicit definition takes precedence.
The complete replay assigns frameworks from source dependencies. The
independent comparison reads them from `meson-info/intro-targets.json`.
On Darwin arm64, passing
`link_args=["-framework", "Accelerate"]` to `pcc.build(..., kind="sharedlib")`
selects that system framework. CoreFoundation, CoreServices, IOKit, Security and SystemConfiguration can be
requested the same way, also several at once, and an import binds to the first one that exports it. The
[loader tests](../tests/c/test_owned_shared_api.py) check these bindings separately from libSystem, execute a matrix
product and read the time zone.
`census.json` records each extension under `links`, by Meson's output path.
A linked extension is written to `<out>/site` under its package path with
the native suffix. A blocked link emits no library for that module and makes
the command exit with status 1. The other modules retain their own results.
A successful link still requires independent loading and execution checks.

After two full scalar builds with the same runtime and Cython reference,
[compare the local products](../scripts/numpy_census_parity.py) before
testing each site's imports. Give the host directory first. The comparison
rechecks the Meson, source template and Tempita renderers, each destination
of a generated template, both Cython package trees, nine Cython outputs,
177 objects and 19 linked libraries against both sets of files. Keep both
producers' runtime include directories available. A separate checkout can verify
the builds if its runtime and Python C API headers match the inputs.

```bash
uv run --frozen python -m scripts.numpy_census_parity BUILD RUNTIME CYTHON_REFERENCE HOST NATIVE
```

The same object path works for a single extension. For example, on macOS arm64
with a matching runtime and two PCC objects, the first defining `PyInit_probe`, run

```bash
pcc1 --emit-shared probe.pcc3-pcc_native-macosx_arm64.so --link-arg helper.o module.o
```

The first object is the positional input. Subsequent objects keep `--link-arg`
order. The driver checks the target and module initializer and admits C API
imports only from the runtime's verified export inventory. The
[executable check](../tests/test_pcc_extension_link.py) loads that exact image
in an application built by the same compiler.

NumPy support requires independent builds with pcc0 and pcc1. Each must
compile and link the extensions, import NumPy and run NumPy's own tests.
CPython runs pcc0 and the reference jobs. The pcc1 build and both sets of
native programs must run without CPython, libpython, external compilers
or external linkers.

On macOS arm64 at `871bc8e4e`, host pcc compiled all 113 scalar `_core` C
steps with its self backend using the existing Meson configuration for
NumPy 2.4.4. The unchanged `loops_minmax` object defines 64 functions that
the other 112 objects reference. It contains single- and double-precision
AArch64 `fmin` and `fmax` instructions. The
[GNU asm tests](../tests/c/test_c_gnu_asm.py) check NaN propagation, signed
zero and operand evaluation against a reference compiler. To repeat just
this compile, add `--only loops_minmax` to the command above.

A separate reference executable linked pcc's `loops_minmax` and `ieee754`
objects with Apple clang 21 and the system linker. The four float and double
`minimum` and `maximum` loops matched scalar AArch64 instructions bit for bit
on 40,400 outputs with strides of one and two elements, including NaNs and
signed zeros. This exercised the loops outside the Python extension.

The full scalar census at `fd4ce8479` on the same platform emitted 160 of
177 objects. The 113 C and 17 C++ objects in `_core` leave seven C++ gaps.
The other targets emitted 28/37 C and 2/3 C++ objects. Six Highway steps
reached the upstream compiler check. After
`<stdexcept>`, `unique.cpp` reached `<unordered_map>` and the FFT extension
reached `<memory>`. Reproduce this subset with `--only .cpp.o --only .cc.o`.
Nine Cython-generated C inputs needed `compile.h`. That census read those
nine files from an existing build.

On 2026-12-20 a separate macOS arm64 run used pcc0 to compile Cython
3.2.4 from its Python entry point with the self backend. The executable
linked only libSystem. The nine NumPy 2.4.4 `numpy.random` jobs ran in
fresh directories containing the configured Python, template, `.pxd` and
`.pyx` inputs. Each job used the paths and options from its Meson rule,
including `-M`. All 11,634,514 generated bytes matched a separate run of
the same Cython sources on CPython. This exercises the
[bytes subclass](../tests/python/test_builtin_call_semantics.py) and
[docstring indentation](../tests/python/test_inspect_cleandoc.py) fixes.
With the PCC C API headers and `Py_LIMITED_API=0x030e0000`, pcc0 emitted
nine arm64 objects without implicit declarations.

On the same platform a native pcc1 also built Cython 3.2.4 with its self
backend and no host compiler or Python interpreter on the tool path.
That Cython executable linked only libSystem and used a separately built
libzstd at run time. All nine outputs matched the CPython reference
byte for byte, including the 3,133,983 bytes for `_generator.pyx`.
The same pcc1 compiled all nine files to arm64 Mach-O objects.

| Local compiler snapshot | Native Cython SHA-256 | Generated C files | Objects |
| --- | --- | ---: | ---: |
| pcc0 at `8211d64bb` | `f09eabc386bf2497d715e5604edbe41cc4c0e83aae06e544458bb2ec98c891d0` | 9/9 | 9/9 |
| pcc1 at `8211d64bb` | `f09eabc386bf2497d715e5604edbe41cc4c0e83aae06e544458bb2ec98c891d0` | 9/9 | 9/9 |

At `8211d64bb` the pcc1 SHA-256 was `dee171a6975e00b84f86b2ae4d6b0aea566f6794f8712aff3a15645b41eb0483`.
Its runtime archive SHA-256 was `428a0da90b6c9edf9767da0539531c9bf838fc71ddaef14ff9f4acc3611d526d`.
Eight objects were byte-identical on the same snapshot. Ten bytes in
`_bounded_integers` differed in stack offsets in the signed and unsigned
64-bit broadcast routines. A replay of the same input showed a failed
`alloc-decision` pass in pcc1 and no failed passes in pcc0. This pcc1
predates the missing-prototype diagnostic check.

On 2026-12-20 the next macOS arm64 comparison used local PCC snapshot
`8b4a337834a090ac679585c2db58811cbc3f99da`. The native pcc1 SHA-256 was
`f10f55eface0336d6318f2a612745e27e1a3ecba6933e23ed6b24f4bac6df1ec`
and the runtime archive SHA-256 was
`e3d9c61d5b250aa5ca4edee70e243fd57b9e92053e6c97f6425e5e4d412b44cb`.
Both compilers passed the missing-prototype control. Each produced a
Cython 3.2.4 executable with SHA-256
`d16fa78e6298b8a255bba7bce3ec4da4906445189a1eae4a016fb58927f78d58`.
All nine regenerated files matched the CPython reference. All nine
object pairs matched byte for byte. The `_bounded_integers` replay
reported no failed passes with either compiler.

Each full scalar run used the same existing Meson rules, regenerated those
nine inputs with its own Cython and included them in the 177 steps.
The compile results agreed for every input.

| NumPy 2.4.4 | Core C | Core C++ | Other C | Other C++ | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| pcc0 | 113/113 | 17/24 | 37/37 | 2/3 | 169/177 |
| pcc1 | 113/113 | 17/24 | 37/37 | 2/3 | 169/177 |

Six Highway units rejected the compiler. `unique.cpp` needed
`<unordered_map>` and the FFT header stopped at a static constant
in a class template. Of the 169 object pairs, 154 matched byte for byte.
Replaying `python_xerbla.c` at that snapshot showed that `loop-rotate` failed
in pcc1 on an unbound `ArrayRef.ir_type` slot. Both core link checks
reported the same 129/136 inputs and 20 unresolved names detailed below.

The [optimizer replay](../tests/integration/test_numpy_optimizer_parity.py)
at `9d3418272` covers the core source and both uses of the LAPACK source.
With the compiler and runtime from `b967a4097`, both compilers ran all
81 passes for each input. Each `loop-rotate` invocation rotated two loops.
The IR, symbol metadata, pass reports excluding timing, and object bytes
agreed for each pair. The application checks above used the same compiler
and runtime. Only scripts and tests changed between those revisions.

The full scalar replay at `9d3418272` produced the same counts in the
table above. **All 169 object pairs matched byte for byte.** Both
native Cython 3.2.4 executables had SHA-256
`d1f3e60b5bd3e645a1d78a44f12057f774e38c237951bb638c4462e3b212c1c7`.
The nine outputs from each matched all 11,634,514 reference bytes.
The core still lacked seven inputs and 20 symbols. The two complete
linear algebra links matched the independently loaded library above.
Six C++ steps still failed Highway's compiler check and `unique.cpp`
still required `<unordered_map>`. Both compilers now reach
`throw std::bad_alloc()` at `pocketfft_hdronly.h:174`.

On macOS arm64 at `3ffebf30f`, pcc0 and native pcc1
compiled the same 177 scalar steps of NumPy 2.4.4 and independently linked
all 19 extensions. Both runs used existing generated files, the configured
`--cython-limited-api 0x030e0000`, `--link-runtime` and no extra definitions.
All 177 source, 177 object and 19 extension pairs matched byte for byte.
The 136 inputs to `_multiarray_umath` left no unresolved archive names or
unavailable imports. Its image uses 353 PCC C API symbols and 22 Accelerate
imports. The native compiler published the output of its own `--emit-shared`
invocation after a separate host comparison. Neither compiler used an
external compiler or linker.

The [application gate](../tests/integration/numpy_native_import.py) uses the
census site's generated Python sources and verifies the linked image hashes.
Both [array programs](../tests/integration/test_numpy_l5_pcc1_gate.py)
loaded their own `_multiarray_umath` and `_umath_linalg` without libpython
(pcc0 at `d61341660` with identical extension bytes, pcc1 at `3ffebf30f`).
Each printed `2.4.4` and `[2, 3, 4]` and passed the quadratic fit check above.
The [behavior reference](../tests/integration/numpy_behavior.json) preserves
the 99 stdout lines of [this program](../tests/integration/numpy_behavior.py)
under CPython 3.14.7 with the macOS arm64 NumPy 2.4.4 wheel. Repeat the
program without arguments in an isolated reference environment. Store each
stdout line as a JSON string, including trailing spaces.

The [upstream check](../tests/integration/test_numpy_upstream_checks.py) imports
nine test functions from four unchanged NumPy files. It prints each name
only after the assertions return. Both compilers passed using their own
sites and the same runtime at `3ffebf30f`. CPython 3.14.7 passed the same
tests with byte-identical test files from the NumPy 2.4.4 wheel.

Select the matching compiler and site for each run. With `arm=pcc0` use
the host census directory for `out`. With `arm=pcc1` use the native census
directory and set `PCC1_BINARY` to its compiler. The gate checks the
compiler and runtime hashes, link owner and loaded image hashes.

```bash
PCC_NO_AUTO_PCC1=1 PCC_TEST_NO_NATIVE_PROVISIONING=1 \
PCC_NUMPY_SITE="$out/site" PCC_RUNTIME_ARCHIVE="$archive" \
PCC_RUN_NUMPY_BEHAVIOR_INTEGRATION=1 \
gtimeout 1980s uv run --frozen python -m pytest -x -v -m integration \
  "tests/integration/test_numpy_upstream_checks.py::test_compiled_numpy_runs_its_own_tests[$arm]"
```

Repeat without a prior Meson build, then run the full upstream test suite
on each package.

At `fd4ce8479`, the owned linker had 129 of Meson's 136 objects for
`_multiarray_umath` on macOS arm64. The other successful core object belongs
to `_simd`. The inputs defined `PyInit__multiarray_umath`. Compared with 102
undefined names at `1cd595e72`, `loops_minmax` supplied 64 and the private C++
allocation defaults supplied two. The census at `974a8290a` dropped BLAS
flags and left 16 CBLAS names unresolved. With the configured ABI, all 22
CBLAS imports have the `$NEWLAPACK` suffix and resolve in Accelerate. A
separate shared library built from NumPy's `npy_cblas.h` bound all 22
addresses to that framework. Its 257 strided double dot products matched a
Python integer reference. Both the archive check and the extension import
check still found the same 20 unresolved names below. The check exited
with status 1 and produced no NumPy library.

| Symbols | Owner |
| --- | --- |
| 10 | Four boolean operations and the float and double forms of sine, cosine and hyperbolic tangent |
| 9 | Highway sorting specializations for ASIMD and ASIMDHP |
| 1 | `array__unique_hash` from `unique.cpp` |

The verified runtime C API inventory covers 359 imports, including data.
NumPy guards imports and `StringDType` storage with `PyMutex`. At `a8b192074`
on macOS arm64, [two native threads in an extension](../tests/python/test_capi_mutex.py)
serialized access to a one-byte lock both with an attached thread state and
inside `Py_BEGIN_ALLOW_THREADS`. Host pcc compiled and linked the extension
and its caller. The output matched a separate CPython run. Contended waits
retry after a short sleep and do not guarantee fairness.

On x86-64 Linux the owned linker writes the extension's shared object and
publishes the runtime names that it needs in the executable. The mutex,
warning, class value and extension loader tests run there without a host C
library.

The [extension warning tests](../tests/python/test_capi_warnings.py) exercise
`PyErr_WarnEx` and `PyErr_WarnFormat` with the compiled `warnings` module.
They check recording, ignoring a category, formatting, a null category
and raising a warning as an exception. The C API defaults to `RuntimeWarning`.
An additional macOS arm64 run at `974a8290a` linked the census object for
NumPy's unchanged `gil_utils.c` into the test extension. Routing the first
warning through `npy_gil_warning` preserved the CPython output. The native
caller and extension loaded without libpython. This exercised one NumPy
helper independently of the main extension.

The compiler includes the filter module when an extension references the
warning functions. Standalone C programs without that module write warnings
to standard error. The Python port still reports `<pcc>` for source locations,
and the C formatter still uses a 2048-byte buffer. `PyErr_CheckSignals` does
not look for signals.

The [exception extension](../tests/python/test_capi_tracebacks.py) checks
`PyException_SetTraceback` and `PyException_GetTraceback` against CPython.
Both use the Python exception's cached traceback. A fetch, clear and restore
round trip preserves the identity of the exception and its traceback.
`PyErr_GetRaisedException` transfers the pending exception to its caller.
`PyErr_SetRaisedException` takes ownership of the supplied reference.
These checks use normalized exception instances.

A C type can [derive from an exception class](../tests/python/test_capi_exception_subtypes.py),
as Cython's `cdef class Status(Exception)` does. Its instances start with a
`PyBaseExceptionObject`, and its slots can call those of the base. Python
subclasses, `except` clauses, chaining and tracebacks treat it like a builtin
exception. The header does not declare the larger structures, such as
`PyOSErrorObject`. A type made from a `PyType_Spec` can have
[several bases](../tests/python/test_capi_spec_bases.py). `tp_base` is then the
base whose storage the instances extend.

NumPy's build runs seven Python scripts before it compiles any C:
`process_src_template.py` expands the `.c.src` and `.h.src` templates,
`tempita.py` the `.pyx.in` Cython templates, `generate_umath.py` and
`generate_umath_doc.py` write the ufunc tables, `generate_numpy_api.py` and
`generate_ufunc_api.py` the C API tables, and `verify_c_api_version.py` checks
the recorded API hash. Compiled by host pcc with its self backend, each writes
byte for byte the files, output and exit status that CPython writes from the
same sources ([test](../tests/python/test_native_numpy_code_generators.py)).
They run CPython's own `re`, `argparse`, `tokenize` and `token` as pcc
compiles them (`pcc/stdlib/*.README.md` list the few changed lines), and the
templates' `eval` and `exec` go through pcc's interpreter `_pcc_eval`.
Commit `653cbd124` records a native Stage1 run of the generators. Repeat
the comparison with the same `pcc1` used for the object census.

The nine `numpy.random` modules are Cython sources. Cython turns them into C
before pcc compiles them. The build must run Cython and Meson under `pcc1`
from the original inputs. On macOS arm64, pure Python Cython 3.2.4 under
CPython 3.11.14 regenerated all nine files byte for byte using Meson's
relative directory layout and flags. CPython 3.15.0 adds a zstd branch for
compressed strings. Compare against the same Python version and available
codecs, keeping the generated paths intact.

At `d33b8a5a0`, host pcc compiled a [utility reader](../tests/python/test_native_utility_templates.py)
using `contextlib.closing` and `string.Template`. A separate native reader
on macOS arm64 substituted all 56 naming sections from Cython's utility
files with the same 222,018 output bytes as CPython. It linked only
libSystem. This isolates template substitution from running Cython itself.

At `1fe98a8b3`, the host Python frontend parsed and lifted the Cython
3.2.4 package and its `cython.py` entry (124 files). The conditional in
`FusedNode._unpack_argument` keeps [an inequality in an f-string field](../tests/python/test_fstring_build_string.py).
Generating IR for the executable's 174-module closure found no direct
CPython bridge calls. Six Cython functions still contained only an error
path, including `tentatively_scan` and two buffer helpers using `locals()`.
The native executable linked only libSystem on macOS arm64. Its first
`-V` run stopped at `@contextmanager` on `PyxCodeWriter.indenter`.

At `1a6fc5810`, [bound generator methods](../tests/python/test_native_generator_with_context.py)
support synchronous context management, including suppression and exception
identity. [Local snapshots](../tests/python/test_native_locals_snapshot.py)
preserve bound objects, nested function names and cell contents in ordinary
functions and methods with tracked slots. This covers the `% locals()` and
`dict(locals())` shapes in Cython's `Buffer.py` and `MemoryView.py`.
Direct zero-argument `vars()` calls now use the same snapshots in functions
and methods. They return the live namespace in a module or class body.
Generator frames and frames without tracked local slots still have no snapshot.

The native Cython executable then printed `Cython version 3.2.4` with
only libSystem linked on macOS arm64. Generating C from `_sfc64.pyx`
reached `Cython.Compiler.Code.sub_tempita`. It imported a local
`Cython.Tempita.Template` but called the module's `string.Template`,
which rejected the `name` keyword.

The [local import test](../tests/python/test_native_utility_templates.py)
checks the two bindings through a cache miss and hit. Further checks cover
[a scanner's saved list across yields](../tests/python/test_native_slice_none_started_fields.py),
[explicit list membership in a subclass](../tests/python/test_native_list_set_subclasses.py)
and [memo dictionaries in recursive copy hooks](../tests/python/test_slot_call_copy_producers.py).
At `d9b1dfae7` the same Cython command passed template substitution and
stopped at `TempitaUtilityCode.__init__`. The compiler had turned an omitted
optional parameter into a lookup of `kwargs['cleanup']`. The
[super call test](../tests/python/test_super_runtime_resolution.py) checks
the parent signature with partial options and unpacked arguments.
[Literal packs](../tests/python/test_super_call_result_roots.py) retain
direct calls when the compiler can bind every argument.

With these changes, native Cython printed its version and passed the imports
of the annotation writer, including [XML escaping](../tests/python/test_native_sax_text.py).
The executable linked only libSystem. With an empty tool search path and
no generated C in the input tree, the original Meson invocation for
`_sfc64.pyx` next stopped at the import of `unicodedata.lookup` in
`Cython.Compiler.Parsing`. Running the version command does not exercise
this import.

The [name lookup test](../tests/python/test_native_unicode_lookup.py) checks
every Unicode 17 character name against CPython 3.15 and runs representative
aliases, named sequences, ideographs and errors natively. Regenerate the
packed data with
`uv run python scripts/generate_unicode_name_data.py --ucd <directory>`
using the pinned `NameAliases.txt` and `NamedSequences.txt`.
The native executable needs neither file.

By default the generated C reads CPython's own structures, such
as the digits of an integer, which pcc's objects do not have. With
`-DPy_LIMITED_API=0x030e0000`, host pcc on macOS arm64 parsed all nine
files generated by the CPython 3.15 reference using pcc's own headers.
They include `compile.h`, `traceback.h`, [callback types and descriptor
slots](../tests/python/test_capi_cython_types.py).
The [buffer exporter](../tests/python/test_capi_buffer_slots.py) covers
inherited get and release callbacks. A [traversal test](../tests/python/test_gc_update_referents.py)
checks that a pointer cast in `Py_VISIT` preserves the original slot.

At `dc80cb9e6`, object generation for the reference `_sfc64.pyx.c`
reached `_Complex_I`. The same pass reported 23 calls without prototypes,
including `PyTraceBack_Here` and `Py_CompileString`. After adding
[complex construction](../tests/c/test_c_complex_values.py) and
[keyword dictionary operations](../tests/python/test_capi_cython_options.py),
the same reference input emitted an arm64 object with 20 undeclared
calls. Keep these diagnostic inputs separate from the unmodified census
and from native Cython output.

Separate Limited API extensions exercise the generated code's
[callable and exception checks](../tests/python/test_capi_cython_callbacks.py),
[module table](../tests/python/test_capi_cython_modules.py),
[heap types](../tests/python/test_capi_cython_types.py) and
[operators and decoders](../tests/python/test_capi_cython_operators.py).
The [integer table test](../tests/python/test_capi_integer_constants.py)
reads the two consecutive base-32 constants from the PCG64 generator.
The first is `2**64`. Both values and the byte positions returned by
`PyLong_FromString` must agree with CPython. These probes ran on macOS
arm64 with host pcc and the self backend.

A program that imports NumPy contains its Python modules as native code and
loads `_multiarray_umath` from a separate file with `dlopen`. Installed packages
need that form, so `pcc1` must be able to write the file;
`pcc/backend/macho_shared.py`, which does it on macOS, is not compiled into
`pcc1` yet.

Linking the extension into the program instead is useful for a single-file
application. It also needs a table of linked extension modules in the import
system.

#### Reference check in CPython

The following checks the object code. It is not NumPy support by pcc: it uses
Apple's linker, Apple clang for six sources, and CPython.

At `f2e0317c4` the objects for macOS arm64 were also linked and imported. Host
pcc compiled them with its self backend, Apple's linker made the modules, and
CPython 3.11.14 ran NumPy's tests. The reference was the same build with every
object by Apple clang. Both used NumPy's scalar code only; `_core` had no BLAS
and `linalg` used Apple's Accelerate.

| Module | Objects by pcc | Objects by Apple clang |
| --- | --- | --- |
| `_multiarray_umath` | 111 C, 17 C++ | `loops_minmax` (C), `abort.cc`, `loops_hyperbolic`, `loops_logical`, `loops_trigonometric` and `unique.cpp` (C++) |
| `_umath_linalg` | `umath_linalg.cpp` | None |
| `_multiarray_tests`, `_umath_tests`, `_rational_tests`, `_struct_ufunc_tests`, `_operand_flag_tests` | 13 C, 2 C++ | None |

With all these modules together, the 117 test files that ran gave the same
outcomes as the reference: 46,583 tests passed, 63 were skipped, 40 failed as
expected and one passed unexpectedly. The files are those of `_core`, `lib`,
`ma`, `linalg`, `fft`, `matrixlib` and `polynomial`.
`test_mem_policy.py`, `test_array_interface.py`, `test_cython.py` and
`test_limited_api.py` build extensions themselves and were left out.

Programs that compare values in more detail show these differences:

- NumPy passes `-ftrapping-math`, which pcc accepts without effect. `<` on a NaN
  does not raise the invalid flag, so a `float16` NaN converts to `StringDType`
  without the `RuntimeWarning` of the clang build.
- `det` and `slogdet` of `complex64` matrices raise an underflow flag in the
  clang build for some inputs and not in pcc's. The values are the same.
- pcc does not fuse `a * b + c`. Clang does by default, which changes the last
  digits of some results.
- A negative floating value converted to an unsigned type of 8 or 16 bits gives 0
  instead of the wrapped value. C leaves this conversion undefined.

The C objects were compiled against CPython 3.11's own headers. The C++ objects
used pcc's `Python.h`, adjusted to CPython's `PyModuleDef` layout, and a small C
file that supplies the functions which CPython 3.11 has only as macros.

Package acquisition, environment selection, extension building and native
import are distinct mechanisms. CPython-ABI artifacts remain rejected in
pcc-native mode. The relevant integration gates are
[`test_numpy_l4_pcc1_gate.py`](../tests/integration/test_numpy_l4_pcc1_gate.py),
[`test_numpy_l5_pcc1_gate.py`](../tests/integration/test_numpy_l5_pcc1_gate.py), and
[`test_pcc1_default_package_environment.py`](../tests/integration/test_pcc1_default_package_environment.py).

## Architecture

The complete overview fits the page width by default. Click the diagram to
open the scalable image. The CPU frontends share an IR/backend layer; the
accelerator lane remains a separate, bounded path. The dashed libpython link in this older
diagram describes a retired path.

[![pcc architecture: C and typed Python frontends, shared backends, native runtime, self-host chain and bounded Metal path](architecture/pcc-overview.svg)](architecture/pcc-overview.svg)

See the [detailed pipeline and repository map](architecture/01-overview.md)
for the implementation behind each layer.

| Layer | Main paths | Role |
|---|---|---|
| CLI | `pcc/driver/cli_launcher.py`, `pcc/__main__.py`, `pcc/driver/cli_bootstrap.py`, `pcc/driver/cli_core.py` | Shared public dispatcher and full C/project option routing. |
| Public API | `pcc/api.py`, `pcc/frontends/c/evaluator/c_evaluator.py` | Embeddable C build/evaluate/module APIs. |
| Project collection | `pcc/driver/project.py` | Directory scanning, make-derived source sets, dependency projects, TU setup. |
| C frontend | `pcc/frontends/c/lex/`, `pcc/frontends/c/parse/`, `pcc/frontends/c/codegen/`, `pcc/frontends/c/evaluator/` | C preprocessing, parsing, semantic lowering, execution/emission. |
| Python frontend | `pcc/frontends/python/`, `pcc/frontends/c/parse/py_*` | Python parse/lift, type inference and native lowering. |
| Runtime | `pcc/runtime/`, `pcc/extern/`, `pcc/unsafe/` | Runtime objects, extern-C bridge, low-level intrinsics. |
| Backends | `pcc/ir/`, `pcc/backend/` | Owned IR construction, optimization and native backend. |

See [AGENTS.md](../AGENTS.md) for the full repository map and maintainer workflow.

## Capabilities

### C frontend

The C frontend implements C99-oriented parsing
and semantic lowering; scalars, pointers, arrays, structs, unions, enums,
typedefs, function pointers, control flow, casts, arithmetic, bitwise/shift ops,
and variadics; preprocessing with macro expansion and conditional compilation;
merged-directory builds, separate translation units, make-derived source
selection, dependency projects, compile caching, and host linking; LLVM IR /
owned object / assembly / executable workflows; and explicit signedness
tracking on top of LLVM integer types (compile-time constant evaluation and
runtime lowering as separate semantic paths).

The repository includes the historical Lua/PCRE example sources. Those
commands remain unverified for this revision. Check each project's source
configuration, Make requirements and explicit host-tool/reference boundaries
before running its C corpus gate.

### Python frontend

The Python frontend is experimental. Its source and test corpus cover typed
functions/locals, dynamically represented values, classes, exceptions, dunder
methods and selected standard-library paths. Coverage of a type or construct
in some tests is not full compatibility for every combination of Python
behavior. Direct C declarations use `pcc.extern`; low-level runtime code uses
`pcc.unsafe`. Missing imports raise a Python exception at the import site.

Compiling the compiler itself stresses a much larger closure than a small
application. Current bootstrap gaps must be reproduced against the exact
source; older subset restrictions are not a substitute for those results.
The semantic requirements remain in [Project Intent](project-intent.md).
NumPy's historical package-boundary work includes the
[target-replay investigation](investigations/m2-numpy-package-target-replay.md);
the intentional CPython-ABI extension rejection is tested in
[`test_package_extension_abi.py`](../tests/python/test_package_extension_abi.py).

The current CLI routes C/project inputs to the full C frontend in the same
process. That implementation change still needs execution through a matching
native `pcc1`; host dispatch or parser tests cannot establish it.

### Self backend

The in-tree backend is the public default, and `self` is the only accepted
backend choice. It contains target-specific emitters, object writers and
linkers; target support must be qualified by actual emitted execution, not
by accepting a target triple or writing an object file. The current-source
native evidence above is scoped to x86_64 Linux host-pcc0 compilation.

LLVM's published IR semantics and historical reference comparisons inform the
implementation. That does not provide an available `--backend llvm` route,
universal target coverage, or a current-source self-hosting result.

### Freestanding runtime and libc ownership (in progress)

Native programs run without libpython. Their use of libc is a separate question. PCC's
stronger ownership target is to compile allocation, object headers, atomics,
syscalls, threads, safepoints, stack maps, the garbage collector, dynamic
loading, and extension ABI entrypoints from freestanding pcc-Python. Raw memory,
atomic, syscall, and host-ABI operations remain compiler-owned machine
intrinsics; existing C and vendored libc implementations remain differential
oracles rather than the intended production runtime.

The historical zero-libc artifact is deliberately narrow: in host-pcc0
Python-frontend, x86_64 Linux self-backend, no-libpython mode,
`freestanding_linux_start.py` produces a static ELF process-entry tracer with a
pcc-Python `_start`, raw `write`, and raw `exit_group`. Its gate observes no
`PT_INTERP`, no `DT_NEEDED`, no undefined symbols, and no hand-written C,
assembly, or libc runtime object. This does not yet prove the complete Python
runtime, garbage collector, C frontend, or a pcc1 Linux cross-compile. See the
[bounded evidence](https://github.com/allstoalls/pcc/blob/2574f5857e89ed177b1b704409d6f05d577c15da/docs/goal/evidence/2026-08-03-linux-zero-libc-python-start.md)
and the [remaining runtime-closure investigation](investigations/freestanding-runtime-final-no-c-closure.md).

The platform goals are intentionally different: the Linux
static closure targets zero C/libc runtime dependencies, while Darwin may call
an explicitly enumerated libSystem ABI and must not be described as zero-libc.

The Darwin linker checks [the platform list](../pcc/backend/darwin_platform_abi.py)
before asking dyld whether a symbol exists. It also checks weak references and
cached executable imports. [The C library inventory](../pcc/backend/darwin_c_library.py)
names the functions and stream variables a native Python program exports to
its extensions. A standalone C program or shared library instead draws the
members it needs from the verified runtime archive. The archive provides
memory, string, allocator, numeric, stream, sorting, TZif and calendar code.
Linux and Darwin share the timezone reader in `freestanding_linux_time.py`.

For [the extension tests](../tests/test_pcc_extension_link.py), inspect the
Mach-O export trie and dyld chained imports. The main executable has ordinal
`-1` and libSystem has ordinal `1`. A list of load commands alone cannot show
which definition of `malloc` or `strrchr` an extension will call.
The [Darwin source check](../pcc/proof/extract_darwin_threads.py) also checks
direct runtime lookups of libSystem symbols. The C API writes to PCC streams
directly. Only an external stream can reach the foreign `fwrite` and `fflush`
bridges. Error text comes from PCC's Darwin errno table. Explicit application
FFI, optional standard-library providers and system frameworks have separate
dependencies.

### GPU kernels (Metal, experimental)

The host compiler can target Apple silicon Macs and versioned arm64 iOS
device and simulator targets. Xcode's offline Metal tools are not needed.
Use the matching [iOS runtime archive](#python-programs-on-the-ios-simulator)
and add `--gpu-backend=metal` when compiling a program with kernels. Run it
with `xcrun simctl spawn "$UDID" "$PWD/example"` on a booted simulator.
Standalone mode disconnects the services used by Metal.
The [simulator check](../tests/python/test_ios_objects.py) compares the
readback with the same host Python reference as the macOS test. Building
the device image alone establishes no on-device execution result.

Kernels are compiled by the `pcc` command. The native `pcc1` does not contain the
kernel compiler yet and rejects `--gpu-backend=metal` with a diagnostic.

Annotate a kernel with `@gpu.kernel` and compile with `--gpu-backend=metal`. The
executable embeds the generated Metal source and the system Metal framework
compiles it at run time. The `.gpu/*.metal` files are kept for inspection. See
the [kernel entry design](design/pcc-local-model-architecture.md#public-annotated-kernel-entry-m1a). The
[interface](../pcc/gpu.py) lists what a kernel may contain: scalar arithmetic,
loops, `math.sqrt` and `math.exp`, and thread groups with shared memory,
barriers and shuffles. Kernels lower through the canonical
route `Kernel IR → validate_kernel() → TIRx-compatible freeze → Metal finalize →
launch package`, not ad-hoc AST-to-Metal translation.

The README has a complete [program with a kernel](../README.md#gpu-kernels).

The `pcc.kernel_ir` library API builds kernel modules directly for shapes the
decorator subset does not cover (tiled/simdgroup GEMM, split-K with atomics,
transposed operands, edge tails). **TVM / TIRx / TileLang are semantic
references, never runtime dependencies** — pcc does not import, link, or execute
TVM, TileLang, or torch anywhere on this route (the same "oracle, not owner"
rule the self backend applies to LLVM). Usable seams: `import_tilelang_source()`
parses a strict TileLang Python-DSL subset into Kernel IR (unknown constructs
fail closed); `lower_to_plain_tir()` freezes tile primitives to a TIRx-shaped
plain-TIR form; `project_to_tir_shape()` is a golden comparison oracle with no
TVM import. GPU evidence is claim-leveled (`GPU_LEVEL_0`..`GPU_LEVEL_5`); the
route contract and level definitions are in
[docs/design/pcc-gpu-next-work.md](design/pcc-gpu-next-work.md).

Kernel/oracle tests live in `tests/kernel`; actual device gates live in
`tests/gpu_hardware`. Read their hardware and opt-in requirements before
selecting them. Deselection or a skipped device gate is not execution proof.

### Native GUI (macOS, experimental)

The declarative GUI framework (layout, elements and controls, window events,
binding, text and images, theme/animation, composition-tree kernel, components,
keyed render/commit, compiled style utilities, typed commands, application
lifecycle) and its macOS canary, a dual-pane file comparison app, now live in
https://github.com/allstoalls/pcc-gui. It is an ordinary pcc package: an
application does `import pcc_gui` and `pcc1` compiles the framework into the
program. A matching compiler and separately installed framework are
prerequisites; current-source native GUI execution is not qualified here. Its
Metal/AppKit window bridge (`pcc_gui/native/pcc_gui_metal_render_bridge.m`) is
maintained in that repository; the core has no GUI code. The GUI still uses AppKit,
Metal, libSystem and a clang-built Objective-C bridge dylib, so **no-libpython
GUI does not mean zero-libc GUI**.

## Bootstrap

The required chain is:

```text
host CPython runs pcc0 -> pcc1
pcc1 compiles the same source -> pcc2
pcc2 compiles the same source -> pcc3
compare pcc2 and pcc3 byte-for-byte; they must be identical
```

[`scripts/bootstrap.py`](../scripts/bootstrap.py) implements staged construction,
reuse and comparison. Its `--help` was executed against this source. Help and
source support for `--stage`, `--from-stage`, `--out-dir` and `--reuse-stage1`
do not establish that those builds complete on every platform. Full bootstrap
is substantial qualification work, not part of the minimal Python example.

A Stage1 artifact must first compile and execute the maintained native controls.
Only then can Stage2/Stage3 and a fixed point be claimed. No such complete
current-source result is claimed here. Historical macOS arm64 receipts in
[`tests/bootstrap_gate_baseline.json`](../tests/bootstrap_gate_baseline.json)
retain their original source and mode boundaries.
[`tests/fallback_baseline.json`](../tests/fallback_baseline.json) holds no
receipts: it states that the self-compile gates tolerate zero CPython
fallbacks and zero no-libpython stubs.

The native `--pytest` subset is different from host pytest; it does not provide
all pytest option semantics or replace the default/integration release suites.
Use the maintained full-GC bootstrap tests under [`tests/python/gc/`](../tests/python/gc/)
only with matching staged artifacts and the validation workflow's resource gates.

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

**Threading:** the threaded runtime uses atomic refcounts and native thread
primitives without a CPython GIL. An extension module that does not declare
`Py_MOD_GIL_NOT_USED` (its `Py_mod_gil` slot, or `PyUnstable_Module_SetGIL`)
relies on one: one lock then lets a single thread at a time into the code of
all such extensions. A thread gives it up where CPython would release the GIL,
in `Py_BEGIN_ALLOW_THREADS` and while it waits, and, once another thread has
waited for 5 ms, at the next function entry or loop back edge of Python code
that the extension called. Compiled Python code itself still runs in parallel,
and a program without such an extension takes no lock. Real parallel execution, object-lifetime
correctness and performance still require their own workload gates. The [threading shim](../pcc/stdlib/threading.py) is backed by
`pthread_*`, and [`boc.py`](../pcc/stdlib/boc.py) provides behavior-oriented
concurrency (`Cown` + a `locked` context manager that acquires cowns in
canonical order). This ordering addresses that lock-acquisition pattern; it
is not a general deadlock-freedom guarantee for applications. Historical
threaded speedups are workload/platform-specific and were not remeasured here.

**Compatibility beyond bootstrap:** finalizers, resurrection, weakrefs,
suspended coroutine frames, native handles and threaded object graphs have
their own backend-specific gates under `tests/python/` and
`tests/python/gc_production_contract/`. A compiler fixed point is not proof of
all those application behaviors. Keep C-runtime and pcc-Python-runtime results,
and single-threaded and `PCC_WITH_THREADS=1` results, separately labeled.

## Virtual threads, effects, and proof checks

[Virtual threads](virtual-threads.md) describes the API. `vthread_scope_lowering.py`
turns `with vt.scope()` into calls of `pcc/stdlib/_pcc_vthread_scope.py`, which
starts, cancels and awaits the tasks with the same primitives a program can use.
`vthread_loop_lowering.py` does the same for `vt.event_loop` and
`pcc/stdlib/_pcc_vthread_loop.py`, an asyncio event loop that waits for its
kqueue or epoll descriptor as a virtual thread waits for a socket.

An active track to make suspended continuations, scheduler queues, timer/IO
waitsets, and GC roots explicit enough that every park/resume path can be checked
against the runtime contract. The implementation registers continuation and scheduler queues as
GC-visible roots for the collectors, with an opaque-handle register
API and bounded ready/waiter/timer/IO node pools. A
[2026-07-16 C-runtime gate](https://github.com/allstoalls/pcc/blob/2574f5857e89ed177b1b704409d6f05d577c15da/docs/goal/evidence/2026-07-16-vthread-1m-production-runtime.md)
completed one million virtual-thread objects across GC0..4 on macOS arm64,
including timers and 1,000 waiters on one pipe. That receipt does not prove a
million sockets, the pcc-Python runtime's equality, or arbitrary application
suspension. Current plain-`def` may-park call sites and external gateway
execution remain under correctness investigation.

A small executable category/effect/proof checker (`pcc/diagnostics/contracts/category.py`,
`pcc/diagnostics/contracts/runtime_effects.py`) models runtime composition and classifies ABI calls
(GC barriers, frame/continuation roots, park/resume, GPU boundaries) as effect
events. It supports scoped proof-carrying claims but is not a dependent-type
proof system and does not prove the compiler correct. Remaining work is tracked
as [GitHub issues](https://github.com/allstoalls/pcc/issues) labelled
`task-board` (the migrated `T-P0-VTHREAD-*` and `R-P1-*` rows).

## Testing

Development tests require [uv](https://docs.astral.sh/uv/) and the locked dev
dependencies (`pytest`, `pytest-xdist` and the other entries in `pyproject.toml`).
`uv sync --locked` is the source-development setup, not a qualified PyPI/native
installation. That dependency-install step was not rerun for this audit.
Use the pinned interpreter in `.python-version`.

The project defaults to six workers and `-m 'not integration'`. An integration
file path does not override that marker: explicitly select `-m integration`.
In particular, the old SQLite command without that selection only exercised a
collection check, not the runtime integration tests. External project corpora,
hardware and opt-in fixtures have additional prerequisites; missing ones may
cause deselection and must be reported separately from executed passes.

Follow [validation-workflow.md](validation-workflow.md) for frozen sources,
matching runtime/compiler artifacts, the shared heavy-build lock, time/RSS
bounds, live logs and complete node accounting. Use `-x` for host pytest;
diagnosis normally also uses `-n0 -vv --tb=short`. GNU `timeout` is the Linux
command; macOS needs an explicitly provisioned equivalent such as coreutils'
`gtimeout`. The former blanket timeouts and full-suite snippets are not a
portable recipe or an already completed release gate.

Only a final successful pytest summary establishes a completed selected gate.
Collection, dots, deselected tests and an unfinished CI run are not passes.
The [Status](verification-status.md) section separates executed, failed and still-open work.

## Benchmarks

Tooling lives under `benchmarks/`. `bench_pcc1.py` measures an existing native
compiler. Its linkage probe rejects a detected `libpython` dependency unless
explicitly allowed, but an unavailable/failing platform linkage tool can leave
the result unknown. Benchmark success alone is not a no-libpython proof.

The benchmark script's `--help` was executed, but no benchmark was run in this
audit. Supply a matching, already qualified native compiler to `--pcc1`;
a default or historical `build/bootstrap/pcc1` path is not proof of identity.
`--include-self-compile` builds pcc2 and checks its help; it does not prove that
pcc2 can compile another program or establish a three-stage fixed point.

Measure a program compiled by `pcc` against CPython with
`benchmarks/bench_py_runtime.py`. Current Python-frontend runtime speed is not
yet a CPython replacement; this bench guards the unboxed-loop and startup work.
Performance claims should be scoped to a benchmarked workload class and record
correctness, fallback mode, allocation behavior, timing, and whether the binary
linked `libpython`.

## Repository map

| Path | Role |
|---|---|
| `pcc/driver/cli_launcher.py`, `pcc/__main__.py`, `pcc/driver/cli_bootstrap.py` | Installed host command, module entrypoint and shared dispatcher. |
| `pcc/api.py`, `pcc/driver/project.py` | C build/module APIs and source collection. |
| `pcc/frontends/c/evaluator/c_evaluator.py`, `pcc/frontends/c/codegen/c_codegen.py` | C compile/evaluate/link and main C lowering. |
| `pcc/frontends/python/` | Python type inference and native lowering. |
| `pcc/runtime/` | Runtime archive sources (C) and pcc-Python ports. |
| GUI framework | Moved to https://github.com/allstoalls/pcc-gui (`import pcc_gui`, compiled by pcc1 with the application). |
| `pcc/backend/`, `pcc/ir/` | Owned native backend and shared IR infrastructure. |
| `pcc/kernel_ir/`, `pcc/gpu_gc/`, `pcc/dist/` | GPU kernel IR, GPU-GC seam, local-only distributed oracles. |
| `pcc/extern/`, `pcc/unsafe/` | Python→C extern decls and low-level intrinsics. |
| `pcc/include/c/`, `pcc/include/common/` | Fake libc headers used by the C frontend; the C++ frontend shares `common/`. |
| `mac_diff_app`, `harness` | GUI examples, now under `examples/` in https://github.com/allstoalls/pcc-gui. |
| `tests/`, `projects/`, `benchmarks/` | Regression/corpus/integration tests, stress targets, perf tooling. |

## Environment controls

CLI flags are preferred where an option has both CLI and environment forms.

General compiler:

| Variable | Values | Effect |
|---|---|---|
| `PCC_BACKEND` | `self` | Owned backend used when `--backend` is unset. |
| `PCC_IR_SCAFFOLD` | `off`, `on`, `auto` | Default for the closed-world Python IR scaffold; unset means `on`. |
| `PCC_COMPILE_CACHE_DIR` / `PCC_DISABLE_COMPILE_CACHE` | path / truthy | Override or disable the TU compile cache, which keeps [at most 10 GiB](compiler-cache-retention.md#c-and-c-units-scripts-and-incremental-links). |

Runtime, GC, and bootstrap:

| Variable | Values | Effect |
|---|---|---|
| `PCC_WITH_THREADS` | `1` | Select threaded runtime construction. The owned builder separately records `PCC_REFCOUNT_KIND` (default `atomic`). Match both when reusing an archive. |
| `PCC_RUNTIME_BUILD` | `owned`, `make` | Defaults to owned runtime construction. `make` is an explicit CPython-host reference route, rejected by native pcc1. |
| `PCC_RUNTIME_ARCHIVE` | absolute archive path | Checkout-built archives must match source, codegen, target and configuration. Installed-wheel archives use their verified wheel stamp and target/configuration checks. |
| `PCC_HOST_PYTHON` | command | Explicit host/compiler-worker configuration; inspect the executed route before making native ownership claims. |
| `PCC_BOOTSTRAP_OUT_DIR` | path | `scripts/bootstrap.py` output directory. |

`PCC_RUNTIME_CC` and `PCC_RUNTIME_HIGH` are not current runtime-owner
selectors. `PCC_WITH_LIBPYTHON` is a C preprocessor definition used by the
explicit compatibility archive target, not a general environment toggle.

Pass and diagnostic controls (`PCC_DISABLE_PASSES`, `PCC_DUMP_BAD_IR`,
`PCC_DEBUG_*`, `PCC_PROBE_*`, …) are documented in [AGENTS.md](../AGENTS.md).

### Locale troubleshooting

Ordinary `uv sync` and `uv run` commands do not require clearing `LC_ALL`.
Keep a working locale unchanged. If a command reports a locale or encoding
error, compare that command with `env -u LC_ALL ...` and check `locale` and
`locale -a` for settings supported by the host. Use the override only when it
resolves the diagnosed problem; `LANG` or other `LC_*` settings may also need
correction. Python's UTF-8 mode does not guarantee that native tools accept
the same locale settings.

## Documentation

Current work is tracked as
[GitHub issues](https://github.com/allstoalls/pcc/issues). Read
[`docs/knowledge/`](knowledge/README.md) before changing the compiler: it
holds the denied experiments, the confirmed root causes and the symptom routing
distilled from [`docs/investigations/`](investigations/INDEX.md). The
retired goal protocol is archived under
[`docs/archive/goal/`](archive/goal/); see
[`docs/goal/README.md`](goal/README.md) for what moved where.

| Topic | Path |
|---|---|
| Architecture background | [docs/system-architecture.md](system-architecture.md) |
| Python tutorial / how-to / older limitation notes (check their dates) | [docs/python-tutorial.md](python-tutorial.md), [docs/python-howto.md](python-howto.md), [docs/python-limitations.md](python-limitations.md) |
| Python semantic contract / historical NumPy work | [Project Intent](project-intent.md), [NumPy target-replay investigation](investigations/m2-numpy-package-target-replay.md) |
| Freestanding runtime / libc ownership | [docs/investigations/freestanding-runtime-final-no-c-closure.md](investigations/freestanding-runtime-final-no-c-closure.md), [Linux zero-libc tracer evidence](https://github.com/allstoalls/pcc/blob/2574f5857e89ed177b1b704409d6f05d577c15da/docs/goal/evidence/2026-08-03-linux-zero-libc-python-start.md) |
| Declarative GUI and macOS canary | https://github.com/allstoalls/pcc-gui (`docs/gui-declarative-absorption.md` there) |
| GPU route contract and Kernel IR | [docs/design/pcc-gpu-next-work.md](design/pcc-gpu-next-work.md), [docs/design/pcc-kernel-ir.md](design/pcc-kernel-ir.md) |
| Investigation reports | [docs/investigations/](investigations/) |
| Contributor / agent notes | [AGENTS.md](../AGENTS.md) |

The [design book](../books/) covers the compiler and runtime in Chinese
and English, with 20 chapters and two appendices per edition. Its chapters
on multiple collectors document earlier designs. See
[project intent](project-intent.md) for the current collector contract.

## Development

pcc supports CPython 3.15.3 only: the package metadata, `.python-version` and
the host checks all name that release. Read [AGENTS.md](../AGENTS.md),
[Project Intent](project-intent.md) and the relevant validation workflow
before changing frontend, codegen, runtime or bootstrap behavior.

Compiler changes should include a minimized regression and the original
integration scenario. Preserve unsupported and unrun boundaries in reports;
source code, current configuration and executed artifacts take precedence over
old README claims or historical receipts.
