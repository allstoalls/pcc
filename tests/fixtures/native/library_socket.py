import errno, os, socket, tempfile, threading


def attempt(call, *arguments, **options):
    try:
        return call(*arguments, **options)
    except Exception as error:
        return type(error).__name__, str(error)


server = socket.create_server(("127.0.0.1", 0), backlog=5)
print(server.family, server.type, server.proto, server.gettimeout(), server.getsockname()[0])
port = server.getsockname()[1]
print(repr(server).startswith("<socket.socket fd="), "family=2, type=1, proto=0, laddr=('127.0.0.1', " in repr(server))


def serve():
    for _ in range(3):
        connection, address = server.accept()
        with connection, connection.makefile("rwb") as stream:
            for line in stream:
                stream.write(line.upper())
                stream.flush()


thread = threading.Thread(target=serve, daemon=True)
thread.start()
with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
    print(client.gettimeout(), client.getpeername() == ("127.0.0.1", port), client.getblocking())
    client.sendall(b"first\nsecond\n")
    buffer = bytearray(20)
    print(client.recv(3), client.recv_into(buffer, 3), bytes(buffer[:4]))
    client.shutdown(socket.SHUT_WR)
    rest = b""
    while data := client.recv(100):
        rest += data
    print(rest)
print(client, client.fileno())
with socket.create_connection(("localhost", port)) as client:
    with client.makefile("rw", encoding="utf-8", newline="\n") as text:
        text.write("grüße\n")
        text.flush()
        print(text.readline().encode("ascii", "replace"), attempt(text.fileno), text.buffer.closed)
        print(type(text).__name__, type(text.buffer).__name__)
client = socket.socket()
print(client.connect_ex(("127.0.0.1", port)))
client.close()
thread.join()
server.close()
print(attempt(server.accept), attempt(client.recv, 1))

left, right = socket.socketpair()
print(left.family, left.type)
right.settimeout(0.02)
print(attempt(right.recv, 1), right.timeout)
right.setblocking(False)
print(attempt(right.recv, 1)[0], right.gettimeout(), right.getblocking())
right.setblocking(True)
file, name = tempfile.mkstemp()
os.unlink(name)
os.write(file, b"passed by descriptor")
socket.send_fds(left, [b"one ", b"message"], [file])
os.close(file)
data, descriptors, flags, address = socket.recv_fds(right, 100, 2)
print(data, len(descriptors), flags, address, os.pread(descriptors[0], 100, 0))
print(os.get_inheritable(left.fileno()), left.get_inheritable())
left.set_inheritable(True)
print(left.get_inheritable())
os.close(descriptors[0])
print(left.sendmsg([b"ab", bytearray(b"cd"), memoryview(b"ef")]))
parts = [bytearray(2), bytearray(10)]
print(right.recvmsg_into(parts), parts)
copy = left.dup()
number = left.detach()
print(left.fileno(), copy.send(b"copy"), right.recv(10))
again = socket.socket(fileno=number)
print(again.family, again.type, again.fileno() == number)
again.close(); copy.close()
print(right.recv(10))
right.close()

datagram = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
datagram.bind(("", 0))
other = socket.socket(type=socket.SOCK_DGRAM)
target = ("127.0.0.1", datagram.getsockname()[1])
print(datagram.getsockname()[0], other.sendto(b"hello", target), other.sendto(b"again", 0, target))
print(datagram.recvfrom(100)[0], datagram.recvfrom_into(buffer)[0], bytes(buffer[:5]))
other.connect(target)
print(other.send(b"third"), datagram.recvmsg(3)[0:3:2] == (b"thi", socket.MSG_TRUNC))
datagram.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
print(datagram.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0, len(datagram.getsockopt(socket.SOL_SOCKET, socket.SO_LINGER, 8)))
other.close(); datagram.close()

print(attempt(socket.create_connection, ("127.0.0.1", port), timeout=5)[0])
print(attempt(socket.socket, socket.AF_INET, 999)[0], attempt(socket.socket, fileno=-5), attempt(socket.socket, "a"))
print(socket.getdefaulttimeout(), socket.setdefaulttimeout(1.5), socket.socket().gettimeout(), socket.setdefaulttimeout(None))
print(socket.inet_aton("1.2.3.4"), socket.inet_ntoa(b"\1\2\3\4"), socket.inet_pton(socket.AF_INET6, "1::2"),
      socket.inet_ntop(socket.AF_INET6, bytes(15) + b"\1"), attempt(socket.inet_aton, "1.2.3.400"))
print(socket.htons(258), socket.ntohl(1), attempt(socket.htons, 1 << 16), attempt(socket.htonl, -1))
print(socket.getaddrinfo("127.0.0.1", 80, type=socket.SOCK_STREAM))
print(socket.getaddrinfo("::1", "80", socket.AF_INET6, socket.SOCK_DGRAM))
print(socket.getnameinfo(("127.0.0.1", 80), socket.NI_NUMERICHOST | socket.NI_NUMERICSERV))
print(socket.getservbyname("http", "tcp"), socket.getservbyport(443, "tcp"), socket.getprotobyname("udp"))
print(attempt(socket.getservbyname, "no such service"), attempt(socket.getservbyport, 1 << 20))
print(socket.gethostbyname("127.0.0.1"), socket.gethostbyname_ex("127.0.0.1"), socket.gethostname() == os.uname().nodename)
index = dict((name, number) for number, name in socket.if_nameindex())
loopback = "lo0" if "lo0" in index else "lo"
print(socket.if_nametoindex(loopback) == index[loopback], socket.if_indextoname(index[loopback]) == loopback)
print(attempt(socket.if_nametoindex, "none such")[0])
print(socket.has_dualstack_ipv6(), socket.has_ipv6, socket.SocketType.__name__, socket.error is OSError,
      socket.timeout is TimeoutError, socket.gaierror.__mro__[1], socket.herror.__module__)
print(socket.CMSG_LEN(4) >= 12 + 4, socket.CMSG_SPACE(5) >= socket.CMSG_LEN(5), attempt(socket.CMSG_LEN, -1))
plain = socket.socket()
print(attempt(plain.bind, "text"), attempt(plain.bind, (1, 2)), attempt(plain.bind, ("127.0.0.1", 70000)),
      attempt(plain.bind, ("127.0.0.1",)), attempt(plain.connect, ("a\0b", 1)))
print(attempt(plain.recv, -1), plain.recv(0), attempt(plain.recv_into, b"abc"), attempt(plain.recv_into, bytearray(2), 5))
print(attempt(plain.sendto, b""), attempt(plain.sendto, "text", ("127.0.0.1", 9)), attempt(plain.settimeout, -1),
      attempt(plain.settimeout, "a"), attempt(plain.setsockopt, 1, 2, None))
print(attempt(plain.getpeername) == ("OSError", "[Errno %d] %s" % (errno.ENOTCONN, os.strerror(errno.ENOTCONN))))
plain.close()
