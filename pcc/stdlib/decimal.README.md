# Owned decimal implementation

`decimal.py` is adapted from CPython 3.15.3's `Lib/_pydecimal.py`, the Python
version of the C module that `import decimal` gives in CPython. The module
docstring lists the places where the source differs. They follow the C module:
its error texts, its checks of context attributes and its order of signals.
The regular expressions became written-out parsers, because `re` was a large
part of the size of a program that uses `decimal`.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/_pydecimal.py` | 233146 | `917649061c5ca546fe06e5734f2f86412e44205b090a4df5e9aadf7b022cc46d` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

Differences from CPython's C module that a program can see:

- An inexact power is rounded in the context's rounding mode. The C module's
  can differ from it by one in the last digit, mostly in the modes other than
  the `ROUND_HALF_*` ones.
- When a trapped signal ends an operation, the flag `Clamped` of a zero result
  can be missing.
- An exponent beyond `MAX_EMAX` in the text of a number is kept, where the C
  module signals `InvalidOperation`.
- The module has `__all__`, and `__libmpdec_version__` is that of
  `_pydecimal.py`.
- `flags` and `traps` are a subclass of `dict`. Assigning an unknown key to one
  is not an error.
- A message that the interpreter makes says `Decimal` for `decimal.Decimal`,
  and wrong arguments are reported as for a Python function.

`tests/python/test_native_decimal_module.py` compares a native program with
CPython: conversions, errors, contexts, formats and random operations.
The oracle requires CPython's C-accelerated module at the pinned release.
If the host build lacks it, set `PCC_DECIMAL_ORACLE_PYTHON` to an absolute
path to a same-platform, same-architecture accelerated CPython executable.
