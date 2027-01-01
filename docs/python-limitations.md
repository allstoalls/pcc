# Where a compiled program differs from CPython

This page lists what a program compiled by pcc does differently from CPython
3.15.3, checked on macOS arm64 with host pcc on 2026-12-25. An error is said
to be one; the rest are results that differ. The files and names of the
standard library, with the modules that are absent, are in
[the library's README](../pcc/stdlib/README.md), and native packages in the
[package status](compat/package-status.md).

pcc also goes further than CPython in places, such as the depth of recursion
that a program may reach. Those are not listed.

## Parameter annotations are contracts

A value that is not an instance of a parameter's annotated builtin type raises
TypeError when the function is entered, and an `int` passed to a `float`
parameter becomes a float ([how-to](python-howto.md#1-run-a-typed-function-fast)).
CPython runs both calls unchanged, and so does pcc for the modules of an
installed package and for a program compiled with `PCC_ANNOTATIONS=hints`.
A `bool` annotation, and a number type with the default None, are hints. An operator of a `str` or `int` subclass
whose result is not of the builtin's kind, such as a `__lt__` that returns a
string, has its result converted.

## Compiled code has no byte code

- A compiled function's code object has no `co_names`, `co_consts` or byte
  code. `FunctionType` takes it only with the globals of its own module.
  Assigning another `f.__code__` raises NotImplementedError.
- In a traceback, compiled frames have carets but no `colno` and
  `end_colno`. The variables of a compiled function that was left are gone,
  and `tb_frame.f_back` is None.
- The runtime's own report of an uncaught exception has no spelling
  suggestions.
- `sys._getframe` does not see a generator expression that is inlined into
  `next()` or `list()`. `f_locals` is an ordinary dictionary.
- Debuggers (`bdb`, `pdb`), `profile` and `trace` stop in and count the source
  that `exec` runs, not compiled functions.
- `inspect.getclosurevars` raises NotImplementedError.
- `.pyc` files hold pcc's own code objects, which CPython refuses, as pcc does
  CPython's.

## Source that `exec`, `eval` and `compile` take

- It can import the modules that are linked into the program and the source
  files on `sys.path`.
- Its code objects have no `co_linetable` and `co_stacksize`, `type(code)` is
  not `types.CodeType`, and `types.FunctionType` does not take one.
- The `gi_frame` of a generator that waits has only its code and first line.
  `sys._getframe(n)` in a compiled function does not count the frames that
  wait in `yield from` or `await`.
- For a debugger, a few `line` events differ where a nested comprehension
  covers several lines.
- A class statement raises NotImplementedError if the program has replaced
  `builtins.__build_class__`.

## Annotations

Compiled functions keep their annotations in a program that has code to read
them (`__annotations__`, `inspect.signature`, `help`). The functions of pcc's
own library keep theirs only in a module that reads them itself. The signature
of a compiled dataclass shows a field's `default_factory` itself, not
`<factory>`.

## Namespaces and imports

- `locals()`, `vars()` and `dir()` without arguments are not implemented in a
  generator or a coroutine. In a comprehension they lack the comprehension's
  own variables.
- Compiled code does not see a name written through `globals()`, `vars()` or a
  module's `__dict__` where the compiler knew the name's value. The same holds
  for a method of another module that `setattr` replaces under a computed name.
- The namespace of a class with annotations under `if`, `for` or `try` has an
  entry `__conditional_annotations__`, where CPython has a closure cell.
- `del sys.modules[name]` and another import run a linked module again; a C
  extension with single-phase initialization raises RuntimeError then.
- What a replaced `builtins.__import__` returns does not matter for a module
  that is linked.
- `import *` does not bind every name that its module binds conditionally.
- `sys.warnoptions` has what `PYTHONWARNINGS` says and nothing else: a compiled
  program has no `-W`. `sys._current_frames` has the calling thread alone.
- A builtin that the program replaces (`builtins.open = f`,
  `mock.patch("builtins.input")`) changes in the program's own modules, not in
  those of the standard library. The replacement must be visible in a text of
  the program: an assignment, or a call with a literal name such as
  `patch("builtins.NAME")`. `eval`, `exec`, `globals`, `locals`, `vars`, `dir` and
  `super` keep their meaning.

## Classes

- `complex`, `enumerate`, `filter`, `map`, `reversed`, `super` and `zip` as a
  base class are compile errors.
- A class whose fields had to be moved cannot also have a base from a C
  extension: this raises the lay-out conflict TypeError.
- `C.__bases__ = bases` raises NotImplementedError where the compiler does not
  see it (a computed attribute name), and for a class over a subscripted
  builtin such as `list[int]`. The new base cannot come from a C extension.
- A program can create about 65,000 classes in all. After that a class
  statement raises RuntimeError.
- `vars(cls)` lists decorated methods in another order. `Cls.__dict__` is not a
  live view.
- `staticmethod` and `classmethod` objects take no attributes, and a class's
  dictionary has a `property` for `functools.cached_property`.
- Slot descriptors cannot be replaced or deleted. A metaclass with a non-empty
  `__slots__` is not supported.
- `@final` does not set `__final__` on a class.
- `~True`, where the compiler knows the operand is a bool, gives the right
  number without the DeprecationWarning, and is a compile error as an argument.

## Virtual threads

- An `Event` or `Condition` made through a value (`make = threading.Event;
  make()`) or from a subclass blocks its carrier thread while it waits. A
  direct call and an imported name let the carrier run another thread.

## Single modules

- `stat` and `statistics` are CPython's files. Where CPython then
  takes a function from a C module that pcc does not have (`_stat`,
  `_statistics`), it stays a Python function, which binds as a method.
- The docstring of a function that CPython has in C can differ or be absent.
- `hashlib` has no `ripemd160`, `sm3` and `md5-sha1`, which CPython takes from
  OpenSSL.
- `io`: `tell()` of a text file is a plain offset, and the write buffer has
  4096 bytes.
- `decimal`: in 100,000 random operations, 55 results of transcendental
  functions differ from the C version in the last digit.
- `pyexpat` limits an estimate of what Expat would allocate, and has no
  `expat_CAPI`. Parsing runs at about 2 MB/s.
- `xml.etree.ElementTree` has the Python classes, because there is no
  `_elementtree`; the library's README lists what a program sees of that.
- `faulthandler` writes neither the C stack nor thread names.
- `socket` encodes a host name that is not ASCII only in a program that names
  `idna`, and has no Bluetooth or Hyper-V addresses.
- `asyncio.tools` and `python -m asyncio` raise ImportError, because they read
  the memory of another CPython process.
- On Windows, `subprocess` is a smaller implementation, and `mmap`, `ctypes`,
  `_multiprocessing`, `winreg`, `_wmi`, `winsound` and `_overlapped` are absent.
