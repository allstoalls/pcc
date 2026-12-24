"""The macOS side of ``_socket``: constants, addresses of the families that
Linux does not have, and the name service of libSystem.
"""
import _posixcall as _k
from _thread import allocate_lock as _allocate_lock
from pcc.extern import (
    c_int as _c_int, c_rawptr as _c_rawptr, c_uint32 as _c_uint32, c_void as _c_void, extern as _extern,
)
from pcc.unsafe import (
    dynamic_library_open as _dynamic_library_open, dynamic_library_symbol as _dynamic_library_symbol,
    load_i32 as _load_i32, load_i64 as _load_i64, ptr_is_null as _ptr_is_null,
    stack_alloc as _stack_alloc, store_i32 as _store_i32, store_i64 as _store_i64, strlen as _strlen,
)

AF_APPLETALK = 16
AF_DECnet = 12
AF_INET = 2
AF_INET6 = 30
AF_IPX = 23
AF_LINK = 18
AF_ROUTE = 17
AF_SNA = 11
AF_SYSTEM = 32
AF_UNIX = 1
AF_UNSPEC = 0
AI_ADDRCONFIG = 1024
AI_ALL = 256
AI_CANONNAME = 2
AI_DEFAULT = 1536
AI_MASK = 5127
AI_NUMERICHOST = 4
AI_NUMERICSERV = 4096
AI_PASSIVE = 1
AI_V4MAPPED = 2048
AI_V4MAPPED_CFG = 512
EAI_ADDRFAMILY = 1
EAI_AGAIN = 2
EAI_BADFLAGS = 3
EAI_BADHINTS = 12
EAI_FAIL = 4
EAI_FAMILY = 5
EAI_MAX = 15
EAI_MEMORY = 6
EAI_NODATA = 7
EAI_NONAME = 8
EAI_OVERFLOW = 14
EAI_PROTOCOL = 13
EAI_SERVICE = 9
EAI_SOCKTYPE = 10
EAI_SYSTEM = 11
ETHERTYPE_ARP = 2054
ETHERTYPE_IP = 2048
ETHERTYPE_IPV6 = 34525
ETHERTYPE_VLAN = 33024
INADDR_ALLHOSTS_GROUP = 3758096385
INADDR_ANY = 0
INADDR_BROADCAST = 4294967295
INADDR_LOOPBACK = 2130706433
INADDR_MAX_LOCAL_GROUP = 3758096639
INADDR_NONE = 4294967295
INADDR_UNSPEC_GROUP = 3758096384
IPPORT_RESERVED = 1024
IPPORT_USERRESERVED = 5000
IPPROTO_AH = 51
IPPROTO_DSTOPTS = 60
IPPROTO_EGP = 8
IPPROTO_EON = 80
IPPROTO_ESP = 50
IPPROTO_FRAGMENT = 44
IPPROTO_GGP = 3
IPPROTO_GRE = 47
IPPROTO_HELLO = 63
IPPROTO_HOPOPTS = 0
IPPROTO_ICMP = 1
IPPROTO_ICMPV6 = 58
IPPROTO_IDP = 22
IPPROTO_IGMP = 2
IPPROTO_IP = 0
IPPROTO_IPCOMP = 108
IPPROTO_IPIP = 4
IPPROTO_IPV4 = 4
IPPROTO_IPV6 = 41
IPPROTO_MAX = 256
IPPROTO_ND = 77
IPPROTO_NONE = 59
IPPROTO_PIM = 103
IPPROTO_PUP = 12
IPPROTO_RAW = 255
IPPROTO_ROUTING = 43
IPPROTO_RSVP = 46
IPPROTO_SCTP = 132
IPPROTO_TCP = 6
IPPROTO_TP = 29
IPPROTO_UDP = 17
IPPROTO_XTP = 36
IPV6_CHECKSUM = 26
IPV6_DONTFRAG = 62
IPV6_DSTOPTS = 50
IPV6_HOPLIMIT = 47
IPV6_HOPOPTS = 49
IPV6_JOIN_GROUP = 12
IPV6_LEAVE_GROUP = 13
IPV6_MULTICAST_HOPS = 10
IPV6_MULTICAST_IF = 9
IPV6_MULTICAST_LOOP = 11
IPV6_NEXTHOP = 48
IPV6_PATHMTU = 44
IPV6_PKTINFO = 46
IPV6_RECVDSTOPTS = 40
IPV6_RECVHOPLIMIT = 37
IPV6_RECVHOPOPTS = 39
IPV6_RECVPATHMTU = 43
IPV6_RECVPKTINFO = 61
IPV6_RECVRTHDR = 38
IPV6_RECVTCLASS = 35
IPV6_RTHDR = 51
IPV6_RTHDRDSTOPTS = 57
IPV6_RTHDR_TYPE_0 = 0
IPV6_TCLASS = 36
IPV6_UNICAST_HOPS = 4
IPV6_USE_MIN_MTU = 42
IPV6_V6ONLY = 27
IP_ADD_MEMBERSHIP = 12
IP_ADD_SOURCE_MEMBERSHIP = 70
IP_BLOCK_SOURCE = 72
IP_DEFAULT_MULTICAST_LOOP = 1
IP_DEFAULT_MULTICAST_TTL = 1
IP_DROP_MEMBERSHIP = 13
IP_DROP_SOURCE_MEMBERSHIP = 71
IP_HDRINCL = 2
IP_MAX_MEMBERSHIPS = 4095
IP_MULTICAST_IF = 9
IP_MULTICAST_LOOP = 11
IP_MULTICAST_TTL = 10
IP_OPTIONS = 1
IP_PKTINFO = 26
IP_RECVDSTADDR = 7
IP_RECVOPTS = 5
IP_RECVRETOPTS = 6
IP_RECVTOS = 27
IP_RECVTTL = 24
IP_RETOPTS = 8
IP_TOS = 3
IP_TTL = 4
IP_UNBLOCK_SOURCE = 73
LOCAL_PEERCRED = 1
MSG_CTRUNC = 32
MSG_DONTROUTE = 4
MSG_DONTWAIT = 128
MSG_EOF = 256
MSG_EOR = 8
MSG_NOSIGNAL = 524288
MSG_OOB = 1
MSG_PEEK = 2
MSG_TRUNC = 16
MSG_WAITALL = 64
NI_DGRAM = 16
NI_MAXHOST = 1025
NI_MAXSERV = 32
NI_NAMEREQD = 4
NI_NOFQDN = 1
NI_NUMERICHOST = 2
NI_NUMERICSERV = 8
PF_SYSTEM = 32
SCM_CREDS = 3
SCM_RIGHTS = 1
SHUT_RD = 0
SHUT_RDWR = 2
SHUT_WR = 1
SOCK_DGRAM = 2
SOCK_RAW = 3
SOCK_RDM = 4
SOCK_SEQPACKET = 5
SOCK_STREAM = 1
SOL_IP = 0
SOL_SOCKET = 65535
SOL_TCP = 6
SOL_UDP = 17
SOMAXCONN = 128
SO_ACCEPTCONN = 2
SO_BINDTODEVICE = 4404
SO_BROADCAST = 32
SO_DEBUG = 1
SO_DONTROUTE = 16
SO_ERROR = 4103
SO_KEEPALIVE = 8
SO_LINGER = 128
SO_OOBINLINE = 256
SO_RCVBUF = 4098
SO_RCVLOWAT = 4100
SO_RCVTIMEO = 4102
SO_REUSEADDR = 4
SO_REUSEPORT = 512
SO_SNDBUF = 4097
SO_SNDLOWAT = 4099
SO_SNDTIMEO = 4101
SO_TYPE = 4104
SO_USELOOPBACK = 64
SYSPROTO_CONTROL = 2
TCP_CONNECTION_INFO = 262
TCP_FASTOPEN = 261
TCP_KEEPALIVE = 16
TCP_KEEPCNT = 258
TCP_KEEPINTVL = 257
TCP_MAXSEG = 2
TCP_NODELAY = 1
TCP_NOTSENT_LOWAT = 513

