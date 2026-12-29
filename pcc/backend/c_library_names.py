"""C library functions a program may define itself in a static link.

One object of the owned runtime holds many C library functions, so a program
that defines ``memcpy`` and calls ``memmove`` would get both ``memcpy``
definitions. As with a libc whose functions call each other by private names,
the program's definition serves the program and the library keeps its own copy.

The allocation functions are not here: memory the library allocates may be
freed by the program, so replacing them is not a matter of one name.
"""

REPLACEABLE_C_FUNCTIONS = frozenset("""
abort abs accept acos acosf acosh acoshf acoshl acosl asin asinf asinh asinhf
asinl atan atan2 atan2f atan2l atanf atanh atanhf atanl atexit atoi atol atoll
bind bsearch bzero cbrt ccos ccosh ceil ceilf cimag cimagf cimagl clock conj
connect copysign copysignf copysignl cos cosf cosh creal crealf creall csin
csinh ctan ctanh difftime erf erfc exit exp exp2 explicit_bzero expm1 fabs
fabsf fclose feclearexcept feraiseexcept ferror fetestexcept fflush fgetc
fgets fileno floor floorf floorl fmod fmodf fmodl fopen fprintf fputs fread
frexp fseek fseeko ftell ftello fwrite getc getenv getpeername getsockname getsockopt htonl
htons hypot isalnum isalpha isblank iscntrl isdigit isgraph islower isprint
ispunct isspace isupper iswalnum iswalpha iswcntrl iswdigit iswgraph iswlower
iswprint iswspace iswupper isxdigit labs ldexp listen llabs localeconv
localtime localtime_r log log10 log1p log1pf log2 log2f log2l logf logl memchr
memcmp memcpy memmove mempcpy memrchr memset modf modff modfl nextafter ntohl
ntohs pow printf puts qsort recv rint rintf rintl round roundf scalbn send
setenv setlocale setsockopt shutdown signal sin sinf sinh snprintf sprintf
sqrt sqrtf sqrtl strcat strchr strchrnul strcmp strcoll strcpy strcspn
strerror strftime strlen strncmp strncpy strnlen strpbrk strrchr strspn strstr
strtod strtol strtoll strtoul strtoull tan tanf tanh time tolower toupper
towlower towupper trunc truncf unsetenv vfprintf vprintf vsnprintf wcwidth
""".split())


def replaced_c_functions(defined) -> list:
    """The replaceable C functions among the names the inputs define."""
    return [name for name in REPLACEABLE_C_FUNCTIONS if name in defined]


def library_copies(replaced, archive_names, entry: str) -> dict:
    """The C library's own name for each function in ``replaced``.

    ``archive_names`` holds the names the archive defines. Only the archive
    that supplies the program's entry is the C library; another archive that
    repeats a definition stays a duplicate definition.
    """
    if entry not in archive_names:
        return {}
    return {name: "__pcc_library_" + name for name in replaced if name in archive_names}
