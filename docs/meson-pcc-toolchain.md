# PCC as a Meson configuration compiler

For a trusted source checkout, `scripts/pcc_meson_setup.py` connects an independently supplied **Meson 1.9.2** to PCC's C11 and C++17 drivers on Linux x86-64 and arm64. The driver selects the native ABI. The archiver rejects an object for another machine before replacing any output. Meson runs under host Python in this workflow. The native `pcc1` build has a separate acceptance test. No file in Meson or the project is patched. The target compiler processes import PCC and the Python standard library only.

Set `PCC_RUNTIME_ARCHIVE` to the absolute path to a source-, target- and configuration-matched `libpy_runtime_pcc_py.a`. The driver uses the normal strict runtime admission checks. Then run, with a new output directory outside the source:

```sh
python scripts/pcc_meson_setup.py \
  --meson-source projects/numpy-2.4.4/vendored-meson/meson \
  /path/to/project /tmp/pcc-project-build
```

Meson emits and runs its own compiler sanity checks and executes the project's actual compiler queries. Compile and link errors stay errors. `--configuration-only` explicitly selects Meson's ordinary `none` backend for a *targetless* project, for example one that configures a header from `cc.run()`; it is not an alternative way to qualify a build containing targets.

The registered driver names are `pcc`, `pcc-self` (fixed static ELF executable linker), and `pcc-ar` (indexed archive writer). To call these tools directly from a PCC checkout:

```sh
python scripts/pcc_meson_setup.py --tool cpp -std=c++17 -c library.cpp -o library.o
python scripts/pcc_meson_setup.py --tool ar --create libexample.a library.o
python scripts/pcc_meson_setup.py --tool c -std=c11 -c main.c -o main.o
python scripts/pcc_meson_setup.py --tool c main.o libexample.a -o program
```

For compile-only `-fPIC`, the [object tests](../tests/cpp/test_cpp_pic_object.py)
cover the [GNU macro values](https://gcc.gnu.org/onlinedocs/gcc/Code-Gen-Options.html)
and symbol interposition. On arm64, externally visible data uses the
[AAELF64](https://github.com/ARM-software/abi-aa/blob/main/aaelf64/aaelf64.rst)
global offset table. Internal data can use page-relative addresses. The linker
resolves public calls, including recursive calls. An address in constant data
can be relocated before read-only protection. Dynamic TLS and absolute
addresses in read-only code are rejected.

Unsupported options and interleaved input order fail before publication. There is no fallback to a system compiler, linker, archiver, target `libm` or downloaded generator. Use only trusted projects and Meson distributions: Meson build descriptions themselves can run programs; this adapter is not a security sandbox. Header dependency-file generation for native target graphs, dynamic/shared linkage, implicit named libraries, other languages and cross-compilation are not qualified here.

An optional `--cython-source-generator /absolute/path/to/cython` binds a
trusted Cython executable for C/C++ source generation only. It does not
authorize any host C/C++ compiler, linker, or library lookup. Optional named
libraries are reported missing; required named libraries fail Meson
configuration unless the project otherwise provides the dependency.

For the unmodified NumPy 2.4.4 source, completing Meson's C and C++ sanity checks is **not** success for the NumPy source gate. The project also requires Cython and further target probes. No `_numpyconfig.h`, package or Stage1/2/3 result is substituted for those checks.

### Experimental SysV unwind-through metadata

`PCC_SELF_X86_64_UNWIND_TABLES=1` adds ELF DWARF CIE/FDE metadata to
ordinary objects emitted by the Linux x86-64 legacy backend's frame-pointer
path. It describes how a compatible external unwinder can cross an ordinary
PCC frame. It is not a C++ exception implementation: PCC still does not lower
`throw`/`try`, emit handlers/personality tables, or register frames with an
unwinder in its own links. It does not enable shared extensions or NumPy FFT.
The flag refuses the process entry point and the typed MIR/Windows paths
rather than giving them incorrect unwind rows.
