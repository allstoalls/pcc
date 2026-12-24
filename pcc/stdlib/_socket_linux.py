"""The Linux side of ``_socket``: constants, addresses of the families that
macOS does not have, interfaces, and the name service of ``_socket_names``.
"""
import _posixcall as _k
import _socket_inet as _inet
import _socket_names as _names
from pcc.unsafe import stack_alloc as _stack_alloc, strlen as _strlen

AF_ALG = 38
AF_APPLETALK = 5
AF_ASH = 18
AF_ATMPVC = 8
AF_ATMSVC = 20
AF_AX25 = 3
AF_BRIDGE = 7
AF_CAN = 29
AF_DECnet = 12
AF_ECONET = 19
AF_INET = 2
AF_INET6 = 10
AF_IPX = 4
AF_IRDA = 23
AF_KEY = 15
AF_LLC = 26
AF_NETBEUI = 13
AF_NETLINK = 16
AF_NETROM = 6
AF_PACKET = 17
AF_PPPOX = 24
AF_QIPCRTR = 42
AF_RDS = 21
AF_ROSE = 11
AF_ROUTE = 16
AF_SECURITY = 14
AF_SNA = 22
AF_TIPC = 30
AF_UNIX = 1
AF_UNSPEC = 0
AF_VSOCK = 40
AF_WANPIPE = 25
AF_X25 = 9
AI_ADDRCONFIG = 32
AI_ALL = 16
AI_CANONNAME = 2
AI_NUMERICHOST = 4
AI_NUMERICSERV = 1024
AI_PASSIVE = 1
AI_V4MAPPED = 8
ALG_OP_DECRYPT = 0
ALG_OP_ENCRYPT = 1
ALG_OP_SIGN = 2
ALG_OP_VERIFY = 3
ALG_SET_AEAD_ASSOCLEN = 4
ALG_SET_AEAD_AUTHSIZE = 5
ALG_SET_IV = 2
ALG_SET_KEY = 1
ALG_SET_OP = 3
ALG_SET_PUBKEY = 6
CAN_BCM = 2
CAN_BCM_CAN_FD_FRAME = 2048
CAN_BCM_RX_ANNOUNCE_RESUME = 256
CAN_BCM_RX_CHANGED = 12
CAN_BCM_RX_CHECK_DLC = 64
CAN_BCM_RX_DELETE = 6
CAN_BCM_RX_FILTER_ID = 32
CAN_BCM_RX_NO_AUTOTIMER = 128
CAN_BCM_RX_READ = 7
CAN_BCM_RX_RTR_FRAME = 1024
CAN_BCM_RX_SETUP = 5
CAN_BCM_RX_STATUS = 10
CAN_BCM_RX_TIMEOUT = 11
CAN_BCM_SETTIMER = 1
CAN_BCM_STARTTIMER = 2
CAN_BCM_TX_ANNOUNCE = 8
CAN_BCM_TX_COUNTEVT = 4
CAN_BCM_TX_CP_CAN_ID = 16
CAN_BCM_TX_DELETE = 2
CAN_BCM_TX_EXPIRED = 9
CAN_BCM_TX_READ = 3
CAN_BCM_TX_RESET_MULTI_IDX = 512
CAN_BCM_TX_SEND = 4
CAN_BCM_TX_SETUP = 1
CAN_BCM_TX_STATUS = 8
CAN_EFF_FLAG = 2147483648
CAN_EFF_MASK = 536870911
CAN_ERR_FLAG = 536870912
CAN_ERR_MASK = 536870911
CAN_ISOTP = 6
CAN_ISOTP_CHK_PAD_DATA = 32
CAN_ISOTP_CHK_PAD_LEN = 16
CAN_ISOTP_DEFAULT_EXT_ADDRESS = 0
CAN_ISOTP_DEFAULT_FLAGS = 0
CAN_ISOTP_DEFAULT_FRAME_TXTIME = 50000
CAN_ISOTP_DEFAULT_LL_MTU = 16
CAN_ISOTP_DEFAULT_LL_TX_DL = 8
CAN_ISOTP_DEFAULT_LL_TX_FLAGS = 0
CAN_ISOTP_DEFAULT_PAD_CONTENT = 204
CAN_ISOTP_DEFAULT_RECV_BS = 0
CAN_ISOTP_DEFAULT_RECV_STMIN = 0
CAN_ISOTP_DEFAULT_RECV_WFTMAX = 0
CAN_ISOTP_EXTEND_ADDR = 2
CAN_ISOTP_FORCE_RXSTMIN = 256
CAN_ISOTP_FORCE_TXSTMIN = 128
CAN_ISOTP_HALF_DUPLEX = 64
CAN_ISOTP_LISTEN_MODE = 1
CAN_ISOTP_LL_OPTS = 5
CAN_ISOTP_OPTS = 1
CAN_ISOTP_RECV_FC = 2
CAN_ISOTP_RX_EXT_ADDR = 512
CAN_ISOTP_RX_PADDING = 8
CAN_ISOTP_RX_STMIN = 4
CAN_ISOTP_SF_BROADCAST = 2048
CAN_ISOTP_TX_PADDING = 4
CAN_ISOTP_TX_STMIN = 3
CAN_ISOTP_WAIT_TX_DONE = 1024
CAN_J1939 = 7
CAN_RAW = 1
CAN_RAW_ERR_FILTER = 2
CAN_RAW_FILTER = 1
CAN_RAW_LOOPBACK = 3
CAN_RAW_RECV_OWN_MSGS = 4
CAN_RTR_FLAG = 1073741824
CAN_SFF_MASK = 2047
EAI_ADDRFAMILY = -9
EAI_AGAIN = -3
EAI_BADFLAGS = -1
EAI_FAIL = -4
EAI_FAMILY = -6
EAI_MEMORY = -10
EAI_NODATA = -5
EAI_NONAME = -2
EAI_OVERFLOW = -12
EAI_SERVICE = -8
EAI_SOCKTYPE = -7
EAI_SYSTEM = -11
ETHERTYPE_ARP = 2054
ETHERTYPE_IP = 2048
ETHERTYPE_IPV6 = 34525
ETHERTYPE_VLAN = 33024
ETH_P_ALL = 3
INADDR_ALLHOSTS_GROUP = 3758096385
INADDR_ANY = 0
INADDR_BROADCAST = 4294967295
INADDR_LOOPBACK = 2130706433
INADDR_MAX_LOCAL_GROUP = 3758096639
INADDR_NONE = 4294967295
INADDR_UNSPEC_GROUP = 3758096384
IOCTL_VM_SOCKETS_GET_LOCAL_CID = 1977
IPPORT_RESERVED = 1024
IPPORT_USERRESERVED = 5000
IPPROTO_AH = 51
IPPROTO_DSTOPTS = 60
IPPROTO_EGP = 8
IPPROTO_ESP = 50
IPPROTO_FRAGMENT = 44
IPPROTO_GRE = 47
IPPROTO_HOPOPTS = 0
IPPROTO_ICMP = 1
IPPROTO_ICMPV6 = 58
IPPROTO_IDP = 22
IPPROTO_IGMP = 2
IPPROTO_IP = 0
IPPROTO_IPIP = 4
IPPROTO_IPV6 = 41
IPPROTO_MPTCP = 262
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
IPPROTO_UDPLITE = 136
IPV6_CHECKSUM = 7
IPV6_DONTFRAG = 62
IPV6_DSTOPTS = 59
IPV6_HDRINCL = 36
IPV6_HOPLIMIT = 52
IPV6_HOPOPTS = 54
IPV6_JOIN_GROUP = 20
IPV6_LEAVE_GROUP = 21
IPV6_MULTICAST_HOPS = 18
IPV6_MULTICAST_IF = 17
IPV6_MULTICAST_LOOP = 19
IPV6_NEXTHOP = 9
IPV6_PATHMTU = 61
IPV6_PKTINFO = 50
IPV6_RECVDSTOPTS = 58
IPV6_RECVERR = 25
IPV6_RECVHOPLIMIT = 51
IPV6_RECVHOPOPTS = 53
IPV6_RECVPATHMTU = 60
IPV6_RECVPKTINFO = 49
IPV6_RECVRTHDR = 56
IPV6_RECVTCLASS = 66
IPV6_RTHDR = 57
IPV6_RTHDRDSTOPTS = 55
IPV6_RTHDR_TYPE_0 = 0
IPV6_TCLASS = 67
IPV6_UNICAST_HOPS = 16
IPV6_V6ONLY = 26
IP_ADD_MEMBERSHIP = 35
IP_ADD_SOURCE_MEMBERSHIP = 39
IP_BIND_ADDRESS_NO_PORT = 24
IP_BLOCK_SOURCE = 38
IP_DEFAULT_MULTICAST_LOOP = 1
IP_DEFAULT_MULTICAST_TTL = 1
IP_DROP_MEMBERSHIP = 36
IP_DROP_SOURCE_MEMBERSHIP = 40
IP_FREEBIND = 15
IP_HDRINCL = 3
IP_MAX_MEMBERSHIPS = 20
IP_MULTICAST_IF = 32
IP_MULTICAST_LOOP = 34
IP_MULTICAST_TTL = 33
IP_OPTIONS = 4
IP_PKTINFO = 8
IP_RECVERR = 11
IP_RECVOPTS = 6
IP_RECVORIGDSTADDR = 20
IP_RECVRETOPTS = 7
IP_RECVTOS = 13
IP_RECVTTL = 12
IP_RETOPTS = 7
IP_TOS = 1
IP_TRANSPARENT = 19
IP_TTL = 2
IP_UNBLOCK_SOURCE = 37
J1939_EE_INFO_NONE = 0
J1939_EE_INFO_TX_ABORT = 1
J1939_FILTER_MAX = 512
J1939_IDLE_ADDR = 254
J1939_MAX_UNICAST_ADDR = 253
J1939_NLA_BYTES_ACKED = 1
J1939_NLA_PAD = 0
J1939_NO_ADDR = 255
J1939_NO_NAME = 0
J1939_NO_PGN = 262144
J1939_PGN_ADDRESS_CLAIMED = 60928
J1939_PGN_ADDRESS_COMMANDED = 65240
J1939_PGN_MAX = 262143
J1939_PGN_PDU1_MAX = 261888
J1939_PGN_REQUEST = 59904
MSG_CMSG_CLOEXEC = 1073741824
MSG_CONFIRM = 2048
MSG_CTRUNC = 8
MSG_DONTROUTE = 4
MSG_DONTWAIT = 64
MSG_EOR = 128
MSG_ERRQUEUE = 8192
MSG_FASTOPEN = 536870912
MSG_MORE = 32768
MSG_NOSIGNAL = 16384
MSG_OOB = 1
MSG_PEEK = 2
MSG_TRUNC = 32
MSG_WAITALL = 256
NETLINK_CRYPTO = 21
NETLINK_DNRTMSG = 14
NETLINK_FIREWALL = 3
NETLINK_IP6_FW = 13
NETLINK_NFLOG = 5
NETLINK_ROUTE = 0
NETLINK_USERSOCK = 2
NETLINK_XFRM = 6
NI_DGRAM = 16
NI_IDN = 32
NI_MAXHOST = 1025
NI_MAXSERV = 32
NI_NAMEREQD = 8
NI_NOFQDN = 4
NI_NUMERICHOST = 1
NI_NUMERICSERV = 2
PACKET_BROADCAST = 1
PACKET_FASTROUTE = 6
PACKET_HOST = 0
PACKET_LOOPBACK = 5
PACKET_MULTICAST = 2
PACKET_OTHERHOST = 3
PACKET_OUTGOING = 4
PF_CAN = 29
PF_PACKET = 17
PF_RDS = 21
SCM_CREDENTIALS = 2
SCM_J1939_DEST_ADDR = 1
SCM_J1939_DEST_NAME = 2
SCM_J1939_ERRQUEUE = 4
SCM_J1939_PRIO = 3
SCM_RIGHTS = 1
SHUT_RD = 0
SHUT_RDWR = 2
SHUT_WR = 1
SOCK_CLOEXEC = 524288
SOCK_DGRAM = 2
SOCK_NONBLOCK = 2048
SOCK_RAW = 3
SOCK_RDM = 4
SOCK_SEQPACKET = 5
SOCK_STREAM = 1
SOL_ALG = 279
SOL_CAN_BASE = 100
SOL_CAN_ISOTP = 106
SOL_CAN_RAW = 101
SOL_IP = 0
SOL_RDS = 276
SOL_SOCKET = 1
SOL_TCP = 6
SOL_TIPC = 271
SOL_UDP = 17
SOMAXCONN = 4096
SO_ACCEPTCONN = 30
SO_BINDTODEVICE = 25
SO_BINDTOIFINDEX = 62
SO_BROADCAST = 6
SO_DEBUG = 1
SO_DOMAIN = 39
SO_DONTROUTE = 5
SO_ERROR = 4
SO_INCOMING_CPU = 49
SO_J1939_ERRQUEUE = 4
SO_J1939_FILTER = 1
SO_J1939_PROMISC = 2
SO_J1939_SEND_PRIO = 3
SO_KEEPALIVE = 9
SO_LINGER = 13
SO_MARK = 36
SO_OOBINLINE = 10
SO_ORIGINAL_DST = 80
SO_PASSCRED = 16
SO_PASSSEC = 34
SO_PEERCRED = 17
SO_PEERSEC = 31
SO_PRIORITY = 12
SO_PROTOCOL = 38
SO_RCVBUF = 8
SO_RCVLOWAT = 18
SO_RCVTIMEO = 20
SO_REUSEADDR = 2
SO_REUSEPORT = 15
SO_SNDBUF = 7
SO_SNDLOWAT = 19
SO_SNDTIMEO = 21
SO_TYPE = 3
SO_VM_SOCKETS_BUFFER_MAX_SIZE = 2
SO_VM_SOCKETS_BUFFER_MIN_SIZE = 1
SO_VM_SOCKETS_BUFFER_SIZE = 0
TCP_CC_INFO = 26
TCP_CONGESTION = 13
TCP_CORK = 3
TCP_DEFER_ACCEPT = 9
TCP_FASTOPEN = 23
TCP_FASTOPEN_CONNECT = 30
TCP_FASTOPEN_KEY = 33
TCP_FASTOPEN_NO_COOKIE = 34
TCP_INFO = 11
TCP_INQ = 36
TCP_KEEPCNT = 6
TCP_KEEPIDLE = 4
TCP_KEEPINTVL = 5
TCP_LINGER2 = 8
TCP_MAXSEG = 2
TCP_MD5SIG = 14
TCP_MD5SIG_EXT = 32
TCP_NODELAY = 1
TCP_NOTSENT_LOWAT = 25
TCP_QUEUE_SEQ = 21
TCP_QUICKACK = 12
TCP_REPAIR = 19
TCP_REPAIR_OPTIONS = 22
TCP_REPAIR_QUEUE = 20
TCP_REPAIR_WINDOW = 29
TCP_SAVED_SYN = 28
TCP_SAVE_SYN = 27
TCP_SYNCNT = 7
TCP_THIN_DUPACK = 17
TCP_THIN_LINEAR_TIMEOUTS = 16
TCP_TIMESTAMP = 24
TCP_TX_DELAY = 37
TCP_ULP = 31
TCP_USER_TIMEOUT = 18
TCP_WINDOW_CLAMP = 10
TCP_ZEROCOPY_RECEIVE = 35
TIPC_ADDR_ID = 3
TIPC_ADDR_NAME = 2
TIPC_ADDR_NAMESEQ = 1
TIPC_CFG_SRV = 0
TIPC_CLUSTER_SCOPE = 2
TIPC_CONN_TIMEOUT = 130
TIPC_CRITICAL_IMPORTANCE = 3
TIPC_DEST_DROPPABLE = 129
TIPC_HIGH_IMPORTANCE = 2
TIPC_IMPORTANCE = 127
TIPC_LOW_IMPORTANCE = 0
TIPC_MEDIUM_IMPORTANCE = 1
TIPC_NODE_SCOPE = 3
TIPC_PUBLISHED = 1
TIPC_SRC_DROPPABLE = 128
TIPC_SUBSCR_TIMEOUT = 3
TIPC_SUB_CANCEL = 4
TIPC_SUB_PORTS = 1
TIPC_SUB_SERVICE = 2
TIPC_TOP_SRV = 1
TIPC_WAIT_FOREVER = -1
TIPC_WITHDRAWN = 2
TIPC_ZONE_SCOPE = 1
UDPLITE_RECV_CSCOV = 11
UDPLITE_SEND_CSCOV = 10
VMADDR_CID_ANY = 4294967295
VMADDR_CID_HOST = 2
VMADDR_CID_LOCAL = 1
VMADDR_PORT_ANY = 4294967295
VM_SOCKETS_INVALID_VERSION = 4294967295

