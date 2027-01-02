# Multi-language architecture and acceptance roadmap

This is the maintained implementation plan, not a claim of implemented features.
Start with [current status](multilanguage-status.md), then inspect current source.
The project remains PCC; unrelated repositories are outside this work.

## Outcome and priority

1. Python comes first, and the source languages are a [closed list](project-intent.md#the-source-languages-are-a-closed-list) (maintainer, 2026-12-24). Among the other languages, the C++, Rust, Java and Go frontends and their required shared infrastructure are the current highest implementation priority. C++17 remains general; NumPy is one consumer, not its specification.
2. Second priority: build and import unmodified NumPy 2.4.4 with the owned PCC toolchain. Close the pure-C extension chain first on Linux; macOS arm64 remains required. User-reported Mac results are external evidence; separately authorized cloud macOS CI is a distinct source-labeled lane. Do not access or run on the user's Mac.
3. Develop Go, Java and Rust frontends in parallel toward the same conformance and real-project standard as C. Initial subsets are milestones, not completion.
4. Common infrastructure and correctness work must support these outcomes. Do not replace language implementation with unrelated cleanup or benchmark tuning.

All four language mainlines compile source through owned parsing/Sema to PCC IR. Each owns parsing, name lookup, typing and language-specific semantics under `pcc/frontends/`. All reuse public IR, the self backend and owned object/link/archive/sign machinery. External compilers are explicitly labeled development oracles, never fallback implementations.

## Convergence contracts

Sharing an IR is necessary but insufficient. Agree and test these boundaries before introducing language-specific runtimes:

- **Code generation:** frontend output has an explicit target triple, data layout, value representation and calling convention. Existing backend ownership checks apply. No external compiler or LLVM in the final pcc1 chain.
- **Interop:** use C ABI entrypoints with explicit scalar/aggregate layouts and ownership. GC references cross through rooted handles, not untracked moving addresses. First test different frontends in one owned-linked process; then add shared-object, GC and exception boundaries. A scalar link test does not qualify the latter.
- **Memory:** one owned allocator and shared GC/root machinery. Rust-owned ordinary allocations are not tracing-GC objects. Language-specific object layouts remain valid; do not impose a universal object header that breaks Itanium layout or Java/Go dispatch semantics.
- **GC metadata:** compiled frames need exact roots and aggregate pointer maps. State when roots become visible and when values are initialized/retired. Moving, concurrent and finalization behavior require actual collector-specific tests, not merely five launches.
- **Scheduling:** use shared blocking/wakeup mechanisms. Define OS/platform threads separately from logical virtual threads. Carrier-local state is not automatically virtual-thread-local. Explicitly specify errno, TLS, exception state, callbacks, pinning and suspension boundaries.
- **Exceptions:** one mechanism to walk frames and enter landings ([marks after a call](../pcc/backend/self_backend_unwind.py)), with language-specific handler and cleanup rules. The [design](design/shared-exception-unwinding.md) makes the C++ walker common and gives Java `try`. C++ exceptions, Java exceptions, Go panic/recover and Rust panic are not interchangeable semantics. Do not unwind through an unrelated carrier stack or silently turn exceptions into error-return protocols.
- **Generics:** reuse instantiation identity, memoization, work queues and cycle handling where correct. C++ overload/SFINAE, Rust traits and Go constraints retain their own rules.
- **Tests:** reuse project materialization, source/manifest integrity, compile/link/run ownership and exact-output checks. Unsupported source is a capability failure, never a semantic pass just because a reference accepts it.

A frontend needing a missing shared capability must state the required contract and tests before creating an alternative allocator, scheduler, handle table or unwinder.

## Shared standard library bindings

[Issue #411](https://github.com/allstoalls/pcc/issues/411) tracks the first common
providers. All twelve frontends can use the same PCC Python implementations.
A language owns its source names and semantics. A provider owns a native
operation. For example, Go `math.Sqrt`, Rust `f64::sqrt` and Python `math.sqrt`
can call `sqrt` with the same binary64 signature. Python checks its domain
and raises a Python exception. Go and Rust retain floating-point results.

1. Resolve an import, type, overload or method in the source language. Diagnose
   missing members there. A user function with the same name stays a user function.
2. At the boundary, adapt checked values to the [provider signature](../pcc/ir/stdlib_bindings.py).
   Share type widths, argument order, result, ownership, effects and target availability.
   The first group takes scalars and buffers borrowed until return. A write needs
   mutable storage. Neither kind of borrow may escape. New blocking calls and
   managed results require explicit roots, lifetime and error handling first.
3. Generate static declarations where the language needs them. Run
   `uv run --python 3.15.3 python scripts/gen_stdlib_bindings.py --check`
   to check Python, C and C++ against the catalog. Reuse the same declaration
   in an IR module and reject ABI conflicts. Link the target runtime archive
   when the program uses a runtime operation. Keep existing instruction
   lowering where the target already implements the operation directly.
4. Exercise each [source entry](../tests/multilanguage/test_stdlib_bindings.py)
   separately. Compare [Go and Rust](../tests/multilanguage/test_go_rust_library.py)
   with independent reference tools outside the offline build. Check host pcc0,
   native pcc1 and installed wheels separately on each release target.

### Byte and text operations

[Issue #412](https://github.com/allstoalls/pcc/issues/412) extends the bindings
to [search and comparison](../pcc/runtime/py/freestanding_mem_str.py),
[UTF-8 decoding](../pcc/runtime/py/freestanding_text_units.py) and
[word operations](../pcc/runtime/py/freestanding_bits.py). The
[source programs](../tests/multilanguage/test_shared_text.py) exercise each
language's public entry. An operation shared with Python must also preserve
Python's observable behavior. Check [keyed bisection](../tests/python/test_bisect_keys.py)
and [Unicode search through the C API](../tests/python/test_native_unicode_bounds.py)
directly against CPython 3.15.3.

* Search borrows buffers until return. Each pointer travels with its initialized
  length. For C and C++ `strstr`, the first NUL terminates each input. A NUL
  inside a length-delimited buffer is ordinary data.
* In `a😀ababa`, `aba` starts at character 2 in Python, UTF-16 unit 3 in
  Java, Scala and TypeScript, and byte 5 in Rust and Go. The UTF-16 paths
  match whole code units, including unpaired surrogates. Neither byte order
  requires transcoding when both buffers use that order.
* Leave range and failure semantics with each caller. Python distinguishes
  an empty search at the end from one starting beyond it. Go counts gaps
  around UTF-8 runes for an empty pattern. Rust represents absence as `None`.

### Buffers, slices and containers

[Issue #413](https://github.com/allstoalls/pcc/issues/413) exercises
[twelve programs](../tests/multilanguage/test_shared_buffers.py). Keep these
three contracts separate when adding an operation.

* Pass a writable span and a borrowed source to the
  [PCC Python buffer operations](../pcc/runtime/py/freestanding_mem_str.py).
  A move copies the shorter initialized length and handles overlap in either
  direction. Callers that promise an exact count check both ranges first.
  Reverse whole elements, swap bytes within components and keep byte strides
  signed. A strided assignment with possible aliases gathers a snapshot
  before writing. Only the caller owns storage or changes the length.
* A string result retains its source lifetime or copies into a new owner.
  Check Go byte windows, Rust UTF-8 boundaries, Java and Scala UTF-16 units
  and Prolog character positions independently. A bounds error must not leave
  a partially written destination. Python additionally checks outstanding
  exports before mutating a BytesIO stream, even for a zero-byte write.
* [Managed array slots](../pcc/ir/functional/runtime.py) retain the incoming
  reference before releasing the old one. Copy backwards when a later
  destination would overwrite unread slots. Preserve TypeScript holes and
  Haskell thunks. Java reference arrays keep their per-store type checks.
  Use the allocation observer to test identity and release, then repeat the
  source program through the CLI with the target archive.

### Growth, concatenation, splitting and replacement

[Issue #414](https://github.com/allstoalls/pcc/issues/414) connects
[twelve more programs](../tests/multilanguage/test_buffer_growth.py) to the
shared operations. Use the following boundaries when extending a binding.

* Check the required length against the caller's limit before doubling.
  Each frontend still chooses the unit, initial capacity and failure mode.
  Copy only initialized elements. A counted array must release displaced
  references, including on the shorter side of a sparse splice.
* Measure replacement and join results before allocating. Write into a fresh
  destination and publish only a complete result. Match bytes in Python
  binary data, pairs of bytes in UTF-16 and rune boundaries for an empty
  pattern in UTF-8. [Text storage](../pcc/runtime/py/py_text_buffer.py)
  separates borrowed calls from operations that can allocate or free.
* A Python view and its descendants share one export. Keep the stream alive,
  release the resize guard before the last stream reference and allow a
  saved exporter to request a fresh view after a resize.
* Go byte cuts preserve the receiver's capacity and backing storage.
  Local string results use PCC managed handles, one per single-evaluation
  site until return. Join accepts a borrowed list from a slice literal.
  Rust split pairs borrow the receiver. Inferred local String values move
  between bindings and release storage on site reuse or function exit.
  Extend these lifetime proofs before allowing arbitrary escapes.

| Source language | Shared surface | Next boundary |
| --- | --- | --- |
| Python | Math, Unicode and byte search, strided views, array slices, reverse and byteswap, BytesIO lifetimes, binary growth and replacement | Qualify across the buffer protocol and native C API |
| C | Math, `memmove`, `memccpy`, `memset`, `strstr`, `strncat` | Check additional C declarations against runtime exports |
| C++ | Math, `std::strstr`, character moves and fills, basic_string growth | Preserve constant evaluation and custom traits in string view search |
| Go | Math, bits, CRC32, text and byte cuts, UTF-8, byte copy and clear, local join, repeat, clone and replacement | Repeated allocation sites and escaping results, then interfaces and formatting |
| Rust | Integer methods, math, borrowed str search, checked slices and split pairs, local String growth, repeat and replacement | Owning returns, captures and borrowing from String |
| Java | Math, bit operations, UTF-16 search and replacement, `getChars`, builder growth, edits and reversal, primitive arraycopy | BigInteger magnitudes |
| Scala | Java math, search, substrings, concatenation and replacement through the object model | Keep overload resolution and trait dispatch in Scala |
| TypeScript | Math, UTF-16 search, split, join, repeat and replacement, typed array reversal, sparse copies, shifts, fills and splice | Shared conversions with JS coercion and buffer lifetimes |
| Scheme | Flonum functions, string order and append, string and vector copy and fill | Exact integer magnitudes and numeric promotion |
| OCaml | Floating-point externals, string comparison, Bytes and Array blits and fills, Buffer growth, character splitting | File handles with OCaml exceptions |
| Prolog | Arithmetic, atom order and interning, UTF-8 atom length, subranges and concatenation | Preserve errors and backtracking across library calls |
| Haskell | Floating primitives, bit counts, byte windows, ByteArray concatenation and boxed array copies | Integer magnitudes with lazy evaluation and sharing |

Go and Rust standard library **implementations belong in PCC Python**. Keep
language declarations and compiler-only operations in the frontend. Do not
embed source strings as a new library provider. The distribution includes
neither upstream library sources nor objects precompiled from them. Missing
support is a diagnostic. Test installation with no upstream toolchains,
source overrides or network, and check both sdist and wheel for `.go` and
`.rs` files. User-supplied application dependencies have a separate resolver.

## Language tracks and exit criteria

### C++17

Complete domains rather than rewriting source tokens: namespaces/name lookup; nominal classes and access; constructors/destructors and lifetimes; references/value categories; operators and overload resolution; class/function templates, partial specialization, SFINAE and packs; lambdas; RTTI and exceptions.

Preserve Itanium object layout, mangling, virtual dispatch and RTTI. Exceptions work between functions that pcc compiled. Interoperation with exceptions of other C++ compilers needs `.eh_frame`, compact unwind and RTTI. External unwind libraries can be interoperability references, not final dependencies.

The standard library is PCC-owned: template headers shipped by PCC, non-template runtime operations implemented in pcc-Python over shared intrinsics. Do not substitute system or self-built libc++/libstdc++ as the final owned implementation. Their tests may be licensed acceptance inputs.

Order: type_traits/utility/limits/new; string/vector/array/smart pointers/algorithms; associative containers/functional; iostream; threads/atomics/chrono; locale/regex/filesystem. `format` is C++20 work, excluded from C++17 completion.

Conformance: GCC g++ execution tests, LLVM C++ SingleSource, standard-library tests and YARPGen differential programs. Projects, unmodified with own tests: TinyXML2/pugixml/Ninja; Snappy/LevelDB/yaml-cpp/googletest; fmt/nlohmann-json/Eigen; DuckDB. Compile-only compiler diagnostics are a separate layer, not executable project qualification.

### Go

Owned frontend and package graph; preserve Go constants, evaluation order, interfaces, maps, channel/select, defer/panic/recover and goroutine semantics. Use shared scheduling/GC mechanisms with Go-specific runtime contracts. Resolve standard packages from typed declarations over PCC Python. Keep explicit original-source plans for compatibility tests.

Accept against official go/test, standard-package tests and a pinned project ladder. An integer package-main program does not establish strings/fmt, a standard library or goroutines. Do not replace panic with abort to make an upstream test compile.

The public Go command resolves its supported standard packages without reading
`GOROOT`. It still checks the main module's declared dependencies and their
checksums. `pcc/frontends/go/program/` is a separate, source-checkout comparison
on arm64 Darwin. It requires `builds.LIBRARY_VERSION` and its Go adapters under
`program/library`. The adapters stay out of release archives. Preserve the
original programs and package tests while migrating capabilities to the CLI.
Do not infer that an installed compiler has the coverage of this comparison.

Go has no collector of its own. Its objects live in pcc's shared slabs and its cycles go through the one cycle collector ([Deferred counts](design/deferred-counts.md)); `library/runtime/pcc_heap.go` is the adapter that makes descriptors from Go's types, names the stacks and runs finalizers, cleanups and weak pointers. The typed subset behind `pcc FILE.go` uses [Shared managed storage for Go and Java](design/go-shared-managed-storage.md). An earlier incremental backend of pcc had tricolor marking, write barriers and an allocation-debt pacer ([investigation](investigations/gc-backend1-incremental-tricolor-pacer.md)), and a survey maps Go's collector onto pcc's hooks ([survey](research/gc-survey/03-go-greentea.md)); commit `0dba50e0f9` removed that backend with the other alternatives, and the collector left counts references and collects cycles by generation.

- A pointer stays a plain address, also into the middle of an object. Stores to memory count, those to a goroutine's frame do not; an object without a count is freed when no stack has a word that points into it. `PCC_GO_CHECK=n` compares all counts with the pointers in memory at each nth allocation.
- Open: several threads that run Go at once, for which counts would have to be atomic; cycles through an object with a weak pointer or a cleanup, which are kept; collection in bounded steps, since every settling stops the program.
- Undecided: whether goroutines become virtual threads of the shared scheduler or keep a scheduler of Go's own files.

Both libraries advance package by package, ordered by real callers and their
dependencies. Keep Go on the shared heap, and Rust on the ordinary allocator
with ownership and Drop. The next targets include the following groups.

- Go: builtin, unsafe, runtime, internal/abi; math/bits, math, errors, unicode/utf8; strings, bytes, strconv, sort, slices; io, os, reflect, fmt; sync, sync/atomic, time, context; encoding/json, bufio, regexp, log; net, net/url, net/http; crypto, crypto/tls, crypto/x509.
- Rust: lang items, intrinsics and prelude; `core` with Option, Result, the operator and ownership traits, then iterators, slices, str, mem, ptr, fmt; `alloc` with Box, Vec, String, Rc, Arc; collections; `std` with output, io, fs, path, env, then thread, sync, net, process, time; proc_macro and build scripts.

First milestones: a smallest program of each language without the original sources; then Go's slices, strings, objects and reference cycles in such packages, and Rust's Box, Vec and String on pcc's allocator.

### Java

Compile Java **source** through an owned parser, name/type analysis and direct lowering to public PCC IR. Libraries are built from verified sources; inspect source archives and licenses rather than assuming every artifact has a usable sources JAR. Do not introduce JVM bytecode, javac or another compiler's IR as a required production stage.

The existing class-file/JAR reader and static-bytecode AOT work is frozen historical compatibility, excluded from source-language acceptance and not the implementation mainline. Do not extend that track. Reuse its verified integer wrap, shift and narrowing semantics in source-independent IR emission helpers; do not force Java source through a JVM operand-stack representation.

Implement source classes, objects, strings and arrays, then the runtime contracts they require: class initialization, monitors, platform/virtual thread distinctions, configured reflection and native interfaces. Runtime-bound Object/Class/Thread/String internals and native operations are owned pcc-Python implementations over the shared allocator/GC/scheduler. Other class-library functionality must come from suitable original sources or independent implementations. OpenJDK behavior/specifications may be studied, but GPL implementation code is not translated into PCC.

Accept with source-level conformance inputs, relevant licensed tests and unmodified real applications with their own tests. Bytecode-reader tests or one method selected from a library do not qualify Java source compilation or that library. No source availability gap may silently select an external-bytecode fallback.

### Scala and Apache Spark

Use `pcc Main.scala --depends-on Library.scala -o program` for a static entry
with source dependencies. Repeat `--depends-on` for individual Scala files.
The primary file supplies the entry object. All units undergo type and access
checks. The [exit-code case](../tests/scala/test_spark_exit.py) uses Spark's
original Scala file. Managed startup and a local Spark job are separate targets.

The user chose Apache Spark on 2026-12-24 as the Java target, with NumPy's
rule: pcc alone builds it from source and passes its own tests. Spark 4.3.0
has 860 production files in Java and 3,307 in Scala 2.13, so it needs a Scala
frontend. This covers the Scala 2.13 that Spark and its dependencies use. It
covers neither Scala 3 nor the whole of Scala 2.13.

Scala shares the object model, class library, collector and exceptions of the
Java frontend. Scala and Java files of one module refer to each other, so both
frontends must resolve names in one project. Neither goes through class files.

1. Compile the Java module `common/sketch` whole and run it against a reference
   JDK. The [frontier test](../tests/java/test_source_spark_project.py) names the
   first blocker of each file.
2. Compile the other Java modules: `common/utils-java`, `common/variant`,
   `common/kvstore`, `common/unsafe`, `common/network-common` and `launcher`.
   They need exceptions, threads, NIO and memory access through `Unsafe`.
3. Parse Scala 2.13: `Partition.scala` first, then every Spark file.
4. Check and lower Scala: classes, traits and their linearization, objects,
   case classes, pattern matching, closures, by-name arguments, implicits,
   higher-kinded types and type inference. Compile the Scala 2.13.18 standard
   library from its own source.
5. Compile Spark's dependencies from source, including Netty and Hadoop.
6. Compile the Java code that Spark SQL generates inside the running program,
   and give `ClosureCleaner` the closure information it reads from bytecode.
7. Run a local Spark job, then Spark's own JUnit and ScalaTest suites, with
   pcc0 and with pcc1.

### Languages over the functional layer

TypeScript, Scheme, OCaml, Prolog and Haskell compile through one
[shared layer](design/functional-layer.md) for closures, data, tail calls, raised
values, continuations and delayed values. Each language is here for what it
demands of the shared compiler and runtime, so its next step builds one more such
ability. Python comes first in the [work order](status.md#work-order).

These steps serve all five:

1. Run the layer on the managed runtime on Linux x86-64. On macOS its programs do,
   and the collector frees the cycles that they drop.
2. Measure Stage1, Stage2 and ordinary Python costs with and without the five
   [source routes](../pcc/driver/cli_functional_program.py). Test the same
   programs through host pcc0 and the newly compiled pcc1.
3. Write a new object over one of the same size that ends just before it. Then
   measure on real Python programs whether pcc's Python gains from this and from
   keeping dead objects by size.
4. Large integers from [one kernel](design/shared-integers.md) for the layer and
   Python. Scheme, Prolog, Haskell and `bigint` need them.

| Language | Abilities it demands | Next step |
| --- | --- | --- |
| Scheme | Multiple values, first-class continuations, hygienic macros and code generation at run time | `syntax-case` with Scheme code that runs during expansion. Most of Chez Scheme is written with it. |
| OCaml | Modules and functors, algebraic data types, effect handlers | GADTs, optional arguments and `stdlib/*.ml` from its own source instead of pcc's version. |
| Prolog | Unification, backtracking, cut, attributed variables | Streams and `read_term`, then `src/lib` from its own source. Scryer's engine needs the Rust frontend. |
| Haskell | Delayed values, type classes, higher-rank types and GHC's extensions | Arrays of values (`Array#`, `SmallArray#`) and threads with `STM`, for `primitive`, `stm` and GHC itself. Vector types in PCC's C compiler, for the C code of `text`. |
| TypeScript | Closures over mutable variables, objects that change their shape, `async` and generators with JavaScript values | Async generators and `await` at the top of a module, then the runtime files of pcc-node. |

`scripts/source_frontier.py LANGUAGE` parses a whole target and compares the first
blocker of each file with the record in `tests/LANGUAGE/`.

A later user of required tail calls is
[Python](design/functional-layer.md#a-later-user-python).

### Rust

Preserve Rust lexical rules, scopes, typing, moves, references, traits, macro_rules, monomorphization and a suitable typed intermediate form. Without borrow checking, an experimental gate cannot claim to be a safe primary Rust compiler; require independently rustc-checked input and disclose missing proof.

Use PCC Python providers for core operations, allocation and system services.
The Rust frontend retains trait resolution, generic instantiation, borrowing,
moves and Drop. Replace the finite embedded core method bodies with typed
declarations and checked lowering as their replacements pass. Qualify core,
alloc, std, procedural macros and build scripts independently.

The separate `pcc/frontends/rust/program/` original-source comparison targets `arm64-apple-darwin`. It reads core, alloc and std from the sources of `target.LIBRARY_VERSION`, compiles macro crates and build scripts for the host, and makes programs and extension modules of Python with pcc's back end and linker (`builds.Session`). It has no borrow checker, does not certify its input and is no part of the CLI; the frontend behind `pcc FILE.rs` keeps its admission rules. Open: other targets, async functions, 128-bit atomics, the borrow checker. Ledger rows `rust.program.*` name the tests.

Rust-owned Box/Vec/Rc memory uses ordinary allocation and language Drop rules. GC interop needs rooted handles, scoped borrows, pinning for exposed raw pointers, write barriers, native/managed thread transitions and explicit finalizer/Drop behavior. Document cross-runtime cycles; test the collector and multithreading.

Use rustc run-pass/UI subsets and unmodified crate projects. Keep arithmetic profile and panic strategy explicit. Research such as Flow Typing can suggest analysis invariants and counterexamples; it is not a replacement for Rust semantics or borrow checking.

## Command-line entry: plan (the user, 2026-11-30: "Plan CLI support first")

Goal: `pcc FILE -o OUT` (and `python -m pcc`, `pcc1`, with one command
semantics) compiles one C++, Go, Rust or Java source file that has its
language's program entry and prints, and OUT runs. The README gets a
"Compile <language>" example only after that language's CLI test passes on
the named platform.

Where things stand (local Mac, host pcc0, 2026-11-30, `ad2c61db7`):
- C++: the CLI already dispatches `.cc/.cpp/.cxx/.c++`; a `main` that calls a declared
  `extern "C" int puts(const char *)` compiles, links and prints. `<cstdio>`
  works on Linux and arm64 Darwin. On Windows it stops at the owned
  preprocessor's `#error owned C++ va_list currently requires a Linux or
  arm64 Darwin ABI`.
- Rust, Java and Go: the CLI does not know `.rs`, `.java` or `.go`; such a
  file is parsed as C and fails with a C syntax error. The frontends are
  library entries only (`compile_rust`, `compile_go_packages`,
  `compile_source`); native tests compile a scalar function and call it
  from an assembled observer `main` that writes its 8-byte result.
- Output: Go's checker admits the `print`/`println` builtins; Rust's
  `println!` expands (`pcc/frontends/rust/print_macros.py`) to std's
  `_print` with no owned I/O behind it; Java has no `System.out` and its
  `compile_source` export is a static method, not `main(String[])` startup.

Milestones, in order; each is one unit with focused tests, an executed
program and a labeled reference comparison, host pcc0 and native pcc1
recorded separately, and a ledger entry:
1. Dispatch. Host and native CLIs recognize `.rs`, `.java` and `.go` and
   route them to their frontend; until a language's entry exists, the CLI
   fails with an explicit diagnostic that names the language and its
   missing entry (never a C parse error). One test per extension, run
   through `pcc`, `python -m pcc` and `pcc1`.
   Done for the boundary (Claude, 2026-11-30, local Mac, host pcc0):
   `pcc/driver/cli_language_entry.py`, called by `cli_core` before the
   Python and C routes, so `pcc`, `python -m pcc` and `pcc1` share it;
   `tests/python/test_cli_language_entry.py` runs the host CLI and
   `python -m pcc`; its pcc1 lane needs `PCC1` (unrun until a Stage1 of this
   source). Ledger rows `rust.cli.program-entry`, `go.cli.program-entry`
   and `java.cli.program-entry` are `missing`.
2. C++ `<cstdio>` on arm64 Darwin and Linux aarch64: the owned C++
   `va_list` for those ABIs (AAPCS64; Darwin's char-pointer va_list), so a
   `printf` hello world compiles on the Mac; then the README's
   "Compile C++" example.
   arm64 Darwin done (Claude, 2026-11-30, local Mac, host pcc0): Apple's
   va_list is the platform's `char *` cursor (`__pcc_va_list.h`), checked
   by `pcc/frontends/cpp/varargs.py` and lowered by the existing C va owner;
   `tests/cpp/test_cpp_darwin_varargs.py` runs the 14 `<cstdarg>` originals
   and a `<cstdio>` printf program through the CLI, each printing its
   expected output. A clang++ reference is unrun on this Mac (its SDK has
   no libc++ headers); pcc1 lowering waits for the next Stage1.
   arm64 Linux uses AAPCS64's record va_list, checked by
   `tests/cpp/test_cpp_linux_arm64_varargs.py`.
3. Go `package main`: process startup that runs package initialization and
   calls `main.main`, exit status 0, and the `print`/`println` builtins
   lowered to an owned write to stderr (Go's builtin destination) for
   integers, bools and strings; `fmt.Println` follows the pinned `fmt`
   closure (interfaces, slices, `defer`), not this milestone.
   Done on the host (Claude, 2026-11-30, local Mac, host pcc0): `pcc
   FILE.go -o OUT` compiles package main through
   `pcc/driver/cli_go_program.py` and links it with pcc's own linker
   (arm64 Darwin Mach-O; x86_64 Linux static ELF). On Apple arm64,
   print/println and terminal panics use libSystem (`write`,
   `pthread_sigmask`, `sigpending`, `sigwait`, `_exit`) with the Linux
   helper's SIGPIPE contract, since macOS has no stable system-call ABI;
   dynamic signed-shift panics stay Linux-only. Six programs match go1.23.6
   (exit status, stdout, stderr; the first line of a panic). Native pcc1
   does not contain the Go frontend yet and reports it; bringing a frontend
   into pcc1 is its own unit (today's pcc1 also stubs the C++ parser:
   `no-libpython function unavailable: pcc.frontends.cpp.parser.parse`).
4. Rust `fn main()`: a crate-root entry wrapper and exit status, and an
   owned `_print` provider for the expanded format plan of integer, bool
   and `&str` Display captures (stdout, then `eprintln!` to stderr), under
   the existing owned admission (no rustc).
   Done on the host (Claude, 2026-11-30, local Mac, host pcc0): `pcc
   FILE.rs -o OUT` compiles a crate root with `fn main()` through
   `pcc/driver/cli_rust_program.py`; println!/eprintln! lower through
   `pcc/frontends/rust/std_output.py` (integers up to 64 bits, bool, &str;
   libSystem on Apple arm64, raw system calls on Linux; a failed write exits
   101 without std's panic text). Six programs match rustc 1.92.0 (exit
   status, stdout, stderr). Not yet: other Display types, format
   specifications, panics with std's message, `u64::MAX`-style associated
   constants, and native pcc1 (the Rust frontend is not in its closure).
5. Java `public static void main(String[] args)`: startup with an empty
   managed `String[]`, class initialization in JLS 12.4 order, and an owned
   minimal `System.out.println` for `int`, `long`, `boolean` and `String`
   on the shared managed runtime.
   Done on the host (Claude, 2026-11-30, local Mac, host pcc0; the user
   chose the compiler-owned entry over compiling OpenJDK's System and
   PrintStream first, by answering "continue"): `pcc FILE.java -o OUT`
   through `pcc/driver/cli_java_program.py`. The parser admits main's
   `String[] args` (also `String args[]`, `String...`) as an unmodeled
   startup array that main may not use; `System.out.print/println` on the
   implicit java.lang.System (never a source class, import, field or local
   named System) prints int, long, short, byte, boolean and String literals
   through `pcc/frontends/platform_output.py` (shared with Rust); the
   startup ignores SIGPIPE as the JVM does. Four programs match Temurin
   21.0.13.1+2. Not yet: String values, char and floating output, using
   args, other PrintStream members, and native pcc1.
6. README: one "Compile <language>" section per language that passed its
   CLI test, naming the platforms it ran on.
   Done (Claude, 2026-11-30): README "Compile C++, Go, Rust and Java", each
   example run exactly as written on macOS arm64 and printing 42; the
   README names that platform and pcc1's missing frontends.

pcc1 carries all four (the user, 2026-11-30: "pcc1 也要支持 4 语言"): each
language's frontend enters pcc1's static closure through `cli_core` when its
entry lands, like the C and C++ frontends today (C++ is 73 Stage1 modules).
That grows Stage1: Rust, Go and Java are about 34k source lines, at about 65
IR lines per source line about 2.2M IR lines, about 6% of today's 35.5M
(an estimate, not a measurement), growing with each frontend. Step 1 alone
adds one module of about 5k IR lines.

## Immediate source dependencies

The current published/candidate boundary and exact tests live in the fixed
[status page](multilanguage-status.md), not in dated plans. Continue actual
frontend code independently of legacy cleanup; only heavy gates and shared
runtime/backend publication are serialized.

- C++: pointer/implicit-this members are published; dot-receiver calls and
  construction/destruction remain open. Close the original TinyXML2 header/class
  frontier and continue generic lookup, lifetime and template semantics.
  External G++ running TinyXML2 is not a PCC project pass.
- Rust: bounded inherent impl methods now join the published move correction
  and generic functions. Prioritize references, arrays, for loops and broader
  generics, extending impl coverage without implying complete methods or traits.
  Do not claim a complete borrow checker from these bounded checks.
- Java: class/initializer semantic models and raw static-source comparisons are
  published; actual allocated-object/member execution remains open. Keep model,
  typecheck and native-instance evidence distinct.
- Go: value methods, expression switch and fixed-array range are published;
  continue remaining source control flow, method/type and managed-value forms. The unchanged original math/bits closure
  still needs error/panic/linkname support. Its table component
  alone is not the complete package or upstream tests.
- Common raw storage: the first experimental batch is published, but production
  integration requires the user's Mac arm64 validation
  and multithreading. That validation is not established here. Next local work
  is managed-allocation/GC design for Go slices/strings and Java objects/arrays;
  these managed capabilities are not implemented. Production archive integration,
  EH and concurrency remain open. Further shared runtime/backend batches,
  including CFI/C-API, still wait for the user's Mac QPS assessment.

## NumPy chain

First execute a small real C extension using native pcc1: executable C-API exports; extension symbols bound to the host; public loading through the owned mapper; package build/link wiring; load, call and release. The process must have one runtime/heap/GC, without cc or host Python in the target chain.

Then close Python subclassing of C extension types, generation scripts run by PCC, PCC execution of the supplied Meson, Cython and a per-option compiler support inventory. Start with bundled lapack_lite/allow-noblas, no external BLAS/Accelerate. Mixed experiments compiling C++ with an external oracle may expose runtime gaps but never count as owned builds.

Final gate: build extensions and package from unmodified NumPy 2.4.4; native import and core tests agree with CPython plus official NumPy without crashes/leaks. Missing capabilities fail explicitly; no package-name special cases.

## Shared optimization track

First audit existing escape/scalar-replacement, ownership/RC and thread-escape analyses. Independently implement generic improvements with semantics preserved. Unknown calls and dynamic loading are conservative; AOT does not automatically imply complete program knowledge.

Identity, weak references, finalizers, resurrection, GC introspection, exceptions and suspension enter the effect/escape model. Prove RC removal and storage reuse across all relevant exits. Logical-thread-private is not carrier-private. Sampling percentages do not establish call counts or predicted end-to-end speedups.

Later directions: local allocation buffers/generations, request arenas, checked owned/borrowed annotations in pcc-Python and Rust hot libraries. Do not turn these into package-specific shortcuts or assume a single collector's behavior applies to all five.

## Source and license discipline

Pin upstream repository, commit, path, file hash and actual license/notice for every adapted input. GraalVM is an architectural reference, not a blanket source license. Graal compiler/SubstrateVM/Espresso implementations are not ported into PCC; use papers/specifications for independent implementations. Audit GraalPy per file: UPL Java files and CPython-derived C files can differ. Retain notices for permitted adaptations. Do not copy Truffle AST-specialization/JIT structure into an AOT compiler merely because it exists upstream.

## Specification inventory and feature acceptance

The published feature/conformance checker and four language maps are the first
partial inventory, not full-spec coverage or a complete official test suite.
Every new feature needs specification-chapter-linked unit tests, at least one
actually run program and an actual same-original-source reference comparison,
then a ledger update. Use only supported, explicitly_unimplemented or missing;
map each unimplemented diagnostic code to a feature. Missing tools stay visibly
unrun, and host pcc0/native pcc1 evidence stays separate. Verified baseline
exports are local only; their files are not published.

Future fast-subset versus nightly CI selection is a separate implementation
step, not a workflow change made here. Until that fast CI exists, the current
whole-affected-language local pre-push gate remains in force.

## Validation and release discipline

- Root publisher alone updates master; integrate fresh complete remote tree and exact path preimages/modes. Never overwrite peers, force-push, rewrite history or create empty progress commits.
- Save independently reviewable real code/test batches promptly with a subject, blank line and accurate body. Before every future push, finish the complete affected-language tests on the final candidate, with ordinary, integration and reference results separate. Focused checks alone are insufficient; known failures, unavailable prerequisites and unfinished work stay visible. Retain `[skip ci]`; do not change CI/workflows or perform old C/legacy-CI cleanup in this task.
- Shared runtime/backend/codegen batches are serialized: after the root publisher publishes the selected validated batch, wait for the user's relayed Mac QPS assessment before stacking another shared batch. Independent frontend work, including frontend-specific IR lowering, and tests continue. Preserve candidates; do not revert correct behavior for a score.
- Preserve the original 90-second/1-GiB language-gate limits, default six-worker pytest execution and thread requirements. Only complete bounded whole-language enumeration may use `-x --maxfail=0` to retain all failure outcomes; other pytest invocations remain fail-fast with `-x`. Use actual shared performance locks; no fake lock-held claims or retries that conceal resource failures.
- Include focused tests for every changed contract and finish whole affected-language validation before push. The latest work split leaves legacy CI/bootstrap/whole-project cleanup to the maintainer; do not let it displace frontend implementation. Preserve earlier full-group results and failures honestly. Shared runtime/backend/linker/GC changes are handed to the maintainer for platform validation. Separate host checks, AST/IR, cross objects, native execution and full bootstrap.
- Missing prerequisites are not selected under the existing collection policy, not pytest.skip or simulated success. Genuine unsupported semantics remain visible failures. Existing failures need fixes or explicit issue tracking.
- macOS arm64 is required, as are Linux x86-64/arm64 results. Access to and execution on the user's Mac are forbidden. Existing user-reported Mac results are external; separately authorized cloud macOS arm64 CI remains a distinct source-labeled lane, currently unrun here. This does not revoke its existing authorization or permit workflow changes, which remain maintainer-owned. Cloud Linux or Darwin cross-object results cannot substitute for Mac execution or qualify a later source snapshot.
- Keep raw logs, receipts, recovery materials and credentials outside Git. These pages contain source-oriented status and reproducible commands, not machine-specific recovery inventories.
