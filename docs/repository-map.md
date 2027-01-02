# Repository map

Where each part of the tree lives and what reads it. `tests/test_repository_map.py`
fails when a tracked top-level directory, a `pcc/`, `pcc/frontends/`, `tests/` or
`scripts/` subdirectory, a top-level `pcc/` module or a `projects/` entry is
missing from this page, or when an entry here no longer exists.

## Finding things

- Everything tracked, `projects/` included, shows up in `git ls-files` and `rg`.
  `rg` skips gitignored outputs (`build/`, `dist/`, `output/`); pass
  `--no-ignore` or list them directly.
- Empty search output is evidence only when the command ran. Check that the tool
  exists and read its exit status before calling a source or artifact missing;
  `2>/dev/null` also hides `command not found`.
- Before calling an upstream source missing, list `projects/`.

## Top level

- `pcc/`: the compiler, its runtime and its libraries (below).
- `tests/`: every test suite (below).
- `projects/`: unchanged upstream projects. Frontend, integration, package and
  NumPy work compiles and tests them here (below).
- `scripts/`: build, measurement, CI and gate tooling;
  [tool index](development-tools.md).
- `docs/`: status, contracts, plans, investigations and knowledge base.
- `benchmarks/`: benchmark programs, drivers, accepted baselines and records of
  tried performance ideas (`candidates/`, `baselines/`, `bench.py`, `bench_pcc1.py`,
  `ci_ab/`, DataSketches workloads).
- `books/`: the book *The Design and Implementation of pcc*, English (`en/`) and
  Chinese (`cn/`).
- `specs/`: conformance and feature specifications (`conformance/`,
  `features/`) and TLA+ models (`tla/`).
- `pcc/include/`: every C and C++ header of pcc. `common/` holds the system
  headers that C and C++ share: numbers, layouts and declarations have one copy
  there. `c/` is for C mode only, `cpp/` for C++ mode only, `python/` holds the
  Python C API, and `darwin/` and `linux/` hold the headers that one system has.
  `owned_header_directories()` in `pcc/driver/paths.py` has the search order.
- `utils/`: `internal/` helpers and the NumPy
  C-API provider `pcc_numpy_capi_provider/`.
- `docker/`: the Linux x86-64 self-backend image.
- `.github/`: CI workflows.
- Root files: `AGENTS.md`, `README.md`,
  `pyproject.toml`, `uv.lock`, `.python-version`, `conftest.py`,
  `hatch_build.py`, `run.py`.
- Untracked outputs: `build/` (runtime archives, caches,
  `build/.pcc-performance.lock`), `dist/`, `output/`, and the bootstrap stage
  binaries `pcc1`, `pcc2`, `pcc3`.

## `pcc/`

- `pcc/__main__.py`: native and host command entry; `pcc/driver/` dispatches
  commands and orchestrates builds.
- `pcc/api.py`: the `import pcc` Python API. `pcc/__init__.py`: package exports.
- `pcc/frontends/`: language frontends lowering into PCC IR.
  - `pcc/frontends/c/`: C preprocessing, parsing, semantic lowering and
    evaluation.
  - `pcc/frontends/cpp/`: owned C++ frontend; [C++ frontend](cpp-frontend.md).
  - `pcc/frontends/python/`: the Python frontend and compile pipeline.
  - `pcc/frontends/rust/`: Rust scalar/aggregate frontend with certified
    borrow rules; `program/`: whole crates with Rust's own library, macros and
    Cargo packages, without a borrow checker.
  - `pcc/frontends/java/`: Java source frontend and the frozen bytecode
    experiment.
  - `pcc/frontends/go/`: typed Go frontend.
  - `pcc/frontends/scala/`: Scala 2.13 source frontend using the shared
    Java source analysis and object lowering.
  - `pcc/frontends/typescript/`, `pcc/frontends/scheme/`,
    `pcc/frontends/ocaml/`, `pcc/frontends/prolog/`, `pcc/frontends/haskell/`:
    frontends over the [functional layer](design/functional-layer.md) that only
    tests reach. They share the tree of `pcc/frontends/source_tree.py`; OCaml and
    Haskell share the type inference of `pcc/frontends/inference.py`.
