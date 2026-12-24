# Native Python descriptors, pipes and child processes

`os.read`, `select`, `selectors` and `subprocess` follow CPython 3.15.3 in a
native program. `selectors.py`, `subprocess.py` and `tempfile.py` are
CPython's own files; [the module table](../pcc/stdlib/README.md) names the
Python ports of the C modules below them.

| Module | What it does natively | Boundary |
| --- | --- | --- |
| `os.read(fd, length)` | Reads up to `length` bytes, keeps embedded zeroes, reports EOF as `b""` and errors as `OSError`. | The descriptor stays open. The caller owns it. |
| `select` | `select`, `poll` and `kqueue` on macOS, `select`, `poll` and `epoll` on Linux, `select` for sockets on Windows. A wait that a signal interrupts continues with the time that is left. | The Linux and Windows functions have been compiled and not run. |
| `subprocess` | `Popen`, `run`, `check_output`, `communicate` with several pipes, timeouts, `cwd`, `env`, `pass_fds`, `start_new_session` and `preexec_fn`, over `_posixsubprocess.fork_exec`. | `preexec_fn` needs a program with one thread. Windows has a smaller module of pcc's, without `_winapi`. |

The programs that are compared with CPython are the
[select](../tests/python/test_native_select_module.py),
[child stream](../tests/python/test_darwin_child_streams.py) and
[library](../tests/python/test_native_library_ports.py) tests.