_ABSTRACT_NAMES = False
_CLOEXEC = 0            # socket() takes no flags in its type
_CONTROL_ALIGNMENT = 4
_CONTROL_HEADER = 12    # struct cmsghdr
_DUPLICATE = 67         # F_DUPFD_CLOEXEC
_EAFNOSUPPORT = 47
_EAGAIN = 35
_ECONNRESET = 54
_EINPROGRESS = 36
_EISCONN = 56
_ENOTSOCK = 38
_FIONBIO = 0x8004667E
_MESSAGE_FLAGS = 44     # of struct msghdr
_NONBLOCK = 0
_PATH_ROOM = 104        # sun_path
_SO_PROTOCOL = 0        # not a socket option here
_TYPE_FLAGS = 0
_UNIX = AF_UNIX
_WIDE_OPTIONS_FAMILY = -1

_EAI_SYSTEM_ERROR = EAI_SYSTEM
_GET_CONTROL_INFO = 0xC0644E03  # CTLIOCGINFO

_inet_pton = _extern("inet_pton", (_c_int, _c_rawptr, _c_rawptr), _c_int)
_inet_ntop = _extern("inet_ntop", (_c_int, _c_rawptr, _c_rawptr, _c_uint32), _c_rawptr)
_inet_aton = _extern("inet_aton", (_c_rawptr, _c_rawptr), _c_int)
_gai_strerror = _extern("gai_strerror", (_c_int,), _c_rawptr)
_hstrerror = _extern("hstrerror", (_c_int,), _c_rawptr)
_freeaddrinfo = _extern("freeaddrinfo", (_c_rawptr,), _c_void)
_getservbyname = _extern("getservbyname", (_c_rawptr, _c_rawptr), _c_rawptr)
_getservbyport = _extern("getservbyport", (_c_int, _c_rawptr), _c_rawptr)
_getprotobyname = _extern("getprotobyname", (_c_rawptr,), _c_rawptr)
_if_nameindex = _extern("if_nameindex", (), _c_rawptr)
_if_freenameindex = _extern("if_freenameindex", (_c_rawptr,), _c_void)
_if_nametoindex = _extern("if_nametoindex", (_c_rawptr,), _c_uint32)
_if_indextoname = _extern("if_indextoname", (_c_uint32, _c_rawptr), _c_rawptr)
_errno_location = _extern("__error", (), _c_rawptr)

