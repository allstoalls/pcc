"""Looks names up with the name service of Linux against a server of its own."""
import os
import socket
import struct
import sys
import threading

import _socket_names as names

FOLDER = sys.argv[1] + os.sep
FILES = {
    "hosts": """
127.0.0.1\tlocalhost
::1 localhost ip6-localhost # comment
# 10.0.0.9 hidden
10.5.0.1 box.example box nick
fd00::5 box6 nick
bad.address box
""",
    "services": """
http 80/tcp www # web
domain 53/tcp
domain 53/udp
syslog 514/udp
""",
    "protocols": "tcp 6 TCP\nicmp 1 ICMP\n",
    "resolv.conf": "nameserver 127.0.0.1\nsearch corp.test second.test\noptions timeout:1 attempts:1 ndots:1\n",
}
for name, text in FILES.items():
    with open(FOLDER + name, "w") as file:
        file.write(text)
ZONE = {
    ("plain.test", 1): [("plain.test", 1, b"\x0a\0\0\1"), ("plain.test", 1, b"\x0a\0\0\2")],
    ("plain.test", 28): [("plain.test", 28, bytes(15) + b"\7")],
    ("short.corp.test", 1): [("short.corp.test", 1, b"\x0a\1\1\1")],
    ("alias.test", 1): [("alias.test", 5, "Middle.test"), ("middle.test", 5, "end.test"), ("end.test", 1, b"\x0a\2\0\1")],
    ("four.test", 1): [("four.test", 1, b"\x0a\3\0\1")],
    ("large.test", 1): [("large.test", 1, bytes((10, 4, high, low))) for high in range(2) for low in range(150)],
    ("1.0.0.10.in-addr.arpa", 12): [("1.0.0.10.in-addr.arpa", 12, "plain.test"), ("1.0.0.10.in-addr.arpa", 12, "other.test")],
    ("7." + "0." * 31 + "ip6.arpa", 12): [("7." + "0." * 31 + "ip6.arpa", 12, "seven.test")],
}
asked = []


def packed_name(name):
    return b"".join([bytes((len(part),)) + part.encode() for part in name.split(".")]) + b"\0"


def reply(query, stream):
    labels = []
    place = 12
    while query[place]:
        size = query[place]
        labels.append(query[place + 1:place + 1 + size].decode())
        place += 1 + size
    question = query[12:place + 5]
    name = ".".join(labels).lower()
    kind = query[place + 2]
    asked.append((name, kind, stream))
    if name.startswith("silent"):
        return None
    if name.startswith("broken"):
        return query[:2] + b"\x81\x82\0\1\0\0\0\0\0\0" + question
    records = ZONE.get((name, kind))
    known = any(entry[0] == name for entry in ZONE)
    if records is None:
        return query[:2] + (b"\x81\x80" if known else b"\x81\x83") + b"\0\1\0\0\0\0\0\0" + question
    if len(records) > 20 and not stream:
        return query[:2] + b"\x83\x80\0\1\0\0\0\0\0\0" + question
    body = b""
    for owner, type_, value in records:
        # A name that is the question refers to it.
        text = b"\xc0\x0c" if owner == name else packed_name(owner)
        data = packed_name(value) if isinstance(value, str) else value
        body += text + struct.pack("!HHIH", type_, 1, 60, len(data)) + data
    return query[:2] + b"\x81\x80\0\1" + struct.pack("!H", len(records)) + b"\0\0\0\0" + question + body


def serve_datagrams(sock):
    while True:
        query, address = sock.recvfrom(1000)
        sock.sendto(b"noise", address)
        answer = reply(query, False)
        if answer is not None:
            sock.sendto(b"\xff\xff" + answer[2:], address)
            sock.sendto(answer, address)


def serve_streams(server):
    while True:
        connection, _ = server.accept()
        with connection:
            size = struct.unpack("!H", connection.recv(2, socket.MSG_WAITALL))[0]
            answer = reply(connection.recv(size, socket.MSG_WAITALL), True)
            connection.sendall(struct.pack("!H", len(answer)) + answer)