_ABSTRACT_NAMES = True
_CLOEXEC = SOCK_CLOEXEC
_CONTROL_ALIGNMENT = 8
_CONTROL_HEADER = 16    # struct cmsghdr
_DUPLICATE = 1030       # F_DUPFD_CLOEXEC
_EAFNOSUPPORT = 97
_EAGAIN = 11
_ECONNRESET = 104
_EINPROGRESS = 115
_EISCONN = 106
_ENOTSOCK = 88
_FIONBIO = 0x5421
_INTERNET_FAMILIES = (AF_INET, AF_RDS)
_MESSAGE_FLAGS = 48     # of struct msghdr
_NONBLOCK = SOCK_NONBLOCK
_PATH_ROOM = 108        # sun_path
_SO_PROTOCOL = SO_PROTOCOL
_TYPE_FLAGS = SOCK_CLOEXEC | SOCK_NONBLOCK
_UNIX = AF_UNIX
_WIDE_OPTIONS_FAMILY = AF_VSOCK

_EAI_SYSTEM_ERROR = EAI_SYSTEM
_GET_INTERFACE_NAME = 0x8910
_GET_INTERFACE_INDEX = 0x8933
_ENODEV = 19
_ENXIO = 6


def _last_error():
    return 0


# ------------------------------------------------------------------ addresses

