"""Implementation module for SSL socket operations.  See the socket module
for documentation."""
# A port of CPython's Modules/_ssl.c over the OpenSSL 3 of the system.
import _posixcall as _k
import _ssl_library as _o
import _ssl_names as _names
import sys as _sys
import weakref as _weakref

from _pcc_warn import warn as _warn
from _socket import _ready, socket as _socket
from _ssl_events import callbacks as _callbacks
from pcc.unsafe import (
    free as _free, int_to_ptr as _int_to_ptr, load_i8 as _load_i8, load_i32 as _load_i32, load_i64 as _load_i64,
    malloc as _malloc, memcpy as _memcpy, ptr_is_null as _ptr_is_null, ptr_to_int as _ptr_to_int,
    stack_alloc as _stack_alloc, store_i8 as _store_i8, store_i32 as _store_i32, store_i64 as _store_i64,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_call = _o.call
_call_int = _o.call_int

_c = _callbacks()

# ------------------------------------------------------------------ constants

_DEFAULT_CIPHERS = (
    "@SECLEVEL=2:ECDH+AESGCM:ECDH+CHACHA20:ECDH+AES:DHE+AES:!aNULL:!eNULL:!aDSS:!SHA1:!AESCCM")

SSL_ERROR_ZERO_RETURN = 6
SSL_ERROR_WANT_READ = 2
SSL_ERROR_WANT_WRITE = 3
SSL_ERROR_WANT_X509_LOOKUP = 4
SSL_ERROR_SYSCALL = 5
SSL_ERROR_SSL = 1
SSL_ERROR_WANT_CONNECT = 7
SSL_ERROR_EOF = 8
SSL_ERROR_INVALID_ERROR_CODE = 10

CERT_NONE = 0
CERT_OPTIONAL = 1
CERT_REQUIRED = 2

VERIFY_DEFAULT = 0
VERIFY_CRL_CHECK_LEAF = 0x4
VERIFY_CRL_CHECK_CHAIN = 0x4 | 0x8
VERIFY_X509_STRICT = 0x20
VERIFY_ALLOW_PROXY_CERTS = 0x40
VERIFY_X509_TRUSTED_FIRST = 0x8000
VERIFY_X509_PARTIAL_CHAIN = 0x80000

ALERT_DESCRIPTION_CLOSE_NOTIFY = 0
ALERT_DESCRIPTION_UNEXPECTED_MESSAGE = 10
ALERT_DESCRIPTION_BAD_RECORD_MAC = 20
ALERT_DESCRIPTION_RECORD_OVERFLOW = 22
ALERT_DESCRIPTION_DECOMPRESSION_FAILURE = 30
ALERT_DESCRIPTION_HANDSHAKE_FAILURE = 40
ALERT_DESCRIPTION_BAD_CERTIFICATE = 42
ALERT_DESCRIPTION_UNSUPPORTED_CERTIFICATE = 43
ALERT_DESCRIPTION_CERTIFICATE_REVOKED = 44
ALERT_DESCRIPTION_CERTIFICATE_EXPIRED = 45
ALERT_DESCRIPTION_CERTIFICATE_UNKNOWN = 46
ALERT_DESCRIPTION_ILLEGAL_PARAMETER = 47
ALERT_DESCRIPTION_UNKNOWN_CA = 48
ALERT_DESCRIPTION_ACCESS_DENIED = 49
ALERT_DESCRIPTION_DECODE_ERROR = 50
ALERT_DESCRIPTION_DECRYPT_ERROR = 51
ALERT_DESCRIPTION_PROTOCOL_VERSION = 70
ALERT_DESCRIPTION_INSUFFICIENT_SECURITY = 71
ALERT_DESCRIPTION_INTERNAL_ERROR = 80
ALERT_DESCRIPTION_USER_CANCELLED = 90
ALERT_DESCRIPTION_NO_RENEGOTIATION = 100
ALERT_DESCRIPTION_UNSUPPORTED_EXTENSION = 110
ALERT_DESCRIPTION_CERTIFICATE_UNOBTAINABLE = 111
ALERT_DESCRIPTION_UNRECOGNIZED_NAME = 112
ALERT_DESCRIPTION_BAD_CERTIFICATE_STATUS_RESPONSE = 113
ALERT_DESCRIPTION_BAD_CERTIFICATE_HASH_VALUE = 114
ALERT_DESCRIPTION_UNKNOWN_PSK_IDENTITY = 115

if _o.function("SSLv3_method"):
    PROTOCOL_SSLv3 = 1
PROTOCOL_SSLv23 = 2
PROTOCOL_TLS = 2
PROTOCOL_TLS_CLIENT = 16
PROTOCOL_TLS_SERVER = 17
if _o.function("TLSv1_method"):
    PROTOCOL_TLSv1 = 3
if _o.function("TLSv1_1_method"):
    PROTOCOL_TLSv1_1 = 4
if _o.function("TLSv1_2_method"):
    PROTOCOL_TLSv1_2 = 5

OP_ALL = 0x80000050
OP_NO_SSLv2 = 0
OP_NO_SSLv3 = 1 << 25
OP_NO_TLSv1 = 1 << 26
OP_NO_TLSv1_1 = 1 << 28
OP_NO_TLSv1_2 = 1 << 27
OP_NO_TLSv1_3 = 1 << 29
OP_CIPHER_SERVER_PREFERENCE = 1 << 22
OP_SINGLE_DH_USE = 0
OP_NO_TICKET = 1 << 14
OP_LEGACY_SERVER_CONNECT = 1 << 2
OP_SINGLE_ECDH_USE = 0
OP_NO_COMPRESSION = 1 << 17
OP_ENABLE_MIDDLEBOX_COMPAT = 1 << 20
OP_NO_RENEGOTIATION = 1 << 30
OP_IGNORE_UNEXPECTED_EOF = 1 << 7
OP_ENABLE_KTLS = 1 << 3

HOSTFLAG_ALWAYS_CHECK_SUBJECT = 0x1
HOSTFLAG_NEVER_CHECK_SUBJECT = 0x20
HOSTFLAG_NO_WILDCARDS = 0x2
HOSTFLAG_NO_PARTIAL_WILDCARDS = 0x4
HOSTFLAG_MULTI_LABEL_WILDCARDS = 0x8
HOSTFLAG_SINGLE_LABEL_SUBDOMAINS = 0x10

ENCODING_PEM = 1
ENCODING_DER = 2

PROTO_MINIMUM_SUPPORTED = -2
PROTO_MAXIMUM_SUPPORTED = -1
PROTO_SSLv3 = 0x300
PROTO_TLSv1 = 0x301
PROTO_TLSv1_1 = 0x302
PROTO_TLSv1_2 = 0x303
PROTO_TLSv1_3 = 0x304

HAS_SNI = True
HAS_TLS_UNIQUE = True
HAS_ECDH = True
HAS_NPN = False
HAS_ALPN = True
HAS_SSLv2 = False
HAS_SSLv3 = _o.function("SSLv3_method") != 0
HAS_TLSv1 = True
HAS_TLSv1_1 = True
HAS_TLSv1_2 = True
HAS_TLSv1_3 = True
HAS_PSK = _o.function("SSL_CTX_set_psk_client_callback") != 0
HAS_PSK_TLS13 = HAS_PSK
HAS_PHA = True

OPENSSL_VERSION_NUMBER = _call("OpenSSL_version_num")
OPENSSL_VERSION_INFO = (
    OPENSSL_VERSION_NUMBER >> 28 & 0xFF, OPENSSL_VERSION_NUMBER >> 20 & 0xFF, OPENSSL_VERSION_NUMBER >> 12 & 0xFF,
    OPENSSL_VERSION_NUMBER >> 4 & 0xFF, OPENSSL_VERSION_NUMBER & 0xF)
OPENSSL_VERSION = _o.text("OpenSSL_version", 0)
_OPENSSL_API_VERSION = OPENSSL_VERSION_INFO

_OP_NO_VERSION = OP_NO_SSLv3 | OP_NO_TLSv1 | OP_NO_TLSv1_1 | OP_NO_TLSv1_2 | OP_NO_TLSv1_3

# Arguments of SSL_ctrl, SSL_CTX_ctrl and BIO_ctrl, which macros of the
# library's headers name.
_SET_TMP_DH = 3
_MODE = 33
_SET_SERVERNAME_CALLBACK = 53
_SET_HOST_NAME = 55
_SET_GROUPS = 91
_SET_GROUPS_LIST = 92
_SET_SIGALGS_LIST = 98
_SET_CLIENT_SIGALGS_LIST = 102
_SET_MIN_VERSION = 123
_SET_MAX_VERSION = 124
_GET_MIN_VERSION = 130
_GET_MAX_VERSION = 131
_GET_IMPLEMENTED_GROUPS = 139
_GET_SIGNATURE_NAME = 140
_GET_PEER_SIGNATURE_NAME = 141
_BIO_EOF = 2
_BIO_INFO = 3
_BIO_GET_KTLS_SEND = 73
_BIO_GET_KTLS_RECV = 76
_BIO_SET_NONBLOCKING = 102
_BIO_SET_FILENAME = 108
_BIO_SET_EOF_RETURN = 130

_VERIFY_PEER = 1
_VERIFY_FAIL_IF_NO_PEER_CERT = 2
_VERIFY_POST_HANDSHAKE = 8
_FILETYPE_PEM = 1
_FILETYPE_ASN1 = 2
_INT_MAX = 0x7FFFFFFF


# --------------------------------------------------------------------- errors

class SSLError(OSError):
    """An error occurred in the SSL implementation."""

    __module__ = "ssl"

    def __str__(self):
        if isinstance(self.strerror, str):
            return self.strerror
        return str(self.args)


class SSLCertVerificationError(SSLError, ValueError):
    """A certificate could not be verified."""

    __module__ = "ssl"


class SSLZeroReturnError(SSLError):
    """SSL/TLS session closed cleanly."""

    __module__ = "ssl"


class SSLWantWriteError(SSLError):
    """Non-blocking SSL socket needs to write more data
before the requested operation can be completed."""

    __module__ = "ssl"


class SSLWantReadError(SSLError):
    """Non-blocking SSL socket needs to read more data
before the requested operation can be completed."""

    __module__ = "ssl"


class SSLSyscallError(SSLError):
    """System error when attempting SSL operation."""

    __module__ = "ssl"


class SSLEOFError(SSLError):
    """SSL/TLS connection terminated abruptly."""

    __module__ = "ssl"


# What _ssl.c calls PY_SSL_ERROR_*, apart from the names above.
_ERROR_NONE = 0

_LIB_SYS = 2
_LIB_PEM = 9
_LIB_X509 = 11
_LIB_SSL = 20
_CERTIFICATE_VERIFY_FAILED = 134
_UNINITIALIZED = 276
_UNEXPECTED_EOF = 294
_CERT_ALREADY_KNOWN = 101
_NO_START_LINE = 108


def _library_of(code):
    return _LIB_SYS if code & 0x80000000 else code >> 23 & 0xFF


def _reason_of(code):
    return code & 0x7FFFFFFF if code & 0x80000000 else code & 0x7FFFFF


def _reason_name(code):
    """The mnemonic of an error code, or None."""
    library = _library_of(code)
    reason = _reason_of(code)
    name = _names.REASONS.get((library, reason))
    if name is None and library != _LIB_SYS and reason < 1 << 18:
        name = _o.text("ERR_reason_error_string", code)
        if name is not None:
            name = name.upper()
            if library == _LIB_SSL and name.startswith("SSL/TLS ALERT "):
                name = "SSLV3" + name[7:]
            name = "_".join("".join([c if c.isalnum() else " " for c in name]).split())
    return name


def _last_error():
    return _call("ERR_peek_last_error")


def _clear_errors():
    _call("ERR_clear_error")


def _error(cls, number, message, line, code=0, connection=None):
    """The exception for an error code of the library, or for none. ``line``
    is where CPython's _ssl.c reports it."""
    library = reason = None
    if number == SSL_ERROR_EOF and connection is not None:
        connection._ended = True
    if code:
        library = _names.LIBRARIES.get(_library_of(code))
        reason = _reason_name(code)
        if message is None:
            message = _o.text("ERR_reason_error_string", code)
    if message is None:
        message = "unknown error (0x%x)" % code
    if library is not None:
        message = "[" + library + ("" if reason is None else ": " + reason) + "] " + message
    verified = connection is not None and cls is SSLCertVerificationError
    if verified:
        verify_code = _call("SSL_get_verify_result", connection._ssl)
        if verify_code == 62:
            verify_message = (
                "Hostname mismatch, certificate is not valid for '" + str(connection._hostname) + "'.")
        elif verify_code == 64:
            verify_message = (
                "IP address mismatch, certificate is not valid for '" + str(connection._hostname) + "'.")
        else:
            verify_message = _o.text("X509_verify_cert_error_string", verify_code)
        message += ": " + str(verify_message)
    error = cls(_reason_of(number), message + " (_ssl.c:" + str(line) + ")")
    error.reason = reason
    error.library = library
    if verified:
        error.verify_code = verify_code
        error.verify_message = verify_message
    _clear_errors()
    return error


def _fail(line, message=None):
    """Raise ``message``, or else what the library reports."""
    code = 0
    if message is None:
        code = _last_error()
    raise _error(SSLError, code, message, line, code)


def _system_error(number, filename=None):
    _clear_errors()
    _k.fail(-number, filename)


def _connection_error(connection, wanted, number, line):
    """The exception for what SSL_get_error answered, ``wanted``. ``number``
    is errno."""
    cls = SSLError
    message = None
    code = _last_error()
    if wanted == SSL_ERROR_ZERO_RETURN:
        cls = SSLZeroReturnError
        message = "TLS/SSL connection has been closed (EOF)"
    elif wanted == SSL_ERROR_WANT_READ:
        cls = SSLWantReadError
        message = "The operation did not complete (read)"
    elif wanted == SSL_ERROR_WANT_WRITE:
        cls = SSLWantWriteError
        message = "The operation did not complete (write)"
    elif wanted == SSL_ERROR_WANT_X509_LOOKUP:
        message = "The operation did not complete (X509 lookup)"
    elif wanted == SSL_ERROR_WANT_CONNECT:
        message = "The operation did not complete (connect)"
    elif wanted == SSL_ERROR_SYSCALL or wanted == SSL_ERROR_SSL:
        library = _library_of(code)
        reason = _reason_of(code)
        if library == _LIB_SSL and reason == _CERTIFICATE_VERIFY_FAILED:
            cls = SSLCertVerificationError
        if code and library == _LIB_SYS:
            _system_error(reason)
        if wanted == SSL_ERROR_SYSCALL:
            if not code:
                _clear_errors()
                if number:
                    _k.fail(-number)
                wanted = SSL_ERROR_EOF
                cls = SSLEOFError
                message = "EOF occurred in violation of protocol"
        elif not code:
            message = "A failure in the SSL library occurred"
        elif library == _LIB_SSL and reason == _UNEXPECTED_EOF:
            wanted = SSL_ERROR_EOF
            cls = SSLEOFError
            message = "EOF occurred in violation of protocol"
    else:
        wanted = SSL_ERROR_INVALID_ERROR_CODE
        message = "Invalid error code"
    return _error(cls, wanted, message, line, code, connection)


# ------------------------------------------------------------------ arguments

def _c_string(value, function):
    """A str argument as a C string."""
    if not isinstance(value, str):
        raise TypeError(function + "() argument must be str, not " + _k.type_name(value))
    if "\0" in value:
        raise ValueError("embedded null character")
    return value.encode("utf-8") + b"\0"


def _path(value, name):
    """A path argument as a C string."""
    try:
        return _k.converted(value) + b"\0"
    except TypeError:
        raise TypeError(name + " should be a valid filesystem path") from None


def _c_int(value):
    number = _k.integer(value)
    if number > _INT_MAX:
        raise OverflowError("signed integer is greater than maximum")
    if number < -_INT_MAX - 1:
        raise OverflowError("signed integer is less than minimum")
    return number


def _bytes_at(address, size):
    return _k.new_bytes(_int_to_ptr(address), size)


# --------------------------------------------------------------- certificates

_STATE_FAILED = "failed to allocate BIO"


def _object_text(name, numeric):
    """The name of an ASN1_OBJECT, or its number."""
    buffer = _stack_alloc(256)
    size = _call_int("OBJ_obj2txt", buffer, 256, name, numeric)
    if size < 0:
        _fail(1170)
    if size > 255:
        memory = _malloc(size + 1)
        if _ptr_is_null(memory):
            raise MemoryError()
        size = _call_int("OBJ_obj2txt", _ptr_to_int(memory), size + 1, name, numeric)
        result = _k.new_bytes(memory, size if size > 0 else 0)
        _free(memory)
        if size < 0:
            _fail(1185)
        return result.decode("utf-8")
    if not size and numeric:
        return None
    return _k.new_bytes(buffer, size).decode("utf-8")


def _string_data(string):
    return _bytes_at(_call("ASN1_STRING_get0_data", string), _call_int("ASN1_STRING_length", string))


def _free_library_memory(address):
    _call("CRYPTO_free", address, _o.NOTHING, 0)


def _name_attribute(entry):
    name = _object_text(_call("X509_NAME_ENTRY_get_object", entry), 0)
    value = _call("X509_NAME_ENTRY_get_data", entry)
    if _call_int("ASN1_STRING_type", value) == 3:  # V_ASN1_BIT_STRING
        return name, _string_data(value)
    slot = _stack_alloc(8)
    _store_i64(slot, 0, 0)
    size = _call_int("ASN1_STRING_to_UTF8", slot, value)
    if size < 0:
        _fail(1223)
    data = _bytes_at(_load_i64(slot, 0), size)
    _free_library_memory(_load_i64(slot, 0))
    return name, data.decode("utf-8")


def _name_tuple(name):
    """An X509_NAME as a tuple of relative names, tuples of attributes."""
    result = []
    relative = []
    level = -1
    for i in range(_call_int("X509_NAME_entry_count", name)):
        entry = _call("X509_NAME_get_entry", name, i)
        place = _call_int("X509_NAME_ENTRY_set", entry)
        if level >= 0 and level != place:
            result.append(tuple(relative))
            relative = []
        level = place
        relative.append(_name_attribute(entry))
    if relative:
        result.append(tuple(relative))
    return tuple(result)


def _memory_bio():
    bio = _call("BIO_new", _call("BIO_s_mem"))
    if not bio:
        raise SSLError(_STATE_FAILED)
    return bio


def _bio_data(bio):
    slot = _stack_alloc(8)
    _store_i64(slot, 0, 0)
    size = _call("BIO_ctrl", bio, _BIO_INFO, 0, slot)
    if not _load_i64(slot, 0) or size < 0:
        raise ValueError("Not a memory BIO")
    return _bytes_at(_load_i64(slot, 0), size)


def _printed(function, value):
    """What a function of the library writes to a BIO about a value."""
    bio = _memory_bio()
    try:
        _call(function, bio, value)
        if not _call("BIO_ctrl_pending", bio):
            return ""
        return _bio_data(bio).decode("utf-8")
    finally:
        _call("BIO_free", bio)


def _general_name(name):
    """A GENERAL_NAME, a type and a pointer, as a pair."""
    kind = _load_i32(_int_to_ptr(name), 0)
    value = _load_i64(_int_to_ptr(name), 8)
    if kind == 4:
        return "DirName", _name_tuple(value)
    if kind == 1:
        return "email", _string_data(value).decode("utf-8")
    if kind == 2:
        return "DNS", _string_data(value).decode("utf-8")
    if kind == 6:
        return "URI", _string_data(value).decode("utf-8")
    if kind == 8:
        return "Registered ID", _object_text(value, 0)
    if kind == 7:
        data = _string_data(value)
        if len(data) == 4:
            text = "%d.%d.%d.%d" % tuple(data)
        elif len(data) == 16:
            text = ":".join(["%X" % (data[i] << 8 | data[i + 1]) for i in range(0, 16, 2)])
        else:
            text = "<invalid>"
        return "IP Address", text
    if kind != 0 and kind != 3 and kind != 5:
        _warn(RuntimeWarning, "Unknown general name type " + str(kind))
    text = _printed("GENERAL_NAME_print", name).partition("\n")[0]
    label, colon, text = text.partition(":")
    if not colon:
        raise ValueError("Invalid value " + label[:200])
    return label, text


def _stack(stack):
    """The addresses that an OpenSSL stack holds."""
    if not stack:
        return []
    return [_call("OPENSSL_sk_value", stack, i) for i in range(_call_int("OPENSSL_sk_num", stack))]


def _alternative_names(certificate):
    names = _call("X509_get_ext_d2i", certificate, 85, 0, 0)  # NID_subject_alt_name
    if not names:
        return None
    try:
        return tuple([_general_name(name) for name in _stack(names)])
    finally:
        _call("GENERAL_NAMES_free", names)


def _uri(name):
    """The text of a GENERAL_NAME that is a URI, or None."""
    if _load_i32(_int_to_ptr(name), 0) != 6:
        return None
    return _string_data(_load_i64(_int_to_ptr(name), 8)).decode("utf-8")


def _access_uris(certificate, method):
    """The URIs of an authority information access method, or None."""
    info = _call("X509_get_ext_d2i", certificate, 177, 0, 0)  # NID_info_access
    if not info:
        return None
    try:
        result = []
        for description in _stack(info):
            address = _int_to_ptr(description)
            if _call_int("OBJ_obj2nid", _load_i64(address, 0)) == method:
                uri = _uri(_load_i64(address, 8))
                if uri is not None:
                    result.append(uri)
        return tuple(result) or None
    finally:
        _call("AUTHORITY_INFO_ACCESS_free", info)


def _distribution_points(certificate):
    points = _call("X509_get_ext_d2i", certificate, 103, 0, 0)  # NID_crl_distribution_points
    if not points:
        return None
    try:
        result = []
        for point in _stack(points):
            # A DIST_POINT_NAME is a type, 0 for full names, and a pointer.
            name = _load_i64(_int_to_ptr(point), 0)
            if not name or _load_i32(_int_to_ptr(name), 0):
                continue
            for general in _stack(_load_i64(_int_to_ptr(name), 8)):
                uri = _uri(general)
                if uri is not None:
                    result.append(uri)
        return tuple(result) or None
    finally:
        _call("CRL_DIST_POINTS_free", points)


def _decoded(certificate):
    """An X509 as the dictionary of getpeercert()."""
    result = {
        "subject": _name_tuple(_call("X509_get_subject_name", certificate)),
        "issuer": _name_tuple(_call("X509_get_issuer_name", certificate)),
        "version": _call("X509_get_version", certificate) + 1,
        "serialNumber": _printed("i2a_ASN1_INTEGER", _call("X509_get_serialNumber", certificate)),
        "notBefore": _printed("ASN1_TIME_print", _call("X509_get0_notBefore", certificate)),
        "notAfter": _printed("ASN1_TIME_print", _call("X509_get0_notAfter", certificate)),
    }
    for key, value in (
            ("subjectAltName", _alternative_names(certificate)),
            ("OCSP", _access_uris(certificate, 178)),
            ("caIssuers", _access_uris(certificate, 179)),
            ("crlDistributionPoints", _distribution_points(certificate))):
        if value is not None:
            result[key] = value
    return result


def _der(function, value):
    """The bytes that an i2d function makes of a value, or None."""
    slot = _stack_alloc(8)
    _store_i64(slot, 0, 0)
    size = _call_int(function, value, slot)
    if size < 0 or not _load_i64(slot, 0):
        return None
    result = _bytes_at(_load_i64(slot, 0), size)
    _free_library_memory(_load_i64(slot, 0))
    return result


def _certificate_der(certificate):
    result = _der("i2d_X509", certificate)
    if result is None:
        _fail(1892)
    return result


class Certificate:
    """A certificate of a connection's chain."""

    __module__ = "_ssl"
    __slots__ = ("_x509",)

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_ssl.Certificate' instances")

    def __del__(self):
        _call("X509_free", self._x509)

    def __repr__(self):
        bio = _memory_bio()
        try:
            # XN_FLAG_RFC2253
            if _call_int("X509_NAME_print_ex", bio, _call("X509_get_subject_name", self._x509), 0, 0x1110317) <= 0:
                _fail(144)
            name = _bio_data(bio).decode("utf-8") if _call("BIO_ctrl_pending", bio) else ""
        finally:
            _call("BIO_free", bio)
        return "<_ssl.Certificate '" + name + "'>"

    def __hash__(self):
        return _call("X509_subject_name_hash", self._x509)

    def __eq__(self, other):
        if type(other) is not Certificate:
            return NotImplemented
        return _call_int("X509_cmp", self._x509, other._x509) == 0

    def __ne__(self, other):
        if type(other) is not Certificate:
            return NotImplemented
        return _call_int("X509_cmp", self._x509, other._x509) != 0

    def public_bytes(self, format=ENCODING_PEM):
        format = _k.int_argument(format)
        if format == ENCODING_PEM:
            function = "PEM_write_bio_X509"
        elif format == 0x101:
            function = "PEM_write_bio_X509_AUX"
        elif format == ENCODING_DER:
            function = "i2d_X509_bio"
        else:
            raise ValueError("Unsupported format")
        bio = _memory_bio()
        try:
            if _call_int(function, bio, self._x509) != 1:
                _fail(105)
            data = _bio_data(bio)
        finally:
            _call("BIO_free", bio)
        return data if format == ENCODING_DER else data.decode("utf-8")

    def get_info(self):
        return _decoded(self._x509)


def _certificate(x509):
    """The object that takes over a reference to an X509."""
    result = object.__new__(Certificate)
    result._x509 = x509
    return result


def _certificates(stack):
    result = []
    for x509 in _stack(stack):
        _call("X509_up_ref", x509)
        result.append(_certificate(x509))
    return result


# -------------------------------------------------------------------- ciphers

def _cipher_tuple(cipher):
    return (_o.text("SSL_CIPHER_get_name", cipher), _o.text("SSL_CIPHER_get_version", cipher),
            _call_int("SSL_CIPHER_get_bits", cipher, 0))


def _cipher_part(function, cipher):
    number = _call_int(function, cipher)
    return _o.text("OBJ_nid2ln", number) if number else None


def _cipher_dict(cipher):
    buffer = _stack_alloc(512)
    _store_i8(buffer, 0, 0)
    _call("SSL_CIPHER_description", cipher, buffer, 511)
    description = _o.c_text(_ptr_to_int(buffer))
    if len(description) > 1 and description[-1] == "\n":
        description = description[:-1]
    strength = _call_int("SSL_CIPHER_get_bits", cipher, buffer)
    return {
        "id": _call("SSL_CIPHER_get_id", cipher) & 0xFFFFFFFF,
        "name": _o.text("SSL_CIPHER_get_name", cipher),
        "protocol": _o.text("SSL_CIPHER_get_version", cipher),
        "description": description,
        "strength_bits": strength,
        "alg_bits": _load_i32(buffer, 0),
        "aead": _call_int("SSL_CIPHER_is_aead", cipher) != 0,
        "symmetric": _cipher_part("SSL_CIPHER_get_cipher_nid", cipher),
        "digest": _cipher_part("SSL_CIPHER_get_digest_nid", cipher),
        "kea": _cipher_part("SSL_CIPHER_get_kx_nid", cipher),
        "auth": _cipher_part("SSL_CIPHER_get_auth_nid", cipher),
    }


# ---------------------------------------------------------------- connections

# The connections and contexts by the address of what the library has.
_connections = {}
_contexts = {}

_NONBLOCKING = 0
_BLOCKING = 1
_TIMED_OUT = 2
_CLOSED = 3
_READY = 4


def _select(sock, writing, timeout):
    """Wait as long as a socket's timeout, in nanoseconds, allows."""
    if sock is None or timeout == 0:
        return _NONBLOCKING
    if timeout < 0:
        return _TIMED_OUT if sock._wait > 0 else _BLOCKING
    if sock._descriptor == -1:
        return _CLOSED
    return _READY if _ready(sock._descriptor, 4 if writing else 1, _k.monotonic_ns() + timeout) else _TIMED_OUT


class SSLSession:
    __module__ = "_ssl"
    __slots__ = ("_session", "_context")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_ssl.SSLSession' instances")

    def __del__(self):
        _call("SSL_SESSION_free", self._session)

    def __eq__(self, other):
        if type(other) is not SSLSession:
            return NotImplemented
        return self is other or self.id == other.id

    def __ne__(self, other):
        if type(other) is not SSLSession:
            return NotImplemented
        return self is not other and self.id != other.id

    __hash__ = None

    @property
    def has_ticket(self):
        """Does the session contain a ticket?"""
        return _call_int("SSL_SESSION_has_ticket", self._session) != 0

    @property
    def id(self):
        """Session ID."""
        size = _stack_alloc(8)
        data = _call("SSL_SESSION_get_id", self._session, size)
        return _bytes_at(data, _load_i32(size, 0))

    @property
    def ticket_lifetime_hint(self):
        """Ticket life time hint."""
        return _call("SSL_SESSION_get_ticket_lifetime_hint", self._session)

    @property
    def time(self):
        """Session creation time (seconds since epoch)."""
        if _o.function("SSL_SESSION_get_time_ex"):
            return _call("SSL_SESSION_get_time_ex", self._session)
        return _call("SSL_SESSION_get_time", self._session)

    @property
    def timeout(self):
        """Session timeout (delta in seconds)."""
        return _call("SSL_SESSION_get_timeout", self._session)


class _SSLSocket:
    __module__ = "_ssl"
    __slots__ = (
        "_ssl", "_layer", "_context", "_seen_zero", "_server", "_owner", "_hostname", "_ended", "_raised",
        "__weakref__")

    def __new__(cls, *args, **kwargs):
        raise TypeError("cannot create '_ssl._SSLSocket' instances")

    def __del__(self):
        ssl = self._ssl
        if ssl:
            self._ssl = 0
            _connections.pop(ssl, None)
            # Without this the library would forget the session.
            _call("SSL_set_shutdown", ssl, 1 | _call_int("SSL_get_shutdown", ssl))
            _call("SSL_free", ssl)

    def _open(self, line):
        """The socket below, or None between memory BIOs."""
        if self._layer is None:
            return None
        sock = self._layer()
        if sock is None or sock._descriptor == -1:
            _fail(line, "Underlying socket connection gone")
        # The program may have changed the blocking state.
        self._set_nonblocking(1 if sock._wait >= 0 else 0)
        return sock

    def _set_nonblocking(self, flag):
        _call("BIO_ctrl", _call("SSL_get_rbio", self._ssl), _BIO_SET_NONBLOCKING, flag, 0)
        _call("BIO_ctrl", _call("SSL_get_wbio", self._ssl), _BIO_SET_NONBLOCKING, flag, 0)

    def _refuse_ended(self):
        if self._ended:
            raise _error(SSLEOFError, SSL_ERROR_EOF, "EOF occurred in violation of protocol", 675)

    def _run(self, failed, name, a=0, b=0, c=0, d=0):
        """``(result, SSL error, errno)`` of an operation. ``failed`` is the
        largest result that means an error."""
        result, number = _o.run(name, self._ssl, a, b, c, d)
        wanted = _ERROR_NONE
        if result <= failed:
            wanted = _call_int("SSL_get_error", self._ssl, result)
        return result, wanted, number

    def _finish(self, failed, outcome, line):
        """Raise the error of an operation, if it had one."""
        raised = self._raised
        self._raised = None
        if failed:
            error = _connection_error(self, outcome[1], outcome[2], line)
            if raised is not None:
                error.__context__ = raised
            raise error
        if raised is not None:
            raise raised

    def _repeat(self, sock, deadline, late, closed, failed, name, a=0, b=0, c=0, d=0):
        """The outcome of an operation, begun again when the socket is ready
        as long as it has a timeout and the operation waits for it."""
        timeout = 0 if sock is None else sock._wait
        while True:
            outcome = self._run(failed, name, a, b, c, d)
            if self._raised is not None:
                return outcome
            _k.check_signals()
            wanted = outcome[1]
            if wanted != SSL_ERROR_WANT_READ and wanted != SSL_ERROR_WANT_WRITE:
                return outcome
            if deadline:
                timeout = deadline - _k.monotonic_ns()
            state = _select(sock, wanted == SSL_ERROR_WANT_WRITE, timeout)
            if state == _TIMED_OUT:
                raise TimeoutError(late)
            if state == _CLOSED and closed is not None:
                raise SSLError(closed)
            if state == _NONBLOCKING:
                return outcome

    def do_handshake(self):
        sock = self._open(1084)
        self._refuse_ended()
        outcome = self._repeat(
            sock, _deadline(sock), "_ssl.c:1130: The handshake operation timed out",
            "_ssl.c:1134: Underlying socket has been closed.", 0, "SSL_do_handshake")
        self._finish(outcome[0] < 1, outcome, 1148)

    def uses_ktls_for_send(self):
        """Check if the Kernel TLS data-path is used for sending."""
        return _call("BIO_ctrl", _call("SSL_get_wbio", self._ssl), _BIO_GET_KTLS_SEND, 0, 0) == 1

    def uses_ktls_for_recv(self):
        """Check if the Kernel TLS data-path is used for receiving."""
        return _call("BIO_ctrl", _call("SSL_get_rbio", self._ssl), _BIO_GET_KTLS_RECV, 0, 0) == 1

    def _prepare_write(self, sock):
        state = _select(sock, True, 0 if sock is None else sock._wait)
        if state == _TIMED_OUT:
            raise TimeoutError("The write operation timed out")
        if state == _CLOSED:
            raise SSLError("Underlying socket has been closed.")

    def sendfile(self, fd, offset, size, flags=0, /):
        """Write size bytes from offset in the file descriptor fd to the SSL connection.

This method uses the zero-copy technique and returns the number of
bytes written.  It should be called only when Kernel TLS is used for
sending data in the connection.

The meaning of flags is platform dependent."""
        fd = _k.int_argument(fd)
        offset = _k.size_integer(offset)
        size = _k.size_integer(size)
        flags = _k.int_argument(flags)
        sock = self._open(2681)
        self._refuse_ended()
        deadline = _deadline(sock)
        self._prepare_write(sock)
        outcome = self._repeat(
            sock, deadline, "The sendfile operation timed out", "Underlying socket has been closed.",
            -1, "SSL_sendfile", fd, offset, size, flags)
        if outcome[1] == SSL_ERROR_SSL and _reason_of(_call("ERR_peek_error")) == _UNINITIALIZED:
            _fail(2768, "Some I/O error occurred in sendfile()")
        self._finish(outcome[0] < 0, outcome, 2773)
        return outcome[0]

    def write(self, b, /):
        """Writes the bytes-like object b into the SSL object.

Returns the number of bytes written."""
        memory = _k.Buffers((b,), False)
        try:
            sock = self._open(2813)
            self._refuse_ended()
            deadline = _deadline(sock)
            self._prepare_write(sock)
            count = _stack_alloc(8)
            _store_i64(count, 0, 0)
            outcome = self._repeat(
                sock, deadline, "The write operation timed out", "Underlying socket has been closed.",
                0, "SSL_write_ex", memory.data(), memory.total, count)
            self._finish(outcome[0] == 0, outcome, 2886)
            return _load_i64(count, 0)
        finally:
            memory.release()

    def pending(self):
        """Returns the number of already decrypted bytes available for read, pending on the connection."""
        return _call_int("SSL_pending", self._ssl)

    def read(self, size, buffer=_k, /):
        """read(size, [buffer])
Read up to size bytes from the SSL socket."""
        size = _k.size_integer(size)
        if buffer is _k:
            if size < 0:
                raise ValueError("size should not be negative")
            sock = self._open(2958)
            self._refuse_ended()
            if not size:
                return b""
            memory = _malloc(size)
            if _ptr_is_null(memory):
                raise MemoryError()
            try:
                return _k.new_bytes(memory, self._receive(sock, _ptr_to_int(memory), size))
            finally:
                _free(memory)
        try:
            memory = _k.Buffers((buffer,), True)
        except (TypeError, BufferError):
            raise TypeError("read() argument 2 must be read-write bytes-like object, not "
                            + _k.type_name(buffer)) from None
        try:
            sock = self._open(2958)
            self._refuse_ended()
            if size <= 0 or size > memory.total:
                size = memory.total
                if size > _INT_MAX:
                    raise OverflowError("maximum length can't fit in a C 'int'")
                if not size:
                    return 0
            return self._receive(sock, memory.data(), size)
        finally:
            memory.release()

    def _receive(self, sock, address, size):
        """Read into memory. The size is 0 after the peer's close_notify."""
        count = _stack_alloc(8)
        _store_i64(count, 0, 0)
        outcome = self._repeat(
            sock, _deadline(sock), "The read operation timed out", None, 0, "SSL_read_ex", address, size, count)
        if (outcome[1] == SSL_ERROR_ZERO_RETURN and self._raised is None
                and _call_int("SSL_get_shutdown", self._ssl) == 2):
            return 0
        self._finish(outcome[0] == 0, outcome, 3043)
        return _load_i64(count, 0)

    def getpeercert(self, der=False, /):
        """Returns the certificate for the peer.

If no certificate was provided, returns None.  If a certificate was
provided, but not validated, returns an empty dictionary.  Otherwise
returns a dict containing information about the peer certificate.

If the optional argument is True, returns a DER-encoded copy of the
peer certificate, or None if no certificate was provided.  This will
return the certificate even if it wasn't validated."""
        if not _call_int("SSL_is_init_finished", self._ssl):
            raise ValueError("handshake not done yet")
        certificate = _call("SSL_get1_peer_certificate", self._ssl)
        if not certificate:
            return None
        try:
            if der:
                return _certificate_der(certificate)
            if not _call_int("SSL_CTX_get_verify_mode", _call("SSL_get_SSL_CTX", self._ssl)) & _VERIFY_PEER:
                return {}
            return _decoded(certificate)
        finally:
            _call("X509_free", certificate)

    def get_channel_binding(self, cb_type="tls-unique"):
        """Get channel binding data for current connection.

Raise ValueError if the requested `cb_type` is not supported.  Return bytes
of the data or None if the data is not available (e.g. before the
handshake).  Only 'tls-unique' channel binding data from RFC 5929 is
supported."""
        _c_string(cb_type, "get_channel_binding")
        if cb_type != "tls-unique":
            raise ValueError("'" + cb_type + "' channel binding type not implemented")
        buffer = _stack_alloc(128)
        if (_call_int("SSL_session_reused", self._ssl) != 0) != (not self._server):
            size = _call("SSL_get_finished", self._ssl, buffer, 128)
        else:
            size = _call("SSL_get_peer_finished", self._ssl, buffer, 128)
        return _k.new_bytes(buffer, size) if size else None

    def cipher(self):
        current = _call("SSL_get_current_cipher", self._ssl)
        return _cipher_tuple(current) if current else None

    def group(self):
        if not _o.function("SSL_get0_group_name"):
            raise NotImplementedError("Getting selected group requires OpenSSL 3.2 or later.")
        # The library reads the session without a look whether there is one.
        if not _call("SSL_get_session", self._ssl):
            return None
        return _o.text("SSL_get0_group_name", self._ssl)

    def _signature_name(self, own):
        if OPENSSL_VERSION_NUMBER < 0x30500000:
            raise NotImplementedError("Getting sig algorithms requires OpenSSL 3.5 or later.")
        slot = _stack_alloc(8)
        _store_i64(slot, 0, 0)
        if not _call("SSL_ctrl", self._ssl, _GET_SIGNATURE_NAME if own else _GET_PEER_SIGNATURE_NAME, 0, slot):
            return None
        return _o.c_text(_load_i64(slot, 0))

    def client_sigalg(self):
        return self._signature_name(not self._server)

    def server_sigalg(self):
        return self._signature_name(self._server)

    def shared_ciphers(self):
        server = _call("SSL_get_ciphers", self._ssl)
        client = _call("SSL_get_client_ciphers", self._ssl)
        if not server or not client:
            return None
        offered = _stack(client)
        return [_cipher_tuple(cipher) for cipher in _stack(server) if cipher in offered]

    def version(self):
        if not _call_int("SSL_is_init_finished", self._ssl):
            return None
        version = _o.text("SSL_get_version", self._ssl)
        return None if version == "unknown" else version

    def selected_alpn_protocol(self):
        slot = _stack_alloc(16)
        _store_i64(slot, 0, 0)
        _store_i64(slot, 8, 0)
        _call("SSL_get0_alpn_selected", self._ssl, slot, slot + 8)
        data = _load_i64(slot, 0)
        return _bytes_at(data, _load_i32(slot, 8)).decode("utf-8") if data else None

    def compression(self):
        method = _call("SSL_get_current_compression", self._ssl)
        kind = _call_int("COMP_get_type", method) if method else 0
        return _o.text("OBJ_nid2sn", kind) if kind else None

    def shutdown(self):
        """Does the SSL shutdown handshake with the remote end."""
        sock = self._open(3091)
        deadline = _deadline(sock)
        timeout = 0 if sock is None else sock._wait
        zeros = 0
        while True:
            if self._seen_zero:
                # What the peer sends after its close_notify is not ours.
                _call("SSL_set_read_ahead", self._ssl, 0)
            outcome = self._run(-1, "SSL_shutdown")
            if self._raised is not None or outcome[0] > 0:
                break
            if outcome[0] == 0:
                zeros += 1
                if zeros > 1:
                    break
                # Ours is sent, now receive the peer's.
                self._seen_zero = True
                continue
            if deadline:
                timeout = deadline - _k.monotonic_ns()
            wanted = outcome[1]
            if wanted != SSL_ERROR_WANT_READ and wanted != SSL_ERROR_WANT_WRITE:
                break
            state = _select(sock, wanted == SSL_ERROR_WANT_WRITE, timeout)
            if state == _TIMED_OUT:
                raise TimeoutError("The read operation timed out" if wanted == SSL_ERROR_WANT_READ
                                   else "The write operation timed out")
            if state != _READY:
                break
        self._finish(outcome[0] < 0, outcome, 3169)
        return sock

    def verify_client_post_handshake(self):
        """Initiate TLS 1.3 post-handshake authentication"""
        if not _call_int("SSL_verify_client_post_handshake", self._ssl):
            _fail(3250)

    def get_unverified_chain(self):
        chain = _call("SSL_get_peer_cert_chain", self._ssl)
        if self._server:
            # A server's chain does not begin with the peer's certificate.
            peer = _call("SSL_get1_peer_certificate", self._ssl)
            if not peer:
                return None
            return [_certificate(peer)] + _certificates(chain)
        return _certificates(chain) if chain else None

    def get_verified_chain(self):
        chain = _call("SSL_get0_verified_chain", self._ssl)
        return _certificates(chain) if chain else None

    @property
    def context(self):
        """This changes the context associated with the SSLSocket.

This is typically used from within a callback function set by the sni_callback
on the SSLContext to change the certificate information associated with the
SSLSocket before the cryptographic exchange handshake messages."""
        return self._context

    @context.setter
    def context(self, value):
        if not isinstance(value, _SSLContext):
            raise TypeError("The value must be a SSLContext")
        self._context = value
        _call("SSL_set_SSL_CTX", self._ssl, value._ctx)
        _call("SSL_set_msg_callback", self._ssl, 0 if value._message is None else _c["message"])

    @property
    def server_side(self):
        """Whether this is a server-side socket."""
        return self._server

    @property
    def server_hostname(self):
        """The currently set server hostname (for SNI)."""
        return self._hostname

    @property
    def owner(self):
        """The Python-level owner of this object.

Passed as "self" in servername callback."""
        return None if self._owner is None else self._owner()

    @owner.setter
    def owner(self, value):
        self._owner = _weakref.ref(value)

    @property
    def session(self):
        """The underlying SSLSession object."""
        session = _call("SSL_get1_session", self._ssl)
        if not session:
            return None
        result = object.__new__(SSLSession)
        result._session = session
        result._context = self._context
        return result

    @session.setter
    def session(self, value):
        if type(value) is not SSLSession:
            raise TypeError("Value is not a SSLSession.")
        if self._context._ctx != value._context._ctx:
            raise ValueError("Session refers to a different SSLContext.")
        if self._server:
            raise ValueError("Cannot set session for server-side SSLSocket.")
        if _call_int("SSL_is_init_finished", self._ssl):
            raise ValueError("Cannot set session after handshake.")
        if not _call_int("SSL_set_session", self._ssl, value._session):
            _fail(3332)

    @property
    def session_reused(self):
        """Was the client session reused during handshake?"""
        return _call_int("SSL_session_reused", self._ssl) != 0


def _deadline(sock):
    """When an operation with a socket's timeout ends, or 0."""
    if sock is None or sock._wait <= 0:
        return 0
    return _k.monotonic_ns() + sock._wait


def _presented(connection):
    """What a callback gets for a connection; None when that is gone."""
    if connection._owner is not None:
        return connection._owner()
    if connection._layer is not None:
        return connection._layer()
    return connection


def _connect(context, sock, server, hostname, owner, session, incoming, outgoing):
    """A new connection over a socket or two memory BIOs."""
    if hostname is not None:
        if not isinstance(hostname, str):
            raise TypeError("must be str, not " + _k.type_name(hostname))
        encoded = hostname.encode("ascii")
        if 0 in encoded:
            raise TypeError("argument must be encoded string without null bytes, not str")
        encoded += b"\0"
    if server and context._protocol == PROTOCOL_TLS_CLIENT:
        _fail(933, "Cannot create a server socket with a PROTOCOL_TLS_CLIENT context")
    if not server and context._protocol == PROTOCOL_TLS_SERVER:
        _fail(940, "Cannot create a client socket with a PROTOCOL_TLS_SERVER context")
    _clear_errors()
    self = object.__new__(_SSLSocket)
    self._ssl = 0
    self._layer = self._owner = self._hostname = self._raised = None
    self._context = context
    self._seen_zero = self._ended = False
    self._server = server
    ssl = _call("SSL_new", context._ctx)
    if not ssl:
        _fail(964)
    self._ssl = ssl
    _connections[ssl] = _weakref.ref(self)
    if server:
        _call("SSL_set_session_id_context", ssl, b"Python\0", 7)
    if sock is not None:
        _call("SSL_set_fd", ssl, sock._descriptor)
    else:
        # SSL_set_bio takes over a reference to each.
        _call("BIO_up_ref", incoming._bio)
        _call("BIO_up_ref", outgoing._bio)
        _call("SSL_set_bio", ssl, incoming._bio, outgoing._bio)
    # SSL_MODE_ACCEPT_MOVING_WRITE_BUFFER | SSL_MODE_AUTO_RETRY
    _call("SSL_ctrl", ssl, _MODE, 2 | 4, 0)
    if context._post_handshake:
        if not server:
            _call("SSL_set_post_handshake_auth", ssl, 1)
        else:
            mode = _call_int("SSL_get_verify_mode", ssl)
            if mode & _VERIFY_PEER:
                _call("SSL_set_verify", ssl, mode | _VERIFY_POST_HANDSHAKE, _call("SSL_get_verify_callback", ssl))
    if hostname is not None:
        self._hostname = _named(ssl, context, hostname, encoded)
    if sock is not None and sock._wait >= 0:
        self._set_nonblocking(1)
    _call("SSL_set_accept_state" if server else "SSL_set_connect_state", ssl)
    if sock is not None:
        self._layer = _weakref.ref(sock)
    if owner is not None:
        self.owner = owner
    if session is not None:
        self.session = session
    return self


def _named(ssl, context, hostname, encoded):
    """Ask for a server by name, and have its certificate checked for it."""
    if not hostname or hostname[0] == ".":
        raise ValueError("server_hostname cannot be an empty string or start with a leading dot.")
    address = _call("a2i_IPADDRESS", encoded)
    if not address:
        _clear_errors()
    try:
        if not address and not _call("SSL_ctrl", ssl, _SET_HOST_NAME, 0, encoded):
            _fail(891)
        if context._check_hostname:
            parameters = _call("SSL_get0_param", ssl)
            if not address:
                if not _call_int("X509_VERIFY_PARAM_set1_host", parameters, encoded, len(hostname)):
                    _fail(900)
            elif not _call_int(
                    "X509_VERIFY_PARAM_set1_ip", parameters, _call("ASN1_STRING_get0_data", address),
                    _call_int("ASN1_STRING_length", address)):
                _fail(906)
    finally:
        if address:
            _call("ASN1_OCTET_STRING_free", address)
    return hostname


# ------------------------------------------------------------------- contexts

_VERIFY_MODES = {
    CERT_NONE: 0,
    CERT_OPTIONAL: _VERIFY_PEER,
    CERT_REQUIRED: _VERIFY_PEER | _VERIFY_FAIL_IF_NO_PEER_CERT,
}


class _Password:
    """What load_cert_chain() answers when a key file asks for a password."""

    __slots__ = ("callable", "data", "error")

    def __init__(self, password):
        self.callable = None
        self.data = b""
        self.error = None
        if password is None:
            return
        if callable(password):
            self.callable = password
        else:
            self._set(password, "password should be a string or callable")

    def _set(self, password, message):
        if isinstance(password, str):
            password = password.encode("utf-8")
        elif not isinstance(password, (bytes, bytearray)):
            raise TypeError(message)
        if len(password) > _INT_MAX:
            raise ValueError("password cannot be longer than " + str(_INT_MAX) + " bytes")
        self.data = bytes(password)

    def write(self, buffer, size):
        """Put the password into the library's buffer. The library may ask
        again after a failure."""
        if self.error is not None:
            return -1
        try:
            if self.callable is not None:
                self._set(self.callable(), "password callback must return a string")
            data = self.data
            if len(data) > size:
                raise ValueError("password cannot be longer than " + str(size) + " bytes")
        except BaseException as error:
            self.error = error
            return -1
        _memcpy(_int_to_ptr(buffer), _k.bytes_address(data), len(data))
        return len(data)


# The passwords of the load_cert_chain() calls that run, by a number.
_passwords = {}
_password_count = 0


class _SSLContext:
    __module__ = "_ssl"
    __slots__ = (
        "_ctx", "_protocol", "_alpn", "_servername", "_check_hostname", "_post_handshake", "_message",
        "_keylog_name", "_keylog_file", "_psk_client", "_psk_server", "__weakref__")

    def __new__(cls, protocol, /):
        protocol = _k.int_argument(protocol)
        method = ""
        old = ""
        if protocol == 1 and HAS_SSLv3:
            method = "SSLv3_method"
            old = "PROTOCOL_SSLv3"
        elif protocol == 3:
            method = "TLSv1_method"
            old = "PROTOCOL_TLSv1"
        elif protocol == 4:
            method = "TLSv1_1_method"
            old = "PROTOCOL_TLSv1_1"
        elif protocol == 5:
            method = "TLSv1_2_method"
            old = "PROTOCOL_TLSv1_2"
        elif protocol == PROTOCOL_TLS:
            method = "TLS_method"
            old = "PROTOCOL_TLS"
        elif protocol == PROTOCOL_TLS_CLIENT:
            method = "TLS_client_method"
        elif protocol == PROTOCOL_TLS_SERVER:
            method = "TLS_server_method"
        if not method or not _o.function(method):
            raise ValueError("invalid or unsupported protocol version " + str(protocol))
        if old:
            _warn(DeprecationWarning, "ssl." + old + " is deprecated")
        ctx = _call("SSL_CTX_new", _call(method))
        if not ctx:
            _fail(3587)
        self = object.__new__(cls)
        self._ctx = ctx
        self._protocol = protocol
        self._alpn = b""
        self._servername = self._message = self._psk_client = self._psk_server = None
        self._keylog_name = self._keylog_file = None
        self._post_handshake = False
        self._check_hostname = protocol == PROTOCOL_TLS_CLIENT
        _contexts[ctx] = _weakref.ref(self)
        self._verify(CERT_REQUIRED if self._check_hostname else CERT_NONE)
        options = OP_ALL | OP_NO_COMPRESSION | OP_CIPHER_SERVER_PREFERENCE
        if protocol != 1:
            options |= OP_NO_SSLv3
        _call("SSL_CTX_set_options", ctx, options)
        if not _call_int("SSL_CTX_set_cipher_list", ctx, _DEFAULT_CIPHERS.encode("ascii") + b"\0"):
            _clear_errors()
            raise SSLError("No cipher can be selected.")
        if protocol in (PROTOCOL_TLS, PROTOCOL_TLS_CLIENT, PROTOCOL_TLS_SERVER):
            if not _call("SSL_CTX_ctrl", ctx, _SET_MIN_VERSION, PROTO_TLSv1_2, 0):
                raise ValueError("Failed to set minimum protocol 0x303")
        _call("SSL_CTX_ctrl", ctx, _MODE, 0x10, 0)  # SSL_MODE_RELEASE_BUFFERS
        parameters = _call("SSL_CTX_get0_param", ctx)
        _call("X509_VERIFY_PARAM_set_flags", parameters, VERIFY_X509_TRUSTED_FIRST)
        _call("X509_VERIFY_PARAM_set_hostflags", parameters, HOSTFLAG_NO_PARTIAL_WILDCARDS)
        _call("SSL_CTX_set_post_handshake_auth", ctx, 0)
        return self

    def __del__(self):
        ctx = self._ctx
        self._ctx = 0
        if self._keylog_file is not None:
            self._keylog_file.close()
        _contexts.pop(ctx, None)
        # The SSL_CTX may live on in connections that got another context.
        _call("SSL_CTX_callback_ctrl", ctx, _SET_SERVERNAME_CALLBACK, 0)
        _call("SSL_CTX_free", ctx)

    def _verify(self, mode):
        bits = _VERIFY_MODES.get(mode)
        if bits is None:
            raise ValueError("invalid value for verify_mode")
        _call("SSL_CTX_set_verify", self._ctx, bits, _c["verify"])

    def _wrap_socket(self, sock, server_side, server_hostname=None, *, owner=None, session=None):
        if not isinstance(sock, _socket):
            raise TypeError("_wrap_socket() argument 'sock' must be _socket.socket, not " + _k.type_name(sock))
        return _connect(self, sock, bool(server_side), server_hostname, owner, session, None, None)

    def _wrap_bio(self, incoming, outgoing, server_side, server_hostname=None, *, owner=None, session=None):
        if not isinstance(incoming, MemoryBIO):
            raise TypeError("_wrap_bio() argument 'incoming' must be _ssl.MemoryBIO, not " + _k.type_name(incoming))
        if not isinstance(outgoing, MemoryBIO):
            raise TypeError("_wrap_bio() argument 'outgoing' must be _ssl.MemoryBIO, not " + _k.type_name(outgoing))
        return _connect(self, None, bool(server_side), server_hostname, owner, session, incoming, outgoing)

    def set_ciphers(self, cipherlist, /):
        if not _call_int("SSL_CTX_set_cipher_list", self._ctx, _c_string(cipherlist, "set_ciphers")):
            _clear_errors()
            raise SSLError("No cipher can be selected.")

    def set_ciphersuites(self, ciphersuites, /):
        if not _call_int("SSL_CTX_set_ciphersuites", self._ctx, _c_string(ciphersuites, "set_ciphersuites")):
            _fail(3796, "No cipher suite can be selected.")

    def get_ciphers(self):
        ssl = _call("SSL_new", self._ctx)
        if not ssl:
            _fail(3819)
        try:
            return [_cipher_dict(cipher) for cipher in _stack(_call("SSL_get_ciphers", ssl))]
        finally:
            _call("SSL_free", ssl)

    def set_groups(self, grouplist, /):
        if not _call("SSL_CTX_ctrl", self._ctx, _SET_GROUPS_LIST, 0, _c_string(grouplist, "set_groups")):
            _fail(3858, "unrecognized group")

    def get_groups(self, *, include_aliases=False):
        if OPENSSL_VERSION_NUMBER < 0x30500000:
            raise NotImplementedError("Getting implemented groups requires OpenSSL 3.5 or later.")
        groups = _call("OPENSSL_sk_new_null")
        if not groups:
            _fail(3884, "Can't allocate stack")
        try:
            if not _call("SSL_CTX_ctrl", self._ctx, _GET_IMPLEMENTED_GROUPS, 1 if include_aliases else 0, groups):
                _fail(3889, "Can't get groups")
            return [_o.c_text(name) for name in _stack(groups)]
        finally:
            _call("OPENSSL_sk_free", groups)

    def set_client_sigalgs(self, sigalgslist, /):
        names = _c_string(sigalgslist, "set_client_sigalgs")
        if not _call("SSL_CTX_ctrl", self._ctx, _SET_CLIENT_SIGALGS_LIST, 0, names):
            _fail(3948, "unrecognized signature algorithm")

    def set_server_sigalgs(self, sigalgslist, /):
        names = _c_string(sigalgslist, "set_server_sigalgs")
        if not _call("SSL_CTX_ctrl", self._ctx, _SET_SIGALGS_LIST, 0, names):
            _fail(3973, "unrecognized signature algorithm")

    def _set_alpn_protocols(self, protos, /):
        memory = _k.Buffers((protos,), False)
        try:
            data = _bytes_at(memory.data(), memory.total)
        finally:
            memory.release()
        self._alpn = data
        if _call_int("SSL_CTX_set_alpn_protos", self._ctx, data, len(data)):
            raise MemoryError()
        _call("SSL_CTX_set_alpn_select_cb", self._ctx, _c["alpn"], self._ctx)

    def load_cert_chain(self, certfile, keyfile=None, password=None):
        global _password_count
        _o.clear_errno()
        _clear_errors()
        certificate = _path(certfile, "certfile")
        key = certificate if keyfile is None else _path(keyfile, "keyfile")
        answer = _Password(password)
        ctx = self._ctx
        former = _call("SSL_CTX_get_default_passwd_cb", ctx)
        former_data = _call("SSL_CTX_get_default_passwd_cb_userdata", ctx)
        _password_count += 1
        number = _password_count
        _passwords[number] = answer
        _call("SSL_CTX_set_default_passwd_cb", ctx, _c["password"])
        _call("SSL_CTX_set_default_passwd_cb_userdata", ctx, number)
        try:
            result, errno = _o.run("SSL_CTX_use_certificate_chain_file", ctx, certificate)
            if result != 1:
                self._refuse_file(answer, errno, certificate, 4680)
            result, errno = _o.run("SSL_CTX_use_PrivateKey_file", ctx, key, _FILETYPE_PEM)
            if result != 1:
                self._refuse_file(answer, errno, key, 4701)
            if _call_int("SSL_CTX_check_private_key", ctx) != 1:
                _fail(4710)
        finally:
            _call("SSL_CTX_set_default_passwd_cb", ctx, former)
            _call("SSL_CTX_set_default_passwd_cb_userdata", ctx, former_data)
            del _passwords[number]

    def _refuse_file(self, answer, errno, path, line):
        if answer.error is not None:
            _clear_errors()
            raise answer.error
        if errno:
            _system_error(errno, path[:-1].decode("utf-8", "surrogateescape"))
        _fail(line)

    def load_dh_params(self, path, /):
        with open(path, "rb") as file:
            data = file.read()
        bio = _call("BIO_new_mem_buf", data, len(data))
        parameters = _call("PEM_read_bio_DHparams", bio, 0, 0, 0)
        _call("BIO_free", bio)
        if not parameters:
            _fail(5038)
        result = _call("SSL_CTX_ctrl", self._ctx, _SET_TMP_DH, 0, parameters)
        _call("DH_free", parameters)
        if not result:
            _fail(5044)

    def load_verify_locations(self, cafile=None, capath=None, cadata=None):
        _o.clear_errno()
        if cafile is None and capath is None and cadata is None:
            raise TypeError("cafile, capath and cadata cannot be all omitted")
        file = 0 if cafile is None else _path(cafile, "cafile")
        folder = 0 if capath is None else _path(capath, "capath")
        if isinstance(cadata, str):
            if not cadata.isascii():
                raise TypeError("cadata should be an ASCII string or a bytes-like object")
            self._add_authorities(cadata.encode("ascii"), _FILETYPE_PEM)
        elif cadata is not None:
            try:
                view = memoryview(cadata)
            except TypeError:
                raise TypeError("cadata should be an ASCII string or a bytes-like object") from None
            if view.ndim > 1:
                raise TypeError("cadata should be a contiguous buffer with a single dimension")
            self._add_authorities(bytes(view), _FILETYPE_ASN1)
        if file or folder:
            result, errno = _o.run("SSL_CTX_load_verify_locations", self._ctx, file, folder)
            if result != 1:
                if errno:
                    _system_error(errno)
                _fail(4982)

    def _add_authorities(self, data, kind):
        """Trust the certificates of cadata."""
        if not data:
            raise ValueError("Empty certificate data")
        if len(data) > _INT_MAX:
            raise OverflowError("Certificate data is too long.")
        bio = _call("BIO_new_mem_buf", data, len(data))
        if not bio:
            _fail(4799, "Can't allocate buffer")
        try:
            store = _call("SSL_CTX_get_cert_store", self._ctx)
            loaded = 0
            ended = False
            while True:
                if kind == _FILETYPE_ASN1:
                    if _call("BIO_ctrl", bio, _BIO_EOF, 0, 0):
                        ended = True
                        break
                    certificate = _call("d2i_X509_bio", bio, 0)
                else:
                    certificate = _call(
                        "PEM_read_bio_X509", bio, 0, _call("SSL_CTX_get_default_passwd_cb", self._ctx),
                        _call("SSL_CTX_get_default_passwd_cb_userdata", self._ctx))
                if not certificate:
                    break
                added = _call_int("X509_STORE_add_cert", store, certificate)
                _call("X509_free", certificate)
                if not added:
                    code = _last_error()
                    if _library_of(code) != _LIB_X509 or _reason_of(code) != _CERT_ALREADY_KNOWN:
                        break
                    _clear_errors()
                loaded += 1
            code = _last_error()
            if not loaded:
                _fail(4848, ("no start line" if kind == _FILETYPE_PEM else "not enough data")
                      + ": cadata does not contain a certificate")
            if ended or kind == _FILETYPE_PEM and _library_of(code) == _LIB_PEM and _reason_of(code) == _NO_START_LINE:
                _clear_errors()
            elif code:
                _fail(4861)
        finally:
            _call("BIO_free", bio)

    def session_stats(self):
        return {
            "number": _call("SSL_CTX_ctrl", self._ctx, 20, 0, 0),
            "connect": _call("SSL_CTX_ctrl", self._ctx, 21, 0, 0),
            "connect_good": _call("SSL_CTX_ctrl", self._ctx, 22, 0, 0),
            "connect_renegotiate": _call("SSL_CTX_ctrl", self._ctx, 23, 0, 0),
            "accept": _call("SSL_CTX_ctrl", self._ctx, 24, 0, 0),
            "accept_good": _call("SSL_CTX_ctrl", self._ctx, 25, 0, 0),
            "accept_renegotiate": _call("SSL_CTX_ctrl", self._ctx, 26, 0, 0),
            "hits": _call("SSL_CTX_ctrl", self._ctx, 27, 0, 0),
            "misses": _call("SSL_CTX_ctrl", self._ctx, 29, 0, 0),
            "timeouts": _call("SSL_CTX_ctrl", self._ctx, 30, 0, 0),
            "cache_full": _call("SSL_CTX_ctrl", self._ctx, 31, 0, 0),
        }

    def set_default_verify_paths(self):
        if not _call_int("SSL_CTX_set_default_verify_paths", self._ctx):
            _fail(5185)

    def set_ecdh_curve(self, name, /):
        number = _call_int("OBJ_sn2nid", _k.converted(name) + b"\0")
        if not number:
            raise ValueError("unknown elliptic curve name " + repr(name))
        slot = _stack_alloc(8)
        _store_i32(slot, 0, number)
        if not _call("SSL_CTX_ctrl", self._ctx, _SET_GROUPS, 1, slot):
            _fail(5225)

    def _trusted(self):
        """``(kind, certificate or 0)`` of the store's objects: 1 for a
        certificate, 2 for a revocation list."""
        store = _call("SSL_CTX_get_cert_store", self._ctx)
        copied = _o.function("X509_STORE_get1_objects")
        if copied:
            objects = _call("X509_STORE_get1_objects", store)
            if not objects:
                raise MemoryError("failed to query cert store")
        else:
            _call("X509_STORE_lock", store)
            objects = _call("X509_STORE_get0_objects", store)
        result = []
        for item in _stack(objects):
            kind = _call_int("X509_OBJECT_get_type", item)
            certificate = 0
            if kind == 1:
                certificate = _call("X509_OBJECT_get0_X509", item)
                _call("X509_up_ref", certificate)
                certificate = _certificate(certificate)
            result.append((kind, certificate))
        if copied:
            _call("OPENSSL_sk_pop_free", objects, _o.function("X509_OBJECT_free"))
        else:
            _call("X509_STORE_unlock", store)
        return result

    def cert_store_stats(self):
        """Returns quantities of loaded X.509 certificates.

X.509 certificates with a CA extension and certificate revocation lists
inside the context's cert store.

NOTE: Certificates in a capath directory aren't loaded unless they have
been used at least once."""
        result = {"x509": 0, "crl": 0, "x509_ca": 0}
        for kind, certificate in self._trusted():
            if kind == 1:
                result["x509"] += 1
                if _call_int("X509_check_ca", certificate._x509):
                    result["x509_ca"] += 1
            elif kind == 2:
                result["crl"] += 1
        return result

    def get_ca_certs(self, binary_form=False):
        """Returns a list of dicts with information of loaded CA certs.

If the optional argument is True, returns a DER-encoded copy of the CA
certificate.

NOTE: Certificates in a capath directory aren't loaded unless they have
been used at least once."""
        result = []
        for kind, certificate in self._trusted():
            if kind == 1 and _call_int("X509_check_ca", certificate._x509):
                if binary_form:
                    result.append(_certificate_der(certificate._x509))
                else:
                    result.append(_decoded(certificate._x509))
        return result

    def set_psk_client_callback(self, callback):
        if self._protocol == PROTOCOL_TLS_SERVER:
            _fail(5677, "Cannot add PSK client callback to a PROTOCOL_TLS_SERVER context")
        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable")
        self._psk_client = callback
        _call("SSL_CTX_set_psk_client_callback", self._ctx, 0 if callback is None else _c["psk_client"])

    def set_psk_server_callback(self, callback, identity_hint=None):
        if self._protocol == PROTOCOL_TLS_CLIENT:
            _fail(5789, "Cannot add PSK server callback to a PROTOCOL_TLS_CLIENT context")
        hint = 0
        if identity_hint is not None:
            hint = _c_string(identity_hint, "set_psk_server_callback")
        if callback is None:
            hint = 0
        elif not callable(callback):
            raise TypeError("callback must be callable")
        if _call_int("SSL_CTX_use_psk_identity_hint", self._ctx, hint) != 1:
            raise ValueError("failed to set identity hint")
        self._psk_server = callback
        _call("SSL_CTX_set_psk_server_callback", self._ctx, 0 if callback is None else _c["psk_server"])

    @property
    def check_hostname(self):
        return self._check_hostname

    @check_hostname.setter
    def check_hostname(self, value):
        value = bool(value)
        if value and not _call_int("SSL_CTX_get_verify_mode", self._ctx):
            self._verify(CERT_REQUIRED)
        self._check_hostname = value

    @property
    def _host_flags(self):
        return _call("X509_VERIFY_PARAM_get_hostflags", _call("SSL_CTX_get0_param", self._ctx)) & 0xFFFFFFFF

    @_host_flags.setter
    def _host_flags(self, value):
        _call("X509_VERIFY_PARAM_set_hostflags", _call("SSL_CTX_get0_param", self._ctx),
              _k.index(value) & 0xFFFFFFFF)

    def _set_version(self, value, lowest):
        value = _c_int(value)
        if self._protocol not in (PROTOCOL_TLS, PROTOCOL_TLS_CLIENT, PROTOCOL_TLS_SERVER):
            raise ValueError("The context's protocol doesn't support modification of highest and lowest version.")
        if value == PROTO_SSLv3:
            _warn(DeprecationWarning, "ssl.TLSVersion.SSLv3 is deprecated")
        elif value == PROTO_TLSv1:
            _warn(DeprecationWarning, "ssl.TLSVersion.TLSv1 is deprecated")
        elif value == PROTO_TLSv1_1:
            _warn(DeprecationWarning, "ssl.TLSVersion.TLSv1_1 is deprecated")
        elif value not in (PROTO_MINIMUM_SUPPORTED, PROTO_MAXIMUM_SUPPORTED, PROTO_TLSv1_2, PROTO_TLSv1_3):
            raise ValueError("Unsupported TLS/SSL version 0x%x" % (value & 0xFFFFFFFF))
        if value == PROTO_MINIMUM_SUPPORTED:
            value = 0 if lowest else PROTO_SSLv3 if HAS_SSLv3 else PROTO_TLSv1
        elif value == PROTO_MAXIMUM_SUPPORTED:
            value = PROTO_TLSv1_3 if lowest else 0
        if not _call("SSL_CTX_ctrl", self._ctx, _SET_MIN_VERSION if lowest else _SET_MAX_VERSION, value, 0):
            raise ValueError("Unsupported protocol version 0x%x" % value)

    @property
    def minimum_version(self):
        return _call("SSL_CTX_ctrl", self._ctx, _GET_MIN_VERSION, 0, 0) or PROTO_MINIMUM_SUPPORTED

    @minimum_version.setter
    def minimum_version(self, value):
        self._set_version(value, True)

    @property
    def maximum_version(self):
        return _call("SSL_CTX_ctrl", self._ctx, _GET_MAX_VERSION, 0, 0) or PROTO_MAXIMUM_SUPPORTED

    @maximum_version.setter
    def maximum_version(self, value):
        self._set_version(value, False)

    @property
    def keylog_filename(self):
        return self._keylog_name

    @keylog_filename.setter
    def keylog_filename(self, value):
        _call("SSL_CTX_set_keylog_callback", self._ctx, 0)
        self._keylog_name = None
        file = self._keylog_file
        self._keylog_file = None
        if file is not None:
            file.close()
        if value is None:
            return
        file = open(value, "ab", 0)
        self._keylog_file = file
        self._keylog_name = value
        try:
            empty = file.tell() == 0
        except OSError:
            empty = False  # a pipe
        if empty:
            file.write(b"# TLS secrets log file, generated by OpenSSL / Python\n")
        _call("SSL_CTX_set_keylog_callback", self._ctx, _c["keylog"])

    @property
    def _msg_callback(self):
        return self._message

    @_msg_callback.setter
    def _msg_callback(self, value):
        if value is not None and not callable(value):
            raise TypeError("not a callable object")
        self._message = value
        _call("SSL_CTX_set_msg_callback", self._ctx, 0 if value is None else _c["message"])

    @property
    def sni_callback(self):
        """Set a callback that will be called when a server name is provided by the SSL/TLS client in the SNI extension.

If the argument is None then the callback is disabled.  The method is
called with the SSLSocket, the server name as a string, and the
SSLContext object.

See RFC 6066 for details of the SNI extension."""
        return self._servername

    @sni_callback.setter
    def sni_callback(self, value):
        if self._protocol == PROTOCOL_TLS_CLIENT:
            raise ValueError("sni_callback cannot be set on TLS_CLIENT context")
        usable = callable(value)
        self._servername = value if usable else None
        _call("SSL_CTX_callback_ctrl", self._ctx, _SET_SERVERNAME_CALLBACK, _c["servername"] if usable else 0)
        if not usable and value is not None:
            raise TypeError("not a callable object")

    @property
    def num_tickets(self):
        """Control the number of TLSv1.3 session tickets."""
        return _call("SSL_CTX_get_num_tickets", self._ctx)

    @num_tickets.setter
    def num_tickets(self, value):
        value = _k.integer(value)
        if value < 0:
            raise ValueError("value must be non-negative")
        if self._protocol != PROTOCOL_TLS_SERVER:
            raise ValueError("SSLContext is not a server context.")
        if _call_int("SSL_CTX_set_num_tickets", self._ctx, value) != 1:
            raise ValueError("failed to set num tickets.")

    @property
    def options(self):
        return _call("SSL_CTX_get_options", self._ctx) & 0xFFFFFFFFFFFFFFFF

    @options.setter
    def options(self, value):
        value = _k.index(value)
        if value < 0:
            raise ValueError("Cannot convert negative int")
        if value > 0xFFFFFFFFFFFFFFFF:
            raise OverflowError("Python int too large for C unsigned long long")
        present = self.options
        added = value & ~present
        if added & _OP_NO_VERSION:
            _warn(DeprecationWarning, "ssl.OP_NO_SSL*/ssl.OP_NO_TLS* options are deprecated")
        if present & ~value:
            _call("SSL_CTX_clear_options", self._ctx, present & ~value)
        if added:
            _call("SSL_CTX_set_options", self._ctx, added)

    @property
    def post_handshake_auth(self):
        return self._post_handshake

    @post_handshake_auth.setter
    def post_handshake_auth(self, value):
        self._post_handshake = bool(value)

    @property
    def protocol(self):
        return self._protocol

    @property
    def verify_flags(self):
        return _call("X509_VERIFY_PARAM_get_flags", _call("SSL_CTX_get0_param", self._ctx))

    @verify_flags.setter
    def verify_flags(self, value):
        value = _k.index(value) & 0xFFFFFFFFFFFFFFFF
        parameters = _call("SSL_CTX_get0_param", self._ctx)
        present = _call("X509_VERIFY_PARAM_get_flags", parameters)
        if present & ~value and not _call_int("X509_VERIFY_PARAM_clear_flags", parameters, present & ~value):
            _fail(4137)
        if value & ~present and not _call_int("X509_VERIFY_PARAM_set_flags", parameters, value & ~present):
            _fail(4143)

    @property
    def verify_mode(self):
        bits = _call_int("SSL_CTX_get_verify_mode", self._ctx) & (_VERIFY_PEER | _VERIFY_FAIL_IF_NO_PEER_CERT)
        if not bits:
            return CERT_NONE
        if bits == _VERIFY_PEER:
            return CERT_OPTIONAL
        if bits == _VERIFY_PEER | _VERIFY_FAIL_IF_NO_PEER_CERT:
            return CERT_REQUIRED
        raise SSLError("invalid return value from SSL_CTX_get_verify_mode")

    @verify_mode.setter
    def verify_mode(self, value):
        value = _c_int(value)
        if value == CERT_NONE and self._check_hostname:
            raise ValueError("Cannot set verify_mode to CERT_NONE when check_hostname is enabled.")
        self._verify(value)

    @property
    def security_level(self):
        """The current security level."""
        return _call_int("SSL_CTX_get_security_level", self._ctx)


# ------------------------------------------------------- calls of the library

def _connection(ssl):
    reference = _connections.get(ssl)
    return None if reference is None else reference()


def _ignored(error, message):
    _sys._report_unraisable(error, "Exception ignored in " + message, None)


def _handle_servername(ssl, alert, *unused):
    # Not the SSL_CTX that has the callback but the connection's own context:
    # the callback may have exchanged it.
    connection = _connection(ssl)
    callback = None if connection is None else connection._context._servername
    if callback is None:
        return 0
    alert = _int_to_ptr(alert)
    presented = _presented(connection)
    if presented is None:
        _store_i32(alert, 0, ALERT_DESCRIPTION_INTERNAL_ERROR)
        return 2
    name = _call("SSL_get_servername", ssl, 0)
    if name:
        name = _bytes_at(name, len(_o.c_text(name).encode("utf-8", "replace")))
    try:
        name = name.decode("ascii") if name else None
    except UnicodeDecodeError as error:
        _ignored(error, "ssl servername callback while decoding name " + repr(name))
        _store_i32(alert, 0, ALERT_DESCRIPTION_INTERNAL_ERROR)
        return 2
    try:
        result = callback(presented, name, connection._context)
    except BaseException as error:
        _ignored(error, "ssl servername callback while calling set SNI callback " + repr(callback))
        _store_i32(alert, 0, ALERT_DESCRIPTION_HANDSHAKE_FAILURE)
        return 2
    if result is None:
        return 0
    try:
        number = _k.integer(result)
    except BaseException as error:
        _ignored(error, "ssl servername callback while calling set SNI callback (result=" + repr(result) + ")")
        number = ALERT_DESCRIPTION_INTERNAL_ERROR
    _store_i32(alert, 0, number & 0xFFFFFFFF)
    return 2


def _handle_alpn(ctx, selected, size, offered, offered_size, *unused):
    reference = _contexts.get(ctx)
    context = None if reference is None else reference()
    if context is None:
        return 3
    protocols = context._alpn
    # OPENSSL_NPN_NEGOTIATED
    if _call_int("SSL_select_next_proto", selected, size, protocols, len(protocols), offered, offered_size) != 1:
        return 3
    return 0


def _handle_password(buffer, size, number, *unused):
    return _passwords[number].write(buffer, size)


def _handle_message(written, version, kind, data, size, ssl):
    connection = _connection(ssl)
    callback = None if connection is None else connection._context._message
    if callback is None:
        return 0
    data = _bytes_at(data, size)
    if kind == 20:  # a change of the cipher
        message = 0x101
    elif kind == 21:  # an alert: its level and type
        message = data[1]
    elif kind == 22:  # a handshake message
        message = data[0]
    elif kind == 256:  # a record's header, which has its version
        version = data[1] << 8 | data[2]
        message = data[0]
    elif kind == 257:  # the inner type of a record
        message = data[0]
    else:
        message = -1
    try:
        callback(_presented(connection), "write" if written else "read", version, kind, message, data)
    except BaseException as error:
        _keep(connection, error)
    return 0


def _keep(connection, error):
    """Have the operation that runs raise the error of a callback."""
    if connection._raised is not None and error.__context__ is None:
        error.__context__ = connection._raised
    connection._raised = error


def _handle_keylog(ssl, line, *unused):
    connection = _connection(ssl)
    file = None if connection is None else connection._context._keylog_file
    if file is not None:
        try:
            file.write(_o.c_text(line).encode("ascii", "replace") + b"\n")
        except OSError as error:
            error.filename = connection._context._keylog_name
            _keep(connection, error)
    return 0


def _optional_name(address):
    """A name from the peer, or None for an empty one."""
    if not address or not _load_i8(_int_to_ptr(address), 0):
        return None
    size = 0
    while _load_i8(_int_to_ptr(address), size):
        size += 1
    return _bytes_at(address, size).decode("utf-8")


def _handle_psk_client(ssl, hint, identity, identity_size, key, key_size):
    connection = _connection(ssl)
    callback = None if connection is None else connection._context._psk_client
    if callback is None:
        return 0
    try:
        hint = _optional_name(hint)
    except UnicodeDecodeError:
        return 0  # the peer breaks the standard
    try:
        name, secret = callback(hint)
        name = b"" if name is None else name.encode("utf-8")
        secret = _plain(secret)
    except BaseException as error:
        _ignored(error, "ssl PSK client callback while calling callback " + repr(callback))
        return 0
    if len(name) + 1 > identity_size or len(secret) > key_size:
        return 0
    name += b"\0"
    _memcpy(_int_to_ptr(key), _k.bytes_address(secret), len(secret))
    _memcpy(_int_to_ptr(identity), _k.bytes_address(name), len(name))
    return len(secret)


def _handle_psk_server(ssl, identity, key, key_size, *unused):
    connection = _connection(ssl)
    callback = None if connection is None else connection._context._psk_server
    if callback is None:
        return 0
    try:
        identity = _optional_name(identity)
    except UnicodeDecodeError:
        return 0
    try:
        secret = callback(identity)
        if not isinstance(secret, bytes):
            raise TypeError("expected bytes, " + _k.type_name(secret) + " found")
    except BaseException as error:
        _ignored(error, "ssl PSK server callback while calling callback " + repr(callback))
        return 0
    if len(secret) > key_size:
        return 0
    _memcpy(_int_to_ptr(key), _k.bytes_address(secret), len(secret))
    return len(secret)


def _plain(value):
    memory = _k.Buffers((value,), False)
    try:
        return _bytes_at(memory.data(), memory.total)
    finally:
        memory.release()


# The SHA-256 of public keys that no certificate chain may contain: those of
# compromised authorities, https://emudhra.we-have-a-problem.com/
_DISTRUSTED = (
    "43bffa19d6ef651451f6841e019931e96f6f2eaeff28ab4b6f1ce4576de2717b",  # CN=EM OV TLS CA - G3B,O=eMudhra BV,C=NL
    "49dd353dc2b919a3770645117d0e60c16115e7d1bc259eefe734b00ea434fe5f",  # CN=EM DV TLS CA - G3C,O=eMudhra Inc,C=US
    "5c0660a2b164910d8ff589c18e14552e9e0ec237dcefe2cb736d41a4811f81a0",  # CN=EM EV TLS CA - G3C,O=eMudhra Inc,C=US
    "63ecefee431d49523bc1136c4e72d0206a477086caf606cd5cf025686c109cf8",  # CN=EM OV TLS CA - G3C,O=eMudhra Inc,C=US
    "92c063d67e8f14db71d288e11266ffdaf69cbf115f7bab14f3bc2f68d25e0e30",  # CN=EM OV CS CA - G3C,O=eMudhra Inc,C=US
    "e0254c7fcdc265e2f0f8a428dabb75ab4ae039b4872d62f5ee57f0877d5a8a41",  # CN=EM EV TLS CA - G3B,O=eMudhra BV,C=NL
    "ebed6475c2c2d80fcb199f3fe8dd6e6b3ce60b77eb15d4e42c3dec0c6f5b5105",  # CN=EM DV TLS CA - G3B,O=eMudhra BV,C=NL
    "ec4ffa1ad0ac88081314b7aaffef6a91f97cd57291bb5ba686c5415f5eb4f6b6",  # CN=EM OV CS CA - G3B,O=eMudhra BV,C=NL
)


def _handle_verify(accepted, store, *unused):
    if not accepted:
        return accepted
    certificate = _call("X509_STORE_CTX_get_current_cert", store)
    if not certificate:
        return accepted
    key = _der("i2d_X509_PUBKEY", _call("X509_get_X509_PUBKEY", certificate))
    digest = _stack_alloc(72)
    if not key or not _call_int(
            "EVP_Digest", key, len(key), digest, digest + 64, _call("EVP_sha256"), 0) or _load_i32(digest, 64) != 32:
        _call("X509_STORE_CTX_set_error", store, 1)  # X509_V_ERR_UNSPECIFIED
        return 0
    if _k.new_bytes(digest, 32).hex() in _DISTRUSTED:
        _call("X509_STORE_CTX_set_error", store, 28)  # X509_V_ERR_CERT_REJECTED
        return 0
    return accepted


_o.handlers["servername"] = _handle_servername
_o.handlers["alpn"] = _handle_alpn
_o.handlers["password"] = _handle_password
_o.handlers["message"] = _handle_message
_o.handlers["keylog"] = _handle_keylog
_o.handlers["psk_client"] = _handle_psk_client
_o.handlers["psk_server"] = _handle_psk_server
_o.handlers["verify"] = _handle_verify


# ---------------------------------------------------------------- memory BIOs

class MemoryBIO:
    __module__ = "_ssl"
    __slots__ = ("_bio", "_ended")

    def __new__(cls):
        self = object.__new__(cls)
        self._bio = 0
        self._ended = False
        bio = _call("BIO_new", _call("BIO_s_mem"))
        if not bio:
            raise MemoryError("failed to allocate BIO")
        self._bio = bio
        # An empty BIO has no data yet, which is not its end.
        _call("BIO_set_flags", bio, 1 | 8)
        _call("BIO_ctrl", bio, _BIO_SET_EOF_RETURN, -1, 0)
        return self

    def __del__(self):
        bio = self._bio
        self._bio = 0
        _call("BIO_free", bio)

    @property
    def pending(self):
        """The number of bytes pending in the memory BIO."""
        return _call("BIO_ctrl_pending", self._bio)

    @property
    def eof(self):
        """Whether the memory BIO is at EOF."""
        return self._ended and not _call("BIO_ctrl_pending", self._bio)

    def read(self, size=-1, /):
        """Read up to size bytes from the memory BIO.

If size is not specified, read the entire buffer.  If the return value
is an empty bytes instance, this means either EOF or that no data is
available.  Use the "eof" property to distinguish between the two."""
        size = _k.int_argument(size)
        available = _call("BIO_ctrl_pending", self._bio)
        if size < 0 or size > available:
            size = available if available < _INT_MAX else _INT_MAX
        if not size:
            return b""
        memory = _malloc(size)
        if _ptr_is_null(memory):
            raise MemoryError()
        try:
            count = _call_int("BIO_read", self._bio, _ptr_to_int(memory), size)
            if count < 0:
                _fail(6018)
            return _k.new_bytes(memory, count)
        finally:
            _free(memory)

    def write(self, b, /):
        """Writes the bytes b into the memory BIO.

Returns the number of bytes written."""
        memory = _k.Buffers((b,), False)
        try:
            if memory.total > _INT_MAX:
                raise OverflowError("string longer than " + str(_INT_MAX) + " bytes")
            if self._ended:
                raise SSLError("cannot write() after write_eof()")
            count = _call_int("BIO_write", self._bio, memory.data(), memory.total)
            if count < 0:
                _fail(6060)
            return count
        finally:
            memory.release()

    def write_eof(self):
        """Write an EOF marker to the memory BIO.

When all data has been read, the "eof" property will be True."""
        self._ended = True
        _call("BIO_clear_flags", self._bio, 7 | 8)
        _call("BIO_ctrl", self._bio, _BIO_SET_EOF_RETURN, 0, 0)


# ----------------------------------------------------------- module functions

def _test_decode_cert(path, /):
    path = _k.converted(path) + b"\0"
    bio = _call("BIO_new", _call("BIO_s_file"))
    if not bio:
        raise SSLError("Can't malloc memory to read file")
    try:
        if _call("BIO_ctrl", bio, _BIO_SET_FILENAME, 1 | 2, path) <= 0:
            raise SSLError("Can't open file")
        certificate = _call("PEM_read_bio_X509", bio, 0, 0, 0)
        if not certificate:
            raise SSLError("Error decoding PEM-encoded file")
        try:
            return _decoded(certificate)
        finally:
            _call("X509_free", certificate)
    finally:
        _call("BIO_free", bio)


def RAND_add(string, entropy, /):
    """Mix string into the OpenSSL PRNG state.

entropy (a float) is a lower bound on the entropy contained in
string.  See RFC 4086."""
    data = string.encode("utf-8") if isinstance(string, str) else _plain(string)
    float(entropy)
    # RAND_add() takes a C double; RAND_seed() is RAND_add() with the size as
    # the entropy, which the library's generator does not count.
    _call("RAND_seed", data, len(data))


def RAND_bytes(n, /):
    """Generate n cryptographically strong pseudo-random bytes."""
    n = _k.int_argument(n)
    if n < 0:
        raise ValueError("num must be positive")
    memory = _malloc(n or 1)
    if _ptr_is_null(memory):
        raise MemoryError()
    try:
        if _call_int("RAND_bytes", _ptr_to_int(memory), n) != 1:
            code = _call("ERR_get_error")
            raise SSLError(code, _o.text("ERR_reason_error_string", code))
        return _k.new_bytes(memory, n)
    finally:
        _free(memory)


def RAND_status():
    """Returns True if the OpenSSL PRNG has been seeded with enough data and False if not.

It is necessary to seed the PRNG with RAND_add() on some platforms before
using the ssl() function."""
    return _call_int("RAND_status") != 0


def get_default_verify_paths():
    """Return search paths and environment vars that are used by SSLContext's \
set_default_verify_paths() to load default CAs.

The values are 'cert_file_env', 'cert_file', 'cert_dir_env', 'cert_dir'."""
    return (_o.text("X509_get_default_cert_file_env"), _o.text("X509_get_default_cert_file"),
            _o.text("X509_get_default_cert_dir_env"), _o.text("X509_get_default_cert_dir"))


def get_sigalgs():
    if not _o.function("SSL_get1_builtin_sigalgs"):
        raise NotImplementedError("Getting signature algorithms requires OpenSSL 3.4 or later.")
    names = _call("SSL_get1_builtin_sigalgs", 0)
    if not names:
        raise MemoryError()
    result = _o.c_text(names).split(":")
    _free_library_memory(names)
    return result


def _object_tuple(value):
    number = _call_int("OBJ_obj2nid", value)
    if not number:
        raise ValueError("Unknown object")
    return number, _o.text("OBJ_nid2sn", number), _o.text("OBJ_nid2ln", number), _object_text(value, 1)


def txt2obj(txt, name=False):
    """Lookup NID, short name, long name and OID of an ASN1_OBJECT.

By default objects are looked up by OID.  With name=True short and
long name are also matched."""
    value = _call("OBJ_txt2obj", _c_string(txt, "txt2obj"), 0 if name else 1)
    if not value:
        raise ValueError("unknown object '" + txt[:100] + "'")
    try:
        return _object_tuple(value)
    finally:
        _call("ASN1_OBJECT_free", value)


def nid2obj(nid, /):
    """Lookup NID, short name, long name and OID of an ASN1_OBJECT by NID."""
    nid = _k.int_argument(nid)
    if nid < 0:
        raise ValueError("NID must be positive.")
    value = _call("OBJ_nid2obj", nid)
    if not value:
        raise ValueError("unknown NID " + str(nid))
    return _object_tuple(value)
