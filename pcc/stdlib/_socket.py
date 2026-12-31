"""Implementation module for socket operations.

See the socket module for documentation."""
import sys as _sys

import _posixcall as _k
from _pcc_warn import warn as _warn
from pcc.extern import (
    c_int64 as _c_int64, c_rawptr as _c_rawptr, extern as _extern,
)
from pcc.unsafe import (
    free as _free, load_i32 as _load_i32, load_i64 as _load_i64, malloc as _malloc, ptr_is_null as _ptr_is_null,
    stack_alloc as _stack_alloc, store_i32 as _store_i32, store_i64 as _store_i64,
)

# CPython has these functions in C.
__pcc_builtin_functions__ = True

if _sys.platform in ("darwin", "ios"):
    from _socket_darwin import *
    import _socket_darwin as _system
elif _sys.platform == "win32":
    from _socket_windows import *
    import _socket_windows as _system
else:
    from _socket_linux import *
    import _socket_linux as _system

has_ipv6 = True
error = OSError
timeout = TimeoutError

# The numbers of the calls, which _posixcall explains.
_POLL = 7
_SOCKET = 41
_CONNECT = 42
_ACCEPT = 43
_SENDTO = 44
_RECVFROM = 45
_SENDMSG = 46
_RECVMSG = 47
_SHUTDOWN = 48
_BIND = 49
_LISTEN = 50
_GETSOCKNAME = 51
_GETPEERNAME = 52
_SOCKETPAIR = 53
_SETSOCKOPT = 54
_GETSOCKOPT = 55

_UNIX = _system._UNIX  # AF_UNIX, or no family
_EINTR = 4
_EBADF = 9
_POLLIN = 1
_POLLOUT = 4
_POLLERR = 8
_ADDRESS_ROOM = 128  # sizeof(struct sockaddr_storage)
_SOCKLEN_LIMIT = 0x7FFFFFFF


class herror(OSError):
    __module__ = "socket"


class gaierror(OSError):
    __module__ = "socket"


# ------------------------------------------------------------------ arguments

def _int(value):
    """An argument that C takes with the "i" format."""
    number = _k.integer(value)
    if number > 2147483647:
        raise OverflowError("signed integer is greater than maximum")
    if number < -2147483648:
        raise OverflowError("signed integer is less than minimum")
    return number


def _unsigned(value):
    """An argument with the "I" format, which drops the high bits."""
    return _k.index(value) & 0xFFFFFFFF


def _nanoseconds(value):
    """A timeout in nanoseconds, or -1 for None."""
    if value is None:
        return -1
    result = _k.nanoseconds(value)
    if result < 0:
        raise ValueError("Timeout value out of range")
    return result


def _encoded(name):
    """What the IDNA codec makes of a name. Programs that write no such name
    need not hold the codec: an ASCII name only has its labels measured."""
    if not name.isascii():
        return name.encode("idna")
    labels = name.split(".")
    start = 0
    for label in labels[:-1]:
        if not label:
            _refuse_label(name, start, start + 1, "label empty")
        start += len(label) + 1
    start = 0
    for label in labels:
        if len(label) >= 64:
            _refuse_label(name, start, start + len(label), "label too long")
        start += len(label) + 1
    return name.encode("ascii")


def _refuse_label(name, start, end, reason):
    error = UnicodeEncodeError("idna", name, start, end, reason)
    error.add_note("encoding with 'idna' codec failed")
    raise error


def _host_name(value):
    """A host name as bytes. ASCII names, numeric addresses among them, do
    not go through the IDNA codec."""
    if isinstance(value, str):
        if value.isascii():
            name = value.encode("ascii")
        else:
            try:
                name = value.encode("idna")
            except LookupError as error:
                raise TypeError("encoding of hostname failed") from error
            except Exception:
                raise TypeError("encoding of hostname failed") from None
    elif isinstance(value, (bytes, bytearray)):
        name = bytes(value)
    else:
        raise TypeError("str, bytes or bytearray expected, not " + type(value).__name__)
    if 0 in name:
        raise TypeError("host name must not contain null character")
    return name


def _encoded_name(value, function):
    """A name that C takes with the "et" format and the IDNA codec."""
    if isinstance(value, str):
        name = _encoded(value)
    elif isinstance(value, (bytes, bytearray)):
        name = bytes(value)
    else:
        raise TypeError(function + "() argument 1 must be str, bytes or bytearray, not "
                        + _k.type_name(value))
    if 0 in name:
        raise TypeError(function + "() argument 1 must be encoded string without null bytes, not "
                        + type(value).__name__)
    return name


def _text(value, function, position):
    """A string that C takes with the "s" format."""
    if not isinstance(value, str):
        raise TypeError(function + "() argument " + str(position) + " must be str, not "
                        + _k.type_name(value))
    data = value.encode("utf-8")
    if 0 in data:
        raise ValueError("embedded null character")
    return data


# ------------------------------------------------------------------ addresses

def _raise_gaierror(number):
    if number == _system._EAI_SYSTEM_ERROR:
        _k.fail(-_system._last_error())
    raise gaierror(number, _system._gai_message(number))


def _look_up(host, port, family, kind, protocol, flags):
    """getaddrinfo(): (family, type, protocol, canonical name, sockaddr)."""
    results = _system._getaddrinfo(host, port, family, kind, protocol, flags)
    if isinstance(results, int):
        _raise_gaierror(results)
    return results


def _sockaddr(family, port, address, flow=0, scope=0):
    """The bytes of a sockaddr_in or a sockaddr_in6."""
    place = port.to_bytes(2, "big")
    if family == AF_INET:
        return _system._sockaddr_head(16, AF_INET) + place + address + bytes(8)
    return (_system._sockaddr_head(28, family) + place + flow.to_bytes(4, "big") + address
            + scope.to_bytes(4, "little"))


def _resolved(name, family):
    """The sockaddr for a host name: "" is any address, "<broadcast>" the
    broadcast address."""
    if not name:
        results = _look_up(None, b"0", family, SOCK_DGRAM, 0, AI_PASSIVE)
        if len(results) > 1:
            raise OSError("wildcard resolved to multiple address")
        return results[0][4]
    if name == b"255.255.255.255" or name == b"<broadcast>":
        if family != AF_INET and family != AF_UNSPEC:
            raise OSError("address family mismatched")
        return _sockaddr(AF_INET, 0, b"\xff\xff\xff\xff")
    if family != AF_INET6:
        packed = _system._pton(AF_INET, name)
        if packed is not None:
            return _sockaddr(AF_INET, 0, packed)
    # getaddrinfo() finds the interface that a scope names.
    if family != AF_INET and b"%" not in name:
        packed = _system._pton(AF_INET6, name)
        if packed is not None:
            return _sockaddr(AF_INET6, 0, packed)
    data = _look_up(name, None, family, 0, 0, 0)[0][4]
    if _system._sockaddr_family(data) not in (AF_INET, AF_INET6):
        raise OSError("unknown address family")
    return data


def _port(value, caller):
    try:
        return _int(value)
    except OverflowError:
        raise OverflowError(caller + "(): port must be 0-65535.") from None


