"""The sockets of the event loop, on the runtime's system calls.

socket.py has no socket class yet, so the loop's transports use this one. It
has the methods of socket.socket that they need, nonblocking, with the errors
that CPython's socket raises.
"""

import os
import sys

from pcc.extern import c_int64, c_obj, c_ptr, c_rawptr, extern
from pcc.unsafe import (
    close, fd_control, free, load_i32, malloc, ptr_add, socket_accept,
    socket_bind, socket_connect, socket_getsockopt, socket_listen,
    socket_open, socket_peername, socket_recvfrom, socket_sendto,
    socket_setsockopt, socket_shutdown, socket_sockname, stack_alloc,
    store_i32,
)

_recv = extern("py_asyncio_fd_recv", (c_ptr, c_int64), c_obj)
_send = extern("py_asyncio_fd_send_some", (c_ptr, c_ptr, c_int64), c_int64)
_raise_errno = extern("py_os_raise_errno", (c_int64,), c_int64)
_bytes_new = extern("py_bytes_new", (c_rawptr, c_int64), c_obj)
_bytes_data = extern("py_bytes_data_ptr", (c_ptr,), c_rawptr)

_DARWIN = sys.platform == 'darwin'

AF_UNSPEC = 0
AF_UNIX = 1
AF_INET = 2
if _DARWIN:
    AF_INET6 = 30
elif sys.platform == 'win32':
    AF_INET6 = 23
else:
    AF_INET6 = 10
SOCK_STREAM = 1
SOCK_DGRAM = 2
IPPROTO_TCP = 6
IPPROTO_UDP = 17
IPPROTO_IPV6 = 41
TCP_NODELAY = 1
SHUT_RD = 0
SHUT_WR = 1
SHUT_RDWR = 2
AI_PASSIVE = 1
if sys.platform == 'linux':
    SOL_SOCKET = 1
    SO_REUSEADDR = 2
    SO_ERROR = 4
    SO_BROADCAST = 6
    SO_KEEPALIVE = 9
    SO_REUSEPORT = 15
    IPV6_V6ONLY = 26
else:
    SOL_SOCKET = 0xffff
    SO_REUSEADDR = 4
    SO_ERROR = 0x1007
    SO_BROADCAST = 0x20
    SO_KEEPALIVE = 8
    SO_REUSEPORT = 0x200
    IPV6_V6ONLY = 27
# Darwin's option that turns the signal of a write to a closed peer off; the
# runtime passes the flag for it on Linux.
_SO_NOSIGPIPE = 0x1022

_ADDRESS_SIZE = 128


class gaierror(OSError):
    pass


gaierror.__module__ = 'socket'


def _ipv4_bytes(text):
    parts = text.split('.')
    if len(parts) != 4:
        return None
    packed = []
    for part in parts:
        if not (part.isascii() and part.isdigit()) or len(part) > 3 or int(part) > 255:
            return None
        packed.append(int(part))
    return bytes(packed)


def _ipv6_groups(text):
    # The 16-bit groups of one side of '::', or None.
    if not text:
        return []
    groups = []
    parts = text.split(':')
    for index, part in enumerate(parts):
        if '.' in part and index == len(parts) - 1:
            packed = _ipv4_bytes(part)
            if packed is None:
                return None
            groups.append(packed[0] << 8 | packed[1])
            groups.append(packed[2] << 8 | packed[3])
            continue
        if not 1 <= len(part) <= 4:
            return None
        value = 0
        for char in part.lower():
            digit = '0123456789abcdef'.find(char)
            if digit < 0:
                return None
            value = value << 4 | digit
        groups.append(value)
    return groups


def _ipv6_bytes(text):
    head, gap, tail = text.partition('::')
    first = _ipv6_groups(head)
    last = _ipv6_groups(tail)
    if first is None or last is None:
        return None
    missing = 8 - len(first) - len(last)
    if (missing < 1) if gap else (missing != 0):
        return None
    packed = []
    for group in first + [0] * missing + last:
        packed.append(group >> 8)
        packed.append(group & 255)
    return bytes(packed)


def _ipv6_text(packed):
    groups = [packed[index] << 8 | packed[index + 1] for index in range(0, 16, 2)]
    if groups[:5] == [0] * 5 and (
            groups[5] == 0xffff or groups[5] == 0 and groups[6] != 0):
        tail = '.'.join([str(byte) for byte in packed[12:16]])
        return ('::ffff:' if groups[5] else '::') + tail
    # The longest run of zero groups becomes '::'.
    best = 0
    best_start = -1
    start = -1
    for index in range(8):
        if groups[index] != 0:
            start = -1
            continue
        if start < 0:
            start = index
        if index - start + 1 > best:
            best = index - start + 1
            best_start = start
    text = ['%x' % group for group in groups]
    if best < 2:
        return ':'.join(text)
    return ':'.join(text[:best_start]) + '::' + ':'.join(text[best_start + best:])