def _sockaddr_head(size, family):
    return bytes((family, 0))


def _sockaddr_family(data):
    return data[0] | data[1] << 8


def _pton(family, name):
    """The packed address of a numeric one, or None."""
    return _inet.read_ipv4(name) if family == AF_INET else _inet.read_ipv6(name)


def _ntop(family, packed):
    return _inet.write_ipv4(packed) if family == AF_INET else _inet.write_ipv6(packed)


def _aton(name):
    return _inet.read_loose(name)


def _check_other_family(family, protocol):
    if family not in (AF_NETLINK, AF_QIPCRTR, AF_VSOCK, AF_RDS, AF_PACKET, AF_TIPC, AF_CAN, AF_ALG):
        raise OSError("getsockaddrlen: bad family")


def _word(value, size=4):
    """An integer of a C structure; the high bits do not count."""
    return (_k.index(value) & (1 << 8 * size) - 1).to_bytes(size, "little")


def _number(data, place, size=4):
    return int.from_bytes(data[place:place + size], "little")


def _parts(address, label, caller, least, most, text):
    if not isinstance(address, tuple):
        raise TypeError(caller + label + " address must be tuple, not " + type(address).__name__)
    if not least <= len(address) <= most:
        raise TypeError(text)
    return address


def _interface(descriptor, name, operation):
    """The struct ifreq for an interface name, or a negative errno."""
    request = _k.Buffers((bytearray(name[:15] + bytes(40 - len(name[:15]))),), True)
    try:
        result = _k.call(16, descriptor, operation, request.data(), 0, 0, 0)
        return result if result < 0 else _k.new_bytes(request.data(), 40)
    finally:
        request.release()


