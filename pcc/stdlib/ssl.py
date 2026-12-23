"""pcc.stdlib.ssl - small SSL context surface."""

from __future__ import annotations

import os

from pcc.extern import c_int64, c_obj, c_rawptr, extern
from pcc.unsafe import (
    call_i64_i64_ptr, cstr, dynamic_library_close, dynamic_library_open,
    dynamic_library_symbol, int_to_ptr, load_i64, memcpy, memset,
    ptr_add, ptr_is_null, ptr_to_int, stack_alloc, store_i8, store_i64, store_ptr,
)

_py_bytes_new = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)

CERT_NONE = 0
CERT_OPTIONAL = 1
CERT_REQUIRED = 2
PROTOCOL_TLS = 2
PROTOCOL_TLS_CLIENT = 16
PROTOCOL_TLS_SERVER = 17


class Purpose:
    SERVER_AUTH = "SERVER_AUTH"
    CLIENT_AUTH = "CLIENT_AUTH"


class SSLContext:
    def __init__(self, protocol=PROTOCOL_TLS, purpose=None):
        self.protocol = protocol
        self.purpose = purpose
        self.check_hostname = purpose == Purpose.SERVER_AUTH or protocol == PROTOCOL_TLS_CLIENT
        self.cafile = ""
        self.verify_mode = CERT_REQUIRED if self.check_hostname else CERT_NONE
        self.certfile = None
        self.keyfile = None

    def load_cert_chain(self, certfile, keyfile=None, password=None):
        self.certfile = certfile
        self.keyfile = keyfile
        if password is not None:
            raise NotImplementedError("SSLContext password loading is not implemented")
        return None

    def _start_tls(self, fd, hostname):
        if not self.check_hostname or self.verify_mode != CERT_REQUIRED:
            raise NotImplementedError("native TLS requires peer and hostname verification")
        if self.certfile is not None or self.protocol == PROTOCOL_TLS_SERVER:
            raise NotImplementedError("native TLS supports server authentication only")
        if not isinstance(hostname, str) or not hostname or not hostname.isascii():
            raise ValueError("native TLS requires an ASCII DNS server_hostname")
        if hostname.endswith("."):
            hostname = hostname[:-1]
        return _ClientStream(fd, hostname.lower(), self.cafile)

    def wrap_socket(self, *args, **kwargs):
        raise NotImplementedError("ssl socket wrapping is not implemented")


def create_default_context(
    purpose=Purpose.SERVER_AUTH, cafile=None, capath=None, cadata=None
):
    if capath is not None or cadata is not None:
        raise NotImplementedError("native TLS supports cafile only")
    context = SSLContext(PROTOCOL_TLS, purpose)
    if cafile is not None:
        if not isinstance(cafile, str) or not cafile.startswith("/"):
            raise ValueError("native TLS cafile must be an absolute path")
        context.cafile = cafile
    return context


class SSLError(OSError):
    pass


class SSLCertVerificationError(SSLError):
    pass


# pcc_tls_provider_v1.h. Each call borrows a stack request and bounded
# staging buffer. The only persistent pointers are owned opaque handles.
_PROBE = 0
_FREE_CONTEXT = 2
_FREE_CONNECTION = 4
_HANDSHAKE = 5
_READ = 8
_WRITE = 9
_SHUTDOWN = 10
_CLIENT_CONTEXT = 11
_CLIENT_CONNECTION = 12
# TLS 1.2/1.3, SNI, nonblocking, close_notify, client, hostname and no ALPN.
_STREAM_CAPS = (
    (1 << 0) | (1 << 1) | (1 << 4) | (1 << 6) | (1 << 7)
    | (1 << 9) | (1 << 10) | (1 << 11)
)
_NO_ALPN = 1
_REQUEST_BYTES = 160
_PRIMARY = 40
_FLAGS = 128
_CHUNK = 16384


def _init_request(request, op, primary):
    memset(request, 0, _REQUEST_BYTES)
    store_i64(request, 0, _REQUEST_BYTES)
    store_i64(request, 8, 1)
    store_i64(request, 16, op)
    store_i64(request, _PRIMARY, primary)


def _dispatch(entry, op, request):
    # Both addresses arrive as managed integers at this helper boundary.
    status = call_i64_i64_ptr(int_to_ptr(entry), op, int_to_ptr(request))
    if status != load_i64(request, 24):
        raise SSLError("inconsistent TLS provider result")
    error = load_i64(request, 32)
    if status == -1 and error == 4:
        raise SSLCertVerificationError("TLS certificate verification failed")
    if status < 0 or status > 3 or error != 0:
        raise SSLError("TLS provider operation %d failed (error %d)" % (op, error))
    return status


def _stage_text(storage, text):
    data = text.encode("utf-8")
    size = len(data)
    if size > 4096 or "\x00" in text:
        raise ValueError("invalid TLS text input")
    memcpy(storage, ptr_add(data, 24), size)
    store_i8(storage, size, 0)
    return size


