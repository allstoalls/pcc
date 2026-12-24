# Owned asyncio implementation

`asyncio/` is CPython 3.15.3's `Lib/asyncio` on the runtime's own readiness
notifier. CPython replaces its `Future` and `Task` with a C module, and where
that module and the Python source disagree (an error's text, `InvalidStateError`
for an exception that is no exception), this package follows the C module,
because that is what a program sees.

`__main__`, `base_futures`, `base_subprocess`, `base_tasks`, `constants`,
`exceptions`, `graph`, `locks`, `log`, `mixins`, `proactor_events`,
`protocols`, `queues`, `sslproto`, `staggered`, `streams`, `subprocess`,
`taskgroups`, `threads`, `timeouts`, `tools`, `transports`, `trsock`,
`windows_events` and `windows_utils` are unchanged. Differences in the others:

- The loop waits with `pcc/runtime/py/py_asyncio_io_runtime.py` (kqueue, epoll
  or WSAPoll) instead of `selectors`. Every loop has a notifier of its own, so
  loops run in several threads, and `call_soon_threadsafe` wakes its loop
  through it instead of a socket pair. `io_waitset_backend()` names the
  interface; it is an extension of pcc.
- pcc has no global interpreter lock. What other threads schedule goes through
  a list with a lock, and the running loop of each thread is kept per thread.
- `ssl` and `sslproto` are imported by the first use of TLS, because `import
  ssl` takes as long as the rest of the package.
- The loop learns of a child's end from the kernel (`EVFILT_PROC` or a pidfd)
  or, without either, looks every few milliseconds. `preexec_fn` needs a process
  with one thread, as `os.fork()` does, so it fails once the default executor
  has run. Windows has no child processes and pipes here yet.
- `../_pcc_vthread_loop.py` has the loop that runs in a virtual thread, an
  extension of pcc; see `docs/virtual-threads.md`. `events.py`, `runners.py`
  and `tasks.py` keep the running loop, the current task and the current
  context per virtual thread for it.
- A signal's Python handler runs on the main thread and wakes the loop, so
  there is no wakeup file descriptor.
- The loop sets the hooks of asynchronous generators in `_pcc_async.py`, where
  `sys.set_asyncgen_hooks` sets them too, so that a program links the rarely
  used part of `sys` only when it names it. The finalizer gets an object that
  takes the body of the abandoned generator over.
- `PYTHONASYNCIODEBUG` turns debug mode on.

`import asyncio.tools` raises ImportError, and so does `asyncio.__main__`,
which imports it: they read the tasks of another process with
`_remote_debugging`, a C module that finds CPython's own structures in that
process's memory. A native program has none of them. `windows_events` and
`windows_utils` raise ImportError on every system but Windows, as in CPython.
On Windows they need `_overlapped`, which is absent, so the loop there is the
one of `unix_events` and there is no proactor loop.

What a program can still see of the difference between compiled code and an
interpreter:

- A generator expression written directly in a call such as `next(...)` or
  `list(...)` runs inside the calling function, so `sys._getframe()` and a call
  graph have no `<genexpr>` frame.
- A frame of source that `exec()` runs has no `f_generator` while it runs. It
  has one while its generator is suspended.
- The frame of a generator or coroutine that another thread runs shows the line
  of its last suspension, or its first line, and has no `f_back`.

