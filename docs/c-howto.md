# Compiling C with pcc

pcc compiles C with its own preprocessor, code generator and linker (the
default `self` backend). The commands below run from the source checkout; see
the [README](../README.md#install) for setup.

## 1. One file

```bash
uv run pcc hello.c -o hello_c
./hello_c
```

## 2. A directory of C files

For an ordinary multi-file program, compile each file as its own translation
unit, the way `cc` and `make` do:

```bash
uv run pcc --separate-tus src/ -o app
```

Exactly one file must define `main()`. Add `--jobs N` to compile files in
parallel.

Without `--separate-tus`, pcc concatenates every `.c` file in the directory
into one translation unit, with the `main()` file last. That is quick for small
programs, but `static` functions, `static` variables and macros from different
files then share one scope and can collide.

## 3. Preprocessor flags and prebuilt objects

```bash
uv run pcc --cpp-arg=-DUSE_FOO=1 --cpp-arg=-Iinclude \
  --link-arg=libfoo.a --separate-tus src/ -o app
```

Repeat `--cpp-arg` for each preprocessor flag. With `-o`, `--link-arg` accepts
object files and archives (`.o`, `.a`, `.lib`); the owned linker rejects
linker flags such as `-lm`.

## 4. Projects with a Makefile

pcc can follow an existing build instead of compiling every file it finds.
The project must already be configured (for example, `./configure` has run)
so that `make` can resolve the goal.

- `--sources-from-make GOAL` runs `make -nB GOAL` in the input directory and
  compiles the `.c` files that goal uses, with its `-D`, `-U`, `-I` and
  `-include` flags. Combine it with `--separate-tus`.
- `--depends-on PATH[=GOAL]` compiles your entry file together with a library
  file or directory. `=GOAL` selects the library's sources through
  `make -nB GOAL`. Only the entry file may define `main()`; repeat the option
  for more libraries.
- `--prepare-cmd CMD` runs a shell command before compiling, and
  `--ensure-make-goal PATH=GOAL` runs `make -C PATH GOAL`, for example to
  generate headers. Both run the project's own host tools.

## 5. Real projects: SQLite, zlib, PostgreSQL libpq

The tests build vendored projects under `projects/` through two link routes.

**pcc's own linker.** zlib ([tests/c/test_zlib.py](../tests/c/test_zlib.py)),
the SQLite amalgamation
([tests/integration/test_sqlite.py](../tests/integration/test_sqlite.py)) and
PCRE ([tests/integration/test_pcre.py](../tests/integration/test_pcre.py)) run
through the same emitter and linker as `-o`. Their test names still say
`mcjit`; the code path is pcc's owned execution.

**The host C compiler.** PostgreSQL `libpq` and Lua are tested only with
`--system-link`: pcc compiles each translation unit to assembly, and the host
C compiler assembles and links it. This is a compatibility route, not an owned
pcc build. libpq also needs its own `configure` and `make` to generate the
configured headers and the support archives (`libpgport_shlib.a`,
`libpgcommon_shlib.a` and zlib's `libz.a`). After that preparation, the libpq
integration test runs:

```bash
uv run pcc --system-link --jobs 2 \
  --depends-on projects/postgresql-17.4/src/interfaces/libpq=libpq.a \
  --link-arg=projects/zlib-1.3.1/libz.a \
  --link-arg=projects/postgresql-17.4/src/common/libpgcommon_shlib.a \
  --link-arg=projects/postgresql-17.4/src/port/libpgport_shlib.a \
  --link-arg=-lm \
  projects/test_postgres_main.c
```

Its output includes `libpq version 170004` and `OK`. The preparation steps and
configure options are in
[tests/integration/test_postgres.py](../tests/integration/test_postgres.py).
No test builds libpq with pcc's own linker yet.

## 6. Inspect or cross-compile

```bash
uv run pcc hello.c --emit-llvm=hello_c.ll
uv run pcc hello.c --emit-asm hello_c.s
uv run pcc hello.c --emit-obj hello_c.o --target x86_64-unknown-linux-gnu
```

The IR uses LLVM syntax; no external LLVM is involved. `--target` requires an
emit option or `--system-link`.

### Shared libraries

```bash
uv run pcc plugin.c --emit-shared plugin.so
```

pcc's own linker writes the library: Mach-O on macOS arm64, ELF on Linux
x86-64 and arm64. `pcc.build(..., kind="sharedlib")` does the same from Python.

A Linux program that pcc links is static, so its runtime has its own
`dlopen`, `dlsym`, `dlclose` and `dlerror`:

- The library uses the C library of the program that opens it. A program that
  calls `dlopen` publishes those functions; the library is refused while it is
  built if it needs any other undefined name.
- A library of the host that was linked with glibc, such as `libz.so.1`, opens
  too and also uses the program's C library. With `RTLD_NOW` it is refused if
  a function is missing there. With `RTLD_LAZY` it opens, and a call of the
  missing function ends the program with its name.
- `dlopen` searches for a name without a slash in `LD_LIBRARY_PATH` and then in
  the system's library directories. It does not read `ld.so.cache`.
- A library that needs another library, thread-local storage or an indirect
  function is refused, and `dlerror` gives the reason.
- C++ sources and thread-local variables are not supported in Linux shared
  libraries yet.

The host's loader opens the same files, for example through `ctypes`. The
[tests](../tests/c/test_linux_shared_library.py) check both.

For ownership boundaries and what each route proves, see
[C compilation and ownership](developer-reference.md#c-compilation-and-ownership-boundaries).

### Static object addresses

In the PCC C frontend, `__builtin_pcc_initializer_address()` represents
the relocated address of the 64-bit integer being initialized. It takes
no arguments and requires static storage. In an array of structures, each
field gets its own address after layout and designator ordering. A copy
still points to the original. The [relocation tests](../tests/c/test_c99_header_and_global_constants.py)
cover that distinction on an executable and target object files.

## 7. GNU extensions

In C, `__has_builtin` recognizes `__builtin_isfinite`, `__builtin_isinf`,
`__builtin_isnan` and `__builtin_signbit`. The [classification checks](../tests/c/test_classification_builtins.py)
exercise NumPy's original feature queries, signed zero and single evaluation.
Linux x86-64 retains x87 precision even for a finite `long double` larger than
the largest `double`. Passing a binary128 value on Linux arm64 or an x87
value on Windows GNU still requires backend support.

The owned path parses GNU `__attribute__` and `asm`. It honors
`aligned` (objects, members, records,
typedefs used to declare objects or members), `packed` (records, members,
bit-fields), integer `mode` (including on typedef and enum types), `weak`,
`constructor` and `destructor` (with priorities) on file-scope function
definitions. Attributes without semantic effect here (`noinline`, `unused`,
`format`, ...) are ignored. See `pcc/frontends/c/codegen/c_gnu_attributes.py`
for the complete attribute policy. `aligned` above one instruction on a function
is a reported gap.

On AArch64 a single `prfm` accepts one base-only `"Q"` memory input
and no outputs or clobbers. Data read and write hints support L1, L2 and
L3 KEEP and L1 STRM. For example, `asm volatile("prfm pldl2keep, %0" :: "Q"(*p++))`
advances the pointer once without reading the pointee. The same address
evaluation rule applies to `__builtin_prefetch` on every target.

On AArch64 `asm volatile("mrs %0, cntvct_el0" : "=r"(ticks))` reads the virtual
counter into a 64-bit integer.

An empty `asm` template evaluates each operand once and assigns tied inputs
to their outputs. On AArch64, one scalar `fmin` or `fmax` instruction can
use a write-only `"=w"` output and two `"w"` inputs. Use `%s` for three
`float` operands or `%d` for three `double` operands. Both numbered and
named references work. The instructions propagate NaNs and order negative
zero below positive zero.

```c
double maximum(double a, double b) {
    double out;
    __asm__("fmax %d0, %d1, %d2" : "=w"(out) : "w"(a), "w"(b));
    return out;
}
```

Any other template on AArch64 is assembled by pcc into a small function that
the statement calls. The template may have several instructions, numeric local
labels, alignment directives, named, matching and read-write operands, and the
constraints `r`, `w`, `Q` and `m`. The instructions are the ones listed in
`pcc/backend/arm64_asm_forms.py`. Immediate operands, templates that name a
symbol, and templates for other processors raise a compilation error. The
executed checks are
`tests/c/test_c_gnu_attributes.py`, `tests/c/test_c_gnu_asm.py`,
`tests/c/test_c_weak_functions.py` and `tests/c/test_c_constructor_attributes.py`.

## Variable-length arrays on Linux x86-64

The owned SysV x86-64 backend supports one-dimensional local variable-length
arrays. For example:

```c
int main(void) {
    int n = 3;
    int a[n];
    a[1] = 42;
    return a[1];
}
```

The array may be used in a later loop or across ordinary function calls.
It may also be declared inside a loop or nested block, or before a label that
code jumps back to. The stack pointer then returns to the arrays still in scope
before the declaration runs again and when control reaches the end of the
block, on AArch64 as well. A function that also calls `alloca` keeps all its
storage until it returns, so an array declared in its loop takes new storage in
every round.
See the [executed x86-64 stack and lifetime
checks](../tests/python/test_x86_64_dynamic_stack.py) and the
[array lifetime programs](../tests/c/test_c_variable_length_arrays.py) for the
supported boundary; this is not a claim about Win64.

## Callback return types in SSA

C17 6.7.6.3 permits a function to return a pointer to a function.
For `long long (*select_op(void))(int)`, the expression `select_op()(x)`
has type `long long`. The SSA builder resolves the prototype when a
caller uses it and keeps the parameter and return types for indirect
calls. An unused declaration in a header cannot prevent unrelated
functions in the same file from reaching SSA.

The [builder tests](../tests/c/test_ssa_builder.py) check the call types.
The [lowering test](../tests/c/test_ssa_lowering.py) executes both the
ordinary optimized program and a program lowered directly from SSA.
It checks the result above 32 bits and the size of the call expression.

## GNU statement expressions and PCC address behavior

In value context, a final array expression statement inside `({ ...; })`
decays to a pointer before an outer `sizeof`. This differs from `sizeof`
of a bare array. An explicit final `&array` retains a pointer to the array.

PCC also preserves the address of the final object in certain statement
expressions that GNU GCC rejects as operands of an outer `&`. These are
**PCC acceptance cases, not a GNU C portability guarantee**. This does not
extend a block-local object's lifetime. When an evaluated pointer must
survive the block, take the address of a still-live outer object *inside*
the block, for example `({ count++; &outer; })`.

The Linux x86-64 address suite keeps each such original C source for independent
owned ELF execution and for a real GNU rejection at its outer ampersand. A separate
legal control for each original must execute on both PCC and the same GCC.
`PCC_C_ORACLE` still chooses the normal reference driver (default: `cc`).
If that driver is not GNU GCC, set `PCC_GNU_C_ORACLE` to the actual GCC
driver for the GNU-specific tests. Failure to find GNU GCC, a crash or an
unrelated diagnostic is not a successful negative result.