def _internet_address(family, address, caller):
    six = family == AF_INET6
    if not isinstance(address, tuple):
        raise TypeError(caller + ("(): AF_INET6" if six else "(): AF_INET")
                        + " address must be tuple, not " + type(address).__name__)
    if six:
        if not 2 <= len(address) <= 4:
            raise TypeError("AF_INET6 address must be a tuple (host, port[, flowinfo[, scopeid]])")
    elif len(address) != 2:
        raise TypeError("AF_INET address must be a pair (host, port)")
    name = _host_name(address[0])
    port = _port(address[1], caller)
    flow = _unsigned(address[2]) if len(address) > 2 else 0
    scope = _unsigned(address[3]) if len(address) > 3 else 0
    data = _resolved(name, family)
    if not 0 <= port <= 0xFFFF:
        raise OverflowError(caller + "(): port must be 0-65535.")
    if six:
        if flow > 0xFFFFF:
            raise OverflowError(caller + "(): flowinfo must be 0-1048575.")
        return _sockaddr(AF_INET6, port, data[8:24], flow, scope)
    return _sockaddr(AF_INET, port, data[4:8])


def _unix_address(address):
    if isinstance(address, str):
        path = address.encode("utf-8", "surrogateescape")
    else:
        path = bytes(memoryview(address))
    if _system._ABSTRACT_NAMES and (not path or path[0] == 0):
        if len(path) > _system._PATH_ROOM:
            raise OSError("AF_UNIX path too long")
        return _system._sockaddr_head(2 + len(path), _UNIX) + path
    if len(path) >= _system._PATH_ROOM:
        raise OSError("AF_UNIX path too long")
    return _system._sockaddr_head(0, _UNIX) + path + b"\0"


def _shown_address(descriptor, data, protocol):
    """The address object for the bytes of a sockaddr."""
    if not data:
        return None
    family = _system._sockaddr_family(data)
    if family == AF_INET:
        return _system._ntop(AF_INET, data[4:8]), data[2] << 8 | data[3]
    if family == AF_INET6:
        return (_system._ntop(AF_INET6, data[8:24]), data[2] << 8 | data[3],
                int.from_bytes(data[4:8], "big"), int.from_bytes(data[24:28], "little"))
    if family == _UNIX:
        path = data[2:]
        if _system._ABSTRACT_NAMES and path[:1] == b"\0":
            return path
        return path.partition(b"\0")[0].decode("utf-8", "surrogateescape")
    return _system._other_address(descriptor, family, data, protocol)


# ------------------------------------------------------------------- waiting

def _ready(descriptor, events, deadline):
    """Wait for one of the poll events; False when the deadline, a time of
    the monotonic clock or 0 for none, passes first."""
    record = _stack_alloc(8)
    while True:
        wait = -1
        if deadline:
            left = deadline - _k.monotonic_ns()
            if left < 0:
                return False
            wait = (left + 999999) // 1000000
            if wait > 2147483647:
                wait = 2147483647
        _store_i32(record, 0, descriptor)
        _store_i32(record, 4, events)
        result = _k.call_blocking(_POLL, record, 1, wait, 0, 0, 0)
        if result >= 0:
            return result > 0
        if result != -_EINTR:
            _k.fail(result)
        _k.check_signals()


class _Record:
    """A struct msghdr with the memory that it refers to."""
    __slots__ = ("memory", "address", "control", "buffers")

    def __init__(self, buffers, name_size, control_size):
        self.memory = 0
        self.buffers = buffers
        memory = _malloc(64 + _ADDRESS_ROOM + control_size)
        if _ptr_is_null(memory):
            raise MemoryError()
        self.memory = memory
        self.address = memory + 64
        self.control = memory + 64 + _ADDRESS_ROOM
        _store_i64(memory, 0, self.address if name_size else 0)
        _store_i64(memory, 8, name_size)
        _store_i64(memory, 16, buffers.address)
        _store_i64(memory, 24, buffers.count)
        _store_i64(memory, 32, self.control if control_size else 0)
        _store_i64(memory, 40, control_size)
        _store_i64(memory, 48, 0)

    def write(self, address, control):
        """Set the bytes of the address and of the control messages."""
        _copy_out(address, self.address)
        _copy_out(control, self.control)

    def name(self):
        size = _load_i32(self.memory, 8)
        return _k.new_bytes(self.address, _ADDRESS_ROOM if size > _ADDRESS_ROOM else size)

    def messages(self):
        """The control messages that arrived, as bytes."""
        return _k.new_bytes(self.control, _load_i64(self.memory, 40) & 0xFFFFFFFF)

    def flags(self):
        return _load_i32(self.memory, _system._MESSAGE_FLAGS)

    def release(self):
        self.buffers.release()
        _free(self.memory)
        self.memory = 0


_copy_memory = _extern("memcpy", (_c_rawptr, _c_rawptr, _c_int64), _c_rawptr)


def _copy_out(data, address):
    if data:
        _copy_memory(address, _k.bytes_address(data), len(data))


_HEADER = _system._CONTROL_HEADER       # CMSG_LEN(0)
_ALIGN = _system._CONTROL_ALIGNMENT


def _aligned(size):
    return (size + _ALIGN - 1) & -_ALIGN


def CMSG_LEN(length, /):
    """CMSG_LEN(length) -> control message length

    Return the total length, without trailing padding, of an ancillary
    data item with associated data of the given length.  This value can
    often be used as the buffer size for recvmsg() to receive a single
    item of ancillary data, but RFC 3542 requires portable applications to
    use CMSG_SPACE() and thus include space for padding, even when the
    item will be the last in the buffer.  Raises OverflowError if length
    is outside the permissible range of values."""
    size = _k.size_integer(length)
    if size < 0 or size > _SOCKLEN_LIMIT - _HEADER:
        raise OverflowError("CMSG_LEN() argument out of range")
    return _HEADER + size


def CMSG_SPACE(length, /):
    """CMSG_SPACE(length) -> buffer size

    Return the buffer size needed for recvmsg() to receive an ancillary
    data item with associated data of the given length, along with any
    trailing padding.  The buffer space needed to receive multiple items
    is the sum of the CMSG_SPACE() values for their associated data
    lengths.  Raises OverflowError if length is outside the permissible
    range of values."""
    size = _k.size_integer(length)
    if size < 0 or size > _SOCKLEN_LIMIT - _HEADER - _ALIGN:
        raise OverflowError("CMSG_SPACE() argument out of range")
    return _HEADER + _aligned(size)


def _control_messages(data):
    """The (level, type, data) of each control message, and whether the last
    one was cut short."""
    messages = []
    start = 0
    width = _HEADER - 8  # of the length; the level and the type follow it
    while start + _HEADER <= len(data):
        size = int.from_bytes(data[start:start + width], "little")
        if size < _HEADER:
            return messages, True
        level = int.from_bytes(data[start + width:start + width + 4], "little", signed=True)
        kind = int.from_bytes(data[start + width + 4:start + _HEADER], "little", signed=True)
        messages.append((level, kind, data[start + _HEADER:start + size]))
        if start + size > len(data):
            return messages, True
        start += _aligned(size)
    return messages, False


def _close_received(messages):
    """Close the descriptors in messages that the caller will not get."""
    for level, kind, data in messages:
        if level == SOL_SOCKET and kind == SCM_RIGHTS:
            for place in range(0, len(data) - 3, 4):
                _k.call(3, int.from_bytes(data[place:place + 4], "little"), 0, 0, 0, 0, 0)


# -------------------------------------------------------------------- sockets

_default_timeout = -1


def getdefaulttimeout():
    """getdefaulttimeout() -> timeout

    Returns the default timeout in seconds (float) for new socket objects.
    A value of None indicates that new socket objects have no timeout.
    When the socket module is first imported, the default is None."""
    return None if _default_timeout < 0 else _default_timeout / 1e9


