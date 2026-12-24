# PyTorch Claim Policy

The [strict-native target](../compat/pcc1-cpython-replacement-workloads.json)
uses [PyTorch 2.16.0](https://github.com/pytorch/pytorch/tree/27e20e8715c941909a0fabc8d9efb408936a04b1).
Record pcc0 and pcc1 separately, with the same source revision, build options,
submodule revisions and test selection. Each compiler must build the original
sources, link, import `torch` and `torch._C`, run the CPU workload and pass the
upstream tests. CPython may host pcc0. Keep the reference installation separate
from the pcc1 build and from both native test runs.

## Mode Tags

Every PyTorch narrative entry must use one of these mode tags:

- `strict-native`: `--backend self` with the owned runtime and no CPython ABI
  extension artifacts and no `py_cpy_*` closure.
- `cpython-compat`: explicit CPython ABI compatibility mode; evidence is
  compatibility evidence only.
- `specialized`: strict-native plus pcc-owned typed/value/shape specialization
  after strict-native import already works.

## Allowed Claims

- "T0 claim hardening is complete: torch/pytorch special-case scanner is green."
- "`cpython-compat` install/import works for a named torch version with command
  and pass count."
- "`strict-native` fails with blocker X, and the blocker is covered by a test."
- "T6 gap analysis found N CPython C-API symbols and M C++ ABI requirements."

## Forbidden Claims

- "PyTorch is supported."
- "PyTorch on pcc works."
- "pcc-native `import torch` is done."
- "T_x is implemented" without mode tag, command, pass count, pcc1 result, and
  explicit non-claim paragraph.

## Strict-native source probes on macOS arm64

Local results on 2026-12-20 used PCC `222b507d591ba91abe0b0eb0d12a9705a88c1e5c`
and the pinned PyTorch source above. With `PCC` set to the checkout, `SRC` to
the unmodified upstream tree and `OUT` to a fresh directory, use the same
arguments for both compiler entry points.

```sh
set -- --backend self --no-cache --target arm64-apple-darwin \
    "--cpp-arg=-I$SRC" "--cpp-arg=-I$PCC/utils/fake_libc_include" \
    "--cpp-arg=-I$PCC/pcc/runtime/include"
uv run python -m pcc "$@" "$SRC/torch/csrc/stub.c" "--emit-obj=$OUT/pcc0.o"
env PATH=/nonexistent PCC_HOST_PYTHON=/nonexistent "$PCC1" "$@" \
    "$SRC/torch/csrc/stub.c" "--emit-obj=$OUT/pcc1.o"
cmp "$OUT/pcc0.o" "$OUT/pcc1.o"
```

Both compilers emitted the same arm64 Mach-O object for the extension entry.
It defines `PyInit__C` and still requires `initModule`. Neither compiler
completed `c10/core/ScalarType.cpp`. The first dependency is the generated
`torch/headeronly/macros/cmake_macros.h`. With a separate CMake 3.27.9
reference header (shared libraries enabled, the other five options disabled),
both reached the missing C++ header `iosfwd`. This diagnostic used external
configuration and counts only as a source probe.

### Package header configuration

The shared [header renderer](../../pcc/package/configure_header.py) accepts
one UTF-8 template and literal feature values. It writes to standard output.
The build supplies the values after feature detection. It does not evaluate
project files, inspect the host or run a configuration tool.

```sh
set -- "$SRC/torch/headeronly/macros/cmake_macros.h.in" \
    -DC10_BUILD_SHARED_LIBS=ON -DC10_USE_GLOG=OFF -DC10_USE_GFLAGS=OFF \
    -DC10_USE_NUMA=OFF -DC10_USE_MSVC_STATIC_RUNTIME=OFF \
    -DC10_USE_ROCM_KERNEL_ASSERT=OFF
uv run python -m pcc -m pcc.package configure-header "$@" >"$OUT/c10.h"
```

On macOS arm64, the two compilers above separately compiled the same
renderer as a program with `--backend self --no-cache --ir-scaffold on`.
Both binaries had SHA-256
`e6fa5e04917669b7aaaa01c5bc34637b43e6249ba971eb40921d825705dd4192`
and linked only libSystem. With an empty tool search path, each rendered
all four original templates listed below byte-for-byte like the CMake
3.27.9 reference using the same literal inputs. Both rejected four
invalid argument cases with exit code 2 and empty stdout.

| Template | Inputs exercised |
| --- | --- |
| `torch/headeronly/macros/cmake_macros.h.in` | Six feature flags in the example |
| `torch/headeronly/version.h.in` | Major 2, minor 16, patch 0 |
| `aten/src/ATen/Config.h.in` | Numeric CPU feature values and native parallel execution |
| `caffe2/core/macros.h.in` | Feature flags, compiler name and build flags |

This exercises the generated binaries and the host driver. The new
`pcc1 -m pcc.package configure-header` route needs a compiler built from
the updated driver. The [paired driver test](../../tests/python/test_package_configure_header.py)
checks its output and error handling with external tools unavailable.

Using each renderer's output and the owned `<iosfwd>`, `<streambuf>`
and `<ostream>` headers as explicit include inputs, both compilers
reached the missing `<memory>` header in `c10/core/ScalarType.cpp`.
The original translation unit was unchanged.

### Strict-native gradient mode probe

On macOS arm64, host pcc0 at `5fa32d488` emitted one arm64 Mach-O
object from the original `c10/core/GradMode.cpp`. With `CFG` pointing to
the configured header tree above, the command is

```sh
uv run python -m pcc --backend self --no-cache --target arm64-apple-darwin \
    "--cpp-arg=-I$CFG" "--cpp-arg=-I$CFG/aten/src" \
    "--cpp-arg=-I$PCC/pcc/frontends/cpp/include" "--cpp-arg=-I$SRC" \
    "$SRC/c10/core/GradMode.cpp" "--emit-obj=$OUT/GradMode.o"
```

The 7,056-byte object had SHA-256
`722d23ef836176c93233ef6fcf3770c94e35dd8626e08a130a8c4c27642a8988`.
It still required `c10::AutogradState::get_tls_state()`. At that revision
`c10/core/AutogradState.cpp` stopped at `constinit thread_local`.

On macOS arm64 at `ab26ed92c`, pcc0 compiled and linked both unmodified
sources with the [gradient mode probe](../../tests/cpp/fixtures/pytorch_grad_mode.cpp).
Use the same configured headers, source tree and an empty output directory.

```sh
uv run python -m pcc --backend self --no-cache --jobs 1 -O2 \
    "--cpp-arg=-I$CFG" "--cpp-arg=-I$CFG/aten/src" \
    "--cpp-arg=-I$PCC/pcc/frontends/cpp/include" "--cpp-arg=-I$SRC" \
    "$PCC/tests/cpp/fixtures/pytorch_grad_mode.cpp" \
    --depends-on "$SRC/c10/core/AutogradState.cpp" \
    --depends-on "$SRC/c10/core/GradMode.cpp" -o "$OUT/grad"
for run in 1 2 3 4 5
do
    status=0
    env PATH=/nonexistent "$OUT/grad" || status=$?
    test "$status" -eq 42 || exit 1
done
```

The executable linked only libSystem. All five runs returned 42, matching
an independent C++20 reference. Each checked nested guard restoration,
assignment of the thread-local state and four newly created pthreads with
independent flags and state addresses. The pcc0 build used the self backend
with subprocesses disabled.

The paired macOS arm64 run at local PCC snapshot
`8b4a337834a090ac679585c2db58811cbc3f99da` used PyTorch
`27e20e8715c941909a0fabc8d9efb408936a04b1`. For each compiler, use its
own configured headers and run the command above at both optimization
levels. For pcc1 replace `uv run python -m pcc` with `"$PCC1"`.
The four configured headers matched across compilers. With external
tools unavailable, pcc0 and pcc1 produced byte-identical executables
at each level. Each executable linked only libSystem.

| Flags | pcc0 runs returning 42 | pcc1 runs returning 42 | Executable SHA-256 |
| --- | ---: | ---: | --- |
| `-O0` | 5/5 | 5/5 | `9c216411be002a5940187cd1d1ea6bcf626c675bfbd3c1ea2e37d582c696e467` |
| `-O2` | 5/5 | 5/5 | `cf316cca472700437f91afe9850b782fe631f62c23ee9b573e268988c8c3e09c` |

### Strict-native c10 census

The four directories below hold the 90 C++ sources of c10's CPU core. On macOS
arm64, host pcc0 at `d36bb8f02` emits objects for **12 of 90** with the
configured headers above and `-std=c++20`, which PyTorch requires. pcc1 has not
been run on this set. With `CFG`, `SRC`, `PCC` and `OUT` as above, run this from
the PCC checkout.

```sh
(cd "$SRC" && find c10/core c10/mobile c10/util -maxdepth 2 -name '*.cpp') |
    sort >"$OUT/units.txt"
xargs -P 4 -I UNIT sh -c '
    log="$OUT/$(echo "$1" | tr / _)"
    if uv run python -m pcc --backend self --no-cache --target arm64-apple-darwin --cpp-arg=-std=c++20 \
        "--cpp-arg=-I$CFG" "--cpp-arg=-I$PCC/pcc/frontends/cpp/include" \
        "--cpp-arg=-I$SRC" --cpp-arg=-DC10_BUILD_MAIN_LIB \
        "$SRC/$1" "--emit-obj=$log.o" >"$log.log" 2>&1
    then echo "ok $1"; else echo "FAIL $1 $(grep -m 1 -i error "$log.log")"; fi
' sh UNIT <"$OUT/units.txt"
```

Export the four variables first. The twelve are `AutogradState.cpp`,
`GradMode.cpp`, `Optional.cpp`, `ParallelGuard.cpp`, `Type_no_demangle.cpp`,
`Unicode.cpp`, `flags_use_gflags.cpp`, `thread_name.cpp` and the four
`Float8_*.cpp`. The other 78 stop first at:

| Sources | First missing piece |
| ---: | --- |
| 15 | `<bit>` |
| 14 | `<ranges>` |
| 10 | `<chrono>` |
| 9 | The using-declarations of `std::stod` and its relatives in `c10/util/string_utils.h:10` |
| 9 | `<iostream>` |
| 4 | `arm_neon.h` |
| 3 | A member of a class template that is defined outside its class, in `SmallVector.h:490` |
| 2 | A template template parameter, in `TypeTraits.h:53` |
| 2 | `fmt/format.h`, a submodule that this source tree does not contain |
| 5 | One each: `<condition_variable>`, `<map>`, `<thread>`, `<queue>`, `<cxxabi.h>` |
| 5 | One each, in the language or an existing header |

At `34cf7e29e` ten of these sources compiled with the same flags, and 60 stopped at
`<variant>`, which `c10/util/Exception.h` includes. With that header, `<compare>`
and `<optional>` for class values, none of the 90 stops at them. C++17 gives the
same twelve.

Next come `<bit>`, `<ranges>`, `<chrono>`, the conversions from strings to numbers
in `<string>` and `<iostream>`, which stop 57 of the 78.

Neither compiler has completed a package build, import or upstream test run.
CPU and accelerator results require separate evidence. Test tensor shapes,
strides, view aliasing, reductions, matrix multiplication, gradients,
in-place version checks, serialization and storage cleanup on the CPU first.
