# Owned queue implementation

`queue.py` is CPython 3.15.0's `Lib/queue.py`, unchanged. `_queue.py`, a C
module in CPython, has `Empty` and a `SimpleQueue` over a deque and a
semaphore, which `queue.py` exports.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/queue.py` | 13455 | `5c2a0057e95a12f5de3e5c7d3f8de747eaea7139a5eb64626f185d93f48f8b79` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` runs one program under CPython and as a
native program and compares the output.