- `pcc/ir/`: shared PCC IR construction, optimization and capture.
  `functional/` compiles closures, data and tail calls for several languages.
  Objects of the shared collector are held through handles in `managed.py`, or
  counted by the generated code in `objects.py`.
- `pcc/backend/`: the self backend: instruction selection, assemblers, object
  writers, linkers and archivers.
- `pcc/runtime/`: the runtime. `py/` holds the pcc-Python runtime modules,
  `include/` the C ABI headers, `src/` the internal C headers, `wasm64/` the
  JavaScript host and page of [WebAssembly programs](wasm64.md); `Makefile` and
  `shared_managed_build.py` build the archives.
- `pcc/stdlib/`: self-host standard-library replacements.
- `pcc/package/`: package inspection, install manifests and the NumPy array
  model.
- `pcc/library/`: ordinary Python helper libraries.
- `pcc/analysis/`: language-independent analyses (ownership).
- `pcc/support/`: shared compiler helpers.
- `pcc/tools/`: small harness command-line helpers (compiler identity, IR
  reduction).
- `pcc/diagnostics/`: structured diagnostics and profile reports.
- `pcc/bootstrap/`: bootstrap-stage helpers (drift classifier).
- `pcc/extern/`: `pcc.extern` C FFI declarations.
- `pcc/unsafe/`: compiler-recognized unsafe intrinsics for runtime code and
  [kernels](kernel-images.md).
- `pcc/value_model.py`: value-class markers for the Python frontend.
- `pcc/virtual_thread.py` and `pcc/vthread/`: the [virtual-thread API](virtual-threads.md)
  and CPU-only scheduling oracles.
- `pcc/gpu.py`, `pcc/gpu_runtime/`, `pcc/kernel_ir/`, `pcc/kernel_assets/`,
  `pcc/gpu_gc/`: GPU kernel markers, device host runtimes, Kernel IR, foreign
  Metal kernels and the GPU collector research oracle.
  The separate `pcc-llm` project owns the inference engine and model tests.
- `pcc/dist/`: local distributed-runtime metadata oracles.
- `pcc/proof/`: dependent type checker for a total Python fragment.

## `tests/`

- `tests/python/`: Python frontend, runtime, collector and pcc1 tests; shared
  fixtures in its `conftest.py`.
- `tests/c/`, `tests/cpp/`, `tests/rust/`, `tests/java/`, `tests/go/`: language
  frontend suites; many compile `projects/` sources.
- `tests/typescript/`, `tests/scheme/`, `tests/ocaml/`, `tests/prolog/`,
  `tests/haskell/`: parsers, with the first blockers of each target project, which
  `scripts/source_frontier.py` records, and programs whose output is compared.
- `tests/scala/`: Scala source, managed-runtime and Spark-shaped tests.
- `tests/functional/`: the layer that these languages share.
- `tests/integration/`: end-to-end builds of real programs and packages from
  `projects/` (SQLite, PostgreSQL, nginx, PCRE, readline, zstd, NumPy) and
  installed-pcc1 scenarios.
- `tests/c_cases/`, `tests/c_files/`, `tests/c_parse_oracle/`, `tests/corpus/`:
  C inputs, parse oracles and the LLVM single-source corpus.
- `tests/py_corpus/`: Python programs with expected output and status.
- `tests/runtime_oracle/`, `tests/runtime_shared/`: runtime behaviour oracles and
  shared-runtime tests.
- `tests/multilanguage/`: cross-frontend component gates.
- `tests/security/`: low-level software security tests.
- `tests/proof/`: proof checker tests.
- `tests/vthread/`: virtual-thread oracle tests.
- `tests/kernel/`, `tests/gpu_hardware/`, `tests/gpu_packages/`,
  `tests/gpu_gc/`: GPU kernel, device, package and collector tests.