def _index_of(descriptor, name):
    record = _interface(descriptor, name, _GET_INTERFACE_INDEX)
    if isinstance(record, int):
        _k.fail(record)
    return _number(record, 16)


def _name_of(descriptor, index):
    if not index:
        return ""
    request = _k.Buffers((bytearray(bytes(16) + _word(index) + bytes(20)),), True)
    try:
        if _k.call(16, descriptor, _GET_INTERFACE_NAME, request.data(), 0, 0, 0) < 0:
            return ""
        return _k.new_bytes(request.data(), 16).partition(b"\0")[0].decode("utf-8", "surrogateescape")
    finally:
        request.release()


def _packet_address(descriptor, address, caller):
    text = "AF_PACKET address must be a tuple of two to five elements"
    parts = _parts(address, "(): AF_PACKET", caller, 2, 5, text)
    if not isinstance(parts[0], str):
        raise TypeError(text)
    numbers = []
    for value in parts[1:4]:
        number = _k.index(value)
        if not -2147483648 <= number <= 2147483647:
            raise OverflowError(caller + "(): address argument out of range")
        numbers.append(number)
    hardware = bytes(memoryview(parts[4])) if len(parts) > 4 else b""
    index = _index_of(descriptor, parts[0].encode("utf-8"))
    if len(hardware) > 8:
        raise ValueError("Hardware address must be 8 bytes or less")
    if not 0 <= numbers[0] <= 0xFFFF:
        raise OverflowError(caller + "(): proto must be 0-65535.")
    kind = numbers[1] if len(numbers) > 1 else PACKET_HOST
    hatype = numbers[2] if len(numbers) > 2 else 0
    return (_word(AF_PACKET, 2) + numbers[0].to_bytes(2, "big") + _word(index) + _word(hatype, 2)
            + _word(kind, 1) + _word(len(hardware), 1) + hardware + bytes(8 - len(hardware)))


