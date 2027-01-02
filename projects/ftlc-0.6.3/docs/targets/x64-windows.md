# Windows (x64)

Experimental.

- Output: a PE executable (unsigned, at a fixed address).
- `dlopen` and `dlsym` open DLLs ([shared-libraries.md](../shared-libraries.md)).
- Programs see POSIX, not `<windows.h>`; `long` is 8 bytes and `fork` fails.
- `long double` is the 80-bit type of x86-64 Linux, in 16 bytes (Microsoft's is 8 bytes).
- `__unix__` is defined and `_WIN32` is not.
- No `-S`, `ftlc run` or `--diff-opt`.