- `tests/ds4/`, `tests/ds4_oracle/`: DS4 inference tests and oracles.
- `tests/dist/`: distributed-runtime oracle tests.
- `tests/benchmarks/`: benchmark harness tests.
- `tests/research/`: research-only checks (confined JDK).
- `tests/fixtures/`, `tests/data/`: shared inputs and recorded data.
- Loose files: `test_ci_*` (CI workflow and gate contracts), `test_elf_*`,
  `elf_*_preimage.py` and `*_reference.py` (pinned backend references),
  `test_runtime_*` (runtime archive build), `*_manifest.json` and
  `*_cases.py` (corpus manifests), and harness helpers.

## `scripts/`

- Top-level scripts: build, measurement (`pcc_perf.py`), CI and gate drivers.
- `scripts/cpython_conformance/`: CPython conformance runner.
- `scripts/data/`: CI validation inputs and import-scan cases.
- `scripts/qualification/`: qualification drivers (async gateway, CPython
  replacement).
- `scripts/release_stats/`: release statistics and charts.
- `scripts/research/`: research experiments with their READMEs.
- `scripts/tune_evolution/`: PCC Tune's offline, proof-checked evolution of
  optimization policies (`scripts/pcc_tune.py evolve`).
- `scripts/tune_scan/`: PCC Tune's study of the register allocator that
  native compiler emission uses (`scripts/pcc_tune.py scan-registers`).
- `scripts/tune_stages/`: PCC Tune's survey of a self build: the phases
  where native Stage2 loses to Stage1 under CPython, and what the worker
  processes spend outside them (`scripts/pcc_tune.py stages`).

## `projects/`

Upstream sources are kept unchanged; tests and scripts read them in place.

- `projects/numpy-2.4.4`: NumPy source for the package, Meson, C-API and
  native frontier gates (`scripts/numpy_*`, `tests/integration/test_numpy_*`,
  `tests/test_numpy_*`).
- `projects/ftlc-0.6.3`: pinned FTLC C++23 compiler source and
  design reference; see its [PCC source target notes](../projects/ftlc-0.6.3/PCC-README.md).
- `projects/c-testsuite`: `tests/c/test_c_testsuite.py`.
- `projects/clang-c-tests`: `tests/c/test_clang_c.py`.
- `projects/gcc-torture-execute`: `tests/c/test_gcc_torture_execute.py`.
  `tests/gcc_torture_gaps.json` names the programs that pcc refuses on a platform, with the message.
- `projects/lua-5.5.0`: `tests/c/test_lua.py`, `tests/c/test_project.py`.
- `projects/lz4-1.10.0`: `tests/c/test_lz4.py`.
- `projects/zlib-1.3.1`: `tests/c/test_zlib.py`, PostgreSQL integration.
- `projects/openssl-3.4.1`: `tests/c/test_openssl.py`.
- `projects/sqlite-amalgamation-3490100`: `tests/integration/test_sqlite.py`.
- `projects/postgresql-17.4`: `tests/integration/test_postgres.py`.
- `projects/readline-8.2`: `tests/integration/test_readline.py`, PostgreSQL
  integration.
- `projects/pcre-8.45`: `tests/integration/test_pcre.py`.
- `projects/zstd-1.5.6`: `tests/integration/test_zstd.py`.
- `projects/nginx-1.28.3`: `tests/integration/test_nginx.py`.
- `projects/tinyxml2-11.0.0`: C++ frontend suite in `tests/cpp/`.
- `projects/fallible-streaming-iterator-0.1.9`, `projects/orjson-3.13.0`,
  `projects/orjson-3.13.0-build-sources`, `projects/uv-0.13.7`: Rust frontend
  suite in `tests/rust/`.
- `projects/java-annotation-metadata-pinned`: pinned JDK, API Guardian and JUnit
  annotation sources checked by `scripts/ci_java_annotation_inputs.py`.
- `projects/openjdk-jdk8u512-ga`, `projects/commons-numbers-1.2`,
  `projects/zxing-3.5.4`: Java source frontend suite in `tests/java/`.