server = socket.create_server(("127.0.0.1", 0))
datagrams = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
datagrams.bind(server.getsockname())
threading.Thread(target=serve_datagrams, args=(datagrams,), daemon=True).start()
threading.Thread(target=serve_streams, args=(server,), daemon=True).start()
names.FOLDER = FOLDER
names.PORT = server.getsockname()[1]


def look(host, port=80, family=0, kind=1, protocol=0, flags=0):
    asked.clear()
    found = names.look_up(host, port if port is None else str(port).encode(), family, kind, protocol, flags)
    if isinstance(found, int):
        found = names.MESSAGES[found]
    elif len(found) > 8:
        found = len(found), found[0], found[-1]
    print(host, port, family, kind, protocol, flags, "->", found, sorted(set(asked)))


look(b"localhost")
look(b"LocalHost", family=2)
look(b"box", flags=names.AI_CANONNAME)
look(b"nick", family=10)
look(b"plain.test", family=2)
look(b"plain.test", family=10, flags=names.AI_CANONNAME)
look(b"plain.test", kind=0, family=10)
look(b"short", family=2, flags=names.AI_CANONNAME)
look(b"alias.test", family=2, flags=names.AI_CANONNAME)
look(b"four.test", family=10)
look(b"four.test", family=10, flags=names.AI_V4MAPPED)
look(b"plain.test", family=10, flags=names.AI_V4MAPPED | names.AI_ALL)
look(b"large.test", family=2)
look(b"absent.test")
look(b"absent.test.", family=2)
look(b"broken.test", family=2)
look(b"bad..test", family=2)
look(b"x" * 64 + b".test", family=2)
look(b"silent.test.", family=2)
look(b"127.0.0.1")
look(b"127.1")
look(b"::1", 443)
look(b"::1", family=2)
look(b"127.0.0.1", family=10)
look(b"127.0.0.1", family=10, flags=names.AI_V4MAPPED)
look(b"::ffff:1.2.3.4")
look(b"::ffff:1.2.3.4", family=2)
look(b"box", flags=names.AI_NUMERICHOST)
look(b"1.2.3.4", "http")
look(b"1.2.3.4", "www", kind=0)
look(b"1.2.3.4", "domain", kind=0)
look(b"1.2.3.4", "domain", kind=2)
look(b"1.2.3.4", "http", kind=2)
look(b"1.2.3.4", "nothing", kind=0)
look(b"1.2.3.4", "http", flags=names.AI_NUMERICSERV)
look(b"1.2.3.4", 5, kind=0)
look(b"1.2.3.4", 5, kind=3)
look(b"1.2.3.4", None, kind=3)
look(b"1.2.3.4", 5, kind=77)
look(b"1.2.3.4", 5, kind=0, protocol=17)
look(b"1.2.3.4", 5, kind=1, protocol=17)
look(b"1.2.3.4", 5, kind=0, protocol=99)
look(b"1.2.3.4", 5, family=99)
look(b"1.2.3.4", 70000)
look(b"1.2.3.4", -1)
look(b"1.2.3.4", 5, flags=1 << 20)
look(None, None)
look(None, 5)
look(None, 5, flags=names.AI_PASSIVE)
look(None, 5, flags=names.AI_CANONNAME)
for host in (b"box", b"alias.test", b"plain.test", b"absent.test", b"9.8.7.6", b"four.test", b"broken.test"):
    print(host, names.host_by_name(host))
for family, address in ((2, b"\x0a\0\0\1"), (2, b"\x0a\0\0\3"), (10, bytes(15) + b"\7"), (2, b"\x0a\5\0\1"), (10, bytes(15) + b"\1")):
    print(address, names.host_by_address(family, address), names.name_of(family, address, 80, 0, 0),
          names.name_of(family, address, 53, 0, names.NI_NUMERICHOST | names.NI_DGRAM),
          names.name_of(family, address, 80, 0, names.NI_NAMEREQD | names.NI_NUMERICSERV))
print(names.service_port(b"domain", None), names.service_port(b"syslog", b"tcp"), names.service_port(b"syslog", b"udp"),
      names.port_service(53, None), names.port_service(80, b"udp"), names.protocol_number(b"tcp"), names.protocol_number(b"ICMP"),
      names.protocol_number(b"none"))
