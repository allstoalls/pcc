# Random numbers

`random.py` is CPython 3.15.3's `Lib/random.py` up to its test program and
command line, which need `argparse`. `_random.py`, a C module in CPython, is
a Python port of its Mersenne Twister: the same seeds give the same numbers.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/random.py` | 37742 | `5b72e94b8e702cc2f9081cfcd6ddd3d2a7e0d6d9f1cbc7b8f3572160eb12d178` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` compares seeded sequences of a
compiled program with CPython's.