Upstream SHA-256:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/asyncio/__init__.py` | 2413 | `8148552daea881e3b33639d6e9bdab0da2021367ab694ee0604431c33c16983f` |
| `Lib/asyncio/__main__.py` | 8440 | `48951daceebe910de89278eec8ee0d5b6537922b02844ad07963a2d6d3787a26` |
| `Lib/asyncio/base_events.py` | 82209 | `1b53c48cedae399a85fefdc4672f2176a64e0961f3d4f8127333aa6c2d83c395` |
| `Lib/asyncio/base_futures.py` | 1974 | `2f3798c4b82f5ac77647908b157c924f734f36871d98970e72849ea9a9a07856` |
| `Lib/asyncio/base_subprocess.py` | 10352 | `23578fd6d8647243b791583ef0c1bc997c3eef34250719e2544b04b82ff67aac` |
| `Lib/asyncio/base_tasks.py` | 2835 | `ef4d4340b9d0cfbc1d31f35cf6860015ffbc641ad27dfb9c2de86586c0b5a80e` |
| `Lib/asyncio/constants.py` | 1413 | `873fc2f9e66313c3c19c337269e704f204b59f9e91d6ecbec59f68335484d338` |
| `Lib/asyncio/coroutines.py` | 3657 | `c5b8563c88e343f3076630aa6545fc77c548ceefb76936a360d7895c13691753` |
| `Lib/asyncio/events.py` | 29555 | `62e2c619c38407309c0d2c98638642174ee7be5b874676c0225392fed4a00b0f` |
| `Lib/asyncio/exceptions.py` | 1752 | `a5971f88be14cd1417d59adf539ae48c5d818f95362a4e0eb00017e3690ab37b` |
| `Lib/asyncio/format_helpers.py` | 2727 | `c02f2f8c1e2508ddb2f8d8c1bef452be1f6b9a1d2a998b89a56d153e42a5f1ef` |
| `Lib/asyncio/futures.py` | 16964 | `32db1900d74514ed85f63d54e94d16636f5bfc5c797b2becd848b1891e3b93b1` |
| `Lib/asyncio/graph.py` | 8992 | `658ddca58a6b2f235020967077ac2bfcafe7f1d01720284cc801391c1b94cc6e` |
| `Lib/asyncio/locks.py` | 20832 | `db5d5c05a4b0d04ac1d6713198453162ee8d056c57c1016edf118572b36ed0b5` |
| `Lib/asyncio/log.py` | 124 | `80e4cc3ded4b138baba486519e7444801a23d6ac35f229d336a407a96af7e8d2` |
| `Lib/asyncio/mixins.py` | 481 | `8f4a3e16eca845ebfba422550cbcee7340ec8166d2bff6b750a8ed0de6b9ae3c` |
| `Lib/asyncio/proactor_events.py` | 36116 | `e753d41bb454b2494677aec7717878b6098563137977d326716c66fbe173645e` |
| `Lib/asyncio/protocols.py` | 6957 | `1d1b49988c338b4ef06e30f9e92d9db2e00080c341f0a3f573bb8312deb8aff6` |
| `Lib/asyncio/queues.py` | 10155 | `9ce87bf63f113509d479ea25fecd25a705766d750c304a180d1bff02a0fe6f6a` |
| `Lib/asyncio/runners.py` | 7491 | `d3b0765c4bd022dac4d101a034ba8c16b6e9c598e44d7b9d82b3239f3106fe65` |
| `Lib/asyncio/selector_events.py` | 50081 | `4791fd78e9813eb2d720aa11f0e42d760c1d7fa0a32437d37241f64bc3ec3f2e` |
| `Lib/asyncio/sslproto.py` | 34011 | `909f6cc3604bc4a56e545fe213788c7b30cc392c228c81bb37aa6c26d1737d13` |
| `Lib/asyncio/staggered.py` | 7271 | `43f4094830e6cfcf43e7aee410676f2aca6a4fd8e88e5b5355f7f07b291d1d35` |
| `Lib/asyncio/streams.py` | 28730 | `5c28e21deeeb5004673c3b9df284f1d44eabc760eb0c64e05828b273d244b05a` |
| `Lib/asyncio/subprocess.py` | 7811 | `ef851a80b151523692059852cd6dbda0bec1e3929674356efc219583ec27c339` |
| `Lib/asyncio/taskgroups.py` | 12499 | `af4dd9657a16874b90e6822205c947c78443b3c836110e5ed5a5459b2e58c2ef` |
| `Lib/asyncio/tasks.py` | 41180 | `13e92605362d5fe04c98ef51f8cbebc85fc463206a22cce42a566d51a1cea949` |
| `Lib/asyncio/threads.py` | 794 | `95877db9bf2c36ce9e630780ae145627f1401b95a9e8ee101b018df2898e8072` |
| `Lib/asyncio/timeouts.py` | 5989 | `58a2e73056fb265a17d92d712f76eedffd8d6231192716850dae0654dcff5ec6` |
| `Lib/asyncio/tools.py` | 11180 | `3132c84280be0f756238357dd34166b0b6fd634aa462e8e41ed36771ba44f4d0` |
| `Lib/asyncio/transports.py` | 10808 | `bfd414b25979e07b74081140bf91332957a9bf8b5aa5a0c7ff0d779d93eada21` |
| `Lib/asyncio/trsock.py` | 2475 | `c0eac37debcc51b702b808f6b7ed3e417343f5ff5f57125dad600a27eb082328` |
| `Lib/asyncio/unix_events.py` | 38661 | `c0570fb3eaf1e692e60279012020ce7cf086e578654557526c091b0fa022285b` |
| `Lib/asyncio/windows_events.py` | 33132 | `1ed7ed98c5c671437d351964297904c226433895ee5b79b236d59763f16f26d7` |
| `Lib/asyncio/windows_utils.py` | 5470 | `b9c40e077d5c00dd22a1058ffd3fad8e21c8753b0710f02d97ade7bfdad03493` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_asyncio_package.py` runs a program for each part under
CPython and as a native program; `test_native_asyncio_network.py` does so for
sockets and child processes and `test_native_asyncio_tls.py` for TLS.