def setdefaulttimeout(timeout, /):
    """setdefaulttimeout(timeout)

    Set the default timeout in seconds (real number) for new socket objects.
    A value of None indicates that new socket objects have no timeout.
    When the socket module is first imported, the default is None."""
    global _default_timeout
    _default_timeout = _nanoseconds(timeout)


def _set_blocking(descriptor, blocking):
    flag = _stack_alloc(8)
    _store_i32(flag, 0, 0 if blocking else 1)
    _k.check(_k.call(16, descriptor, _system._FIONBIO, flag, 0, 0, 0))


def _not_inherited(descriptor):
    """The descriptor, which a started program does not get."""
    if not _system._CLOEXEC:
        result = _k.call(1061, descriptor, 0, 0, 0, 0, 0)
        if result < 0:
            _k.call(3, descriptor, 0, 0, 0, 0, 0)
            _k.fail(result)
    return descriptor


class socket:
    """socket(family=AF_INET, type=SOCK_STREAM, proto=0) -> socket object
    socket(family=-1, type=-1, proto=-1, fileno=None) -> socket object

    Open a socket of the given type.  The family argument specifies the
    address family; it defaults to AF_INET.  The type argument specifies
    whether this is a stream (SOCK_STREAM, this is the default)
    or datagram (SOCK_DGRAM) socket.  The protocol argument defaults to 0,
    specifying the default protocol.  Keyword arguments are accepted.
    The socket is created as non-inheritable.

    When a fileno is passed in, family, type and proto are auto-detected,
    unless they are explicitly set.

    A socket object represents one endpoint of a network connection.

    Methods of socket objects (keyword arguments not allowed):

    _accept() -- accept connection, returning new socket fd and client address
    bind(addr) -- bind the socket to a local address
    close() -- close the socket
    connect(addr) -- connect the socket to a remote address
    connect_ex(addr) -- connect, return an error code instead of an exception
    dup() -- return a new socket fd duplicated from fileno()
    fileno() -- return underlying file descriptor
    getpeername() -- return remote address [*]
    getsockname() -- return local address
    getsockopt(level, optname[, buflen]) -- get socket options
    gettimeout() -- return timeout or None
    listen([n]) -- start listening for incoming connections
    recv(buflen[, flags]) -- receive data
    recv_into(buffer[, nbytes[, flags]]) -- receive data (into a buffer)
    recvfrom(buflen[, flags]) -- receive data and sender's address
    recvfrom_into(buffer[, nbytes, [, flags])
      -- receive data and sender's address (into a buffer)
    sendall(data[, flags]) -- send all data
    send(data[, flags]) -- send data, may not send all of it
    sendto(data[, flags], addr) -- send data to a given address
    setblocking(bool) -- set or clear the blocking I/O flag
    getblocking() -- return True if socket is blocking, False if non-blocking
    setsockopt(level, optname, value[, optlen]) -- set socket options
    settimeout(None | float) -- set or clear the timeout
    shutdown(how) -- shut down traffic in one or both directions

     [*] not available on all platforms!"""

    __slots__ = ("_descriptor", "_family", "_type", "_proto", "_wait")

    def __new__(cls, *args, **kwargs):
        self = object.__new__(cls)
        self._descriptor = -1
        self._family = self._type = self._proto = 0
        self._wait = -1
        return self

    def __init__(self, family=-1, type=-1, proto=-1, fileno=None):
        family = _int(family)
        type = _int(type)
        proto = _int(proto)
        if _sys.platform == "win32" and isinstance(fileno, bytes):
            shared = _system._open_shared(fileno)
            _sys.audit("socket.__new__", self, *shared[1:])
            self._own(*shared)
            return
        _sys.audit("socket.__new__", self, family, type, proto)
        if fileno is not None:
            descriptor = _k.int_argument(fileno)
            if descriptor < 0:
                raise ValueError("negative file descriptor")
            address = _name_of(_GETSOCKNAME, descriptor)
            if isinstance(address, bytes):
                if family == -1:
                    family = _system._sockaddr_family(address)
            elif family == -1 or address == -_EBADF or address == -_system._ENOTSOCK:
                _k.fail(address)
            if type == -1:
                type = _option(descriptor, SOL_SOCKET, SO_TYPE)
            if proto == -1:
                proto = 0
                if _system._SO_PROTOCOL:
                    proto = _option(descriptor, SOL_SOCKET, _system._SO_PROTOCOL)
        else:
            family = AF_INET if family == -1 else family
            type = SOCK_STREAM if type == -1 else type
            proto = 0 if proto == -1 else proto
            descriptor = _not_inherited(_k.check(
                _k.call(_SOCKET, family, type | _system._CLOEXEC, proto, 0, 0, 0)))
        self._own(descriptor, family, type, proto)

    def _own(self, descriptor, family, type, proto):
        """Take over an open descriptor."""
        self._descriptor = descriptor
        self._family = family
        self._type = type & ~_system._TYPE_FLAGS
        self._proto = proto
        if type & _system._NONBLOCK:
            self._wait = 0
            return
        self._wait = _default_timeout
        if _default_timeout >= 0:
            try:
                _set_blocking(descriptor, False)
            except OSError:
                self._descriptor = -1
                _k.call(3, descriptor, 0, 0, 0, 0, 0)
                raise

    def __repr__(self):
        return ("<socket object, fd=" + str(self._descriptor) + ", family=" + str(self._family)
                + ", type=" + str(self._type) + ", proto=" + str(self._proto) + ">")

    def __del__(self):
        descriptor = self._descriptor
        if descriptor != -1:
            _warn(ResourceWarning, "unclosed " + repr(self), self)
            self._descriptor = -1
            _k.call_blocking(3, descriptor, 0, 0, 0, 0, 0)

    @property
    def family(self):
        """the socket family"""
        return self._family

    @property
    def type(self):
        """the socket type"""
        return self._type

    @property
    def proto(self):
        """the socket protocol"""
        return self._proto

    @property
    def timeout(self):
        """the socket timeout"""
        return None if self._wait < 0 else self._wait / 1e9

    def _perform(self, events, deadline, number, a=0, b=0, c=0, d=0, e=0):
        """The result of a system call on the socket. With a timeout, wait
        for the poll events first, and again when the call found nothing."""
        limited = self._wait > 0
        while True:
            if limited and self._descriptor != -1 and not _ready(self._descriptor, events, deadline):
                raise TimeoutError("timed out")
            result = _k.system_call(number, self._descriptor, a, b, c, d, e)
            if result >= 0:
                return result
            if not limited or result != -_system._EAGAIN:
                _k.fail(result)

    def _deadline(self):
        return _k.monotonic_ns() + self._wait if self._wait > 0 else 0

    def _packed(self, address, caller):
        """The bytes of the sockaddr that an address argument means."""
        family = self._family
        if family == AF_INET or family == AF_INET6:
            return _internet_address(family, address, caller)
        if family == _UNIX:
            return _unix_address(address)
        data = _system._other_sockaddr(self._descriptor, family, self._proto, address, caller)
        if data is None:
            raise OSError(caller + "(): bad family")
        return data

    def _check_family(self):
        """Refuse a family whose addresses have no known size."""
        family = self._family
        if family != AF_INET and family != AF_INET6 and family != _UNIX:
            _system._check_other_family(family, self._proto)

    def _accept(self):
        """_accept() -> (integer, address info)

        Wait for an incoming connection.  Return a new socket file descriptor
        representing the connection, and the address of the client.
        For IP sockets, the address info is a pair (hostaddr, port)."""
        self._check_family()
        address = _stack_alloc(_ADDRESS_ROOM + 8)
        size = address + _ADDRESS_ROOM
        _store_i32(address, _ADDRESS_ROOM, _ADDRESS_ROOM)
        if _system._CLOEXEC:
            descriptor = self._perform(_POLLIN, self._deadline(), 288, address, size, _system._CLOEXEC)
        else:
            descriptor = _not_inherited(
                self._perform(_POLLIN, self._deadline(), _ACCEPT, address, size))
        try:
            data = _k.new_bytes(address, _known_size(_load_i32(address, _ADDRESS_ROOM)))
            return descriptor, _shown_address(self._descriptor, data, self._proto)
        except BaseException:
            _k.call(3, descriptor, 0, 0, 0, 0, 0)
            raise

    def bind(self, address, /):
        """bind(address)

        Bind the socket to a local address.  For IP sockets, the address is a
        pair (host, port); the host must refer to the local host. For raw packet
        sockets the address is a tuple (ifname, proto [,pkttype [,hatype [,addr]]])"""
        data = self._packed(address, "bind")
        _sys.audit("socket.bind", self, address)
        _k.check(_k.call(_BIND, self._descriptor, _k.bytes_address(data), len(data), 0, 0, 0))

    def close(self):
        """close()

        Close the socket.  It cannot be used after this call."""
        descriptor = self._descriptor
        if descriptor != -1:
            self._descriptor = -1
            result = _k.call_blocking(3, descriptor, 0, 0, 0, 0, 0)
            if result < 0 and result != -_system._ECONNRESET:
                _k.fail(result)

    def _begin_connection(self, data):
        """Connect; 0, or the errno of the failure."""
        result = _k.call_blocking(_CONNECT, self._descriptor, _k.bytes_address(data), len(data), 0, 0, 0)
        if result >= 0:
            return 0
        if result == -_EINTR:
            _k.check_signals()
            if self._wait == 0:
                return _EINTR
        elif self._wait <= 0 or result != -_system._EINPROGRESS:
            return -result
        # The system goes on connecting.
        deadline = self._deadline()
        while True:
            if not _ready(self._descriptor, _POLLOUT | _POLLERR, deadline):
                return -1
            number = _option(self._descriptor, SOL_SOCKET, SO_ERROR)
            if number == 0 or number == _system._EISCONN:
                return 0
            if number != _system._EAGAIN or self._wait <= 0:
                return number

    def connect(self, address, /):
        """connect(address)

        Connect the socket to a remote address.  For IP sockets, the address
        is a pair (host, port)."""
        data = self._packed(address, "connect")
        _sys.audit("socket.connect", self, address)
        number = self._begin_connection(data)
        if number == -1:
            raise TimeoutError("timed out")
        if number:
            _k.fail(-number)

    def connect_ex(self, address, /):
        """connect_ex(address) -> errno

        This is like connect(address), but returns an error code (the errno value)
        instead of raising an exception when an error occurs."""
        data = self._packed(address, "connect_ex")
        _sys.audit("socket.connect", self, address)
        number = self._begin_connection(data)
        return _k.error_number(_system._EAGAIN if number == -1 else number)

    def detach(self):
        """detach()

        Close the socket object without closing the underlying file descriptor.
        The object cannot be used after this call, but the file descriptor
        can be reused for other purposes.  The file descriptor is returned."""
        descriptor = self._descriptor
        self._descriptor = -1
        return descriptor

    def fileno(self):
        """fileno() -> integer

        Return the integer file descriptor of the socket."""
        return self._descriptor

    def getpeername(self):
        """getpeername() -> address info

        Return the address of the remote endpoint.  For IP sockets, the address
        info is a pair (hostaddr, port)."""
        return self._end_point(_GETPEERNAME)

    def getsockname(self):
        """getsockname() -> address info

        Return the address of the local endpoint. The format depends on the
        address family. For IPv4 sockets, the address info is a pair
        (hostaddr, port). For IPv6 sockets, the address info is a 4-tuple
        (hostaddr, port, flowinfo, scope_id)."""
        return self._end_point(_GETSOCKNAME)

    def _end_point(self, number):
        self._check_family()
        data = _name_of(number, self._descriptor)
        if isinstance(data, int):
            _k.fail(data)
        return _shown_address(self._descriptor, data, self._proto)

    def getsockopt(self, level, option, buffersize=0, /):
        """getsockopt(level, option[, buffersize]) -> value

        Get a socket option.  See the Unix manual for level and option.
        If a nonzero buffersize argument is given, the return value is a
        string of that length; otherwise it is an integer."""
        level = _int(level)
        option = _int(option)
        room = _int(buffersize)
        wide = _system._WIDE_OPTIONS_FAMILY == self._family
        if room == 0:
            return _option(self._descriptor, level, option, wide)
        if wide:
            raise OSError("getsockopt string buffer not allowed")
        if room < 0 or room > 1024:
            raise OSError("getsockopt buflen out of range")
        value = _stack_alloc(1032)
        _store_i32(value, 1024, room)
        _k.check(_k.call(_GETSOCKOPT, self._descriptor, level, option, value, value + 1024, 0))
        return _k.new_bytes(value, _load_i32(value, 1024))

    def setsockopt(self, level, option, value, *length):
        """setsockopt(level, option, value: int)
        setsockopt(level, option, value: buffer)
        setsockopt(level, option, None, optlen: int)

        Set a socket option.  See the Unix manual for level and option.
        The value argument can either be an integer, a string buffer, or
        None, optlen."""
        level = _int(level)
        option = _int(option)
        if len(length) > 1:
            raise TypeError("setsockopt() takes at most 4 arguments (" + str(3 + len(length)) + " given)")
        if length:
            size = _unsigned(length[0])
            if value is not None:
                raise TypeError("setsockopt() only takes 4 arguments when the third argument is None (got "
                                + _full_name(value) + ")")
            _k.check(_k.call(_SETSOCKOPT, self._descriptor, level, option, 0, size, 0))
            return
        if value is None:
            raise TypeError("setsockopt() requires 4 arguments when the third argument is None")
        kind = type(value)
        if hasattr(kind, "__index__"):
            storage = _stack_alloc(8)
            size = 4
            if _system._WIDE_OPTIONS_FAMILY == self._family:
                size = 8
                _store_i64(storage, 0, _k.index(value))
            else:
                _store_i32(storage, 0, _int(value))
            _k.check(_k.call(_SETSOCKOPT, self._descriptor, level, option, storage, size, 0))
            return
        try:
            data = bytes(memoryview(value))
        except TypeError:
            raise TypeError("socket option should be int, bytes-like object or None (got "
                            + _full_name(value) + ")") from None
        _k.check(_k.call(_SETSOCKOPT, self._descriptor, level, option, _k.bytes_address(data),
                         len(data), 0))

    def listen(self, backlog=128, /):
        """listen([backlog])

        Enable a server to accept connections.  If backlog is specified, it must be
        at least 0 (if it is lower, it is set to 0); it specifies the number of
        unaccepted connections that the system will allow before refusing new
        connections. If not specified, a default reasonable value is chosen."""
        backlog = _int(backlog)
        _k.check(_k.call(_LISTEN, self._descriptor, backlog if backlog > 0 else 0, 0, 0, 0, 0))

    def recv(self, buffersize, flags=0, /):
        """recv(buffersize[, flags]) -> data

        Receive up to buffersize bytes from the socket.  For the optional flags
        argument, see the Unix manual.  When no data is available, block until
        at least one byte is available or until the remote end is closed.  When
        the remote end is closed and all data is read, return the empty string."""
        count = _k.size_integer(buffersize)
        flags = _int(flags)
        if count < 0:
            raise ValueError("negative buffersize in recv")
        if count == 0:
            return b""
        buffer = _malloc(count)
        if _ptr_is_null(buffer):
            raise MemoryError()
        try:
            size = self._perform(_POLLIN, self._deadline(), _RECVFROM, buffer, count, flags)
            return _k.new_bytes(buffer, size)
        finally:
            _free(buffer)

    def recv_into(self, buffer, nbytes=0, flags=0):
        """recv_into(buffer, [nbytes[, flags]]) -> nbytes_read

        A version of recv() that stores its data into a buffer rather than creating
        a new string.  Receive up to buffersize bytes from the socket.  If buffersize
        is not specified (or 0), receive up to the size available in the given buffer.

        See recv() for documentation about the flags."""
        memory = _writable(buffer, "recv_into")
        try:
            count = _k.size_integer(nbytes)
            flags = _int(flags)
            if count < 0:
                raise ValueError("negative buffersize in recv_into")
            if count == 0:
                count = memory.total
            if memory.total < count:
                raise ValueError("buffer too small for requested bytes")
            if count == 0:
                return 0
            return self._perform(_POLLIN, self._deadline(), _RECVFROM, memory.data(), count, flags)
        finally:
            memory.release()

    def _receive_from(self, buffer, count, flags):
        """The size of a message and its sender."""
        self._check_family()
        address = _stack_alloc(_ADDRESS_ROOM + 8)
        size = address + _ADDRESS_ROOM
        _store_i32(address, _ADDRESS_ROOM, _ADDRESS_ROOM)
        result = self._perform(_POLLIN, self._deadline(), _RECVFROM, buffer, count, flags, address, size)
        data = _k.new_bytes(address, _known_size(_load_i32(address, _ADDRESS_ROOM)))
        return result, _shown_address(self._descriptor, data, self._proto)

    def recvfrom(self, buffersize, flags=0, /):
        """recvfrom(buffersize[, flags]) -> (data, address info)

        Like recv(buffersize, flags) but also return the sender's address info."""
        count = _k.size_integer(buffersize)
        flags = _int(flags)
        if count < 0:
            raise ValueError("negative buffersize in recvfrom")
        buffer = _malloc(count or 1)
        if _ptr_is_null(buffer):
            raise MemoryError()
        try:
            size, sender = self._receive_from(buffer, count, flags)
            return _k.new_bytes(buffer, size), sender
        finally:
            _free(buffer)

    def recvfrom_into(self, buffer, nbytes=0, flags=0):
        """recvfrom_into(buffer[, nbytes[, flags]]) -> (nbytes, address info)

        Like recv_into(buffer[, nbytes[, flags]]) but also return the sender's address info."""
        memory = _writable(buffer, "recvfrom_into")
        try:
            count = _k.size_integer(nbytes)
            flags = _int(flags)
            if count < 0:
                raise ValueError("negative buffersize in recvfrom_into")
            if count == 0:
                count = memory.total
            elif count > memory.total:
                raise ValueError("nbytes is greater than the length of the buffer")
            return self._receive_from(memory.data(), count, flags)
        finally:
            memory.release()

    def _receive_message(self, buffers, room, flags):
        """The size, control messages, flags and sender of a message. It
        releases the buffers."""
        try:
            self._check_family()
            if room < 0 or room > _SOCKLEN_LIMIT:
                raise ValueError("invalid ancillary data buffer length")
            record = _Record(buffers, _ADDRESS_ROOM, room)
        except BaseException:
            buffers.release()
            raise
        try:
            # A message without a sender leaves the family unspecified.
            _store_i64(record.address, 0, 0)
            size = self._perform(_POLLIN, self._deadline(), _RECVMSG, record.memory, flags)
            messages, malformed = _control_messages(record.messages())
            try:
                if malformed:
                    _warn(RuntimeWarning, "received malformed or improperly-truncated ancillary data")
                return (size, messages, record.flags(),
                        _shown_address(self._descriptor, record.name(), self._proto))
            except BaseException:
                _close_received(messages)
                raise
        finally:
            record.release()

    def recvmsg(self, bufsize, ancbufsize=0, flags=0, /):
        """recvmsg(bufsize[, ancbufsize[, flags]]) -> (data, ancdata, msg_flags, address)

        Receive normal data (up to bufsize bytes) and ancillary data from the
        socket.  The ancbufsize argument sets the size in bytes of the
        internal buffer used to receive the ancillary data; it defaults to 0,
        meaning that no ancillary data will be received.  Appropriate buffer
        sizes for ancillary data can be calculated using CMSG_SPACE() or
        CMSG_LEN(), and items which do not fit into the buffer might be
        truncated or discarded.  The flags argument defaults to 0 and has the
        same meaning as for recv().

        The return value is a 4-tuple: (data, ancdata, msg_flags, address).
        The data item is a bytes object holding the non-ancillary data
        received.  The ancdata item is a list of zero or more tuples
        (cmsg_level, cmsg_type, cmsg_data) representing the ancillary data
        (control messages) received: cmsg_level and cmsg_type are integers
        specifying the protocol level and protocol-specific type respectively,
        and cmsg_data is a bytes object holding the associated data.  The
        msg_flags item is the bitwise OR of various flags indicating
        conditions on the received message; see your system documentation for
        details.  If the receiving socket is unconnected, address is the
        address of the sending socket, if available; otherwise, its value is
        unspecified.

        If recvmsg() raises an exception after the system call returns, it
        will first attempt to close any file descriptors received via the
        SCM_RIGHTS mechanism."""
        count = _k.size_integer(bufsize)
        room = _k.size_integer(ancbufsize)
        flags = _int(flags)
        if count < 0:
            raise ValueError("negative buffer size in recvmsg()")
        buffer = bytearray(count)
        size, messages, flags, sender = self._receive_message(_k.Buffers((buffer,), True), room, flags)
        del buffer[size:]
        return bytes(buffer), messages, flags, sender

    def recvmsg_into(self, buffers, ancbufsize=0, flags=0, /):
        """recvmsg_into(buffers[, ancbufsize[, flags]]) -> (nbytes, ancdata, msg_flags, address)

        Receive normal data and ancillary data from the socket, scattering the
        non-ancillary data into a series of buffers.  The buffers argument
        must be an iterable of objects that export writable buffers
        (e.g. bytearray objects); these will be filled with successive chunks
        of the non-ancillary data until it has all been written or there are
        no more buffers.  The ancbufsize argument sets the size in bytes of
        the internal buffer used to receive the ancillary data; it defaults to
        0, meaning that no ancillary data will be received.  Appropriate
        buffer sizes for ancillary data can be calculated using CMSG_SPACE()
        or CMSG_LEN(), and items which do not fit into the buffer might be
        truncated or discarded.  The flags argument defaults to 0 and has the
        same meaning as for recv().

        The return value is a 4-tuple: (nbytes, ancdata, msg_flags, address).
        The nbytes item is the total number of bytes of non-ancillary data
        written into the buffers.  The ancdata item is a list of zero or more
        tuples (cmsg_level, cmsg_type, cmsg_data) representing the ancillary
        data (control messages) received: cmsg_level and cmsg_type are
        integers specifying the protocol level and protocol-specific type
        respectively, and cmsg_data is a bytes object holding the associated
        data.  The msg_flags item is the bitwise OR of various flags
        indicating conditions on the received message; see your system
        documentation for details.  If the receiving socket is unconnected,
        address is the address of the sending socket, if available; otherwise,
        its value is unspecified.

        If recvmsg_into() raises an exception after the system call returns,
        it will first attempt to close any file descriptors received via the
        SCM_RIGHTS mechanism."""
        room = _k.size_integer(ancbufsize)
        flags = _int(flags)
        try:
            targets = tuple(buffers)
        except Exception:
            raise TypeError("recvmsg_into() argument 1 must be an iterable") from None
        try:
            memory = _k.Buffers(targets, True)
        except (TypeError, BufferError):
            raise TypeError("recvmsg_into() argument 1 must be an iterable "
                            "of single-segment read-write buffers") from None
        return self._receive_message(memory, room, flags)

    def _send_from(self, address, count, flags, deadline):
        return self._perform(_POLLOUT, deadline, _SENDTO, address, count, flags)

    def send(self, data, flags=0, /):
        """Send a data string to the socket.

        For the optional flags argument, see the Unix manual.
        Return the number of bytes sent; this may be less than len(data)
        if the network is busy."""
        flags = _k.int_argument(flags)
        memory = _k.Buffers((data,), False)
        try:
            return self._send_from(memory.data(), memory.total, flags, self._deadline())
        finally:
            memory.release()

    def sendall(self, data, flags=0, /):
        """Send a data string to the socket.

        For the optional flags argument, see the Unix manual.
        This calls send() repeatedly until all data is sent.
        If an error occurs, it's impossible to tell how much data has been sent."""
        flags = _k.int_argument(flags)
        memory = _k.Buffers((data,), False)
        try:
            address = memory.data()
            left = memory.total
            deadline = self._deadline()
            while True:
                size = self._send_from(address, left, flags, deadline)
                address += size
                left -= size
                _k.check_signals()
                if left <= 0:
                    return
        finally:
            memory.release()

    def sendto(self, *args):
        """sendto(data[, flags], address) -> count

        Like send(data, flags) but allows specifying the destination address.
        For IP sockets, the address is a pair (hostaddr, port)."""
        if not 2 <= len(args) <= 3:
            raise TypeError("sendto() takes 2 or 3 arguments (" + str(len(args)) + " given)")
        address = args[-1]
        memory = _k.Buffers((args[0],), False)
        try:
            flags = _int(args[1]) if len(args) == 3 else 0
            target = self._packed(address, "sendto")
            _sys.audit("socket.sendto", self, address)
            return self._perform(_POLLOUT, self._deadline(), _SENDTO, memory.data(), memory.total, flags,
                                 _k.bytes_address(target), len(target))
        finally:
            memory.release()

    def sendmsg(self, buffers, ancdata=(), flags=0, address=None, /):
        """Send normal and ancillary data to the socket.

        It gathering the non-ancillary data from a series of buffers and
        concatenating it into a single message.
        The buffers argument specifies the non-ancillary data as an iterable
        of bytes-like objects (e.g. bytes objects).
        The ancdata argument specifies the ancillary data (control messages)
        as an iterable of zero or more tuples (cmsg_level, cmsg_type,
        cmsg_data), where cmsg_level and cmsg_type are integers specifying the
        protocol level and protocol-specific type respectively, and cmsg_data
        is a bytes-like object holding the associated data.  The flags
        argument defaults to 0 and has the same meaning as for send().  If
        address is supplied and not None, it sets a destination address for
        the message.  The return value is the number of bytes of non-ancillary
        data sent."""
        flags = _k.int_argument(flags)
        target = b""
        if address is not None:
            target = self._packed(address, "sendmsg")
        _sys.audit("socket.sendmsg", self, address)
        try:
            parts = tuple(buffers)
        except Exception:
            raise TypeError("sendmsg() argument 1 must be an iterable") from None
        memory = _k.Buffers(parts, False)
        try:
            control = _packed_messages(ancdata)
            record = _Record(memory, len(target), len(control))
        except BaseException:
            memory.release()
            raise
        try:
            record.write(target, control)
            return self._perform(_POLLOUT, self._deadline(), _SENDMSG, record.memory, flags)
        finally:
            record.release()

    def setblocking(self, flag, /):
        """setblocking(flag)

        Set the socket to blocking (flag is true) or non-blocking (false).
        setblocking(True) is equivalent to settimeout(None);
        setblocking(False) is equivalent to settimeout(0.0)."""
        blocking = bool(flag)
        self._wait = -1 if blocking else 0
        _set_blocking(self._descriptor, blocking)

    def getblocking(self):
        """getblocking()

        Returns True if socket is in blocking mode, or False if it
        is in non-blocking mode."""
        return self._wait != 0

    def settimeout(self, timeout, /):
        """settimeout(timeout)

        Set a timeout on socket operations.  'timeout' can be a float,
        giving in seconds, or None.  Setting a timeout of None disables
        the timeout feature and is equivalent to setblocking(1).
        Setting a timeout of zero is the same as setblocking(0)."""
        self._wait = _nanoseconds(timeout)
        _set_blocking(self._descriptor, self._wait < 0)

    def gettimeout(self):
        """gettimeout() -> timeout

        Returns the timeout in seconds (float) associated with socket
        operations. A timeout of None indicates that timeouts on socket
        operations are disabled."""
        return None if self._wait < 0 else self._wait / 1e9

    def shutdown(self, flag, /):
        """shutdown(flag)

        Shut down the reading side of the socket (flag == SHUT_RD), the writing side
        of the socket (flag == SHUT_WR), or both ends (flag == SHUT_RDWR)."""
        _k.check(_k.call(_SHUTDOWN, self._descriptor, _k.int_argument(flag), 0, 0, 0, 0))