def _tipc_address(address, caller):
    parts = _parts(address, "(): AF_TIPC", caller, 4, 5,
                   "AF_TIPC address must be a tuple (addr_type, v1, v2, v3[, scope])")
    kind = _k.index(parts[0]) & 0xFFFFFFFF
    scope = parts[4] if len(parts) > 4 else TIPC_CLUSTER_SCOPE
    if kind == TIPC_ADDR_NAMESEQ:
        data = _word(parts[1]) + _word(parts[2]) + _word(parts[3])
    elif kind == TIPC_ADDR_NAME:
        data = _word(parts[1]) + _word(parts[2]) + bytes(4)
    elif kind == TIPC_ADDR_ID:
        data = _word(parts[2]) + _word(parts[1]) + bytes(4)
    else:
        raise TypeError("Invalid address type")
    return _word(AF_TIPC, 2) + _word(kind, 1) + _word(scope, 1) + data


def _can_address(descriptor, protocol, address, caller):
    if protocol not in (CAN_RAW, CAN_BCM, CAN_ISOTP, CAN_J1939):
        raise OSError(caller + "(): unsupported CAN protocol")
    if protocol in (CAN_RAW, CAN_BCM):
        parts = _parts(address, "(): AF_CAN", caller, 1, 1, "AF_CAN address must be a tuple (interface, )")
        data = bytes(16)
    else:
        size = 3 if protocol == CAN_ISOTP else 4
        if not isinstance(address, tuple) or len(address) != size:
            raise TypeError("AF_CAN address must be a tuple of " + str(size) + " elements")
        parts = address
        if protocol == CAN_ISOTP:
            data = _word(parts[1]) + _word(parts[2]) + bytes(8)
        else:
            data = _word(parts[1], 8) + _word(parts[2]) + _word(parts[3], 1) + bytes(3)
    name = _k.converted(parts[0])
    if len(name) >= 16:
        raise OSError("AF_CAN interface name too long")
    index = _index_of(descriptor, name) if name else 0
    return _word(AF_CAN, 2) + bytes(2) + _word(index) + data


