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
_iswprint _iswspace _iswupper _isxdigit _labs _ldexp _llabs _localtime _localtime_r _localeconv
_log _log10 _log1p _log1pf _log2 _log2f _logf _malloc _malloc_usable_size _mbrlen
_mbrtowc _mbstowcs _memalign _memchr _memcmp _memcpy _memmove _mempcpy _memrchr
_memset _modf _modff _nextafter _nl_langinfo
_pclose _perror _popen _posix_memalign _pow _printf _putc _putchar _puts _qsort
_realloc _remove _rint _rintf _round _roundf _scalbn _setenv _setlocale _sin _sinf _sinh
_snprintf _sprintf _sqrt _sscanf _stderr _stdin _stdout _strcat _strchr _strchrnul
_strcmp _strcoll _strcpy _strcspn _strftime _strlen _strncmp _strncpy _strnlen _strpbrk
_strrchr _strspn _strstr _strtod _strtof _strtol _strtoll _strtoul _strtoull _tan
_tanf _tanh _time _tolower _toupper _towlower _towupper _trunc _truncf _ungetc
_unsetenv _usleep _vfprintf _vfscanf _vprintf _vsnprintf _vsprintf _vsscanf _wcscoll _wcsxfrm _wcwidth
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
    from .c_library_names import DIVISIONS, division_object, library_aliases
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
        objects.append(division_object("arm64-apple-darwin"))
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
