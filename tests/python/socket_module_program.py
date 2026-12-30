"""The functions of socket: conversions, the name service, their errors."""
import socket


def show(call, *arguments, **options):
    try:
        result = call(*arguments, **options)
    except Exception as error:
        result = type(error).__name__, error.args
    print(call.__name__, arguments, options, "->", result)


def refused(call, *arguments):
    """The type of the error for a wrong number of arguments."""
    try:
        print(call(*arguments))
    except TypeError:
        print(call.__name__, "TypeError")


for call in (socket.htons, socket.ntohs, socket.htonl, socket.ntohl):
    for value in (1, 65535, 65536, -1, 2 ** 32, 2 ** 32 - 1, 2 ** 70, 1.5, "a", None, True):
        show(call, value)
    refused(call)
for value in ("127.0.0.1", "1.2", "1", "0x7f.1", "1.2.3.4 ", "1.2.3.4 x", "256.1.1.1", "", "010.1", b"1.2.3.4", 1,
              "010.0.0.1", "0x.1", "1.0x", "4294967297", "1.4294967297", "18446744073709551617.2.3.4",
              "a\0b", "::1", "\u00e9"):
    show(socket.inet_aton, value)
for value in (b"\1\2\3\4", b"123", bytearray(b"1234"), "abcd"):
    show(socket.inet_ntoa, value)
print(socket.inet_ntoa(memoryview(b"01234")[1:]))
for family in (socket.AF_INET, socket.AF_INET6, 99, "x"):
    for value in ("127.0.0.1", "::1", "::ffff:1.2.3.4", "1", "::1::", "a\0", b"::1", "1:2:3:4:5:6:7:8", "::1.2.3.256",
                  "010.0.0.1", "0.1..2", "::ffff:001.2.3.4", "00000::1", "11111::"):
        show(socket.inet_pton, family, value)
    for value in (b"1234", b"0123456789abcdef", b"", bytes(16), bytes(15) + b"\1", bytes(10) + b"\xff\xff\1\2\3\4",
                  bytes(12) + b"\1\2\3\4", "a"):
        show(socket.inet_ntop, family, value)

for arguments in (("http",), ("http", "tcp"), ("nope",), (b"http",), ("a\0b",), (1,), ("http", 1)):
    show(socket.getservbyname, *arguments)
for arguments in ((80,), (80, "tcp"), (80, "xxx"), (99999,), (-1,), (2 ** 40,), ("80",), (1.5,)):
    show(socket.getservbyport, *arguments)
for name in ("tcp", "icmp", "nope", "TCP", b"tcp"):
    show(socket.getprotobyname, name)
refused(socket.getservbyname)
refused(socket.getservbyname, "a", "b", "c")

interfaces = socket.if_nameindex()
print(all(socket.if_nametoindex(name) == index and socket.if_indextoname(index) == name for index, name in interfaces),
      len(interfaces) > 0)
for value in (0, 99999, -1, 2 ** 40, "a"):
    show(socket.if_indextoname, value)
for value in ("nope0", 1, "a\0b", ""):
    show(socket.if_nametoindex, value)

for name in ("127.0.0.1", "localhost", "", b"localhost", 1, "a\0", "<broadcast>", "a" * 70, "a..b", "."):
    show(socket.gethostbyname, name)
for name in ("127.0.0.1", 1):
    show(socket.gethostbyname_ex, name)
show(socket.gethostbyaddr, 1)
print(socket.gethostname() == socket.gethostname() != "")
refused(socket.gethostname, 1)
refused(socket.getdefaulttimeout, 1)
for value in (1, 1.5, None, "a", -1, -1.0, float("nan"), float("inf"), 1e300, 2 ** 70, 1e-10, -1e-12, True):
    show(socket.setdefaulttimeout, value)
    print(socket.getdefaulttimeout())
socket.setdefaulttimeout(None)

for arguments, options in (
        (("127.0.0.1", 80), {"type": socket.SOCK_STREAM}), (("127.0.0.1", "http"), {"type": socket.SOCK_STREAM}),
        ((None, 0), {"type": socket.SOCK_STREAM, "flags": socket.AI_PASSIVE, "family": socket.AF_INET}),
        (("::1", 80, 0, socket.SOCK_DGRAM), {}), ((b"127.0.0.1", b"80"), {"proto": socket.IPPROTO_UDP}),
        (("", 1, socket.AF_INET, socket.SOCK_STREAM), {}), ((1, 2), {}), (("a\0", 1), {}), (("a", "\0"), {}),
        (("127.0.0.1", 1.5), {}), (("127.0.0.1", None, 0, 1, 0, socket.AI_CANONNAME), {}), (("a" * 64, 1), {}),
        (("127.0.0.1", True, 0, 1), {}), (("127.0.0.1", 2 ** 40, 0, 1), {}), (("127.0.0.1", 1, "a"), {})):
    show(socket.getaddrinfo, *arguments, **options)


def refused_by_name_service(*arguments, **options):
    try:
        print(socket.getaddrinfo(*arguments, **options))
    except socket.gaierror as error:
        print(arguments, error.errno in (socket.EAI_NONAME, socket.EAI_SERVICE, socket.EAI_FAMILY, socket.EAI_SOCKTYPE,
                                         getattr(socket, "EAI_ADDRFAMILY", 0), getattr(socket, "EAI_BADHINTS", 0)),
              isinstance(error, OSError), len(error.args), error.strerror == error.args[1])


refused_by_name_service(None, None)
refused_by_name_service("127.0.0.1", "nosuch", 0, socket.SOCK_STREAM)
refused_by_name_service("127.0.0.1", 80, type=77)
refused_by_name_service("localhost", 80, 0, socket.SOCK_STREAM, 0, socket.AI_NUMERICHOST)
refused_by_name_service("::1", 80, socket.AF_INET, socket.SOCK_DGRAM)

numeric = socket.NI_NUMERICHOST | socket.NI_NUMERICSERV
for arguments in ((("127.0.0.1", 80), numeric), (("::1", 80, 0, 0), numeric), (("::1", 80), numeric),
                  (["127.0.0.1", 80], 0), (("127.0.0.1", 80, 0), 0), (("127.0.0.1",), 0), ((1, 2), 0),
                  (("::1", 80, 2 ** 21, 0), 0), (("127.0.0.1", "80"), 0)):
    show(socket.getnameinfo, *arguments)
show(socket.getnameinfo, ("127.0.0.1", 53), socket.NI_NUMERICHOST | socket.NI_DGRAM)
refused(socket.getnameinfo, ("127.0.0.1", 80))
print(socket.gaierror.__mro__, socket.herror.__module__, socket.timeout, socket.error, socket.has_ipv6)