SocketType = socket


def _full_name(value):
    """The name of a value's type as the "%T" format writes it."""
    kind = type(value)
    return kind.__qualname__ if kind.__module__ == "builtins" else kind.__module__ + "." + kind.__qualname__


def _known_size(size):
    return _ADDRESS_ROOM if size > _ADDRESS_ROOM else size


def _writable(buffer, function):
    """The memory of a buffer that the system fills."""
    try:
        return _k.Buffers((buffer,), True)
    except (TypeError, BufferError):
        raise TypeError(function + "() argument 1 must be read-write bytes-like object, not "
                        + _k.type_name(buffer)) from None


def _name_of(number, descriptor):
    """The bytes of a socket's own or its peer's sockaddr, or an error."""
    address = _stack_alloc(_ADDRESS_ROOM + 8)
    _store_i32(address, _ADDRESS_ROOM, _ADDRESS_ROOM)
    _store_i64(address, 0, 0)
    result = _k.call(number, descriptor, address, address + _ADDRESS_ROOM, 0, 0, 0)
    if result < 0:
        return result
    return _k.new_bytes(address, _known_size(_load_i32(address, _ADDRESS_ROOM)))


def _option(descriptor, level, option, wide=False):
    """An integer option."""
    value = _stack_alloc(16)
    _store_i64(value, 0, 0)
    _store_i32(value, 8, 8 if wide else 4)
    _k.check(_k.call(_GETSOCKOPT, descriptor, level, option, value, value + 8, 0))
    return _load_i64(value, 0) if wide else _load_i32(value, 0)