# The older functions of the name service return memory that the next call
# writes over.
_shared_memory = _allocate_lock()


def _text(address: int):
    return _k.new_bytes(address, _strlen(address)).decode("utf-8", "surrogateescape")


def _last_error():
    return _load_i32(_errno_location(), 0)


# ------------------------------------------------------------------ addresses

def _sockaddr_head(size, family):
    return bytes((size, family))


def _sockaddr_family(data):
    return data[1]


def _pton(family, name):
    """The packed address of a numeric one, or None."""
    packed = _stack_alloc(16)
    if _inet_pton(family, _k.bytes_address(name), packed) != 1:
        return None
    return _k.new_bytes(packed, 4 if family == AF_INET else 16)


def _ntop(family, packed):
    text = _stack_alloc(48)
    if _ptr_is_null(_inet_ntop(family, _k.bytes_address(packed), text, 48)):
        _k.fail(-_last_error())
    return _k.new_bytes(text, _strlen(text)).decode("ascii")


def _aton(name):
    packed = _stack_alloc(4)
    if _inet_aton(_k.bytes_address(name), packed) == 0:
        return None
    return _k.new_bytes(packed, 4)


def _check_other_family(family, protocol):
    if family != PF_SYSTEM:
        raise OSError("getsockaddrlen: bad family")
    if protocol != SYSPROTO_CONTROL:
        raise OSError("getsockaddrlen: unknown PF_SYSTEM protocol")


def _other_sockaddr(descriptor, family, protocol, address, caller):
    """The bytes of a struct sockaddr_ctl; None for an unknown family."""
    if family != PF_SYSTEM:
        return None
    if protocol != SYSPROTO_CONTROL:
        raise OSError(caller + "(): unsupported PF_SYSTEM protocol")
    if isinstance(address, str):
        name = _k.converted(address)
        if len(name) > 96:
            raise ValueError("provided string is too long")
        info = _k.Buffers((bytearray(4) + name + bytes(97 - len(name)),), True)
        try:
            if _k.call(16, descriptor, _GET_CONTROL_INFO, info.data(), 0, 0, 0) < 0:
                raise OSError("cannot find kernel control with provided name")
            number = _load_i32(info.data(), 0) & 0xFFFFFFFF
        finally:
            info.release()
        unit = 0
    else:
        try:
            number, unit = address
            number = _k.index(number) & 0xFFFFFFFF
            unit = _k.index(unit) & 0xFFFFFFFF
        except (TypeError, ValueError):
            raise TypeError(caller + "(): PF_SYSTEM address must be a str or a pair (id, unit)") from None
    return (bytes((32, PF_SYSTEM)) + AF_SYS_CONTROL.to_bytes(2, "little") + number.to_bytes(4, "little")
            + unit.to_bytes(4, "little") + bytes(20))


def _other_address(descriptor, family, data, protocol):
    """The address object of a family that is not an Internet one."""
    if family == PF_SYSTEM:
        if protocol != SYSPROTO_CONTROL:
            raise ValueError("Invalid address type")
        return int.from_bytes(data[4:8], "little"), int.from_bytes(data[8:12], "little")
    return family, (data[2:] + bytes(14))[:14]


# ------------------------------------------------------------ the name service

def _service_name(service, flags):
    """The port for getaddrinfo(), which refuses "0" with AI_NUMERICSERV."""
    return b"00" if flags & AI_NUMERICSERV and (service is None or service == b"0") else service


