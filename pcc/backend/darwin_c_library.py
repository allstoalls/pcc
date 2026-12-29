"""C entry points exported by the PCC program that loads a Darwin extension.

Use Mach-O names on both sides. Keep the inventory independent of which
symbols the build machine's libSystem happens to export. The host link
requires every entry from its own inputs. The shared link uses only imports
so that a definition private to an extension stays private.
"""

DARWIN_C_LIBRARY = tuple("""
___stderrp ___stdinp ___stdoutp _abs _acos _acosf _acosh _acoshf _aligned_alloc _asin
_asinf _asinh _asinhf _atan _atan2 _atan2f _atanf _atanh _atanhf _atoi _atol _atoll
_bsearch _bzero _calloc _cbrt _ceil _ceilf _clearerr _clock _copysign _cos _cosf _cosh
_difftime _erf _erfc _exp _exp2 _explicit_bzero _expm1 _fabs _fabsf _fclose _feof
_ferror _fflush _fgetc _fgets _fileno _floor _fmod _fmodf _fnmatch _fopen _fprintf
_fputc _fputs _fread _free _freopen _frexp _fscanf _fseek _ftell _fwrite _getc _getenv
_hypot _isalnum _isalpha _isblank _iscntrl _isdigit _isgraph _islower _isprint
_ispunct _isspace _isupper _iswalnum _iswalpha _iswcntrl _iswdigit _iswgraph _iswlower
_iswprint _iswspace _iswupper _isxdigit _labs _ldexp _llabs _localtime _localtime_r
_log _log10 _log1p _log1pf _log2 _log2f _logf _malloc _malloc_usable_size _memalign
_memchr _memcmp _memcpy _memmove _mempcpy _memrchr _memset _modf _modff _nextafter
_pclose _perror _popen _posix_memalign _pow _printf _putc _putchar _puts _qsort
_realloc _remove _rint _rintf _round _roundf _scalbn _setenv _sin _sinf _sinh
_snprintf _sprintf _sqrt _sscanf _stderr _stdin _stdout _strcat _strchr _strchrnul
_strcmp _strcpy _strcspn _strftime _strlen _strncmp _strncpy _strnlen _strpbrk
_strrchr _strspn _strstr _strtod _strtof _strtol _strtoll _strtoul _strtoull _tan
_tanf _tanh _time _tolower _toupper _towlower _towupper _trunc _truncf _ungetc
_unsetenv _usleep _vfprintf _vfscanf _vprintf _vsnprintf _vsprintf _vsscanf _wcwidth
""".split())


def extension_exports(capi):
    """Require real definitions from the same archive as the Python C API."""
    return tuple(capi) + tuple(name for name in DARWIN_C_LIBRARY if name not in capi)


def extension_imports(symbols, host):
    """Bind undefined C services to the program before probing system symbols."""
    imports = {item.name for item in symbols if not item.section_index}
    return tuple(host) + tuple(
        name for name in DARWIN_C_LIBRARY if name in imports and name not in host
    )


def c_runtime_path(objects, target, archives=()):
    """Select the verified archive for a C link with no PCC Python host.

    An input archive can introduce new C references during extraction.
    The normal archive linker chooses the needed members, in input order.
    """
    from .macho_exec import _external_symbol_state

    if not archives:
        _, imports = _external_symbol_state(objects)
        if not any(name in imports for name in DARWIN_C_LIBRARY):
            return None
    from pcc.frontends.python.pipeline import _ensure_runtime
    return _ensure_runtime(False, target_triple=target)


def standalone_library_inputs(objects, target, exports):
    """Keep the C runtime private to a standalone shared library."""
    from .macho_exec import _external_symbol_state, prepare_executable_object

    path = c_runtime_path(objects, target)
    if path is None:
        return objects, exports
    defined, _ = _external_symbol_state(objects)
    with open(path, "rb") as stream:
        archive = stream.read()
    merged = prepare_executable_object(objects, archives=[archive], _relinked=True)
    return [merged], exports or tuple(sorted(defined))
