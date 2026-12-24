# Owned pickle implementation

`pickle.py` is a port of CPython 3.15.3's `Lib/pickle.py`. It reads and
writes CPython's pickle protocols 0 to 5. `_compat_pickle.py` is
`Lib/_compat_pickle.py` unchanged. The port differs in these places:

- The Python classes are the module's `Pickler`, `Unpickler`, `dump`, `dumps`,
  `load` and `loads`; there is no `_pickle` accelerator behind them. The names
  with an underscore refer to the same objects.
- `PickleBuffer` is a Python class over `memoryview`. Its `raw()` copies a
  buffer whose layout or format `memoryview.cast()` refuses.
- An object without a `__reduce_ex__` of its own is reduced by
  `_pcc_reduce.object_reduce()`, which answers what `object.__reduce_ex__()`
  answers in CPython. The runtime's `object.__reduce_ex__()`,
  `object.__reduce__()` and `object.__getstate__()` call the same module.
- `_codecs.py` holds the three functions that pickles name in that module.
- The opcode names in `__all__` are written out, and the command line
  interface is left out.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/pickle.py` | 70866 | `d4c01f696a404b966032c0ac3589b54f226ab76c447d127a4598e51737cbe1b7` |
| `Lib/_compat_pickle.py` | 8625 | `c05d6fe432dccba616ee61e61356d1ca796121c905bc7cc876a14722ee9acd4b` |

The Python Software Foundation license and the upstream license notices are
included in `tokenize.LICENSE.txt`.

`tests/python/test_native_pickle_format.py` compares the bytes with CPython's
for every protocol, on the host and in a native program.
