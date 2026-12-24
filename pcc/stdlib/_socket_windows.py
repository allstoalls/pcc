"""The Windows side of ``_socket``: constants, the name service of Winsock and
the operations that no other system has.
"""
import _posixcall as _k
from _socket_inet import read_ipv4 as _read_ipv4, read_ipv6 as _read_ipv6, read_loose as _read_loose
from _socket_inet import write_ipv4 as _write_ipv4, write_ipv6 as _write_ipv6
from pcc.extern import (
    c_int as _c_int, c_int64 as _c_int64, c_rawptr as _c_rawptr, c_void as _c_void, extern as _extern,
)
from pcc.unsafe import (
    call_c_abi as _call_c_abi, dynamic_library_open as _dynamic_library_open,
    dynamic_library_symbol as _dynamic_library_symbol, free as _free, int_to_ptr as _int_to_ptr,
    load_i8 as _load_i8, load_i32 as _load_i32, load_i64 as _load_i64, malloc as _malloc,
    ptr_is_null as _ptr_is_null, ptr_to_int as _ptr_to_int, stack_alloc as _stack_alloc,
    store_i32 as _store_i32, store_i64 as _store_i64, strlen as _strlen,
)

AF_APPLETALK = 16
AF_DECnet = 12
AF_INET = 2
AF_INET6 = 23
AF_IPX = 6
AF_IRDA = 26
AF_SNA = 11
AF_UNSPEC = 0
AI_ADDRCONFIG = 1024
AI_ALL = 256
AI_CANONNAME = 2
AI_NUMERICHOST = 4
AI_NUMERICSERV = 8
AI_PASSIVE = 1
AI_V4MAPPED = 2048
EAI_AGAIN = 11002
EAI_BADFLAGS = 10022
EAI_FAIL = 11003
EAI_FAMILY = 10047
EAI_MEMORY = 8
EAI_NODATA = 11004
EAI_NONAME = 11001
EAI_SERVICE = 10109
EAI_SOCKTYPE = 10044
INADDR_ALLHOSTS_GROUP = -536870911
INADDR_ANY = 0
INADDR_BROADCAST = -1
INADDR_LOOPBACK = 2130706433
INADDR_MAX_LOCAL_GROUP = -536870657
INADDR_NONE = -1
INADDR_UNSPEC_GROUP = -536870912
IPPORT_RESERVED = 1024
IPPORT_USERRESERVED = 5000
IPPROTO_AH = 51
IPPROTO_CBT = 7
IPPROTO_DSTOPTS = 60
IPPROTO_EGP = 8
IPPROTO_ESP = 50
IPPROTO_FRAGMENT = 44
IPPROTO_GGP = 3
IPPROTO_HOPOPTS = 0
IPPROTO_ICLFXBM = 78
IPPROTO_ICMP = 1
IPPROTO_ICMPV6 = 58
IPPROTO_IDP = 22
IPPROTO_IGMP = 2
IPPROTO_IGP = 9
IPPROTO_IP = 0
IPPROTO_IPV4 = 4
IPPROTO_IPV6 = 41
IPPROTO_L2TP = 115
IPPROTO_MAX = 256
IPPROTO_ND = 77
IPPROTO_NONE = 59
IPPROTO_PGM = 113
IPPROTO_PIM = 103
IPPROTO_PUP = 12
IPPROTO_RAW = 255
IPPROTO_RDP = 27
IPPROTO_ROUTING = 43
IPPROTO_SCTP = 132
IPPROTO_ST = 5
IPPROTO_TCP = 6
IPPROTO_UDP = 17
IPV6_CHECKSUM = 26
IPV6_DONTFRAG = 14
IPV6_HDRINCL = 2
IPV6_HOPLIMIT = 21
IPV6_HOPOPTS = 1
IPV6_JOIN_GROUP = 12
IPV6_LEAVE_GROUP = 13
IPV6_MULTICAST_HOPS = 10
IPV6_MULTICAST_IF = 9
IPV6_MULTICAST_LOOP = 11
IPV6_PKTINFO = 19
IPV6_RECVERR = 75
IPV6_RECVRTHDR = 38
IPV6_RECVTCLASS = 40
IPV6_RTHDR = 32
IPV6_TCLASS = 39
IPV6_UNICAST_HOPS = 4
IPV6_V6ONLY = 27
IP_ADD_MEMBERSHIP = 12
IP_ADD_SOURCE_MEMBERSHIP = 15
IP_BLOCK_SOURCE = 17
IP_DROP_MEMBERSHIP = 13
IP_DROP_SOURCE_MEMBERSHIP = 16
IP_HDRINCL = 2
IP_MULTICAST_IF = 9
IP_MULTICAST_LOOP = 11
IP_MULTICAST_TTL = 10
IP_OPTIONS = 1
IP_PKTINFO = 19
IP_RECVDSTADDR = 25
IP_RECVERR = 75
IP_RECVTOS = 40
IP_RECVTTL = 21
IP_TOS = 3
IP_TTL = 4
IP_UNBLOCK_SOURCE = 18
MSG_BCAST = 1024
MSG_CTRUNC = 512
MSG_DONTROUTE = 4
MSG_MCAST = 2048
MSG_OOB = 1
MSG_PEEK = 2
MSG_TRUNC = 256
MSG_WAITALL = 8
NI_DGRAM = 16
NI_MAXHOST = 1025
NI_MAXSERV = 32
NI_NAMEREQD = 4
NI_NOFQDN = 1
NI_NUMERICHOST = 2
NI_NUMERICSERV = 8
RCVALL_MAX = 3
RCVALL_OFF = 0
RCVALL_ON = 1
RCVALL_SOCKETLEVELONLY = 2
SHUT_RD = 0
SHUT_RDWR = 2
SHUT_WR = 1
SIO_KEEPALIVE_VALS = 2550136836
SIO_LOOPBACK_FAST_PATH = 2550136848
SIO_RCVALL = 2550136833
SOCK_DGRAM = 2
SOCK_RAW = 3
SOCK_RDM = 4
SOCK_SEQPACKET = 5
SOCK_STREAM = 1
SOL_IP = 0
SOL_SOCKET = 65535
SOL_TCP = 6
SOL_UDP = 17
SOMAXCONN = 2147483647
SO_ACCEPTCONN = 2
SO_BROADCAST = 32
SO_DEBUG = 1
SO_DONTROUTE = 16
SO_ERROR = 4103
SO_EXCLUSIVEADDRUSE = -5
SO_KEEPALIVE = 8
SO_LINGER = 128
SO_OOBINLINE = 256
SO_RCVBUF = 4098
SO_RCVLOWAT = 4100
SO_RCVTIMEO = 4102
SO_REUSEADDR = 4
SO_SNDBUF = 4097
SO_SNDLOWAT = 4099
SO_SNDTIMEO = 4101
SO_TYPE = 4104
SO_USELOOPBACK = 64
TCP_FASTOPEN = 15
TCP_KEEPCNT = 16
TCP_KEEPIDLE = 3
TCP_KEEPINTVL = 17
TCP_MAXSEG = 4
TCP_NODELAY = 1
TCP_QUICKACK = -1744830441