def numeric_address(host):
    """(family, packed address) of a numeric host, or (0, None)."""
    if isinstance(host, bytes):
        host = host.decode('ascii')
    if '\0' in host:
        # inet_pton's check: the name would end there.
        raise ValueError('embedded null character')
    packed = _ipv4_bytes(host)
    if packed is not None:
        return AF_INET, packed
    if ':' in host:
        packed = _ipv6_bytes(host.partition('%')[0])
        if packed is not None:
            return AF_INET6, packed
    return 0, None


def _host_addresses(host):
    # Addresses of host in the system's host table, IPv6 first.
    found = []
    name = host.lower()
    if sys.platform == 'win32':
        lines = []
    else:
        try:
            with open('/etc/hosts') as file:
                lines = file.read().split('\n')
        except OSError:
            lines = []
    for line in lines:
        words = line.partition('#')[0].split()
        if name in [word.lower() for word in words[1:]]:
            family, packed = numeric_address(words[0])
            if family and (family, packed) not in found:
                found.append((family, packed))
    if not found and name == 'localhost':
        found = [(AF_INET6, _ipv6_bytes('::1')), (AF_INET, bytes([127, 0, 0, 1]))]
    return ([entry for entry in found if entry[0] == AF_INET6]
            + [entry for entry in found if entry[0] == AF_INET])


def getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    """Numeric addresses, and names of the system's host table.

    There is no DNS client here; other names raise gaierror.
    """
    if isinstance(host, bytes):
        host = host.decode('ascii')
    if host is not None and '\0' in host:
        raise ValueError('getaddrinfo() host must not contain null characters')
    if isinstance(port, str) and '\0' in port or isinstance(port, bytes) and b'\0' in port:
        raise ValueError('getaddrinfo() port must not contain null characters')
    if port is None or port == '' or port == b'':
        port = 0
    elif isinstance(port, (str, bytes)):
        try:
            port = int(port)
        except ValueError:
            raise gaierror(8, 'nodename nor servname provided, or not known') from None
    if not 0 <= port <= 65535:
        raise OverflowError('getsockaddrarg: port must be 0-65535.')
    if host is None:
        if flags & AI_PASSIVE:
            entries = [(AF_INET6, bytes(16)), (AF_INET, bytes(4))]
        else:
            entries = [(AF_INET6, _ipv6_bytes('::1')), (AF_INET, bytes([127, 0, 0, 1]))]
    else:
        numeric, packed = numeric_address(host)
        entries = [(numeric, packed)] if numeric else _host_addresses(host)
    result = []
    for entry_family, packed in entries:
        if family and family != entry_family:
            continue
        if entry_family == AF_INET:
            address = ('.'.join([str(byte) for byte in packed]), port)
        else:
            address = (_ipv6_text(packed), port, 0, 0)
        for kind, protocol in ((SOCK_DGRAM, IPPROTO_UDP), (SOCK_STREAM, IPPROTO_TCP)):
            if type in (0, kind) and proto in (0, protocol):
                result.append((entry_family, kind, protocol, '', address))
    if not result:
        raise gaierror(8, 'nodename nor servname provided, or not known')
    return result


def _encode(family, address):
    # The sockaddr of address.
    if family == AF_UNIX:
        path = os.fsencode(address)
        room = 104 if _DARWIN else 108
        if len(path) >= room and not path.startswith(b'\0') or len(path) > room:
            raise OSError('AF_UNIX path too long')
        if _DARWIN:
            return bytes([len(path) + 2, AF_UNIX]) + path + b'\0'
        if path.startswith(b'\0'):
            return bytes([AF_UNIX, 0]) + path
        return bytes([AF_UNIX, 0]) + path + b'\0'
    host = address[0]
    port = address[1]
    if not 0 <= port <= 65535:
        raise OverflowError('bind(): port must be 0-65535.')
    if (b'\0' if isinstance(host, bytes) else '\0') in host:
        raise TypeError('host name must not contain null character')
    if host == '':
        host = '0.0.0.0' if family == AF_INET else '::'
    found, packed = numeric_address(host)
    if found != family:
        for found, packed in _host_addresses(host):
            if found == family:
                break
        else:
            raise gaierror(8, 'nodename nor servname provided, or not known')
    size = 16 if family == AF_INET else 28
    if _DARWIN:
        head = bytes([size, family, port >> 8, port & 255])
    else:
        head = bytes([family, 0, port >> 8, port & 255])
    if family == AF_INET:
        return head + packed + bytes(8)
    flow = address[2] if len(address) > 2 else 0
    scope = address[3] if len(address) > 3 else 0
    return head + flow.to_bytes(4, 'big') + packed + scope.to_bytes(4, 'little')


def _decode(data):
    # The address in a sockaddr.
    if len(data) < 2:
        return ''
    family = data[1] if _DARWIN else data[0]
    if family == AF_UNIX:
        path = data[2:]
        if path.startswith(b'\0') and not _DARWIN:
            return path
        return os.fsdecode(path.partition(b'\0')[0])
    port = data[2] << 8 | data[3]
    if family == AF_INET:
        return ('.'.join([str(byte) for byte in data[4:8]]), port)
    return (_ipv6_text(data[8:24]), port, int.from_bytes(data[4:8], 'big'),
            int.from_bytes(data[24:28], 'little'))


