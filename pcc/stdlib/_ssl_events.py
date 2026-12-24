"""The C functions that OpenSSL calls for ``_ssl``. Private to pcc.

The library runs inside a blocking region (_ssl_library.run). Each function
leaves it for as long as its handler uses objects. Addresses arrive as numbers,
because an argument without a type would be an object.
"""
from pcc.extern import c_abi_typed_export, c_int64, c_void, extern
from pcc.unsafe import function_addr, ptr_to_int

from _ssl_library import handle

_ensure = extern("PyGILState_Ensure", (), c_int64)
_release = extern("PyGILState_Release", (c_int64,), c_void)


@c_abi_typed_export("pcc_ssl_verify", "i32", ("i32", "i64"))
def _verify(accepted: int, store: int) -> int:
    state: int = _ensure()
    result: int = handle("verify", accepted, store, 0, 0, 0, 0)
    _release(state)
    return result


@c_abi_typed_export("pcc_ssl_servername", "i32", ("i64", "i64", "i64"))
def _servername(ssl: int, alert: int, argument: int) -> int:
    state: int = _ensure()
    result: int = handle("servername", ssl, alert, 0, 0, 0, 0)
    _release(state)
    return result


@c_abi_typed_export("pcc_ssl_alpn", "i32", ("i64", "i64", "i64", "i64", "i32", "i64"))
def _alpn(ssl: int, selected: int, size: int, offered: int, offered_size: int, context: int) -> int:
    state: int = _ensure()
    result: int = handle(
        "alpn", context, selected, size, offered, offered_size, 0)
    _release(state)
    return result


@c_abi_typed_export("pcc_ssl_password", "i32", ("i64", "i32", "i32", "i64"))
def _password(buffer: int, size: int, writing: int, argument: int) -> int:
    state: int = _ensure()
    result: int = handle("password", buffer, size, argument, 0, 0, 0)
    _release(state)
    return result


@c_abi_typed_export("pcc_ssl_message", "void", ("i32", "i32", "i32", "i64", "i64", "i64", "i64"))
def _message(written: int, version: int, kind: int, data: int, size: int, ssl: int, argument: int) -> None:
    state: int = _ensure()
    handle("message", written, version, kind, data, size, ssl)
    _release(state)


@c_abi_typed_export("pcc_ssl_keylog", "void", ("i64", "i64"))
def _keylog(ssl: int, line: int) -> None:
    state: int = _ensure()
    handle("keylog", ssl, line, 0, 0, 0, 0)
    _release(state)


@c_abi_typed_export("pcc_ssl_psk_client", "i32", ("i64", "i64", "i64", "i32", "i64", "i32"))
def _psk_client(ssl: int, hint: int, identity: int, identity_size: int, key: int, key_size: int) -> int:
    state: int = _ensure()
    result: int = handle(
        "psk_client", ssl, hint, identity, identity_size,
        key, key_size)
    _release(state)
    return result


@c_abi_typed_export("pcc_ssl_psk_server", "i32", ("i64", "i64", "i64", "i32"))
def _psk_server(ssl: int, identity: int, key: int, key_size: int) -> int:
    state: int = _ensure()
    result: int = handle("psk_server", ssl, identity, key, key_size, 0, 0)
    _release(state)
    return result


def callbacks():
    """The addresses of the functions, by their handlers' names."""
    return {
        "verify": ptr_to_int(function_addr("pcc_ssl_verify")),
        "servername": ptr_to_int(function_addr("pcc_ssl_servername")),
        "alpn": ptr_to_int(function_addr("pcc_ssl_alpn")),
        "password": ptr_to_int(function_addr("pcc_ssl_password")),
        "message": ptr_to_int(function_addr("pcc_ssl_message")),
        "keylog": ptr_to_int(function_addr("pcc_ssl_keylog")),
        "psk_client": ptr_to_int(function_addr("pcc_ssl_psk_client")),
        "psk_server": ptr_to_int(function_addr("pcc_ssl_psk_server")),
    }