def _packed_messages(messages):
    """The bytes of the control messages (level, type, data)."""
    try:
        items = tuple(messages)
    except Exception:
        raise TypeError("sendmsg() argument 2 must be an iterable") from None
    width = _HEADER - 8
    parts = []
    total = 0
    for item in items:
        if not isinstance(item, (tuple, list)):
            raise TypeError("[sendmsg() ancillary data items] argument must be 3-item tuple, not "
                            + _k.type_name(item))
        if len(item) != 3:
            raise TypeError("[sendmsg() ancillary data items] argument must be tuple of length 3, not "
                            + str(len(item)))
        level = _int(item[0])
        kind = _int(item[1])
        data = bytes(memoryview(item[2]))
        if len(data) > _SOCKLEN_LIMIT - _HEADER - _ALIGN:
            raise OSError("ancillary data item too large")
        total += CMSG_SPACE(len(data))
        if total > _SOCKLEN_LIMIT:
            raise OSError("too much ancillary data")
        parts.append((_HEADER + len(data)).to_bytes(width, "little")
                     + level.to_bytes(4, "little", signed=True) + kind.to_bytes(4, "little", signed=True)
                     + data + bytes(_aligned(len(data)) - len(data)))
    return b"".join(parts)


def close(fd, /):
    """close(integer) -> None

    Close an integer socket file descriptor.  This is like os.close(), but for
    sockets; on some platforms os.close() won't work for socket file descriptors."""
    result = _k.call_blocking(3, _k.int_argument(fd), 0, 0, 0, 0, 0)
    if result < 0 and result != -_system._ECONNRESET:
        _k.fail(result)


