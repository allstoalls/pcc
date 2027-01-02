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
    _Exit __assert_fail __cxa_atexit __cxa_finalize __cxa_thread_atexit_impl __errno_location
    __fprintf_chk __memcpy_chk __memmove_chk __memset_chk __snprintf_chk __stack_chk_fail
    __stack_chk_guard __strcpy_chk __vsnprintf_chk _exit abort abs accept access acos acosf acosh
    acoshf alarm aligned_alloc alphasort arc4random_buf asctime asin asinf asinh asinhf at_quick_exit atan
    atan2 atan2f atanf atanh atanhf atexit atof atoi atol atoll bcmp bcopy bind bsearch btowc bzero
    calloc cbrt cbrtf ccos ccosf ccosh ccoshf ceil ceilf cfgetispeed cfgetospeed cfmakeraw cfsetispeed
    cfsetospeed chdir chmod chown cimag cimagf clearerr clock clock_getres clock_gettime close
    closedir conj conjf connect copysign copysignf cos cosf cosh coshf creal crealf csin csinf csinh
    csinhf ctan ctanf ctanh ctanhf ctime difftime dirfd dlclose dlerror dlopen dlsym dprintf dup
    dup2 endpwent erf erfc erfcf erff exit exp exp2 exp2f expf explicit_bzero expm1 expm1f fabs
    fabsf fchmod fchown fclose fcntl fdim fdimf fdopen fdopendir feof ferror fflush fgetc fgetpos
    fgets fileno flock floor floorf fma fmaf fmax fmaxf fmin fminf fmod fmodf fnmatch fopen fork
    fprintf fputc fputs fputwc fputws fread free freopen frexp frexpf fscanf fseek fseeko fsetpos
    fstat fsync ftell ftello ftruncate fwrite getauxval getc getchar getcwd getdelim getentropy
    getenv geteuid getgid gethostname getline getpagesize getpeername getpid getpwuid getrlimit getrusage
    getsockname getsockopt gettimeofday getuid gmtime gmtime_r htonl htons hypot hypotf if_indextoname
    if_nametoindex ilogb ilogbf
    imaxabs in6addr_any in6addr_loopback index inet_addr inet_aton inet_ntoa inet_ntop inet_pton
    ioctl isalnum isalpha isatty isblank iscntrl isdigit isgraph islower isprint ispunct isspace
    isupper iswalnum iswalpha iswblank iswcntrl iswctype iswdigit iswgraph iswlower iswprint
    iswpunct iswspace iswupper iswxdigit isxdigit kill labs ldexp ldexpf link linkat listen llabs llrint llrintf
    llround llroundf localeconv localtime localtime_r log log10 log10f log1p log1pf log2 log2f logb
    logbf logf lrint lrintf lround lroundf lseek lstat madvise malloc malloc_usable_size mblen
    mbrlen mbrtowc mbsinit mbsrtowcs mbstowcs mbtowc memalign memccpy memchr memcmp memcpy memmem memmove
    mempcpy memrchr memset mkdir mkdtemp mkstemp mktime mmap modf modff mprotect munmap nan nanf
    nanosleep nearbyint nearbyintf nextafter nextafterf ntohl ntohs open opendir pclose perror pipe
    poll popen posix_memalign pow powf pread printf pthread_atfork pthread_cond_broadcast pthread_cond_destroy
    pthread_cond_init pthread_cond_signal pthread_cond_timedwait pthread_cond_wait pthread_create
    pthread_detach pthread_equal pthread_getspecific pthread_join pthread_key_create pthread_kill
    pthread_key_delete pthread_mutex_destroy pthread_mutex_init pthread_mutex_lock
    pthread_mutex_trylock pthread_mutex_unlock pthread_once pthread_rwlock_destroy
    pthread_rwlock_init pthread_rwlock_rdlock pthread_rwlock_tryrdlock pthread_rwlock_trywrlock
    pthread_rwlock_unlock pthread_rwlock_wrlock pthread_self pthread_setspecific pthread_sigmask
    putc putchar puts putwc putwchar pwrite qsort quick_exit raise rand read readdir readlink
    realloc realpath recv remainder remainderf remove remquo remquof rename rewind rewinddir rindex rint
    rintf rmdir round roundf scalbln scalblnf scalbn scalbnf scandir scanf sched_yield select sem_close
    sem_destroy sem_getvalue sem_init sem_open sem_post sem_timedwait sem_trywait sem_unlink
    sem_wait send setbuf setenv setitimer setlocale setpgid setrlimit setsockopt setvbuf shm_open
    shm_unlink shutdown sigaction sigaddset sigdelset sigemptyset sigfillset sigismember signal
    sigpending sigprocmask sigsuspend sin sinf sinh sinhf sleep snprintf socket sprintf sqrt sqrtf
    srand sscanf stat stderr stdin stdout stpcpy stpncpy strcasecmp strcasestr strcat strchr
    strchrnul strcmp strcoll strcpy strcspn strdup strerror strerror_r strftime strlcat strlcpy
    strlen strncasecmp strncat strncmp strncpy strndup strnlen strpbrk strptime strrchr strsep strspn strstr
    strtod strtof strtoimax strtok strtok_r strtol strtoll strtoul strtoull strtoumax strxfrm
    symlink symlinkat sysconf system tan tanf tanh tanhf tcdrain tcflow tcflush tcgetattr tcsendbreak tcsetattr time
    timegm tmpfile tmpnam tolower toupper towlower towupper trunc truncf umask uname ungetc unlink
    unsetenv usleep utime utimes vfprintf vfscanf vprintf vscanf vsnprintf vsprintf vsscanf waitpid
    wcrtomb wcscat wcschr wcscmp wcscoll wcscpy wcscspn wcslen wcsncat wcsncmp wcsncpy wcspbrk
    wcsrchr wcsrtombs wcsspn wcsstr wcstod wcstof wcstok wcstol wcstoll wcstombs wcstoul wcstoull
    wcsxfrm wctob wctomb wctype wcwidth wmemchr wmemcmp wmemcpy wmemmove wmemset write
""".split()
_X86_64_NAMES = """
    acoshl acosl asinl atan2l atanl ccoshl ccosl cimagl conjl copysignl creall csinhl csinl
    ctanhl ctanl feclearexcept feraiseexcept fetestexcept floorl fmodl log2l logl modfl rintl
    sqrtl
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
