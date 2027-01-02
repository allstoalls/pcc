# Shared libraries (experimental)

A program can open a shared library with `dlopen` and call its functions: a graphics driver, BLAS, a plugin, a library
that exists only as a binary. `<dlfcn.h>` has `dlopen`, `dlsym`, `dlclose`, `dlerror` and `dladdr` on every target.

    void* lib = dlopen("libopenblas.so.0", RTLD_NOW);
    auto ddot = (double (*)(int, const double*, int, const double*, int))dlsym(lib, "cblas_ddot");

| | Flag | How it works |
|---|---|---|
| Linux (x86-64, arm64) | `-fdlopen` | The program starts through glibc's loader and needs glibc, not musl (Alpine) |
| macOS | none | `dlopen` is the system's; a framework is opened by its path (`/System/Library/Frameworks/Accelerate.framework/Accelerate`) |
| Windows | none | `LoadLibraryExW` and `GetProcAddress`; `RTLD_DEFAULT` searches the modules that are loaded |
| WebAssembly | none | No loading: `dlopen` returns null and `dlerror` says why |

This is new and experimental. It has not been extensively tested across many machines.

Without `-fdlopen` a Linux program stays static, `dlopen` returns null and `dlerror` says why. `-ldl` alone changes
nothing. Give the flag when compiling or when linking; `-fno-dlopen` at the link turns it off. With it, `-pie` and
`-static` have no effect (the compiler warns): the program is a dynamic executable at a fixed address.

## What a call can pass

Numbers and pointers: up to 8 floating-point arguments and up to 15 others on Linux and macOS, any number on Windows.
`printf`-style functions (`curl_easy_setopt`) work too; on macOS they take up to 7 arguments after the fixed ones. On
macOS, arguments after the eighth integer must each fall on an 8-byte boundary, as they do in `cblas_dgemm`.

A call to a loaded function that takes or returns a struct or union by value (`div`, `ldiv`), `__int128`,
`long double` (except on macOS) or a reference result ends the program with a message.

## Callbacks

A library can call the program's functions, also from threads of its own. A function pointer of FTLC's holds a small
number, not an address; an argument whose type is a function pointer is converted on its way to the library:

    qsort_of_the_library(v, n, sizeof *v, compare);

Where the type does not show it, in a struct or as a `void*`, convert it with `__builtin_ftl_callback`:

    info.pfnUserCallback = __builtin_ftl_callback(on_message);
    act.sa_sigaction = __builtin_ftl_callback(on_signal);  // a struct sigaction given to the library's sigaction
    register_handler((void*)__builtin_ftl_callback(on_event));

A table of function pointers that a library fills in or reads is the same case. A program that embeds SQLite and
loads a stock extension wraps the entries the extension calls, for example
`api.create_function = __builtin_ftl_callback(my_create_function);`: without that, the extension's first call through
the table ends the program as described next.

Without it the library jumps to the small number and the program ends with SIGSEGV. On Linux it first prints

    ftlc: a library called the program through a function pointer FTLC did not convert for it (one in a struct, such as sa_sigaction): pass it through __builtin_ftl_callback

unless the program has a SIGSEGV handler of its own.

A callback takes and returns what a call can. It cannot be variadic, and an exception that leaves it ends the program.
If the library hands the pointer back, it is an address: it can be called, but does not compare equal to the
function. `thread_local` objects work in it, also on a thread that the library made: their destructors run when it
ends.

## Two C libraries in one process

The library sees the system's C library, the program FTLC's. Each keeps its own state:

- **Memory goes back to the side that gave it.** A string from the library's `strdup` is freed with the library's
  `free`, found with `dlsym`; FTLC's `free` ignores it (a leak), and glibc's `free` of FTLC's memory ends the program.

      char* (*lib_strdup)(const char*) = dlsym(RTLD_DEFAULT, "strdup");
      void (*lib_free)(void*) = dlsym(RTLD_DEFAULT, "free");
      char* s = lib_strdup("x");
      lib_free(s);

- A `FILE*` cannot cross: the program's `stdout` given to the library's `fprintf` crashes it.
- `dlsym(RTLD_DEFAULT, "printf")` (or `"malloc"`) finds the system's, not FTLC's: that `printf` writes through its own
  `stdout` buffer, so its output can come out of order with the program's.
- `errno`, the locale (`setlocale`) and the environment are separate: the program's `setenv` is not seen by the
  library's `getenv`, nor by a process that the library starts.
- Library destructors and `atexit` handlers run at exit.

## Linux

- `LD_LIBRARY_PATH`, `LD_PRELOAD` and the other loader variables act as for any glibc program: a preloaded library
  can replace the functions the program reaches through glibc, `dlopen` and `exit` included.
- A `-fdlopen` program is less hardened than a static one: it is not a PIE, has no read-only relocations (RELRO), and
  keeps glibc's addresses in memory at fixed places.
- At exit the program's `atexit` handlers and static destructors run as one block: a library's handler registered
  after start-up runs before all of them, and library destructors run after.
- A thread given its own stack (`pthread_attr_setstack`) needs room there for the program's `thread_local` data.
- `-fprofile-generate` writes no profile from a `-fdlopen` program.
- glibc only: on musl systems the program does not start.

## Windows

- Names are DLL names (`"zlib1.dll"`, `"user32.dll"`), not `libfoo.so`.
- A name without a slash or backslash is looked for in the program's directory, System32 and the directories added
  with `AddDllDirectory`; not in the current directory or `PATH`. To load from elsewhere give a path:
  `dlopen("./foo.dll", ...)` or a full path.
- `dlopen(NULL)` gives the program's own module, so `dlsym` on it finds only the program's exports. `RTLD_NEXT` acts
  as `RTLD_DEFAULT`, and `dladdr` gives the file and base but no symbol name.
- `long` is 64 bits in an FTLC program on Windows and 32 bits in a native DLL: declare a DLL's `long` parameters and
  results as `int` (or `int32_t`) on the FTLC side.
- Windows 7 or later (Windows 7 with update KB2533623, for the search order above).

## Limits

- C functions only: no C++ classes, and no exception crosses the border.
- Libraries that expect symbols from the program (`-rdynamic`: a Lua C module in a program with Lua built in) do not
  load.
- FTLC does not link shared libraries: `-lfoo` and `libfoo.so` on the command line still need the library's source,
  and FTLC writes no shared libraries (`-shared`).
