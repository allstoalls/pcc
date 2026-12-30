# Compiler contracts

Maintainer requirements, not a report of current implementation coverage.
Use current source and matching execution receipts to determine what works.
The root [AGENTS.md](../AGENTS.md) is the startup guide; consult the relevant
section here when changing an execution, language, runtime or public boundary.

## Dependency ownership contract (maintainer directive, 2026-09-07)

**Host pcc depends only on CPython and the Python standard library. Native
pcc1 requires no external toolchain or language-runtime dependencies.** This
contract applies to the entire supported workflow, including C processing,
runtime construction, optimization, object emission, linking, cache checks,
bootstrap and installed use. It overrides historical implementation notes
below that describe external execution owners.

- Remove LLVM, libLLVM, llvmlite, cc/clang/gcc and equivalent dependencies
  from the product paths. Host pcc must also remove third-party Python
  dependencies such as pycparser, PLY and cffi; internal pcc implementations
  may use CPython and its standard library only.
- pcc1 must not invoke host Python/CPython, load libpython, or require
  externally installed compiler, preprocessor, assembler, linker, archiver
  or signing tools. These operations must use pcc-owned native code, compiled
  into pcc1 or supplied as part of the pcc toolchain. Moving an external
  dependency into a subprocess, build script, cache helper, bundled LLVM
  library or compatibility wrapper does not remove the dependency.
- C is part of this contract: preprocessing, parsing, semantic analysis,
  optimization, code generation, assembly and linking must be owned by pcc.
  C inputs, runtime builds and extension builds are not exceptions. Do not
  route C processing to host cc or LLVM, or label that route self-hosted.
- Reuse and complete pcc's existing implementations. A Python-authored
  algorithm that still uses LLVM to parse, verify, optimize or emit its IR
  has not completed this migration. Host execution of pcc's own code satisfies
  the host-pcc contract only when it uses the standard library; the same host
  subprocess remains an unfinished dependency in pcc1.
- Existing external routes are migration defects to track and eliminate,
  not evidence that those dependencies are necessary. Fail explicitly at an
  unimplemented boundary; never silently restore an external owner to make a
  test pass or improve a benchmark. Preserve Python/C semantics and all GC
  contracts while completing the native path.
- LLVM/cc measurements may be retained as explicitly labeled external
  reference experiments. They cannot be required by the shipped compiler or
  counted as proof of pcc1-owned optimization. Prove the owned route with
  dependency-denial checks and execution of its emitted programs; checking
  only dynamic library links or a successful compiler exit is insufficient.

The target OS's kernel/platform ABI is the execution boundary, not a license
to rely on an external compiler or language runtime. This is the required
end state, not a claim that every current implementation already meets it.

On Darwin, linking libSystem gives access to named OS interfaces. It does
not authorize its C library as an alternative implementation. The Mach-O
linker must refuse imports outside the [Darwin ABI list](../pcc/backend/darwin_platform_abi.py)
unless the symbol has an explicit provider such as the main program or a
requested framework. Classify calls by what they do on that target. A Linux
implementation of `read` does not make `read` a C library fallback on Darwin.

Darwin supplies the host, protocol and service databases, resolver error
messages and network interface names. The [socket adapter](../pcc/stdlib/_socket_darwin.py)
uses those named OS services. PCC [parses and formats numeric addresses](../pcc/stdlib/_socket_inet.py)
itself, including Darwin's padded decimal components and legacy IPv4 numbers.

PCC Python extensions must bind their C services to the loading program's
runtime. Check each symbol's provider and the executable's exports as well as
loaded libraries. Audit runtime symbol lookups in source separately. Foreign
objects that cross the API keep their ownership, including a foreign `FILE *`.

Darwin extensions access `errno` through the loading program's
`pcc_errno_location`. The runtime reads the thread slot that Darwin writes
on a failed system call. PCC supplies the register save and restore for
`_setjmp` and `_longjmp`. A saved context belongs to the matching PCC
implementation. The freestanding C library supplies the C locale. Python's
`_locale` also reads installed Darwin locale files and interprets their
collation tables in PCC. Neither path may import locale routines from
libSystem. Check both [extension bindings](../tests/test_pcc_extension_link.py)
and [locale results](../tests/python/test_native_locale.py).

## CPython library contract (maintainer directive, 2026-09-08)

