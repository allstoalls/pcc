# Package qualification status

The [README](../../README.md#packages) summarizes package support. This page holds the
measured results behind that table and the rules for claiming support.

## NumPy build progress

### Configured scalar build

On macOS arm64, pcc0 and pcc1 each built NumPy using the same scalar
configuration. Each compiler built Cython 3.2.4, regenerated the nine
`numpy.random` C files and compiled NumPy's C and C++ sources.
All 177 object files and 19 linked extensions
[matched byte for byte](../developer-reference.md#configured-scalar-builds-of-numpy-244)
between compilers. This run used a pcc1 relinked after a
[compiler fix](https://github.com/allstoalls/pcc/commit/cbe8519bab04ac0e5b2e7d56b592064291005bb4).

Both compilers built the same Python programs against their own extensions.
The [test driver](../../tests/integration/numpy_native_import.py) checked which
libraries the programs loaded, including `_multiarray_umath` and
`_umath_linalg`, and verified that they ran without libpython.

| Check | Result for both compilers |
|---|---|
| [Import](../../tests/integration/test_numpy_l4_pcc1_gate.py) and [array arithmetic](../../tests/integration/test_numpy_l5_pcc1_gate.py) | NumPy reported 2.4.4. Adding 1 to `[1, 2, 3]` produced `[2, 3, 4]`. A quadratic fit recovered all three coefficients within `1e-10`. |
| [Behavior across 19 areas](../../tests/integration/test_numpy_behavior_gate.py) | All [99 output lines](../../tests/integration/numpy_behavior.json) matched CPython 3.14.7 with NumPy 2.4.4. Cases include dtypes, indexing, broadcasting, reductions, linear algebra, FFTs, random numbers and serialization. The program rounds selected floating-point results before printing. |
| [Unmodified NumPy tests](../../tests/integration/test_numpy_upstream_checks.py) | Nine tests from four upstream files passed. They check exports, versions, error handling and matrix diagonals. |

This example uses the same two linear equations as the
[comparison with CPython](../../tests/integration/numpy_behavior.py).

```python
import numpy as np

a = np.array([[4.0, 1.0], [2.0, 3.0]])
x = np.linalg.solve(a, [1.0, 2.0])
print([round(float(v), 10) for v in np.ravel(x)])  # [0.1, 0.6]
```

### From source to an installed application

The builds above used a configured Meson target list. Separate macOS arm64
runs tested two steps that matter for a fresh installation.

- **Building from an unconfigured source tree.** After a fix for compiling
  Meson, [pcc0 built all 177 objects and 19 extensions](https://github.com/allstoalls/pcc/issues/386#issuecomment-8158868591)
  and produced a local wheel that installed successfully. A repeat with a
  fresh pcc1 containing that fix is still pending.
- **Installing by name.** A [local 0.1.8 test distribution](https://github.com/allstoalls/pcc/issues/166#issuecomment-8153464419)
  included a pcc-native NumPy wheel. In a fresh environment,
  `pcc1 -m pip install numpy` installed all 19 extensions from that wheel.
  A second install left them unchanged. Compiling the [matrix program](../../tests/integration/test_bundled_native_numpy.py)
  hit the 720-second limit before execution. The default build bundles
  [no third-party wheels](../developer-reference.md#install-application-packages-into-one-environment).

The full upstream test suite and the Linux x86_64 package run remain open.
For the build inputs, commands and isolated package directory, see
[source compilation and linking](../developer-reference.md#source-compilation-and-linking).
The [NumPy workload](pcc1-cpython-replacement-workloads.json)
also requires a fully offline source build, resource measurements and
cleanup checks.

### Earlier measurements

On macOS arm64 at `3ffebf30f`, pcc0 and native pcc1 each compiled all
177 scalar inputs for NumPy 2.4.4. Each compiler
[linked all 19 extensions](../developer-reference.md#numpy-and-other-packages)
from its own objects. All object and extension pairs matched byte for byte.
Both core links used all 136 inputs. Each [array program](../../tests/integration/test_numpy_l5_pcc1_gate.py)
imported its own core and linear algebra libraries, added a scalar to
an array and fitted a quadratic. The loader verified both paths and the
absence of libpython. These builds reused Meson's generated files.
Both compilers also ran [nine unchanged tests](../../tests/integration/test_numpy_upstream_checks.py)
from four NumPy files. They cover duplicate exports, version checks,
version comparisons, error handling and matrix diagonals. CPython 3.14.7
passed the same tests with the NumPy 2.4.4 wheel. Independent source
installation, the full upstream tests and the [native callback audit](https://github.com/allstoalls/pcc/issues/245)
remain open. The earlier pcc0 build at `d61341660` used the same generated
inputs and produced the same object and library bytes.

On macOS arm64, both compilers at `b967a4097` built native programs that
imported NumPy 2.4.4, added a scalar to an array and fitted a quadratic.
Their output matched CPython. Neither program loaded libpython. Both used
an existing PCC-native `_multiarray_umath`. The [linear algebra check](../developer-reference.md#numpy-and-other-packages)
also passed with `_umath_linalg` rebuilt from each compiler's objects by
the host PCC linker. The optional reference-count audit reported
an unregistered static descriptor, `DOUBLE_Descr`.

With those compilers and the scalar replay at `9d3418272`, pcc0 and
pcc1 each emitted **169 of 177 objects**. All 169 pairs matched
byte for byte, up from 154 at `8b4a33783`. Both compilers failed on
the same eight C++ steps. The [core link check](../developer-reference.md#numpy-and-other-packages)
found 129 of 136 inputs and 20 unresolved names in each build.
Neither build produced a loadable core extension.

| NumPy 2.4.4 compile steps | C | C++ |
|---|---|---|
| `_core` targets | 113 of 113 | 17 of 24 |
| Other extensions and tests | 37 of 37 | 2 of 3 |

The count includes all nine `numpy.random` objects. Each compiler built
native Cython 3.2.4 and regenerated the C sources using the existing
Meson rules. All nine sources matched Cython on CPython byte for byte.
Both [Cython executables and the nine object pairs](../developer-reference.md#numpy-and-other-packages)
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
multiply-add for `umath_linalg.cpp`. Of the [eight C++ steps missing at that revision](../cpp-frontend.md#numpy-scalar-compilation),
six use Highway. The other two were `unique.cpp` and `_pocketfft_umath.cpp`. You can [repeat the
count](../developer-reference.md#numpy-and-other-packages) on your own build.

## Other packages

- **pproxy 1.9.5.** On macOS arm64, pcc1 from a local 0.1.8 wheel
  installed and ran the [unmodified service](https://github.com/allstoalls/pcc/issues/307#issuecomment-8141867393)
  with host tools blocked. The [test](../../tests/integration/test_pcc1_pure_python_service_replacement.py)
  matched CPython 3.15.3 for 16 concurrent requests, HTTP and SOCKS5 before
  and after reload, status and shutdown. The [30-minute load test](https://github.com/allstoalls/pcc/issues/168)
  remains open.
- **PyTorch 2.16.0, strict-native.** On macOS arm64, pcc0 compiled
  [86 of 90 c10 sources](../reports/pytorch-claim-policy.md#strict-native-c10-census).
  With stand-ins for GoogleTest, fmt and cpuinfo, all
  [56 test programs](../reports/pytorch-claim-policy.md#c10s-own-tests)
  passed. pcc1 passed a [gradient-mode check](../reports/pytorch-claim-policy.md#strict-native-gradient-mode-probe)
  using two c10 sources. Neither compiler has completed a `torch` import.
- **simplejson 4.1.1.** The [extension test](../../tests/integration/test_pcc1_generic_package_abi_matrix.py)
  checks the native `_speedups` module. A complete pcc1 build and test run
  remains unverified.

## What replacing CPython takes

pcc aims to run ordinary Python programs and packages with the same behavior
as CPython, from arbitrary-precision integers to finalizers. The native
compiler must build, install and run them without a host Python installation
and must reproduce itself.

The [replacement contract](pcc1-cpython-replacement-matrix.json)
sets three levels. Each includes the ones before it.

| Level | pcc1 replaces CPython for | State |
|---|---|---|
| [1](https://github.com/allstoalls/pcc/issues/168) | A pure-Python network service, from installation to a 30-minute run | Not reached |
| [2](https://github.com/allstoalls/pcc/issues/169) | NumPy, PyTorch, other native extensions and build tools | Not reached |
| [3](https://github.com/allstoalls/pcc/issues/170) | The `python3` command, language, standard library and packages | Not reached |

## Claiming support

Native support claims must identify the package version, platform, pcc1/runtime
build and workload actually executed. Parsing, host tests and CPython-fallback
results must not be counted as native pcc1 package support.

## Contracts

See the [qualification catalog](pcc1-cpython-replacement-workloads.json),
[claim contract](pcc1-cpython-replacement-matrix.json), and
[package limitations](../developer-reference.md#numpy-and-other-packages).
