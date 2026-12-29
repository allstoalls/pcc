"""C entry points exported by the PCC program that loads a Darwin extension.

Use Mach-O names on both sides. Keep the inventory independent of which
symbols the build machine's libSystem happens to export. The host link
requires every entry from its own inputs. The shared link uses only imports
so that a definition private to an extension stays private.
"""

DARWIN_C_LIBRARY = tuple("""
___stderrp ___stdinp ___stdoutp _abs _acos _acosf _acosh _acoshf _aligned_alloc _asctime _asin
_asinf _asinh _asinhf _at_quick_exit _atan _atan2 _atan2f _atanf _atanh _atanhf _atof _atoi _atol
_atoll _bcmp _bcopy _bsearch _btowc _bzero _calloc _cbrt _cbrtf _ceil _ceilf _clearerr _clock
_copysign _copysignf _cos _cosf _cosh _coshf _ctime _difftime _dprintf _erf _erfc _erfcf _erff _exp
_exp2 _exp2f _expf _explicit_bzero _expm1 _expm1f _fabs _fabsf _fclose _fdim _fdimf _fdopen _feof
_ferror _fflush _fgetc _fgetpos _fgets _fileno _floor _floorf _fma _fmaf _fmax _fmaxf _fmin _fminf
_fmod _fmodf _fnmatch _fopen _fprintf _fputc _fputs _fputwc _fputws _fread _free _freopen _frexp
_frexpf _fscanf _fseek _fseeko _fsetpos _ftell _ftello _fwrite _getc _getchar _getdelim _getenv
_getline _gmtime _gmtime_r _htonl _htons _hypot _hypotf _ilogb _ilogbf _imaxabs _index _isalnum
_isalpha _isblank _iscntrl _isdigit _isgraph _islower _isprint _ispunct _isspace _isupper _iswalnum
_iswalpha _iswblank _iswcntrl _iswctype _iswdigit _iswgraph _iswlower _iswprint _iswpunct _iswspace
_iswupper _iswxdigit _isxdigit _labs _ldexp _ldexpf _llabs _llrint _llrintf _llround _llroundf
_localeconv _localtime _localtime_r _log _log10 _log10f _log1p _log1pf _log2 _log2f _logb _logbf
_logf _lrint _lrintf _lround _lroundf _malloc _malloc_usable_size _mblen _mbrlen _mbrtowc _mbsinit
_mbsrtowcs _mbstowcs _mbtowc _memalign _memchr _memcmp _memcpy _memmem _memmove _mempcpy _memrchr
_memset _mkdtemp _mkstemp _mktime _modf _modff _nan _nanf _nearbyint _nearbyintf _nextafter
_nextafterf _nl_langinfo _ntohl _ntohs _pclose _perror _popen _posix_memalign _pow _powf _printf
_putc _putchar _puts _putwc _putwchar _qsort _quick_exit _rand _realloc _remainder _remainderf
_remove _remquo _remquof _rewind _rindex _rint _rintf _round _roundf _scalbln _scalblnf _scalbn
_scalbnf _scanf _setbuf _setenv _setlocale _setvbuf _sin _sinf _sinh _sinhf _sleep _snprintf
_sprintf _sqrt _sqrtf _srand _sscanf _stderr _stdin _stdout _stpcpy _stpncpy _strcasecmp _strcasestr
_strcat _strchr _strchrnul _strcmp _strcoll _strcpy _strcspn _strdup _strerror _strerror_r _strftime
_strlcat _strlcpy _strlen _strncasecmp _strncat _strncmp _strncpy _strndup _strnlen _strpbrk
_strrchr _strsep _strspn _strstr _strtod _strtof _strtoimax _strtok _strtok_r _strtol _strtoll
_strtoul _strtoull _strtoumax _strxfrm _tan _tanf _tanh _tanhf _time _timegm _tmpfile _tmpnam
_tolower _toupper _towlower _towupper _trunc _truncf _ungetc _unsetenv _usleep _vfprintf _vfscanf
_vprintf _vscanf _vsnprintf _vsprintf _vsscanf _wcrtomb _wcscat _wcschr _wcscmp _wcscoll _wcscpy
_wcscspn _wcslen _wcsncat _wcsncmp _wcsncpy _wcspbrk _wcsrchr _wcsrtombs _wcsspn _wcsstr _wcstod
_wcstof _wcstok _wcstol _wcstoll _wcstombs _wcstoul _wcstoull _wcsxfrm _wctob _wctomb _wctype
_wcwidth _wmemchr _wmemcmp _wmemcpy _wmemmove _wmemset
""".split())


# The runtime owns access to the thread slot Darwin writes on failure.
_EXTENSION_SYMBOLS = DARWIN_C_LIBRARY + ("_pcc_errno_location",)


def extension_errno_object():
    """Keep the Darwin C/C++ object ABI and use the loading program's slot.

    Only extensions receive this private tail call. The program itself
    must be able to reach the OS accessor without recursing back into PCC.
    """
    from .arm64_asm_driver import assemble_file
    from .native_object import NativeObject

    sections, undefined = assemble_file(
        ".section __TEXT,__text,regular,pure_instructions\n"
        ".globl ___error\n___error:\n  b _pcc_errno_location\n"
    )
    return NativeObject.from_sections(sections, undefined=undefined)


def library_name_objects(pending):
    """Objects for the undefined names that the archive has under another name.

    These are ``sinl`` for ``sin``, and the functions whose result is a structure.
    """
    from .arm64_asm_driver import assemble_file
    from .c_library_names import DIVISIONS, division_ir, library_aliases
    from .native_object import NativeObject

    aliases = library_aliases()
    lines = []
    for name in aliases:
        if "_" + name in pending:
            lines.append(".globl _" + name + "\n.p2align 2\n_" + name + ":\n  b _" + aliases[name] + "\n")
    objects = []
    if lines:
        sections, undefined = assemble_file(".section __TEXT,__text,regular,pure_instructions\n" + "".join(lines))
        objects.append(NativeObject.from_sections(sections, undefined=undefined))
    if any("_" + name in pending for name, _type in DIVISIONS):
        from .self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
        from .self_backend_parse import parse_self_backend_module

        transport = emit_aarch64_darwin_indexed_transport(
            parse_self_backend_module(division_ir("arm64-apple-darwin")), optimize=True, structured_instructions=True)
        sections, undefined = transport.assemble_sections()
        objects.append(NativeObject.from_sections(sections, undefined=undefined))
    return objects


def extension_exports(capi):
    """Require real definitions from the same archive as the Python C API."""
    return tuple(capi) + tuple(name for name in _EXTENSION_SYMBOLS if name not in capi)


def extension_imports(symbols, host):
    """Bind undefined C services to the program before probing system symbols."""
    imports = {item.name for item in symbols if not item.section_index}
    if "___error" in imports:
        # A weak reference does not pull in the accessor. It must not
        # silently turn into a direct libSystem import.
        from . import BackendUnavailable
        raise BackendUnavailable("unresolved Darwin extension errno accessor: ___error")
    return tuple(host) + tuple(
        name for name in _EXTENSION_SYMBOLS if name in imports and name not in host
    )
