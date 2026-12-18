# Owned tokenize implementation

`token.py` is CPython 3.15.0's `Lib/token.py` unchanged. `tokenize.py` is
CPython 3.15.0's `Lib/tokenize.py` with three changes:

- pcc has no `lazy import`, so `_colorize` is imported eagerly;
- `tokenize.open` detects the encoding and then opens the file with the
  builtin `open` in text mode, because pcc has no `io.TextIOWrapper` over a
  binary file yet; the file reads, and reports `name`, `mode` and `encoding`,
  as CPython's does;
- `_get_token_colors` returns a `dict`, because pcc has no `frozendict`.

`_tokenize.py` stands in for CPython's C module `_tokenize`
(`Python/Python-tokenize.c` over `Parser/lexer`): a Python implementation of
its `TokenizerIter` that yields the same tuples and raises the same
`SyntaxError`, `IndentationError` and `TabError`. Only the form `tokenize`
uses exists, the one with `extra_tokens=True`.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/tokenize.py` | 23365 | `3253bdce27b31649cc31c04e9bae6a74f5a59abd89077153f405aa77c792dfcb` |
| `Lib/token.py` | 2584 | `61d4270311099c8a0c0b2e45fb363fd1c4e347a720bcc25f682b63dc28c34234` |

The Python Software Foundation license and the upstream license notices are
included in `tokenize.LICENSE.txt`.

`tests/python/test_native_tokenize.py` runs the same programs under CPython
and as native programs and compares what they print.
