# pcc for Python — How-To

Short recipes for common tasks. Each is end-to-end tested under
`tests/py_corpus/phase[1-4]/`.

---

## 1. Run a typed function fast

Stay fully annotated to avoid the CPython fallback.

```python
def mandelbrot(cx: float, cy: float, n: int) -> int:
    x: float = 0.0
    y: float = 0.0
    i: int = 0
    while i < n:
        if x * x + y * y > 4.0:
            return i
        x2: float = x * x - y * y + cx
        y = 2.0 * x * y + cy
        x = x2
        i = i + 1
    return n


def main() -> None:
    print(mandelbrot(-0.5, 0.5, 100))


main()
```

Annotations are contracts. A parameter annotated with exactly one builtin
type — `str`, `int`, `bytes`, `bytearray`, `list`, `dict`, `tuple` or `set`,
with or without element types, and the `typing` names `List`, `Dict`, `Tuple`
and `Set` — is checked when the function is entered. An instance of that type
or of a subclass passes. None passes when the default is None, and
`Optional[str]` or `str | None` admits None. Any other value raises
TypeError, where CPython would run the body with it:

```python
def shout(text: str) -> str:
    return text.upper()


shout(5)  # TypeError: shout() argument 'text' must be str, not int
```

An instance of a `str` or `int` subclass keeps its class's behavior in the
body: its methods and operators answer, as in CPython. Where the body expects
the builtin's result, an override's result is converted: a comparison or a
predicate such as `startswith` gives the result's truth, and an `int` operation
or count gives its `__index__`, which raises TypeError for anything else. A
`list`, `dict` or `set` subclass instance answers with its own methods as well.
A `tuple`, `bytes` or `bytearray` subclass instance passes the check, but the
body does not yet call its overrides. The same types may be assigned to an
annotated name or field: `rules: dict = defaultdict(list)` keeps the
`defaultdict`.

A float argument of an `int` parameter raises the same TypeError at the call
instead of being truncated. An `int` argument of a `float` parameter becomes a
float, so `type(x)` in the body is `float` where CPython reports `int`, and an
argument that is no number raises TypeError.

A `bool` annotation is a hint, and so are `int` and `float` on a parameter whose
default is None: the parameter holds the object that the caller passed. A
function annotated `-> bool` gives the object that it returns, except where
every `return` is a test, such as a comparison or `not x`. The generated
`__init__` of a dataclass stores any object in any field.

A return annotation is a hint too: a function annotated `-> str` that returns 3
returns 3. `-> float` gives a float for an integer and raises TypeError for
what is no number. Where a local variable holds the result of a function
annotated `-> int`, arithmetic on it takes an integer, and a float raises
TypeError. For a machine integer, a value class or a C function the annotation
is the layout of the result, and a value of another type is an error.

The annotation of a variable is a hint: `x: str = 3` leaves 3 in `x`, as in
CPython, and the name then holds any object. For a machine integer or a value
class it is the layout, and a value of another type is an error.

An installed package was written for CPython, which never looks at these
annotations. In the modules of a package site all of them are hints: a
parameter, a result, a variable and a field hold whatever object they are
given, and its own operations answer, at the speed of code without annotations.
A module that imports `pcc` keeps its contracts. `PCC_ANNOTATIONS=hints`
compiles every module of the program in this way, as an application needs
whose annotations were never checked, and `PCC_ANNOTATIONS=contracts` no
module. pcc's own library is not affected.

An annotation naming a class is a hint and is not checked. Any object passes,
and its own attributes, properties and methods answer, as in CPython. A field
annotated `int`, `float` or `bool` can hold None or another object, and stays
that object when it is compared with None, printed, returned from a function
without a return annotation or stored in a container. Arithmetic or a comparison
on a `float` field, or on a number read through such a hint, needs a machine
number: any other type raises TypeError there, also for `==`. An `int` field of
`self` is not checked yet: one that holds another type reads as zero where a
machine integer is needed, such as an index.

A `__setattr__` or `__delattr__` that a class defines, inherits or gets later
runs for every store and delete of an instance attribute, `self.name = value` in
the class's own methods included, and one on the metaclass runs for the class's
attributes. `object.__setattr__(obj, name, value)` and `super().__setattr__`
store past it, as in CPython. An annotated field of such a class is read as an
ordinary object, because the hook can store a value of another type.
A property or another data descriptor that the class or a subclass has under the
name of a field answers for that field, also when it is added later.
`@dataclass(frozen=True)` installs both methods, so a store from outside the
class raises `dataclasses.FrozenInstanceError` too.
A class whose `__bases__` the program assigns gets its method resolution order
again, and its instances follow, as in CPython. The compiler has to see the
assignment (`C.__bases__ = (B,)`, `setattr(C, "__bases__", bases)`): one with a
computed attribute name raises `NotImplementedError`.