_ABSTRACT_NAMES = False
_CLOEXEC = 0
_CONTROL_ALIGNMENT = 8
_CONTROL_HEADER = 16
_DUPLICATE = 0
_EAFNOSUPPORT = 97
_EAGAIN = 11
_ECONNRESET = 104
_EINPROGRESS = 11          # connect() reports WSAEWOULDBLOCK
_EISCONN = 106
_ENOTSOCK = 88
_FIONBIO = 0x8004667E
_INTERNET_FAMILIES = (AF_INET,)
_MESSAGE_FLAGS = 48
_NONBLOCK = 0
_PATH_ROOM = 0
_SO_PROTOCOL = 0
_TYPE_FLAGS = 0
_UNIX = -2                 # CPython has no AF_UNIX here
_WIDE_OPTIONS_FAMILY = -1

_EAI_SYSTEM_ERROR = 0
_ENODEV = 19
_ENXIO = 6
_PROTOCOL_INFO_SIZE = 628  # sizeof(WSAPROTOCOL_INFOW)
_INTERFACE_ROW_SIZE = 1352  # sizeof(MIB_IF_ROW2)

_freeaddrinfo = _extern("freeaddrinfo", (_c_rawptr,), _c_void)
_getpid = _extern("pcc_platform_getpid", (), _c_int64)
_descriptor_handle = _extern("pcc_win_fd_handle", (_c_int64,), _c_rawptr)
_register_socket = _extern("pcc_win_socket_register", (_c_int64,), _c_int64)
_socket_failure = _extern("pcc_windows_socket_failure", (), _c_int64)

_k.check(_k.call(1078, 0, 0, 0, 0, 0, 0))  # WSAStartup