Priority: native pcc1 self-hosting and the collector migration remain P0. CPython
embedding, public tooling and ecosystem packages are P1 and must not displace
or block that spine, change native execution ownership, or weaken GC contracts.

`pcc` is also an executable capability library embedded in CPython. After
`import pcc`, its public APIs must provide real compiler, native execution,
artifact-inspection, binding-generation and accelerator capabilities. `pcc1`
is the standalone entrypoint, not a prerequisite for calling every public
library API. Upper-level packages that depend on pcc must be able to consume
these working APIs from CPython as well.

Operations requiring native code must compile/load/call the owned native
implementation through a specified boundary. Import success, declaration
stubs, metadata-only results and CPU test oracles are not proof that the public
capability executes. Explicit Metal requests require real device execution or
an explicit unavailable-capability error. Keep shared semantics and validate
both CPython-callable and native-pcc1 entrypoints; neither proves the other.
This is a required product contract, not a claim that the current implementation
has completed every surface. The dependency ownership contract above still
applies; do not implement the native entrypoint by delegating to CPython.

## Garbage collection and extension ownership

The [2026-11-24 decision](../AGENTS.md#project-intent) supersedes the
2026-11-19 collector selection and retirement plan. PCC uses [one
collector](developer-reference.md#garbage-collection) with reference counting and
generational cycle collection. Do not restore the selector or read
`PCC_GC_BACKEND`.

- Check finalization, weakref callbacks and resurrection on both the last
  reference release and the collection of unreachable cycles.
- Explicit `gc.collect()` is a synchronization point. Before it returns, all
  unreachable objects' finalizers and weakref callbacks due to the collection
  must have completed, including callbacks deferred until the world resumes.
  Do not treat a reachable or resurrected object as dead to satisfy this rule.
- The `gc.collect()` return count need not equal CPython's integer. Lifecycle
  regressions assert that the target object was collected and the expected
  callbacks ran, not a particular incidental number of other objects.
- CPython C-API objects keep counted compatibility ownership via the existing
  `CpyHandle` boundary, including the NumPy extension chain. The observable
  `Py_INCREF` / `Py_DECREF` ownership contract needs dedicated C-API tests
  in each migration layer alongside ordinary heap ownership tests.

Validate against unchanged upstream projects and relevant CPython lifecycle
tests, including the NumPy extension chain. Follow the [collector measurement
rules](status.md#collector-measurement-rules) for throughput, pause and
peak memory comparisons. Keep local macOS and CI evidence separate.

## Public CLI parity contract (maintainer directive, 2026-09-08)

`pcc`, `python -m pcc`, and `pcc1` must expose the same declared user-facing
command semantics. The first two run the compiler driver under CPython; pcc1
runs the native compiler. That implementation distinction must not change
defaults, input interpretation, supported options, diagnostics or exit status.

- The production default is the owned self backend.
- On all three compiler commands, `-V` and `--version` identify pcc and its
  distribution version. `-VV` adds the Python compatibility target. Only an
  explicit native `python` or `python3` launcher uses Python's version format.
- C files and projects enter the full pcc-owned C compilation pipeline;
  native C frontend gaps are unfinished capabilities, not permission to
  delegate to host Python, cc or LLVM.
- Python scripts and ordinary `-m` modules compile and execute native code.
  Host `runpy` execution is not an equivalent implementation of that command.
- Tool commands use the corresponding owned native tool execution path and
  share argument, output and error contracts across the entrypoints.
- Environment selection, install paths, cache behavior, program arguments and
  `-o` behavior must agree. Internal bootstrap worker modes may remain private.

Current differences in cli_core/cli_bootstrap and the legacy adapter are
migration gaps, even where historical code calls them intentional divergences.
This paragraph specifies the target, not current completion. The maintainer
promoted entry convergence to P0 for immediate work on 2026-09-08. It runs
alongside native pcc1 self-host and collector migration, without editing another
session's performance optimization. Do not replace
the bootstrap entry or alter defaults without the relevant execution/parity
and source-frozen bootstrap gates. Reuse capability-parity issue #171 for the
underlying native C owner rather than duplicating its implementation scope.

## Project Intent

The complete project direction, six pillars, seven obligations, value model,
industrial/research relationship, accelerator scope and runtime layering live
in [Project Intent](project-intent.md). This file keeps the detailed dependency,
CPython-library and CLI contracts; it does not replace the project intent.
