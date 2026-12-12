# Native Python descriptor and pipe checks

The following scope was exercised on Darwin arm64 with the self backend on
2026-12-12. The binary checks run with no Python on PATH. Their only dynamic
dependency is libSystem.

| Operation | Verified behavior | Boundary |
| --- | --- | --- |
| `os.read(fd, length)` | A positional read preserves embedded zeroes and advances the descriptor by the actual byte count. Zero-length reads, short reads, EOF, EBADF and negative length were checked. | The descriptor stays open. Callers own it. |
| `select.select([stream], [], [], timeout)` | A single descriptor or stream is returned unchanged when readable, including at EOF. The implementation uses the existing poll primitive. | Multiple descriptors, write lists and exception lists are explicitly unsupported. |
| `subprocess.Popen` with live pipes | Darwin file actions set cwd and redirect both streams. The child receives an explicit environment. Bytes were read from stdout and stderr before exit. Wait, repeated poll, termination and a post-reap kill were checked. | Use absolute executable and cwd paths, a string argument list, an explicit environment, `stdin=DEVNULL`, `stdout=PIPE`, `stderr=PIPE`, `bufsize=0` and `close_fds=True`. Drain both streams before waiting. Communication with input, timeout waits and buffered pipes are outside the profile. |

[Descriptor control](../tests/python/test_owned_read_ready.py) and
[child control](../tests/python/test_darwin_child_streams.py) contain the
actual programs and their CPython comparisons. With an admitted build, run
the two integration files under the repository validation policy. A checkout
without the matching runtime archive cannot certify native execution.

The Stage1 build uses `0258d7de0807e0bd1d8aa462b5a23fdb2e4e1adf`.
The pipe run selects the standard library of
`774de5408355029f7fdbc2ef11ff042f8d4d3e0f` through
`PCC_PY_STDLIB_ROOT`, keeping the compiler sources and verified runtime
archive together. The two changed providers are subprocess and its private
Darwin helper. A separately verified host PCC build also ran the programs
and the linked renderer's unmodified service module, including its reader
threads and child release. Neither the full language suite, a self-hosting
fixed point nor other platforms were tested by these checks.
