# Owned logging implementation

`logging/__init__.py` and `logging/handlers.py` are CPython 3.15.0's files,
unchanged. `logging.config` is not here: it needs `socketserver` and
`configparser`. `SMTPHandler` and `HTTPHandler` import `smtplib` and
`http.client` when they send, and pcc has neither.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/logging/__init__.py` | 85443 | `2df2742d7132b43fcbcaa6f40c420e259130e5e8c7ad115e3764abccbe0b82d3` |
| `Lib/logging/handlers.py` | 63189 | `7637dcc2531d1c9dceebd357d4397c81e53907df92d278d4a1ab86fc27b8ff1d` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` runs one program under CPython and as a
native program and compares the output.