The names of `typing` are resolved at compile time to objects like CPython's.
A `TypeAlias` is its value, and calling a `TypedDict` class makes a dict.
Source that `exec` runs can import `typing` if the program imports it too.
The module can be used as a value too (`getattr(typing, name)`), which links all
of its names.
`frozenset` parameters and the fields a dataclass `__init__` takes are not
checked.

---

## 2. Read a stdlib value

```python
import sys

def main() -> None:
    print(sys.platform)

main()
```

pcc auto-links libpython; any `import` triggers it.

---

## 3. Call a stdlib function

```python
import math

def main() -> None:
    print(math.pow(2.0, 10.0))
    print(math.sqrt(16.0))

main()
```

Scalar args (int / float / str) get marshalled to CPython
`PyObject *`; the result is tagged as a CPython value and
`print(...)` converts to pcc-native str.

---

## 4. Handle an exception

```python
def main() -> None:
    try:
        raise ValueError("bad input")
    except ValueError as e:
        print("caught")
        print(str(e))

main()
```

---

## 5. Define a class with properties

```python
class Temperature:
    def __init__(self, celsius: int) -> None:
        self._celsius = celsius

    @property
    def celsius(self) -> int:
        return self._celsius

    @celsius.setter
    def celsius(self, v: int) -> None:
        self._celsius = v


def main() -> None:
    t = Temperature(20)
    print(t.celsius)
    t.celsius = 30
    print(t.celsius)


main()
```

---

## 6. Overload arithmetic + comparison

```python
class Money:
    def __init__(self, amount: int) -> None:
        self.amount = amount

    def __add__(self, other: "Money") -> "Money":
        return Money(self.amount + other.amount)

    def __lt__(self, other: "Money") -> bool:
        return self.amount < other.amount


def main() -> None:
    a = Money(100)
    b = Money(50)
    c = a + b
    print(c.amount)
    print(a < b)


main()
```

---

## 7. Use `with open(...)` / any context manager

Works for CPython-backed context managers (happy-path exit; exception
propagation through `__exit__` is a pending gap).

```python
import io

def main() -> None:
    with io.StringIO() as buf:
        buf.write("hello")
        print(buf.getvalue())

main()
```

---

## 8. Iterate a CPython iterable

```python
import os

def main() -> None:
    for entry in os.listdir("."):
        print(entry)

main()
```

---

## 9. Module-level constants

```python
PI: float = 3.14159
MAX: int = 100
NAME: str = "pcc"


def main() -> None:
    print(PI)
    print(MAX)
    print(NAME)


main()
```

---

## 10. Emit LLVM IR for debugging

```bash
python -m pcc myfile.py --emit-llvm -o myfile.ll
cat myfile.ll | head -40
```

For benchmark + acceptance of the whole corpus:

```bash
python tests/py_corpus/run_pcc.py --bench
```

---

## 11. Install a uv project's locked dependencies (numpy included)

`pcc sync --locked` projects the project's `uv.lock` into a pcc-native
environment under `.venv/.pcc`; uv itself still resolves and writes the lock.
It needs the native `pcc1` shipped in the pcc wheel.

```bash
uv add numpy              # uv writes uv.lock (format 1, revisions 0-5 accepted)
uv run pcc sync --locked  # downloads each locked artifact and checks its sha256
```

For every locked package, a pcc-native or pure-Python wheel is preferred;
otherwise the locked sdist is built from source. All numpy wheels on PyPI
target the CPython ABI, so `uv add numpy` builds numpy 2.4.4 from its sdist.
A local registry or `find-links` archive (`sdist = { path = ... }`) is hashed
when the lock is projected and its snapshot is checked again before the build.
Dependency groups are installed only when named with `--group`; default
groups recorded by revision 5 are not applied.

Building numpy from source still goes through Meson. The executed path today
uses the host Meson/ninja build (`pcc pip`'s `host` build mode); the owned mode
stops before Meson with `PCC-PKG-OWNED-BUILD-TOOL-REQUIRED`. The numpy C++
sources, Cython modules and C-extension base classes are open gaps; see
`docs/status.md` for the current frontier.
