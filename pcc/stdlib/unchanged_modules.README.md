# Modules copied from CPython unchanged

These files are CPython 3.15.3's own. `quopri` finds no `a2b_qp` in pcc's
`binascii` and uses its Python code instead. `weakref` and `_weakrefset` stand
on pcc's own `_weakref`.

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/_weakrefset.py` | 3962 | `2dd7cb459d654fe78b00c5c47ee8e786c037ee77763304603f5e976dd62cbf81` |
| `Lib/colorsys.py` | 4062 | `65e3dfbf7bad61d4d7d7731a69dd7e75a347fd350d91327a51010a94e6fd2f1d` |
| `Lib/getopt.py` | 8091 | `f42eecb0e854a89b0c08d4c8c10930b49fbde0baea2bfcce9b23e797b7d10a38` |
| `Lib/graphlib.py` | 12482 | `905c5e625e19dd472d4e960518f51e640b7ee44788cab81cad5bc4a9baaa011b` |
| `Lib/nturl2path.py` | 2818 | `2d367c4edde6bdbb85c32a20afaec5a49b3979e8c423896fb41144f04e362f1b` |
| `Lib/optparse.py` | 60217 | `632248c623b68e40332762c27712154ec25cd34d3965a53e2d2f3286e89a10b3` |
| `Lib/quopri.py` | 7159 | `744ae69027b180e7155b8be70ea2bb264c2358f7ea4e3af986a215d4c743390f` |
| `Lib/reprlib.py` | 8064 | `b04872e10d76252e44eae50cc785eb0fe478491afc4d7f0825a93f82b2eaba5f` |
| `Lib/sched.py` | 6351 | `56588f00a68ef953014f41baf36e0dbb7ed7793f8aa883ebcb1a8bd3787c06a6` |
| `Lib/weakref.py` | 17893 | `2526b21ff722b7ad6defd5df81bf32889e3f08c52cdc11cc24d6cdae9e5417b3` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` checks the digests and compares
programs that use all of them, compiled, with CPython.
