# Owned queue implementation

`queue.py` is CPython 3.15.3's `Lib/queue.py`, unchanged. `_queue.py`, a C
module in CPython, has only `Empty` here, so `SimpleQueue` is the Python
version that `queue.py` defines for that case.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/queue.py` | 13506 | `5a368568f849096d4b619503389e3832a1a0b9a8c053f87e29da7f47db753a23` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` runs one program under CPython and as a
native program and compares the output.