def _cipher_address(address, caller):
    text = "AF_ALG address must be a tuple (type, name[, feat[, mask]])"
    parts = _parts(address, "(): AF_ALG", caller, 2, 4, text)
    if not isinstance(parts[0], str) or not isinstance(parts[1], str):
        raise TypeError(text)
    kind = parts[0].encode("utf-8")
    name = parts[1].encode("utf-8")
    if len(kind) >= 14:
        raise ValueError("AF_ALG type too long.")
    if len(name) >= 64:
        raise ValueError("AF_ALG name too long.")
    features = _k.index(parts[2]) & 0xFFFF if len(parts) > 2 else 0
    mask = _k.index(parts[3]) & 0xFFFF if len(parts) > 3 else 0
    return (_word(AF_ALG, 2) + kind + bytes(14 - len(kind)) + _word(features) + _word(mask)
            + name + bytes(64 - len(name)))


def _other_sockaddr(descriptor, family, protocol, address, caller):
    """The bytes of the sockaddr of an address; None for an unknown family."""
    if family == AF_NETLINK:
        parts = _parts(address, "(): AF_NETLINK", caller, 2, 2,
                       "AF_NETLINK address must be a pair (pid, groups)")
        return _word(family, 4) + _word(parts[0]) + _word(parts[1])
    if family == AF_QIPCRTR or family == AF_VSOCK:
        name = ": AF_QIPCRTR" if family == AF_QIPCRTR else ": AF_VSOCK"
        parts = _parts(address, name, "getsockaddrarg", 2, 2, "getsockaddrarg() takes exactly 2 arguments")
        if family == AF_QIPCRTR:
            return _word(family, 4) + _word(parts[0]) + _word(parts[1])
        return _word(family, 4) + _word(parts[1]) + _word(parts[0]) + bytes(4)
    if family == AF_PACKET:
        return _packet_address(descriptor, address, caller)
    if family == AF_TIPC:
        return _tipc_address(address, caller)
    if family == AF_CAN:
        return _can_address(descriptor, protocol, address, caller)
    if family == AF_ALG:
        return _cipher_address(address, caller)
    return None