- `projects/spark-4.3.0`: Apache Spark, read by
  `tests/java/test_source_spark_project.py`.
- `projects/ChezScheme-10.4.1`, `projects/ocaml-5.5.2`,
  `projects/scryer-prolog-0.10.0`, `projects/ghc-9.14.2`: targets of the
  languages that pcc parses but does not compile. `scripts/pinned_releases.py` and
  `tests/test_pinned_releases.py` keep these four and Spark unchanged.
- `projects/go-enry-2.9.6`: `tests/go/test_go_enry_tokenizer_project.py`.
- `projects/datasketches-cpp-5.2.0`, `projects/datasketches-go-0.3.0`,
  `projects/datasketches-java-9.1.0`, `projects/datasketches-python-5.2.0`,
  `projects/datasketches-rust-0.6.0`: cross-language DataSketches projects
  (`tests/test_datasketches_projects.py`, `scripts/datasketches_*`).
- `projects/python-proxy`: `tests/python/test_project_python_proxy.py` and the
  pure-Python service replacement gate.
- Drivers: `projects/test_lz4_main.c`, `projects/test_openssl_main.c`,
  `projects/test_pcre_main.c`, `projects/test_postgres_main.c`,
  `projects/test_postgres_query_main.c`, `projects/test_readline_main.c`,
  `projects/test_readline_history_main.c`, `projects/test_sqlite_main.c`,
  `projects/test_zlib_main.c`, `projects/test_zstd_main.c` are the `main`
  programs of the tests named above.

### Python extension project priorities

| Order | Source distributions | Sources | First acceptance check |
| --- | --- | --- | --- |
| 1 | `projects/protobuf-5.29.6` | C | Link all 73 units into `google._upb._message` and load a file descriptor through that extension. |
| 2 | `projects/asyncpg-0.32.0` | Cython and C | Build both protocol modules and the C record type. The driver needs all three. |
| 3 | `projects/orjson-3.13.0` → `projects/rpds-py-2026.12.2` → `projects/jiter-0.19.0` → `projects/pydantic-core-2.50.5` | Rust | Start with orjson's C API bindings, then exercise PyO3 and the JSON parser version locked by pydantic-core. |
| 4 | `projects/grpcio-1.86.1` | Cython and C++ | Link `grpc._cython.cygrpc` with its C++ core and open a loopback channel. |

`scripts/pinned_releases.py` records the five new PyPI source distributions.
`tests/test_pinned_releases.py` checks their bytes in Git.
`tests/test_python_extension_projects.py` checks the Cython source lists,
Cargo manifests and jiter dependency without running upstream build scripts.
The generated C and C++ files shipped in the distributions are references
for Cython regeneration. These source checks do not qualify a native import.

On macOS arm64, `test_protobuf_upb_link_and_import` in
`tests/test_pcc_extension_link.py` runs each compiler through the public
object and shared library commands. It checks the loaded image path, absence
of libpython and descriptor identity after lookup by filename.

In the same file, `test_asyncpg_record_link_and_import` builds the upstream
`recordobj.c` with pcc0 and imports `asyncpg.protocol.record` from an isolated
site. It creates and drops 40 one-slot records through `RecordDescriptor`.
The test checks the type and length before any protocol decoder fills the
slots. It does not run the package initializer or connect to PostgreSQL.

For [the two asyncpg protocol modules](https://github.com/allstoalls/pcc/issues/393),
the source distribution supplies Cython 3.3.0 output. Both files request
`internal/pycore_frame.h` for traceback handling. With the
[NumPy limited API setting](developer-reference.md#source-compilation-and-linking),
both instead reach the invalid portable `apg_bswap16` definition in
`projects/asyncpg-0.32.0/asyncpg/pgproto/hton.h`. The parameter has no name,
the body uses `x` and the return expression has two extra closing parentheses.
The pgproto source also warns about CPython datetime internals.
Keep the shipped C checks separate from regenerating C from the two pyx files.
