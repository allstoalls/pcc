# pcc/stdlib — native-compilable stdlib replacements

Programs that pcc compiles take the standard library from here, so neither
they nor pcc's self-host binary depend on CPython's. A module is

- CPython's own file, unchanged where pcc compiles it as it is
  ([the list](unchanged_modules.README.md)),
- a Python port of what CPython writes in C, or
- a small module over functions of the runtime.

A wheel holds these modules compiled for its target, so a program links them
and compiles only its own
([rules](../../docs/compiler-cache-retention.md#the-compiled-standard-library)).
A program holds only the modules it can reach. Imports in code that few
programs run are listed in `pipeline_dependency_closure.py`, with the names
that bring them back.

## Modules

| Module | Status | Notes |
|---|---|---|
| `builtins` | finite port | Live module namespace with core constants, callable values and type objects for dynamic attribute lookup; the builtins that `site` adds (`_pcc_site`, `_pcc_site_texts`) |
| `sys` | partial | everything but the frames and exceptions of other threads and the allocator's statistics. `meta_path`, `path_hooks` and `path_importer_cache` are there in a program that names one of them (`_imp`). `settrace`, `setprofile`, `sys.monitoring` and `call_tracing` see the source that `exec` runs; compiled code gives no events, and a program without `compile`, `eval` or `exec` gets `NotImplementedError` (`_pcc_watch`). Lazy import modes, asyncgen hooks and coroutine origins can be asked for and switched off; switching one on raises `NotImplementedError` (`_sys_tools`). Programs link these when they name them |
| `compile`, `eval`, `exec` | port | `_pcc_eval` parses (`_ast_parser`), compiles (`_pcc_symbols`, `_pcc_compile`) and runs source text with CPython's modes, flags, `optimize`, warnings and SyntaxErrors; `_pcc_frames` gives frames and tracebacks of the running source, `_pcc_watch` its trace, profile and monitoring events, `_pcc_jumps` a debugger's jumps. `_pcc_tree` checks and copies an `ast` tree that `compile` gets and folds the constants of an optimized one. The module's docstring lists what is missing |
| `os` | port | CPython 3.15's `Lib/os.py` over `posix`. `spawnv` and `popen` start their program in the runtime and do not import `subprocess`. A program holds the rare parts (`_os_programs`, `_os_fwalk`, `_os_generic`) when it may name one of their functions ([rule](../frontends/python/pipeline_os_links.py)). |
| `posix` | port | CPython's `posixmodule.c` in Python over numbered system calls (`_posixcall`), with the names and values of macOS (`_posix_darwin`) or Linux (`_posix_linux`). `_posix_system` and `_posix_programs` are linked like the rare parts of `os`. No `extern` of a C library on Linux. |
| `nt` | finite port | The Windows functions of `os` that the runtime has. `dup`, `pipe` and `rename` raise `NotImplementedError`; the others of CPython's are absent. |
| `errno` | complete | CPython's names and numbers for macOS, Linux and Windows |
| `posixpath`, `ntpath`, `genericpath` | port | CPython 3.15's files; `expandvars` scans the text without `re`, and `commonprefix` warns without `warnings` |
| `stat` | port | CPython 3.15's file, with the reparse tags of Windows in it, which CPython has in `_stat` |
| `platform` | port | CPython 3.15's file. On Windows the version comes from the system call, not from the `ver` command |
| `pwd`, `grp` | port | macOS: the re-entrant functions of libSystem. Linux: `/etc/passwd` and `/etc/group`, without other name services. |
| `io`, `_io` | port | CPython 3.15's `Lib/io.py`, see `unchanged_modules.README.md`, over a Python `_io`. The position that a text file's `tell()` gives is a plain offset, not CPython's cookie |
| `asyncio` | port | CPython 3.15's `Lib/asyncio` on kqueue (macOS arm64), epoll (Linux x86_64 and arm64) or WSAPoll (Windows x86_64); see `asyncio.README.md` for what is absent. [Programs for each part](../../tests/python/test_native_asyncio_package.py) are compared with CPython; [stream tests](../../tests/python/test_native_asyncio_nonblocking_streams.py) cover readiness, backpressure, close and refused connections. |
| `re` | port | CPython 3.15 `Lib/re` over `_sre.py` and a port of the `_sre` engine; see `re.README.md` |
| `argparse`, `_colorize` | CPython's file | see `unchanged_modules.README.md` |
| `colorsys`, `getopt`, `graphlib`, `nturl2path`, `optparse`, `quopri`, `reprlib`, `sched` | port | CPython 3.15's files, unchanged; see `unchanged_modules.README.md` |
| `random`, `_random` | port | CPython 3.15 `Lib/random.py` without its test program and command line, over a port of the Mersenne Twister; see `random.README.md` |
| `marshal` | port | Format version 6. The code object of source that `compile` read is written in pcc's own instructions, which CPython cannot read. That of CPython or of a compiled function raises `NotImplementedError` |
| `ipaddress`, `queue` | port | CPython 3.15's files, unchanged; see `ipaddress.README.md` and `queue.README.md` |
| `_queue` | port | `SimpleQueue` and `Empty`, for `queue` |
| `csv`, `_csv` | port | CPython 3.15 `Lib/csv.py` over a Python `_csv`; see `csv.README.md` |
| `zlib`, `_bz2`, `_lzma`, `_zstd` | port | CPython's C modules in Python over libz, libbz2, liblzma and libzstd, opened when the module is imported. `zlib` imports without its library; the others raise `ImportError`, as CPython built without them. |
| `socketserver`, `http`, `urllib`, `wsgiref`, `ftplib`, `poplib`, `imaplib`, `smtplib` | port | CPython 3.15's files, unchanged; see `unchanged_modules.README.md`. `_scproxy`, the proxies of the system's settings on macOS, is a Python port. |
| `_pcc_url_client` | provider | The download client of pcc's own package tools over libcurl, which links neither `http` nor `ssl` |
| `socket`, `selectors`, `ssl` | port | CPython 3.15's files, unchanged; see `unchanged_modules.README.md` |
| `_socket`, `select` | port | CPython's C modules in Python over the system's calls, with the names and values of macOS, Linux or Windows. A program that looks up host names outside ASCII has to name the `idna` codec |
| `_ssl` | port | CPython's `_ssl.c` in Python over the system's OpenSSL 3 (on macOS that of Homebrew or MacPorts), opened when the module is imported. Without the library, and always on Windows, `import ssl` raises `ImportError`, as CPython built without it does |
| `gzip`, `bz2`, `lzma`, `compression` | port | CPython 3.15's files, unchanged; see `unchanged_modules.README.md` |
| `tarfile`, `zipfile`, `zipapp`, `shutil` | port | CPython 3.15's files, unchanged; see `unchanged_modules.README.md`. `zipfile.PyZipFile.writepy` stores what `py_compile` writes |
| `logging`, `logging.handlers`, `logging.config` | port | CPython 3.15's files, unchanged; see `logging.README.md` |
| `tokenize`, `token` | port | CPython 3.15 `Lib/tokenize.py` and `Lib/token.py` over a Python `_tokenize`; see `tokenize.README.md` |
| `codecs`, `_codecs`, `encodings` | port | CPython 3.15's files, see `unchanged_modules.README.md`, over a Python `_codecs`; a program holds the encodings that it names |
| `warnings`, `_py_warnings`, `_warnings` | port | CPython's files, see `unchanged_modules.README.md`, over a Python `_warnings`. `sys.warnoptions` has what `PYTHONWARNINGS` says. A program that only calls `warn` links no `re`: `filterwarnings` does |
| `linecache` | port | CPython 3.15.3's `Lib/linecache.py` without `os` and `tokenize`; its header lists the differences |
| `importlib`, `runpy`, `pkgutil`, `zipimport`, `site` | port | CPython 3.15's files over the port `_imp`; only `runpy` has an addition, which runs the program's own module under another name. A linked module is found by `_imp.LinkedImporter` and runs its compiled code; `PathFinder` finds source files on `sys.path` while the program runs, and `_pcc_eval` runs them. A program links `_pcc_eval`, `zipimport` and the import system itself when its text asks for them ([rule](../frontends/python/pipeline_import_links.py)); without them an import of a linked module does not use importlib. `reload` of a linked module runs its compiled code again, not a changed file. The code of an imported source file is kept in `__pycache__` under pcc's own tag (`x.pcc-315.pyc`) and magic number; `sys.dont_write_bytecode` and `PYTHONDONTWRITEBYTECODE` stop that |
| `heapq`, `_heapq` | port | CPython's `Lib/heapq.py`, see `unchanged_modules.README.md`, over a Python `_heapq` |
| `concurrent.futures` | CPython's files | see `unchanged_modules.README.md`. Its executors link only when a program names them; `ProcessPoolExecutor` needs `multiprocessing` |
| `json` | port | CPython 3.15's `json` package; see `json.README.md`. `json.tool` is CPython's file |
| `math` | complete | Modules/mathmodule.c in Python over pcc's own libm; `fma` works on exact integers |
| `functools` | port | CPython 3.15.3's `Lib/functools.py` joined with what `_functools` does; its header lists the differences |
| `contextlib` | port | CPython 3.15.3's `Lib/contextlib.py`; its header lists the differences. A `with` over a generator with a static `@contextmanager` is lowered by the compiler |
| `_pcc_breakpoint` | provider | `sys.breakpointhook` with `$PYTHONBREAKPOINT`; a program that names `breakpoint` holds it and `pdb` |
| `_pcc_type_parameters` | provider | The type parameters and aliases of source that `_pcc_eval` runs |
| `_symtable` | port | The compiler's symbol tables for `symtable`, from `_pcc_symbols` |
| `_pcc_async` | provider | Async generator objects and the builtins `aiter` and `anext`; the compiler adds it to programs that need it |
| `_pcc_exception_groups` | provider | The builtins `BaseExceptionGroup` and `ExceptionGroup` and the run-time part of `except*`; the compiler adds it to programs that use them |
| `_pcc_frozendict` | provider | The builtin `frozendict` of CPython 3.15; the compiler adds it to programs that name it |
| `_pcc_sentinel` | provider | The builtin `sentinel` of CPython 3.15; the compiler adds it to programs that name it |
| `itertools` | port | The iterator classes of CPython 3.15.3's `Modules/itertoolsmodule.c` in Python. A call with wrong arguments names `itertools.count.__new__()` where CPython names `count()` |
| `collections` | port | `Counter`, `ChainMap`, `UserDict`, `UserList` and `UserString` of CPython 3.15.3; `OrderedDict`, `defaultdict` and `deque`, C classes in CPython, are Python classes. `namedtuple` builds its class as CPython's does |
| `copyreg` | port | CPython 3.15.3's [`Lib/copyreg.py`](https://github.com/python/cpython/blob/v3.15.3/Lib/copyreg.py), unchanged. Covers reducer registration and extension codes. [License and notices](tokenize.LICENSE.txt). |
| `pickle`, `_compat_pickle` | port | CPython 3.15 `Lib/pickle.py` and `Lib/_compat_pickle.py`: protocols 0 to 5, `Pickler`, `Unpickler` and `PickleBuffer`; see `pickle.README.md` |
| `decimal` | port | CPython 3.15 `Lib/_pydecimal.py` with the results and messages of the C module; see `decimal.README.md` |
| `array` | port | `array` with every type code of CPython 3.15, over a bytearray; `memoryview(a)` shares its items. Not safe to resize while another thread uses it. |
| `fractions` | port | CPython 3.15 `Fraction`; see `fractions.README.md` |
| `pathlib` | CPython's files | see `unchanged_modules.README.md`. `as_uri` and `from_uri` bring `urllib.request` with them |
| `unittest`, `unittest.mock` | CPython's files | see `unchanged_modules.README.md`. A module on the command line (`python -m unittest name`) is one that the program was linked with |
| `mailbox` | CPython's file | see `unchanged_modules.README.md` |
| `msvcrt` | platform boundary | compile-owned Windows import; non-Windows import parity and unowned CRT operations fail closed |
| `__future__` | copy | CPython 3.15 `Lib/__future__.py`, unchanged; bound by `import __future__` (a `from __future__` import stays a compiler directive) |
| `unicodedata` | port | Every function of CPython's module over the tables of Unicode 17.0.0, with `ucd_3_2_0` |
| `pyexpat`, `xml.parsers.expat` | port | Modules/pyexpat.c and the Expat 2.11.0 below it in Python (`_expat`, `_expat_scan`, `_expat_roles`); `xml.parsers.expat` is CPython's file. Handlers, positions, errors, encodings, entities and the limits on their expansion are Expat's. `SetAllocTrackerActivationThreshold` and `SetAllocTrackerMaximumAmplification` limit an estimate of what Expat would allocate, so the byte where a document is refused can differ. There is no `expat_CAPI` |
| `xml`, `plistlib` | CPython's files | see `unchanged_modules.README.md`. There is no `_elementtree`, so `xml.etree.ElementTree` uses its Python classes: some errors have other texts, `Element.keys()` and `items()` return views instead of lists, an `Element` takes any attribute, `TreeBuilder.close()` refuses a tree without an element, and parsing is slower. `xml.sax.saxutils` imports `urllib` lazily |
| `hashlib`, `_hashlib`, `_blake2` | port | Every digest is Python code of pcc's own; no OpenSSL. `ripemd160`, `sm3` and `md5-sha1`, which CPython takes from OpenSSL, are absent |
| `time` | port | Modules/timemodule.c in Python over the clocks and the time zones of the system |
| `threading` | port | CPython 3.15's file over native threads; its header lists the differences. Direct calls such as `threading.Event()` make the runtime's own objects, whose types are `threading`'s and `_thread`'s classes. The trace and profile hooks see the source that `exec` runs in the thread. |
| `atexit` | finite port | `register`, `unregister`, `_clear`, `_ncallbacks`, `_run_exitfuncs`; the functions run after the threads are joined. |
| `_thread` | finite port | Thread handles, locks, `start_new_thread`, `start_joinable_thread` and `_local` over native threads. No `interrupt_main`, `get_native_id` or stack sizes. |
| `resource` | port | macOS and Linux, with `prlimit` on Linux |
| `fcntl`, `termios` | port | macOS and Linux |
| `tty`, `pty` | CPython's file | see `unchanged_modules.README.md`; macOS and Linux |
| `_posixsubprocess` | port | `fork_exec` for macOS and Linux. The child runs no Python code unless there is a `preexec_fn`. |
| `select`, `selectors` | port | `select` is Modules/selectmodule.c in Python over system calls: `select`, `poll` and `kqueue` on macOS, `select`, `poll` and `epoll` on Linux, `select` on Windows. `selectors` is CPython's file |
| `subprocess`, `tempfile` | CPython's file | see `unchanged_modules.README.md`. `subprocess` runs over `_posixsubprocess`; on Windows a smaller module of pcc's (`_subprocess_windows`) stands in for it, because there is no `_winapi` |
| `zoneinfo`, `_zoneinfo` | CPython's files | see `unchanged_modules.README.md`. `_zoneinfo` gives the class the texts of CPython's C module |
| `dbm`, `shelve`, `_dbm` | CPython's files | see `unchanged_modules.README.md`. `_dbm` is Modules/_dbmmodule.c in Python over macOS's libSystem; there is no `_gdbm`, and `dbm.sqlite3` needs `sqlite3` |
| `string`, `string.templatelib`, `_string`, `_templatelib` | port | CPython's files, see `unchanged_modules.README.md`, over a Python `_string`; `_templatelib` holds the `Template` and `Interpolation` that a t-string makes |
| `email` | CPython's files | see `unchanged_modules.README.md` |
| `_uuid` | port | Modules/_uuidmodule.c in Python over macOS's libSystem |
| `mmap` | port | Modules/mmapmodule.c in Python; macOS and Linux |
| `multiprocessing` | CPython's files | see `unchanged_modules.README.md`. A process that it starts with `spawn` or `forkserver` is the program itself with a command to do. macOS and Linux |
| `_multiprocessing`, `_posixshmem` | port | Modules/_multiprocessing/semaphore.c and posixshmem.c in Python over the named semaphores and shared memory of the system; macOS and Linux. On Windows both raise `ImportError` |
| `faulthandler` | port | macOS and Linux; on Windows only `dump_traceback` and `dump_traceback_later`. A handler and the watching thread write the frames of compiled functions. The C stack is not written: the text is that of a CPython without `backtrace()`. |
| `tracemalloc`, `_tracemalloc` | port | CPython's file, see `unchanged_modules.README.md`, over the runtime's allocator. The sizes are those asked for, of every block given to the program and to the runtime since `start()`: objects and what lists, dicts and the like keep outside of them. Memory that a system library allocates is not counted. The numbers differ from CPython's, whose objects have other sizes. |
| `signal`, `_signal` | port | CPython's file, see `unchanged_modules.README.md`, over a Python `_signal`. The main thread runs a handler at the next function entry, loop back edge or return from an interruptible wait. |
| `syslog` | port | Modules/syslogmodule.c in Python; over libc on macOS, over the socket `/dev/log` on Linux |
| `curses`, `_curses`, `_curses_panel` | port | CPython's files, see `unchanged_modules.README.md`, over Python ports of the two C modules. The ncurses and panel libraries of the system open when a program imports them. On Linux, where programs are static, the import raises `ImportError` if ncurses needs another library, as it does on common distributions. |
| `readline` | port | Modules/readline.c in Python over the system's libedit (macOS) or libreadline (Linux), opened when the module is imported. A libreadline that needs another library does not open on Linux, and the import raises `ImportError`. `input()` reads from a terminal through it once a program has imported it. |
| `ctypes`, `_ctypes` | port | CPython's files, see `unchanged_modules.README.md`, over a Python `_ctypes`, which calls and is called through the libffi of the system; macOS and Linux. Without a libffi, as on Windows, the import raises `ImportError`. `pythonapi` finds the C API functions that the program exports. |
| `sqlite3`, `_sqlite3` | port | CPython's files, see `unchanged_modules.README.md`, over a Python `_sqlite3`. The SQLite library of the system opens when the module is imported; without one the import raises `ImportError`, as on Windows and, if that library needs another one, on Linux. |
| `cmath` | port | Modules/cmathmodule.c in Python; the last digits can differ where the C compiler fuses a multiplication and an addition |
| `difflib`, `glob`, `keyword`, `opcode`, `_opcode_metadata`, `pickletools`, `pstats`, `rlcompleter`, `trace` | CPython's file | see `unchanged_modules.README.md`. `trace` counts the lines of source that `exec` runs; compiled code has no trace events |
| `pyclbr` | CPython's file | see `unchanged_modules.README.md`. A compiled program's `sys.path` holds its own folder and no library sources, so a class of a library module that the program does not import is missing among the bases |
| `py_compile`, `compileall` | CPython's file | see `unchanged_modules.README.md`. `py_compile` and `compileall` write the files that the import of a source file reads in a compiled program, not CPython's |
| `bdb`, `pdb`, `profile`, `doctest` | CPython's file | see `unchanged_modules.README.md`. They stop in, time and test the source that `exec` runs. Frames of compiled functions are shown in a stack, but no debugger stops there |
| `cProfile`, `profiling`, `profiling.tracing` | CPython's file | see `unchanged_modules.README.md`. `_lsprof` below them is `Modules/_lsprof.c` over `sys.monitoring`: a report has the functions of the source that `exec` runs and what they call. A compiled function is one line of it, and compiled code that nothing of that source calls is not in it. `profiling.sampling` is absent |
| `dis` | CPython's file | see `unchanged_modules.README.md`. It reads the instruction tables; compiled code has no byte code to disassemble |
| `base64` | CPython's file | see `unchanged_modules.README.md` |
| `typing` | compiled forms | Every name of `typing.__all__` in 3.15.3. The compiler links the `_typing*` modules that define the names a program evaluates (`typing_values`). `get_type_hints` and `evaluate_forward_ref` are CPython's over `annotationlib`. Overloads are recorded in a module that names `get_overloads` or `clear_overloads`; `@final` marks a function in one that names `__final__`. Source that `exec`, `eval` or `compile` get and code that uses the module as a value (`getattr(typing, name)`, `dir(typing)`) read the module's attributes: `typing` itself finds their modules, which a program links that imports `typing` and does one of these; in another program such a read raises ImportError |
| `types`, `_types`, `_namespace` | port | CPython's `Lib/types.py`, see `unchanged_modules.README.md`, over a Python `_types`; `_namespace` has `SimpleNamespace`, which `sys.implementation` is. A code object made by `CodeType(...)` cannot be executed. `FunctionType` makes a function from the code of a compiled one, and only with the globals of that code's module. Code objects have no `co_names`, `co_consts` or bytecode, and `co_varnames` lists the parameters alone |
| `modulefinder` | CPython's file, changed | `Lib/modulefinder.py` of 3.15.3. It reads the imports and names from what `_pcc_compile` makes of the source, as there is no byte code. It finds modules by their files on the given path, not those compiled into the program |
| `traceback` | CPython's file, changed | `Lib/traceback.py` of 3.15.3; its header lists the changes. A compiled frame has the line and the carets that the compiler recorded, not columns: `colno` and `end_colno` are None. The variables of a compiled function that was left are gone, so `capture_locals=True` shows none of them; suggestions use the names in its code. `_colorize`, `_ast_parser`, `codeop`, `difflib` and `tokenize` are linked for a program that names what needs them (`colorize`, `end_colno`, `SyntaxError`, `exec`) |
| `annotationlib` | CPython's file, changed | `Lib/annotationlib.py` of 3.15.3; its header lists the changes. Expressions are kept as text, not as `ast` nodes. The evaluator is linked for a program that names `evaluate`, `get_annotations(eval_str=...)` or `Format.FORWARDREF` |
| `copy` | port | The runtime's copier under CPython's names |
| `operator` | port | `_operatormodule.c` in Python. Its functions, like those of every port of a C module, are builtin functions to a program: they do not bind as methods, have no `__code__`, and refuse arguments with CPython's messages (`__pcc_builtin_functions__`). Their `__module__` is `operator`, not `_operator` |
| `contextvars`, `_contextvars` | port | CPython 3.15.3's `Lib/contextvars.py` over a Python `_contextvars`. `Context` is not registered as a `collections.abc.Mapping`, which would link that package |
| `_pcc_type_alias` | pcc | `types.GenericAlias` and `typing.Union`, which `list[int]` and `int \| str` make |
| `abc`, `_abc` | port | The runtime has the module, private functions included (`runtime/py/py_abc_runtime.py`), so `import abc` links nothing; `abc.py` is CPython's file, see `unchanged_modules.README.md`. An ABC's two caches are part of one table for the whole program, so `_get_dump` can lack answers that CPython's has |
| `numbers` | CPython's file | see `unchanged_modules.README.md` |
| `enum` | finite port | The whole public API of CPython 3.15.3's `Lib/enum.py`, written anew over the compiler's reading of the class body. A module that uses `enum` only for literal `Enum` and `IntEnum` classes has them expanded in place (`intenum_classes`) and does not compile this module in. `__signature__` needs a program that links `inspect`. `EnumType(name, bases, namespace)` also takes a plain dict, which CPython refuses |
| Literal `IntEnum` subclasses | finite port | Direct module definitions with integer literals preserve member methods, aliases and value lookup. Custom construction and decorated classes are outside this lowering. |
| `inspect` | CPython's file, changed | `Lib/inspect.py` of 3.15.3; its header lists the changes. `getclosurevars()` raises `NotImplementedError`. A frame's `f_lasti` is -1, so `positions` has the line alone. `tokenize` is linked for a program that names `getsource`, `getsourcelines`, `getblock` or `BlockFinder`. The signature of a compiled dataclass has no annotations |
| `weakref`, `_weakrefset` | CPython's file | see `unchanged_modules.README.md`; a call `weakref.ref(x)` goes to the runtime directly |
| `_weakref` | port | `ref` is the runtime's class; `proxy` and the two proxy types are Python classes |
| `_collections_abc` | names | The classes of `collections.abc`, `_check_methods`, and the types that CPython names there (`dict_keys`, `generator`, `mappingproxy`), each found when a program asks for it. `_CallableGenericAlias` and `ByteString`'s helpers are absent |
| `dataclasses` | finite port | The compiler expands `@dataclass` and its field options; `fields`, `is_dataclass`, `asdict`, `astuple`, `replace`, `ClassVar`, `InitVar`, `KW_ONLY` and the generated docstring. A docstring needs every annotation to be a name, a subscript or a union the compiler can write; `__replace__` is missing. |
| `ast` | CPython's file | see `unchanged_modules.README.md`. The node classes are in `_ast`, a port of CPython's generated `Python-ast.c`; `parse` reads the source with `_ast_parser` |

A `finite port` has a part of the module's names; the notes say which.

## Modules of CPython that are not here

An import of one of these raises `ModuleNotFoundError`, or CPython's own error
for a module that is missing on the platform.

| Module | Why |
|---|---|
| `tkinter`, `turtle`, `turtledemo`, `idlelib` | they need the Tk toolkit |
| `concurrent.interpreters` | each interpreter has its own modules and objects; a compiled program has one set |
| `profiling.sampling` | it reads the memory of another CPython process |
| `ensurepip`, `venv` | they install packages into a CPython installation |
| `sysconfig.__main__`, `_sysconfigdata_*` | they write and hold the values of CPython's own build |
| `test` | CPython's test suite |
| `_abc`, `_asyncio`, `_bisect`, `_collections`, `_datetime`, `_decimal`, `_elementtree`, `_functools`, `_hmac`, `_json`, `_math_integer`, `_operator`, `_pickle`, `_stat`, `_statistics`, `_struct` | the C halves of modules that hold all of it here |
| `_gdbm`, `_overlapped`, `_wmi`, `winsound` | not written yet |

## Audit

```
python scripts/audit_selfhost.py pcc -v | grep unstubbed-import
```

Should hit zero once every import in `pcc/*.py` resolves to one of
the modules above (or to the extern / llvm_capi scaffolds).

## Build

Each module file is ordinary Python. pcc compiles them through the
same frontend it uses for user code. They live on-disk under
`pcc/stdlib/<name>.py`; when the self-hosted binary starts up it
reads its own stdlib from disk via the parser — no runtime load
from CPython.

Eventually the stdlib ships embedded in the pcc binary (bytecode-
style compilation of the Python source into the executable segment).
That's P6C.6-adjacent work and not yet wired.