def _other_address(descriptor, family, data, protocol):
    """The address object of a family that is not an Internet one."""
    if family == AF_NETLINK or family == AF_QIPCRTR:
        return _number(data, 4), _number(data, 8)
    if family == AF_VSOCK:
        return _number(data, 8), _number(data, 4)
    if family == AF_PACKET:
        return (_name_of(descriptor, _number(data, 4)), data[2] << 8 | data[3], data[10], _number(data, 8, 2),
                data[12:12 + data[11]])
    if family == AF_TIPC:
        kind = data[2]
        scope = data[3]
        if kind == TIPC_ADDR_NAMESEQ:
            return kind, _number(data, 4), _number(data, 8), _number(data, 12), scope
        if kind == TIPC_ADDR_NAME:
            return kind, _number(data, 4), _number(data, 8), _number(data, 8), scope
        if kind == TIPC_ADDR_ID:
            return kind, _number(data, 8), _number(data, 4), 0, scope
        raise ValueError("Invalid address type")
    if family == AF_CAN:
        name = _name_of(descriptor, _number(data, 4))
        if protocol == CAN_ISOTP:
            return name, _number(data, 8), _number(data, 12)
        if protocol == CAN_J1939:
            return name, _number(data, 8, 8), _number(data, 16), data[20]
        return (name,)
    if family == AF_ALG:
        return (data[2:16].partition(b"\0")[0].decode("utf-8"), data[24:88].partition(b"\0")[0].decode("utf-8"),
                _number(data, 16, 2), _number(data, 20, 2))
    return family, (data[2:] + bytes(14))[:14]


def _cipher_messages(op, iv, assoclen):
    """The control messages of sendmsg_afalg()."""
    messages = [(SOL_ALG, ALG_SET_OP, _word(op))]
    if iv is not None:
        iv = bytes(memoryview(iv))
        messages.append((SOL_ALG, ALG_SET_IV, _word(len(iv)) + iv))
    if assoclen is not None:
        messages.append((SOL_ALG, ALG_SET_AEAD_ASSOCLEN, _word(assoclen)))
    return messages