def _function(library, name):
    """The address of a function of a system library."""
    module = _dynamic_library_open(_k.bytes_address(library), "win32")
    if _ptr_is_null(module):
        raise OSError(library[:-1].decode("ascii") + " is not available")
    function = _dynamic_library_symbol(module, _k.bytes_address(name))
    if _ptr_is_null(function):
        raise OSError(name[:-1].decode("ascii") + " is not available")
    return _ptr_to_int(function)


def _winsock(name):
    return _function(b"ws2_32.dll\0", name)


def _interface_library(name):
    return _function(b"iphlpapi.dll\0", name)


def _text(address: int):
    """A string of the name service, which has the ANSI code page."""
    return _k.new_bytes(address, _strlen(address)).decode("utf-8", "surrogateescape")


def _wide_text(address: int):
    size = 0
    while _load_i8(address, size) or _load_i8(address, size + 1):
        size += 2
    return _k.new_bytes(address, size).decode("utf-16-le", "surrogatepass")


# ------------------------------------------------------------------ addresses

def _sockaddr_head(size, family):
    return family.to_bytes(2, "little")


def _sockaddr_family(data):
    return data[0] | data[1] << 8


def _pton(family, name):
    """The packed address of a numeric one, or None."""
    return _read_ipv4(name) if family == AF_INET else _read_ipv6(name)


def _ntop(family, packed):
    return _write_ipv4(packed) if family == AF_INET else _write_ipv6(packed)


def _aton(name):
    return _read_loose(name)


def _check_other_family(family, protocol):
    raise OSError("getsockaddrlen: bad family")


def _other_sockaddr(descriptor, family, protocol, address, caller):
    return None


def _other_address(descriptor, family, data, protocol):
    return family, (data[2:] + bytes(14))[:14]


# ------------------------------------------------------------ the name service

def _service_name(service, flags):
    return service


def _gai_message(number):
    return "getaddrinfo failed"


def _host_message(number):
    return "host not found"


def _last_error():
    return 0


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
    if number != 0:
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
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"getnameinfo\0")), "i32", ("ptr", "i32", "ptr", "i32", "ptr", "i32", "i32"),
                (_k.bytes_address(data), len(data), text, 1025, text + 1025, 32, flags), result)
    number = _load_i32(result, 0)
    if number:
        return number
    return _text(text), _text(text + 1025)


def _host_entry(entry: int):
    """The name, aliases, addresses and family of a struct hostent, or the
    number of the error."""
    if not entry:
        result = _stack_alloc(8)
        _call_c_abi(_int_to_ptr(_winsock(b"WSAGetLastError\0")), "i32", (), (), result)
        return _load_i32(result, 0)
    aliases = []
    names = _load_i64(entry, 8)
    while names:
        name = _load_i64(names, 8 * len(aliases))
        if not name:
            break
        aliases.append(_text(name))
    kinds = _load_i32(entry, 16)
    size = kinds >> 16
    addresses = []
    places = _load_i64(entry, 24)
    while True:
        place = _load_i64(places, 8 * len(addresses))
        if not place:
            break
        addresses.append(_k.new_bytes(place, size))
    return _text(_load_i64(entry, 0)), aliases, addresses, kinds & 0xFFFF


# Winsock keeps the results of these functions for each thread.

def _host_by_name(name):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"gethostbyname\0")), "ptr", ("ptr",), (_k.bytes_address(name),), result)
    return _host_entry(_load_i64(result, 0))


def _host_by_address(family, packed):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"gethostbyaddr\0")), "ptr", ("ptr", "i32", "i32"),
                (_k.bytes_address(packed), len(packed), family), result)
    return _host_entry(_load_i64(result, 0))


def _swapped(port):
    return (port & 0xFF) << 8 | port >> 8 & 0xFF


def _service_port(name, protocol):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"getservbyname\0")), "ptr", ("ptr", "ptr"),
                (_k.bytes_address(name), _k.bytes_address(protocol) if protocol is not None else 0), result)
    entry = _load_i64(result, 0)
    return _swapped(_load_i32(entry, 24)) if entry else None


def _port_service(port, protocol):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"getservbyport\0")), "ptr", ("i32", "ptr"),
                (_swapped(port), _k.bytes_address(protocol) if protocol is not None else 0), result)
    entry = _load_i64(result, 0)
    return _text(_load_i64(entry, 0)) if entry else None


def _protocol_number(name):
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"getprotobyname\0")), "ptr", ("ptr",), (_k.bytes_address(name),), result)
    entry = _load_i64(result, 0)
    return _load_i32(entry, 16) & 0xFFFF if entry else None


