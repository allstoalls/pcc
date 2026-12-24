# Owned argparse implementation

`argparse.py` is CPython 3.15.3's `Lib/argparse.py` with one line changed:
pcc has no `lazy import`, so `_colorize` is imported eagerly.

`_colorize.py` is the part of CPython 3.15.3's `Lib/_colorize.py` that
`argparse` and `tokenize` use: the color names, the rules of `can_colorize`
and the `argparse`, `syntax` and `tokenize` theme sections. Its module
docstring lists the differences. Other theme sections are absent, so a
program that reads one gets an `AttributeError`.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/argparse.py` | 114307 | `4857acfc44ee2339b2ae856df66fadda22cf7a437395d9c792db7bf66998e154` |
| `Lib/_colorize.py` | 21205 | `d43930e23704a39ba9a4c554652b3776732537b81df46152487064adf9a50362` |

The Python Software Foundation license and the upstream license notices are
included in `argparse.LICENSE.txt`.

`tests/python/test_native_argparse.py` runs the same programs under CPython
and as native programs and compares their standard output, standard error and
exit codes. Translation is the identity: `gettext` in pcc loads no catalogs.
