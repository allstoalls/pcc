# Package qualification status

The [README](../../README.md#packages) summarizes package support. This page holds the
measured results behind that table and the rules for claiming support.

## NumPy build progress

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
installation, the full upstream tests and the [static object audit](https://github.com/allstoalls/pcc/issues/243)
remain open. The earlier pcc0 build at `d61341660` used the same generated
inputs and produced the same object and library bytes.

### Earlier measurements

On macOS arm64, both compilers at `b967a4097` built native programs that
imported NumPy 2.4.4, added a scalar to an array and fitted a quadratic.
Their output matched CPython. Neither program loaded libpython. Both used
an existing PCC-native `_multiarray_umath`. The [linear algebra check](../developer-reference.md#numpy-and-other-packages)
also passed with `_umath_linalg` rebuilt from each compiler's objects by
the host PCC linker. The optional reference-count audit still reports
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

## Claiming support

Native support claims must identify the package version, platform, pcc1/runtime
build and workload actually executed. Parsing, host tests and CPython-fallback
results must not be counted as native pcc1 package support.

## Contracts

See the [qualification catalog](pcc1-cpython-replacement-workloads.json),
[claim contract](pcc1-cpython-replacement-matrix.json), and
[package limitations](../developer-reference.md#numpy-and-other-packages).
