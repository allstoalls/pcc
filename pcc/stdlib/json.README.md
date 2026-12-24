# Owned json implementation

`json/` is CPython 3.15.3's `Lib/json`. CPython runs most of it in C, and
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
- `json.tool` and `json.__main__` are CPython's, unchanged.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/json/__init__.py` | 15444 | `3b7308615a92caffff6702149d2a1f79c5f17997e0f3bcf63ca223396d4c694f` |
| `Lib/json/decoder.py` | 13588 | `19e7d9c023281775e329818263fe393e50422c2d666893d123d45526f56ad3a4` |
| `Lib/json/encoder.py` | 17115 | `6211733141ce156c90ceb3aa7c34ddbaf7ed3b3ee67d6934ee837f43992fe49c` |
| `Lib/json/scanner.py` | 2482 | `b8ca5e22d0f8d6a9ade7574f3f7c9dfa9eea2f848a6c0123f96eb454112f854a` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_json_matches_cpython.py` compares the package with
CPython over random values, documents and options, and runs one program under
CPython and as a native program.
