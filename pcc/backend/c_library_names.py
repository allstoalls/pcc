"""C library functions a program may define itself in a static link.

One object of the owned runtime holds many C library functions, so a program
that defines ``memcpy`` and calls ``memmove`` would get both ``memcpy``
definitions. As with a libc whose functions call each other by private names,
the program's definition serves the program and the library keeps its own copy.

The allocation functions are not here: memory the library allocates may be
freed by the program, so replacing them is not a matter of one name.

The end of the file has what the linkers add to that archive.
"""

REPLACEABLE_C_FUNCTIONS = frozenset("""
abort abs accept access acos acosf acosh acoshf acoshl acosl alarm asctime asin
asinf asinh asinhf asinl at_quick_exit atan atan2 atan2f atan2l atanf atanh
atanhf atanl atexit atof atoi atol atoll bcopy bind bsearch btowc bzero cbrt
cbrtf ccos ccosh ceil ceilf chdir cimag cimagf cimagl clock clock_getres
clock_gettime close conj connect copysign copysignf copysignl cos cosf cosh
coshf creal crealf creall csin csinh ctan ctanh ctime difftime dprintf dup erf
erfc erfcf erff exit exp exp2 exp2f expf explicit_bzero expm1 expm1f fabs fabsf
fclose fdim fdimf feclearexcept feraiseexcept ferror fetestexcept fflush fgetc
fgetpos fgets fileno floor floorf floorl fma fmaf fmax fmaxf fmin fminf fmod
fmodf fmodl fopen fprintf fputs fputwc fputws fread frexp frexpf fseek fseeko
fsetpos ftell ftello fwrite getc getchar getdelim getentropy getenv getline
getpeername getsockname getsockopt gettimeofday gmtime gmtime_r htonl htons
hypot hypotf ilogb ilogbf imaxabs index isalnum isalpha isblank iscntrl isdigit
isgraph islower isprint ispunct isspace isupper iswalnum iswalpha iswcntrl
iswblank iswctype iswpunct iswxdigit wctype
iswdigit iswgraph iswlower iswprint iswspace iswupper isxdigit labs ldexp
ldexpf listen llabs llrint llrintf llround llroundf localeconv localtime
localtime_r log log10 log10f log1p log1pf log2 log2f log2l logb logbf logf logl
lrint lrintf lround lroundf mblen mbrlen mbrtowc mbsinit mbsrtowcs mbstowcs
mbtowc memchr memcmp memcpy memmem memmove mempcpy memrchr memset mkdtemp
mkstemp mktime modf modff modfl nan nanf nanosleep nearbyint nearbyintf
nextafter nextafterf ntohl ntohs pow powf printf puts putwc putwchar qsort
quick_exit raise rand read recv remainder remainderf remquo remquof rename
rewind rindex rint rintf rintl rmdir round roundf scalbln scalblnf scalbn
scalbnf scanf send setbuf setenv setlocale setsockopt setvbuf shutdown signal
sin sinf sinh sinhf sleep snprintf sprintf sqrt sqrtf sqrtl srand stpcpy
stpncpy strcasecmp strcasestr strcat strchr strchrnul strcmp strcoll strcpy
strcspn strerror strerror_r strftime strlcat strlcpy strlen strncasecmp strncat
strncmp strncpy strnlen strpbrk strrchr strsep strspn strstr strtod strtof
strtoimax strtok strtok_r strtol strtoll strtoul strtoull strtoumax strxfrm
system tan tanf tanh tanhf time timegm tmpfile tmpnam tolower toupper towlower
towupper trunc truncf unlink unsetenv vfprintf vprintf vscanf vsnprintf wcrtomb
wcscat wcschr wcscmp wcscoll wcscpy wcscspn wcslen wcsncat wcsncmp wcsncpy
wcspbrk wcsrchr wcsrtombs wcsspn wcsstr wcstod wcstof wcstok wcstol wcstoll
wcstombs wcstoul wcstoull wctob wctomb wcwidth wmemchr wmemcmp wmemcpy wmemmove
wmemset write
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


# ``long double`` is ``double`` on macOS, wasm64 and Windows, so each of these also
# has the name that ends in "l".
_DOUBLE_FUNCTIONS = (
    "acos asin atan atan2 cos sin tan acosh asinh atanh cosh sinh tanh exp exp2 expm1 frexp ilogb ldexp log log10 "
    "log1p log2 logb modf scalbn scalbln cbrt fabs hypot pow sqrt erf erfc ceil floor nearbyint rint lrint llrint "
    "round lround llround trunc fmod remainder remquo copysign nan nextafter fdim fmax fmin fma"
)
# C's functions that return a quotient and a remainder as one structure.
DIVISIONS = (("div", "int"), ("ldiv", "long"), ("lldiv", "long long"), ("imaxdiv", "long long"))


def library_aliases() -> dict:
    """Other names of the functions that programs link."""
    names = {"strtold": "strtod", "nexttoward": "nextafter", "nexttowardl": "nextafter", "wcstold": "wcstod"}
    for name in _DOUBLE_FUNCTIONS.split(" "):
        names[name + "l"] = name
    return names


def division_ir(target: str) -> str:
    """A module with DIVISIONS for a target.

    ``c_library_divisions`` makes the object. That module loads the emitters
    of all targets, which a Darwin link must not depend on.
    """
    lines = ['target triple = "' + target + '"']
    for name, c_type in DIVISIONS:
        kind = "i32" if c_type == "int" or c_type == "long" and "windows" in target else "i64"
        pair = "{ " + kind + ", " + kind + " }"
        lines += [
            "define " + pair + " @" + name + "(" + kind + " %a, " + kind + " %b) {",
            "  %q = sdiv " + kind + " %a, %b", "  %r = srem " + kind + " %a, %b",
            "  %first = insertvalue " + pair + " undef, " + kind + " %q, 0",
            "  %both = insertvalue " + pair + " %first, " + kind + " %r, 1",
            "  ret " + pair + " %both", "}",
        ]
    return "\n".join(lines) + "\n"
