# Owned csv implementation

`csv.py` is CPython 3.15.0's `Lib/csv.py`, unchanged. `_csv.py` is a Python
port of the parser and writer that CPython implements in C: the same parser
states, quoting rules, dialect checks and error messages. A dialect's
read-only attributes are properties, so assigning one raises
`AttributeError` with a property's message.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/csv.py` | 20509 | `7588c062d28be62a6430a6e5e45b0bcfc5dcadb6b0f7557f4366f3af716438d4` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` compares `_csv.py` with CPython's `_csv`
over random dialects, lines and rows, and runs one program under CPython and
as a native program.
