# Owned json implementation

`json/` is CPython 3.15.0's `Lib/json`. CPython runs most of it in C, and
where that C module and the Python source disagree (an error's text or
position), this package follows the C module, because that is what a program
sees.

Differences in the source:

- The regular expressions are written out as loops, so importing `json` does
  not compile any. `json.decoder.WHITESPACE`, `json.scanner.NUMBER_RE` and
  the other pattern objects do not exist.
- `JSONEncoder.encode` uses a one-shot encoder in Python where CPython has
  `_json.make_encoder`. `iterencode` keeps CPython's generators.
- `dumps` without an indent and `loads` first ask the runtime
  (`pcc_json_try_dumps` and `pcc_json_try_loads`). It handles only exact
  builtin values and valid documents. For anything else it declines before
  any Python code has run, and the package does the whole job. `dump` writes
  such a result with one `write` call.
- `json.decoder` keeps its table of constants in a `dict`, and the encoder writes
  `frozendict` values only when that builtin exists.
- `json.tool` and `python -m json` are absent.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/json/__init__.py` | 15446 | `4cc35eb04b789ce4890cffa944829c946e4c5dd032aaa6dc01f53449b250985a` |
| `Lib/json/decoder.py` | 13584 | `613ee26089a431ed2324210ce059f42d375dc30c46fcf96ae5275cb9108204ea` |
| `Lib/json/encoder.py` | 17116 | `2d3ded41ec1251b6334ee2d8a53b3fbb22a05202b7085636c749f99a38d00902` |
| `Lib/json/scanner.py` | 2482 | `b8ca5e22d0f8d6a9ade7574f3f7c9dfa9eea2f848a6c0123f96eb454112f854a` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_json_matches_cpython.py` compares the package with
CPython over random values, documents and options, and runs one program under
CPython and as a native program.