def _load_provider():
    path = os.environ.get("PCC_TLS_PROVIDER_LIBRARY", "")
    digest = os.environ.get("PCC_TLS_PROVIDER_SHA256", "")
    if not path.startswith("/") or len(digest) != 64:
        raise SSLError("native TLS requires PCC_TLS_PROVIDER_LIBRARY and PCC_TLS_PROVIDER_SHA256")
    if os._pcc_sha256_file_hex_bounded(path, 268435456) != digest:
        raise SSLError("TLS provider SHA-256 mismatch")
    storage = stack_alloc(4097)
    _stage_text(storage, path)
    library = dynamic_library_open(storage)
    if ptr_is_null(library):
        raise SSLError("cannot load TLS provider")
    return ptr_to_int(library)


class _ClientStream:
    """One nonblocking TLS session borrowing the transport's connected fd."""

    def __init__(self, fd, hostname, cafile):
        self._library = 0
        self._entry = 0
        self._context = 0
        self._session = 0
        self._library = _load_provider()
        try:
            symbol = dynamic_library_symbol(int_to_ptr(self._library), cstr("pcc_tls_provider_v1_call"))
            if ptr_is_null(symbol):
                raise SSLError("missing TLS provider v1 entry")
            self._entry = ptr_to_int(symbol)
            request = stack_alloc(_REQUEST_BYTES)
            _init_request(request, _PROBE, 0)
            identity = stack_alloc(64)
            store_ptr(request, 104, identity)
            store_i64(request, 112, 64)
            if (_dispatch(self._entry, _PROBE, request) != 0
                    or load_i64(request, _FLAGS) & _STREAM_CAPS != _STREAM_CAPS):
                raise SSLError("TLS provider lacks verified stream support")
            self._context = self._create(_CLIENT_CONTEXT, 0, 0, cafile, _NO_ALPN)
            self._session = self._create(_CLIENT_CONNECTION, self._context, fd, hostname, 0)
        except BaseException:
            self.close()
            raise

    def _create(self, op, primary, fd, text, flags):
        request = stack_alloc(_REQUEST_BYTES)
        _init_request(request, op, primary)
        storage = stack_alloc(4097)
        length = _stage_text(storage, text)
        store_i64(request, 48, fd)
        store_ptr(request, 56, storage)
        store_i64(request, 64, length)
        store_i64(request, _FLAGS, flags)
        if _dispatch(self._entry, op, request) != 0 or not load_i64(request, _PRIMARY):
            raise SSLError("TLS provider returned no handle")
        return load_i64(request, _PRIMARY)

    def _step(self, op):
        request = stack_alloc(_REQUEST_BYTES)
        _init_request(request, op, self._session)
        return _dispatch(self._entry, op, request)

    def handshake(self):
        status = self._step(_HANDSHAKE)
        if status == 3:
            raise SSLError("TLS peer closed during handshake")
        return status

    def shutdown(self):
        return self._step(_SHUTDOWN)

    def read(self, size):
        size = min(size, _CHUNK)
        request = stack_alloc(_REQUEST_BYTES)
        _init_request(request, _READ, self._session)
        output = stack_alloc(_CHUNK)
        store_ptr(request, 104, output)
        store_i64(request, 112, size)
        status = _dispatch(self._entry, _READ, request)
        if status == 3:
            return 0, b""
        if status:
            return status, b""
        count = load_i64(request, 120)
        if count <= 0 or count > size:
            raise SSLError("invalid TLS read count")
        return 0, _py_bytes_new(output, count)

    def write(self, data, offset):
        size = min(len(data) - offset, _CHUNK)
        request = stack_alloc(_REQUEST_BYTES)
        _init_request(request, _WRITE, self._session)
        storage = stack_alloc(_CHUNK)
        memcpy(storage, ptr_add(data, 24 + offset), size)
        store_ptr(request, 56, storage)
        store_i64(request, 64, size)
        status = _dispatch(self._entry, _WRITE, request)
        if status == 3:
            raise SSLError("TLS peer closed during write")
        if status:
            return status, 0
        count = load_i64(request, 120)
        if count <= 0 or count > size:
            raise SSLError("invalid TLS write count")
        return 0, count

    def close(self):
        if self._library:
            request = stack_alloc(_REQUEST_BYTES)
            if self._session:
                _init_request(request, _FREE_CONNECTION, self._session)
                call_i64_i64_ptr(int_to_ptr(self._entry), _FREE_CONNECTION, request)
                self._session = 0
            if self._context:
                _init_request(request, _FREE_CONTEXT, self._context)
                call_i64_i64_ptr(int_to_ptr(self._entry), _FREE_CONTEXT, request)
                self._context = 0
            dynamic_library_close(int_to_ptr(self._library))
            self._library = 0

    def __del__(self):
        self.close()