# ----------------------------------------------------------------- interfaces

def _host_name():
    record = _stack_alloc(65 * 6)  # struct utsname
    _k.check(_k.call(63, record, 0, 0, 0, 0, 0))
    return _k.new_bytes(record + 65, _strlen(record + 65)).decode("utf-8", "surrogateescape")


def _any_socket():
    return _k.check(_k.call(41, AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC, 0, 0, 0, 0))


def _interface_index(name):
    """The number of an interface, or a negative errno."""
    if len(name) > 15:
        return -_ENODEV
    descriptor = _any_socket()
    try:
        record = _interface(descriptor, name, _GET_INTERFACE_INDEX)
        return record if isinstance(record, int) else _number(record, 16)
    finally:
        _k.call(3, descriptor, 0, 0, 0, 0, 0)


def _interface_name(index):
    descriptor = _any_socket()
    try:
        return _name_of(descriptor, index) or -_ENXIO
    finally:
        _k.call(3, descriptor, 0, 0, 0, 0, 0)


def _interfaces():
    """Ask the kernel for its links (NETLINK_ROUTE)."""
    import _socket
    found = []
    sock = _socket.socket(AF_NETLINK, SOCK_RAW, NETLINK_ROUTE)
    try:
        sock.bind((0, 0))
        # RTM_GETLINK with NLM_F_REQUEST and NLM_F_DUMP, number 1.
        sock.sendto(_word(32) + _word(18, 2) + _word(0x301, 2) + _word(1) + bytes(20), (0, 0))
        while True:
            data = sock.recv(65536)
            while len(data) >= 16:
                size = _number(data, 0)
                kind = _number(data, 4, 2)
                if kind == 3 or size < 16:  # NLMSG_DONE
                    return found
                if kind == 2:  # NLMSG_ERROR
                    _k.check(_number(data, 16) - (1 << 32))
                    return found
                if kind == 16:  # RTM_NEWLINK
                    place = 32
                    while place + 4 <= size:
                        length = _number(data, place, 2)
                        if _number(data, place + 2, 2) == 3:  # IFLA_IFNAME
                            name = data[place + 4:place + length].partition(b"\0")[0]
                            found.append((_number(data, 20), name.decode("utf-8", "surrogateescape")))
                        if length < 4:
                            break
                        place += length + 3 & -4
                data = data[size + 3 & -4:]
    finally:
        sock.close()


# ------------------------------------------------------------ the name service

def _service_name(service, flags):
    return service


def _gai_message(number):
    return _names.MESSAGES.get(number, "Unknown error")


def _host_message(number):
    return _names.HOST_MESSAGES.get(number, "Unknown resolver error")


def _getaddrinfo(host, port, family, kind, protocol, flags):
    """(family, type, protocol, canonical name, sockaddr) of each result, or
    the number of the error."""
    found = _names.look_up(host, port, family, kind, protocol, flags)
    if isinstance(found, int):
        return found
    results = []
    for address_family, socket_type, number, name, packed, place, scope in found:
        data = _word(address_family, 2) + place.to_bytes(2, "big")
        if address_family == AF_INET:
            data += packed + bytes(8)
        else:
            data += bytes(4) + packed + _word(scope)
        results.append((address_family, socket_type, number, name, data))
    return results


def _getnameinfo(data, flags):
    """The host and the service of a sockaddr, or the number of the error."""
    port = data[2] << 8 | data[3]
    if _sockaddr_family(data) == AF_INET:
        return _names.name_of(AF_INET, data[4:8], port, 0, flags)
    return _names.name_of(AF_INET6, data[8:24], port, _number(data, 24), flags)


def _host_by_name(name):
    return _names.host_by_name(name)


def _host_by_address(family, packed):
    return _names.host_by_address(family, packed)


def _service_port(name, protocol):
    return _names.service_port(name, protocol)


def _port_service(port, protocol):
    return _names.port_service(port, protocol)


def _protocol_number(name):
    return _names.protocol_number(name)
