"""The proxies of the system's settings, for urllib.request on macOS."""
# A port of CPython's Modules/_scproxy.c.
from _clibrary import c_text as _c_text, direct as _direct, library_function as _library_function
from _clibrary import open_library as _open_library
from pcc.unsafe import (
    free as _free, int_to_ptr as _int_to_ptr, load_i32 as _load_i32, load_i64 as _load_i64, malloc as _malloc,
    ptr_to_int as _ptr_to_int, stack_alloc as _stack_alloc,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_UTF_8 = 0x08000100
_SINT32 = 3

_library = _open_library((b"/System/Library/Frameworks/SystemConfiguration.framework/SystemConfiguration\0",), ())


def _call(name, a=0, b=0, c=0, d=0):
    return _direct(_library_function(_library, name), a, b, c, d)


def _value(proxies, key):
    """The entry of the framework's constant ``key``, or 0."""
    constant = _library_function(_library, b"kSCPropNetProxies" + key + b"\0")
    return _call(b"CFDictionaryGetValue\0", proxies, _load_i64(_int_to_ptr(constant), 0))


def _number(value):
    result = _stack_alloc(8)
    _call(b"CFNumberGetValue\0", value, _SINT32, _ptr_to_int(result))
    return _load_i32(result, 0)


def _text(value):
    found = _call(b"CFStringGetCStringPtr\0", value, _UTF_8)
    if found:
        return _c_text(found)
    size = _call(b"CFStringGetLength\0", value) * 4 + 1
    memory = _malloc(size)
    try:
        if _call(b"CFStringGetCString\0", value, _ptr_to_int(memory), size, _UTF_8) & 0xFF == 0:
            return None
        return _c_text(_ptr_to_int(memory))
    finally:
        _free(memory)


def _get_proxy_settings():
    proxies = _call(b"SCDynamicStoreCopyProxies\0")
    if not proxies:
        return None
    try:
        simple = _value(proxies, b"ExcludeSimpleHostnames")
        result = {"exclude_simple": bool(simple and _number(simple))}
        exceptions = _value(proxies, b"ExceptionsList")
        if exceptions:
            texts = []
            for i in range(_call(b"CFArrayGetCount\0", exceptions)):
                item = _call(b"CFArrayGetValueAtIndex\0", exceptions, i)
                texts.append(_text(item) if item else None)
            result["exceptions"] = tuple(texts)
        return result
    finally:
        _call(b"CFRelease\0", proxies)


def _get_proxies():
    proxies = _call(b"SCDynamicStoreCopyProxies\0")
    result = {}
    if not proxies:
        return result
    try:
        for scheme, name in (("http", b"HTTP"), ("https", b"HTTPS"), ("ftp", b"FTP"), ("gopher", b"Gopher"),
                             ("socks", b"SOCKS")):
            enabled = _value(proxies, name + b"Enable")
            if not enabled or not _number(enabled):
                continue
            host = _value(proxies, name + b"Proxy")
            text = _text(host) if host else None
            if text is not None:
                port = _value(proxies, name + b"Port")
                result[scheme] = "http://" + text + (":" + str(_number(port)) if port else "")
        return result
    finally:
        _call(b"CFRelease\0", proxies)