def dup(fd, /):
    """dup(integer) -> integer

    Duplicate an integer socket file descriptor.  This is like os.dup(), but for
    sockets; on some platforms os.dup() won't work for socket file descriptors."""
    if _sys.platform == "win32":
        return _system._duplicate(_k.int_argument(fd))
    return _k.check(_k.call(72, _k.int_argument(fd), _system._DUPLICATE, 0, 0, 0, 0))


def socketpair(family=_UNIX, type=SOCK_STREAM, proto=0, /):
    """socketpair([family[, type [, proto]]]) -> (socket object, socket object)

    Create a pair of socket objects from the sockets returned by the platform
    socketpair() function.
    The arguments are the same as for socket() except the default family is
    AF_UNIX if defined on the platform; otherwise, the default is AF_INET."""
    family = _int(family)
    type = _int(type)
    proto = _int(proto)
    pair = _stack_alloc(8)
    _k.check(_k.call(_SOCKETPAIR, family, type | _system._CLOEXEC, proto, pair, 0, 0))
    sockets = []
    for descriptor in (_load_i32(pair, 0), _load_i32(pair, 4)):
        end = socket.__new__(socket)
        end._own(_not_inherited(descriptor), family, type, proto)
        sockets.append(end)
    return sockets[0], sockets[1]


