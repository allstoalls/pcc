# Owned regular expressions

The `re` package is CPython 3.15.0's `Lib/re`. `_sre.py` stands in for the C
module `_sre`; the matching engine is
`pcc/runtime/py/freestanding_sre_engine.py`, a port of `Modules/_sre/sre_lib.h`
that runs the same compiled code arrays, and
`pcc/runtime/py/py_sre_runtime.py` is its entry from Python objects.

| File | Bytes | Upstream SHA-256 | Change |
| --- | --- | --- | --- |
| `Lib/re/__init__.py` | 18511 | `4884aa60c267974b51e372b547bf13dc0315d7d75fe1f2a9ebd01ddfed24a14b` | `RegexFlag` is an `int` subclass with its own operators and `repr`, because pcc compiles no `enum.IntFlag`; `Pattern` is not registered with `copyreg` |
| `Lib/re/_parser.py` | 40327 | `a3ae4b5e8442b39d82ac611a11bec6a7367fb47a95b3b5bceaee6e7e9c39883a` | none |
| `Lib/re/_casefix.py` | 5444 | `1b12d9136f23db6c3f6f26053fefc15ca964b886838c7b9c1fabf8d2efc1e5c8` | none |
| `Lib/re/_compiler.py` | 26861 | `170f7ff5432b78cdcd2227a01cf8e42110d2184426ebea7395177e9fe7b088ea` | `_bytes_to_codes` builds the words without `memoryview.cast` |
| `Lib/re/_constants.py` | 6036 | `42253b3181b81aad6c46392f44a0ab26dcfa31feea411296f43ba16616a1ab0b` | the opcode names are written out instead of being added to `globals()` |

The Python Software Foundation license and the upstream license notices are
in `re.LICENSE.txt`. The files of `Lib/re` keep Secret Labs' copyright notice,
and `_sre.py` and `freestanding_sre_engine.py`, ported from `Modules/_sre`,
carry the notice of `sre.c`.

Not supported: `\N{...}`, because `unicodedata.lookup` has no name table yet.