def _check(status):
    if status < 0:
        _raise_errno(-status)
    return status


class Socket:
    """A nonblocking socket that owns its file descriptor."""

    def __init__(self, family=AF_INET, type=SOCK_STREAM, proto=0, fileno=None,
                 accepted=False):
        self.family = family
        self.type = type
        self.proto = proto
        self._fd = -1
        if fileno is None:
            fileno = _check(socket_open(family, type, proto))
        self._fd = fileno
        try:
            _set_nonblocking(fileno)
            if _DARWIN and not accepted:
                self.setsockopt(SOL_SOCKET, _SO_NOSIGPIPE, 1)
        except BaseException:
            self.close()
            raise

    def __repr__(self):
        text = (f'<socket.socket fd={self._fd}, family={self.family}, '
                f'type={self.type}, proto={self.proto}')
        if self._fd >= 0:
            try:
                text += f', laddr={self.getsockname()}'
                text += f', raddr={self.getpeername()}'
            except OSError:
                pass
        return text + '>'

    def __del__(self):
        self.close()

    def fileno(self):
        return self._fd

    def gettimeout(self):
        return 0.0

    def setblocking(self, flag):
        if flag:
            raise ValueError('sockets of the event loop never block')

    def detach(self):
        fd = self._fd
        self._fd = -1
        return fd

    def close(self):
        fd = self._fd
        if fd >= 0:
            self._fd = -1
            close(fd)

    def bind(self, address):
        data = _encode(self.family, address)
        _check(socket_bind(self._fd, _bytes_data(data), len(data)))

    def listen(self, backlog=128):
        _check(socket_listen(self._fd, backlog))

    def connect(self, address):
        data = _encode(self.family, address)
        _check(socket_connect(self._fd, _bytes_data(data), len(data)))

    def accept(self):
        fd = _check(socket_accept(self._fd))
        # It has this socket's options; when the peer has already reset the
        # connection, macOS refuses to set them again.
        connection = Socket(self.family, self.type, self.proto, fd, accepted=True)
        try:
            address = connection.getpeername()
        except OSError:
            # The peer has already gone.
            address = None
        return connection, address

    def recv(self, size):
        return _recv(self._fd, size)

    def recv_into(self, buffer):
        view = memoryview(buffer)
        data = _recv(self._fd, len(view))
        view[:len(data)] = data
        return len(data)

    def send(self, data):
        return _send(self._fd, data, 0)

    def sendto(self, data, address):
        if self.family != AF_UNIX and not isinstance(address, tuple):
            name = 'AF_INET' if self.family == AF_INET else 'AF_INET6'
            raise TypeError(f'sendto(): {name} address must be tuple, '
                            f'not {type(address).__name__}')
        target = _encode(self.family, address)
        if isinstance(data, memoryview):
            data = bytes(data)
        return _check(socket_sendto(self._fd, _bytes_data(data), len(data), 0,
                                    _bytes_data(target), len(target)))

    def recvfrom(self, size):
        """One datagram and its sender's address, None for a sender without."""
        buffer = malloc(size)
        address = stack_alloc(_ADDRESS_SIZE + 8)
        # The address, then the 32-bit length of it.
        store_i32(address, _ADDRESS_SIZE, _ADDRESS_SIZE)
        try:
            count = _check(socket_recvfrom(
                self._fd, buffer, size, 0, address, ptr_add(address, _ADDRESS_SIZE)))
            length = load_i32(address, _ADDRESS_SIZE)
            sender = _decode(_bytes_new(address, length)) if length else None
            return _bytes_new(buffer, count), sender
        finally:
            free(buffer)

    def shutdown(self, how):
        _check(socket_shutdown(self._fd, how))

    def getsockname(self):
        return self._address(False)

    def getpeername(self):
        return self._address(True)

    def _address(self, peer):
        storage = stack_alloc(_ADDRESS_SIZE)
        if peer:
            size = socket_peername(self._fd, storage, _ADDRESS_SIZE)
        else:
            size = socket_sockname(self._fd, storage, _ADDRESS_SIZE)
        _check(size)
        if size > _ADDRESS_SIZE:
            size = _ADDRESS_SIZE
        return _decode(_bytes_new(storage, size))

    def getsockopt(self, level, option, buflen=0):
        if buflen:
            raise NotImplementedError('getsockopt() of the event loop reads integers')
        value = stack_alloc(4)
        store_i32(value, 0, 0)
        _check(socket_getsockopt(self._fd, level, option, value, 4))
        return load_i32(value, 0)

    def setsockopt(self, level, option, value):
        if isinstance(value, int):
            storage = stack_alloc(4)
            store_i32(storage, 0, value)
            _check(socket_setsockopt(self._fd, level, option, storage, 4))
        else:
            data = bytes(value)
            _check(socket_setsockopt(self._fd, level, option, _bytes_data(data), len(data)))


def _set_nonblocking(fd):
    flags = _check(fd_control(fd, 3, 0))
    _check(fd_control(fd, 4, flags | (4 if _DARWIN else 2048)))
    # Not inherited by the processes that the loop starts.
    _check(fd_control(fd, 2, 1))
