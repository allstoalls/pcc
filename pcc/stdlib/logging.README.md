# Owned logging implementation

`logging/__init__.py` and `logging/handlers.py` are CPython 3.15.3's files,
unchanged, and so is `logging/config.py`, which
[`unchanged_modules.README.md`](unchanged_modules.README.md) lists. A class that
a configuration names by its dotted path has to be linked, so the program must
import its module. `SMTPHandler` and `HTTPHandler` import `smtplib` and
`http.client` when they send, and pcc has neither.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/logging/__init__.py` | 85650 | `87a1907cd9081e07c3a92e678015f94cd77acb2fe8987b70a4d589bcf89338ea` |
| `Lib/logging/handlers.py` | 63763 | `8fc0fdbc9019fcbfdfc3c9c1aed3421c7bd7b8517e029979efabb9175330423a` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` runs one program under CPython and as a
native program and compares the output.