# -------------------------------------------------------------------- numbers

def ntohs(x, /):
    """Convert a 16-bit unsigned integer from network to host byte order."""
    x = _k.short_integer(x, 0xFFFF, "uint16_t")
    return (x & 0xFF) << 8 | x >> 8


def htons(x, /):
    """Convert a 16-bit unsigned integer from host to network byte order."""
    x = _k.short_integer(x, 0xFFFF, "uint16_t")
    return (x & 0xFF) << 8 | x >> 8


def ntohl(x, /):
    """Convert a 32-bit unsigned integer from network to host byte order."""
    return int.from_bytes(_k.short_integer(x, 0xFFFFFFFF, "uint32_t").to_bytes(4, "little"), "big")


def htonl(x, /):
    """Convert a 32-bit unsigned integer from host to network byte order."""
    return int.from_bytes(_k.short_integer(x, 0xFFFFFFFF, "uint32_t").to_bytes(4, "little"), "big")


def _octets(value):
    try:
        return bytes(memoryview(value))
    except TypeError:
        raise TypeError("a bytes-like object is required, not '" + type(value).__name__ + "'") from None


def inet_aton(ip_addr, /):
    """Convert an IP address in string format (123.45.67.89) to the 32-bit packed binary format used in low-level network functions."""
    if not isinstance(ip_addr, str):
        raise TypeError("inet_aton() argument must be str, not " + _k.type_name(ip_addr))
    packed = _system._aton(_text(ip_addr, "inet_aton", 1))
    if packed is None:
        raise OSError("illegal IP address string passed to inet_aton")
    return packed


def inet_ntoa(packed_ip, /):
    """Convert an IP address from 32-bit packed binary format to string format."""
    packed = _octets(packed_ip)
    if len(packed) != 4:
        raise OSError("packed IP wrong length for inet_ntoa")
    return _system._ntop(AF_INET, packed)


def inet_pton(af, ip, /):
    """inet_pton(af, ip) -> packed IP address string

    Convert an IP address from string format to a packed string suitable
    for use with low-level network functions."""
    af = _int(af)
    data = _text(ip, "inet_pton", 2)
    if af != AF_INET and af != AF_INET6:
        _k.fail(-_system._EAFNOSUPPORT)
    packed = _system._pton(af, data)
    if packed is None:
        raise OSError("illegal IP address string passed to inet_pton")
    return packed


def inet_ntop(af, packed_ip, /):
    """inet_ntop(af, packed_ip) -> string formatted IP address

    Convert a packed IP address of the given family to string format."""
    af = _int(af)
    packed = _octets(packed_ip)
    if af != AF_INET and af != AF_INET6:
        raise ValueError("unknown address family " + str(af))
    if len(packed) != (4 if af == AF_INET else 16):
        raise ValueError("invalid length of packed IP address string")
    return _system._ntop(af, packed)


# ------------------------------------------------------------ the name service

def getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    """getaddrinfo(host, port [, family, type, proto, flags])
        -> list of (family, type, proto, canonname, sockaddr)

    Resolve host and port into addrinfo struct."""
    family = _int(family)
    type = _int(type)
    proto = _int(proto)
    flags = _int(flags)
    if host is None:
        name = None
    elif isinstance(host, str):
        name = _encoded(host)
    elif isinstance(host, bytes):
        name = host
    else:
        raise TypeError("getaddrinfo() argument 1 must be string or None")
    if name is not None and 0 in name:
        raise ValueError("getaddrinfo() host must not contain null characters")
    if port is None:
        service = None
    elif isinstance(port, str):
        service = port.encode("utf-8")
    elif isinstance(port, bytes):
        service = port
    elif hasattr(port, "__index__"):
        service = str(_k.index(port)).encode("ascii")
    else:
        raise OSError("Int or String expected")
    if service is not None and 0 in service:
        raise ValueError("getaddrinfo() port must not contain null characters")
    _sys.audit("socket.getaddrinfo", host, port, family, type, proto)
    found = _look_up(name, _system._service_name(service, flags), family, type, proto, flags)
    return [(kind[0], kind[1], kind[2], kind[3], _shown_address(-1, kind[4], proto)) for kind in found]