def _gai_message(number):
    return _text(_gai_strerror(number))


def _getaddrinfo(host, port, family, kind, protocol, flags):
    """(family, type, protocol, canonical name, sockaddr) of each result, or
    the number of the error."""
    hints = _stack_alloc(56)  # a struct addrinfo and the address of the list
    _store_i32(hints, 0, flags)
    _store_i32(hints, 4, family)
    _store_i32(hints, 8, kind)
    _store_i32(hints, 12, protocol)
    for place in (16, 24, 32, 40, 48):
        _store_i64(hints, place, 0)
    number = _k.call_blocking(1073, 0 if host is None else _k.bytes_address(host),
                              0 if port is None else _k.bytes_address(port), hints, hints + 48, 0, 0)
    if number < 0:
        _k.fail(number)
    if number > 0:
        return number
    first = _load_i64(hints, 48)
    try:
        found = []
        item = first
        while item:
            name = _load_i64(item, 24)
            found.append((_load_i32(item, 4), _load_i32(item, 8), _load_i32(item, 12),
                          _text(name) if name else "",
                          _k.new_bytes(_load_i64(item, 32), _load_i32(item, 16))))
            item = _load_i64(item, 40)
        return found
    finally:
        _freeaddrinfo(first)


def _getnameinfo(data, flags):
    """The host and the service of a sockaddr, or the number of the error."""
    text = _stack_alloc(1025 + 32)
    number = _k.call_blocking(1074, _k.bytes_address(data), len(data), text, 1025, text + 1025, flags)
    if number < 0:
        _k.fail(number)
    if number > 0:
        return number
    return _text(text), _text(text + 1025)


def _host_message(number):
    return _text(_hstrerror(number))


def _host_entry(entry: int):
    """The name, aliases, addresses and family of a struct hostent, or
    h_errno."""
    if not entry:
        library = _dynamic_library_open(_k.bytes_address(b"/usr/lib/libSystem.B.dylib\0"), "darwin")
        return _load_i32(_dynamic_library_symbol(library, _k.bytes_address(b"h_errno\0")), 0)
    aliases = []
    names = _load_i64(entry, 8)
    while names:
        name = _load_i64(names, 8 * len(aliases))
        if not name:
            break
        aliases.append(_text(name))
    size = _load_i32(entry, 20)
    addresses = []
    places = _load_i64(entry, 24)
    while True:
        place = _load_i64(places, 8 * len(addresses))
        if not place:
            break
        addresses.append(_k.new_bytes(place, size))
    return _text(_load_i64(entry, 0)), aliases, addresses, _load_i32(entry, 16)


def _host_by_name(name):
    with _shared_memory:
        return _host_entry(_k.call_blocking(1075, _k.bytes_address(name), 0, 0, 0, 0, 0))


def _host_by_address(family, packed):
    with _shared_memory:
        return _host_entry(_k.call_blocking(1076, _k.bytes_address(packed), len(packed), family, 0, 0, 0))


def _swapped(port):
    return (port & 0xFF) << 8 | port >> 8 & 0xFF


def _service_port(name, protocol):
    with _shared_memory:
        entry = _getservbyname(_k.bytes_address(name), _k.bytes_address(protocol) if protocol is not None else 0)
        return None if _ptr_is_null(entry) else _swapped(_load_i32(entry, 16))


def _port_service(port, protocol):
    with _shared_memory:
        entry = _getservbyport(_swapped(port), _k.bytes_address(protocol) if protocol is not None else 0)
        return None if _ptr_is_null(entry) else _text(_load_i64(entry, 0))


def _protocol_number(name):
    with _shared_memory:
        entry = _getprotobyname(_k.bytes_address(name))
        return None if _ptr_is_null(entry) else _load_i32(entry, 16)


def _host_name():
    name = _stack_alloc(1024)
    _k.check(_k.call(1072, name, 1023, 0, 0, 0, 0))
    return _text(name)


def _interfaces():
    first = _if_nameindex()
    if _ptr_is_null(first):
        _k.fail(-_last_error())
    try:
        found = []
        while True:
            index = _load_i32(first, 16 * len(found)) & 0xFFFFFFFF
            if index == 0:
                return found
            found.append((index, _text(_load_i64(first, 16 * len(found) + 8))))
    finally:
        _if_freenameindex(first)


def _interface_index(name):
    """The number of an interface, or a negative errno."""
    index = _if_nametoindex(_k.bytes_address(name))
    return index if index else -_last_error()


def _interface_name(index):
    name = _stack_alloc(17)
    if _ptr_is_null(_if_indextoname(index, name)):
        return -_last_error()
    return _text(name)
