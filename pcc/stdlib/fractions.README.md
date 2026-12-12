# Owned fractions implementation

`fractions.py` is a port of CPython 3.15.0's `Lib/fractions.py` (the Go
frontend's exact untyped constants need `Fraction` inside native pcc1). It
imports no host `fractions` module and keeps CPython's public behavior; the
module docstring lists the places where the source differs for pcc-native
compilation (written-out string and format-specification parsers instead of
`re`, written-out forward and reverse operators instead of
`_operator_fallbacks`, and int, float and complex named next to the
`numbers` ABCs).

Upstream SHA-256 (CPython 3.15.0 `Lib/fractions.py`, 41453 bytes):
`0beea8be61f7b93f7a7faa14bb822505ea708977e101e654e22a64555e34c877`.

The Python Software Foundation license and the upstream license notices are
included in `fractions.LICENSE.txt`.

`tests/python/test_native_fractions_stdlib.py` checks it operation by
operation against CPython, exceptions included, on the host and in a native
program. This is not a claim of `numbers` registration for the builtin types
or of `decimal.Decimal` arithmetic.