def getnameinfo(sockaddr, flags, /):
    """getnameinfo(sockaddr, flags) --> (host, port)

    Get host and port for a sockaddr."""
    flags = _int(flags)
    if not isinstance(sockaddr, tuple):
        raise TypeError("getnameinfo() argument 1 must be a tuple")
    size = len(sockaddr)
    if not 2 <= size <= 4 or not isinstance(sockaddr[0], str):
        raise TypeError("getnameinfo(): illegal sockaddr argument")
    host = _text(sockaddr[0], "getnameinfo", 1)
    port = _int(sockaddr[1])
    flow = _unsigned(sockaddr[2]) if size > 2 else 0
    scope = _unsigned(sockaddr[3]) if size > 3 else 0
    if flow > 0xFFFFF:
        raise OverflowError("getnameinfo(): flowinfo must be 0-1048575.")
    _sys.audit("socket.getnameinfo", sockaddr)
    found = _look_up(host, str(port).encode("ascii"), AF_UNSPEC, SOCK_DGRAM, 0, AI_NUMERICHOST)
    if len(found) > 1:
        raise OSError("sockaddr resolved to multiple addresses")
    family = found[0][0]
    data = found[0][4]
    if family == AF_INET:
        if size != 2:
            raise OSError("IPv4 sockaddr must be 2 tuple")
    elif family == AF_INET6:
        data = _sockaddr(AF_INET6, data[2] << 8 | data[3], data[8:24], flow, scope)
    result = _system._getnameinfo(data, flags)
    if isinstance(result, int):
        _raise_gaierror(result)
    return result


def gethostname():
    """gethostname() -> string

    Return the current host name."""
    _sys.audit("socket.gethostname")
    return _system._host_name()


def sethostname(name, /):
    """sethostname(name)

    Sets the hostname to name."""
    if not isinstance(name, bytes):
        name = _k.converted(name)
    _sys.audit("socket.sethostname", name)
    _k.check(_k.call(170, _k.bytes_address(name), len(name), 0, 0, 0, 0))


def _entry(result):
    """The tuple of a host entry: name, aliases, addresses and family."""
    if isinstance(result, int):
        raise herror(result, _system._host_message(result))
    name, aliases, addresses, family = result
    return name, aliases, [_system._ntop(family, address) for address in addresses]


def gethostbyname(host, /):
    """gethostbyname(host) -> address

    Return the IP address (a string of the form '255.255.255.255') for a host."""
    name = _encoded_name(host, "gethostbyname")
    _sys.audit("socket.gethostbyname", host)
    return _system._ntop(AF_INET, _resolved(name, AF_INET)[4:8])


def gethostbyname_ex(host, /):
    """gethostbyname_ex(host) -> (name, aliaslist, addresslist)

    Return the true host name, a list of aliases, and a list of IP addresses,
    for a host.  The host argument is a string giving a host name or IP number."""
    name = _encoded_name(host, "gethostbyname_ex")
    _sys.audit("socket.gethostbyname", host)
    _resolved(name, AF_INET)
    return _entry(_system._host_by_name(name))


def gethostbyaddr(host, /):
    """gethostbyaddr(host) -> (name, aliaslist, addresslist)

    Return the true host name, a list of aliases, and a list of IP addresses,
    for a host.  The host argument is a string giving a host name or IP number."""
    name = _encoded_name(host, "gethostbyaddr")
    _sys.audit("socket.gethostbyaddr", host)
    data = _resolved(name, AF_UNSPEC)
    family = _system._sockaddr_family(data)
    return _entry(_system._host_by_address(family, data[4:8] if family == AF_INET else data[8:24]))


def getservbyname(servicename, protocolname=_k, /):
    """getservbyname(servicename[, protocolname]) -> integer

    Return a port number from a service name and protocol name.
    The optional protocol name, if given, should be 'tcp' or 'udp',
    otherwise any protocol will match."""
    name = _text(servicename, "getservbyname", 1)
    protocol = None if protocolname is _k else _text(protocolname, "getservbyname", 2)
    _sys.audit("socket.getservbyname", servicename, None if protocolname is _k else protocolname)
    port = _system._service_port(name, protocol)
    if port is None:
        raise OSError("service/proto not found")
    return port


def getservbyport(port, protocolname=_k, /):
    """getservbyport(port[, protocolname]) -> string

    Return the service name from a port number and protocol name.
    The optional protocol name, if given, should be 'tcp' or 'udp',
    otherwise any protocol will match."""
    port = _int(port)
    protocol = None if protocolname is _k else _text(protocolname, "getservbyport", 2)
    if not 0 <= port <= 0xFFFF:
        raise OverflowError("getservbyport: port must be 0-65535.")
    _sys.audit("socket.getservbyport", port, None if protocolname is _k else protocolname)
    name = _system._port_service(port, protocol)
    if name is None:
        raise OSError("port/proto not found")
    return name


def getprotobyname(name, /):
    """getprotobyname(name) -> integer

    Return the protocol number for the named protocol.  (Rarely used.)"""
    number = _system._protocol_number(_text(name, "getprotobyname", 1))
    if number is None:
        raise OSError("protocol not found")
    return number


def if_nameindex():
    """if_nameindex()

    Returns a list of network interface information (index, name) tuples."""
    return _system._interfaces()


def if_nametoindex(oname, /):
    """Returns the interface index corresponding to the interface name if_name."""
    return _k.check(_system._interface_index(_k.converted(oname)))


def if_indextoname(index, /):
    """Returns the interface name corresponding to the interface index if_index."""
    name = _system._interface_name(_k.short_integer(index, 0xFFFFFFFF, "unsigned int"))
    if isinstance(name, int):
        _k.fail(name)
    return name


# ----------------------------------------------- operations of single systems

def _send_to_cipher(self, msg=(), *, op=None, iv=None, assoclen=None, flags=0):
    """sendmsg_afalg([msg], *, op[, iv[, assoclen[, flags=MSG_MORE]]])

    Set operation mode, IV and length of associated data for an AF_ALG
    operation socket."""
    if self._family != AF_ALG:
        raise OSError("algset is only supported for AF_ALG")
    if op is None or _k.int_argument(op) < 0:
        raise TypeError("Invalid or missing argument 'op'")
    if assoclen is not None and _k.int_argument(assoclen) < 0:
        raise TypeError("assoclen must be positive")
    return self.sendmsg(msg, _system._cipher_messages(op, iv, assoclen), flags)


def _share(self, process_id, /):
    """share(process_id) -> bytes

    Share the socket with another process.  The target process id
    must be provided and the resulting bytes object passed to the target
    process.  There the shared socket can be instantiated by calling
    socket.fromshare()."""
    return _system._share(self._descriptor, _unsigned(process_id))


def _control(self, cmd, option, /):
    """ioctl(cmd, option) -> long

    Control the socket with WSAIoctl syscall. Currently supported 'cmd' values are
    SIO_RCVALL:  'option' must be one of the socket.RCVALL_* constants.
    SIO_KEEPALIVE_VALS:  'option' is a tuple of (onoff, timeout, interval).
    SIO_LOOPBACK_FAST_PATH: 'option' is a boolean value, and is disabled by default"""
    command = _unsigned(cmd)
    if command == SIO_KEEPALIVE_VALS:
        if not isinstance(option, tuple) or len(option) != 3:
            raise TypeError("ioctl() argument 2 must be 3-item sequence, not " + _k.type_name(option))
        return _system._control(self._descriptor, command, [_unsigned(value) for value in option])
    if command != SIO_RCVALL and command != SIO_LOOPBACK_FAST_PATH:
        raise ValueError("invalid ioctl command " + str(command))
    return _system._control(self._descriptor, command, [_unsigned(option)])


def _provide(name, function):
    function.__name__ = name
    function.__qualname__ = "socket." + name
    setattr(socket, name, function)


if _sys.platform == "linux":
    _provide("sendmsg_afalg", _send_to_cipher)
if _sys.platform == "win32":
    _provide("share", _share)
    _provide("ioctl", _control)
    # Winsock has no control messages and no pairs of sockets.
    for _name in ("recvmsg", "recvmsg_into", "sendmsg"):
        delattr(socket, _name)
    del CMSG_LEN, CMSG_SPACE, sethostname, socketpair
