"""The C library that a pcc program on Linux offers to its shared libraries.

The owned runtime's C functions are part of every static program, so a
library must use the program's copy: a second heap, errno or stdio in the
same process would not know the first. A program that calls ``dlopen``
therefore publishes these names, and the builder of a shared library admits
them as imports. ``tests/test_elf_shared.py`` compares the list with the
runtime modules that define the names.
"""

from .elf_x86_64 import EM_X86_64


_NAMES = """
    _Exit __assert_fail __cxa_atexit __cxa_finalize __cxa_thread_atexit_impl __errno_location __fprintf_chk __memcpy_chk
    __memmove_chk __memset_chk __snprintf_chk __stack_chk_fail __stack_chk_guard __strcpy_chk
    __vsnprintf_chk _exit abort abs accept access acos acosf acosh acoshf alarm aligned_alloc
    arc4random_buf asin asinf asinh asinhf atan atan2 atan2f atanf atanh atanhf atexit atoi atol
    atoll bind bsearch bzero calloc cbrt ccos ccosf ccosh ccoshf ceil ceilf chmod chown cimag
    cimagf clearerr clock close conj conjf connect copysign cos cosf cosh creal crealf csin
    csinf csinh csinhf ctan ctanf ctanh ctanhf difftime dlclose dlerror dlopen dlsym endpwent
    erf erfc exit exp exp2 explicit_bzero expm1 fabs fabsf fchmod fchown fclose fcntl fdopen
    feof ferror fflush fgetc fgets fileno floor fmod fmodf fnmatch fopen fork fprintf fputc
    fputs fread free freopen frexp fscanf fseek fseeko fstat fsync ftell ftello ftruncate fwrite getauxval
    getc getcwd getenv geteuid getpagesize getpeername getpid getpwuid getrlimit getrusage
    getsockname getsockopt gettimeofday getuid htonl htons hypot isalnum isalpha isatty isblank
    iscntrl isdigit isgraph islower isprint ispunct isspace isupper iswalnum iswalpha iswcntrl
    iswdigit iswgraph iswlower iswprint iswspace iswupper isxdigit labs ldexp listen llabs
    localeconv localtime localtime_r log log10 log1p log1pf log2 log2f logf lseek lstat madvise
    malloc malloc_usable_size mbrlen mbrtowc mbstowcs memalign memchr memcmp memcpy memmove mempcpy
    memrchr memset mkdir mmap modf modff mprotect munmap nanosleep nextafter ntohl ntohs open
    pclose perror pipe poll popen posix_memalign pow pread printf pthread_cond_broadcast
    pthread_cond_destroy pthread_cond_init pthread_cond_signal pthread_cond_timedwait
    pthread_cond_wait pthread_create pthread_detach pthread_join pthread_mutex_destroy
    pthread_mutex_init pthread_mutex_lock pthread_mutex_trylock pthread_mutex_unlock putc
    putchar puts pwrite qsort raise read readlink realloc recv remove rename rint rintf rmdir round
    roundf scalbn sched_yield send setenv setitimer setlocale setpgid setrlimit setsockopt
    shutdown sigaction sigaddset sigdelset sigemptyset sigfillset sigismember signal sin sinf
    sinh snprintf socket sprintf sqrt sscanf stat stderr stdin stdout strcat strchr strchrnul
    strcmp strcoll strcpy strcspn strerror strftime strlen strncmp strncpy strnlen strpbrk
    strrchr strspn strstr strtod strtof strtol strtoll strtoul strtoull sysconf tan tanf tanh time
    tmpfile tmpnam tolower toupper towlower towupper trunc truncf ungetc unlink unsetenv usleep
    utime utimes vfprintf vfscanf vprintf vsnprintf vsprintf vsscanf waitpid wcscoll wcsxfrm wcwidth write
""".split()
_X86_64_NAMES = """
    acoshl acosl asinl atan2l atanl ccoshl ccosl cimagl conjl copysignf copysignl creall csinhl csinl
    ctanhl ctanl feclearexcept feraiseexcept fetestexcept floorf floorl fmodl log2l logl modfl rintl
    sqrtf sqrtl
""".split()


# These parts of a C library are one library here, and always linked.
C_LIBRARY_ARGUMENTS = ("-lc", "-lm", "-lpthread", "-ldl")


def c_library_names(machine: int) -> tuple:
    """The published names, in the order of the program's export table."""
    return tuple(_NAMES + _X86_64_NAMES if machine == EM_X86_64 else _NAMES)


# What a program calls that opens a library: the first in C and through
# pcc.unsafe, the others where a Python program imports an extension module.
_OPENING = ("dlopen", "py_native_extension_import", "py_native_extension_import_by_name")


def exports_for_libraries(undefined, machine: int, extensions: bool = False) -> tuple:
    """What a program publishes, by the names its own objects leave undefined.

    The runtime archive refers to ``dlopen`` on error paths of every program.
    Only a program that opens libraries needs the whole C library in its
    image: it calls ``dlopen`` itself, or it publishes the C API and imports
    extension modules.
    """
    for name in _OPENING if extensions else _OPENING[:1]:
        if name in undefined:
            return c_library_names(machine)
    return ()