def _host_name():
    name = _stack_alloc(1024)
    size = _stack_alloc(8)
    _store_i32(size, 0, 512)
    result = _stack_alloc(8)
    # ComputerNamePhysicalDnsHostname
    _call_c_abi(_int_to_ptr(_function(b"kernel32.dll\0", b"GetComputerNameExW\0")), "i32", ("i32", "ptr", "ptr"),
                (5, name, size), result)
    if _load_i32(result, 0) == 0:
        raise OSError("the name of the computer is not available")
    return _wide_text(name)


def _interfaces():
    table = _stack_alloc(8)
    result = _stack_alloc(8)
    name = _stack_alloc(1024)
    _call_c_abi(_int_to_ptr(_interface_library(b"GetIfTable2Ex\0")), "i32", ("i32", "ptr"), (1, table), result)
    if _load_i32(result, 0):
        raise OSError("the network interfaces are not available")
    first = _load_i64(table, 0)
    try:
        found = []
        for place in range(_load_i32(first, 0)):
            row = first + 8 + place * _INTERFACE_ROW_SIZE
            _call_c_abi(_int_to_ptr(_interface_library(b"ConvertInterfaceLuidToNameW\0")), "i32",
                        ("ptr", "ptr", "i64"), (row, name, 257), result)
            if _load_i32(result, 0):
                raise OSError("the name of a network interface is not available")
            found.append((_load_i32(row, 8) & 0xFFFFFFFF, _wide_text(name)))
        return found
    finally:
        _call_c_abi(_int_to_ptr(_interface_library(b"FreeMibTable\0")), "void", ("ptr",), (first,), None)


def _interface_index(name):
    """The number of an interface, or a negative errno."""
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_interface_library(b"if_nametoindex\0")), "i32", ("ptr",),
                (_k.bytes_address(name),), result)
    index = _load_i32(result, 0) & 0xFFFFFFFF
    return index if index else -_ENODEV


def _interface_name(index):
    name = _stack_alloc(264)
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_interface_library(b"if_indextoname\0")), "ptr", ("i32", "ptr"), (index, name), result)
    if not _load_i64(result, 0):
        return -_ENXIO
    return _text(name)


# ------------------------------------------------------------ shared sockets

def _share(descriptor, process):
    """The WSAPROTOCOL_INFOW with which a process opens the same socket."""
    information = _stack_alloc(640)
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"WSADuplicateSocketW\0")), "i32", ("i64", "i32", "ptr"),
                (_ptr_to_int(_descriptor_handle(descriptor)), process, information), result)
    if _load_i32(result, 0):
        _k.fail(_socket_failure())
    return _k.new_bytes(information, _PROTOCOL_INFO_SIZE)


def _open_shared(information):
    """The descriptor, family, type and protocol of a shared socket."""
    if len(information) != _PROTOCOL_INFO_SIZE:
        raise ValueError("socket descriptor string has wrong size, should be 628 bytes.")
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"WSASocketW\0")), "i64", ("i32", "i32", "i32", "ptr", "i32", "i32"),
                (-1, -1, -1, _k.bytes_address(information), 0, 1), result)
    if _load_i64(result, 0) == -1:
        _k.fail(_socket_failure())
    descriptor = _k.check(_register_socket(_load_i64(result, 0)))
    _k.check(_k.call(1061, descriptor, 0, 0, 0, 0, 0))
    return (descriptor, int.from_bytes(information[76:80], "little"), int.from_bytes(information[88:92], "little"),
            int.from_bytes(information[92:96], "little"))


def _duplicate(descriptor):
    return _open_shared(_share(descriptor, _getpid()))[0]


def _control(descriptor, command, values):
    """WSAIoctl with unsigned integers of 32 bits."""
    record = _stack_alloc(16)
    for place in range(len(values)):
        _store_i32(record, 4 * place, values[place])
    received = _stack_alloc(8)
    result = _stack_alloc(8)
    _call_c_abi(_int_to_ptr(_winsock(b"WSAIoctl\0")), "i32",
                ("i64", "i32", "ptr", "i32", "ptr", "i32", "ptr", "ptr", "ptr"),
                (_ptr_to_int(_descriptor_handle(descriptor)), command, record, 4 * len(values), 0, 0, received, 0, 0),
                result)
    if _load_i32(result, 0):
        _k.fail(_socket_failure())
    return _load_i32(received, 0) & 0xFFFFFFFF
