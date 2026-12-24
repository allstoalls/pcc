"""What asyncio does with sockets, files and the options of child processes.

The argument is a Python for the child processes to run."""
import asyncio
import io
import os
import socket
import sys
import tempfile


def plain_socket(kind=socket.SOCK_STREAM):
    sock = socket.socket(socket.AF_INET, kind)
    sock.setblocking(False)
    sock.bind(("127.0.0.1", 0))
    return sock


async def names(loop):
    print(await loop.getnameinfo(("127.0.0.1", 80), socket.NI_NUMERICHOST | socket.NI_NUMERICSERV))
    print(await loop.getnameinfo(("127.0.0.1", 80), socket.NI_NUMERICHOST))
    found = await loop.getaddrinfo("localhost", 80, family=socket.AF_INET, type=socket.SOCK_STREAM)
    print(found)
    try:
        await loop.getaddrinfo("no-such-name.invalid", None)
    except socket.gaierror as error:
        print(type(error).__name__, error.errno == socket.EAI_NONAME)


async def datagrams(loop):
    left, right = plain_socket(socket.SOCK_DGRAM), plain_socket(socket.SOCK_DGRAM)
    with left, right:
        waiting = asyncio.ensure_future(loop.sock_recvfrom(right, 100))
        await asyncio.sleep(0)
        print(await loop.sock_sendto(left, b"first", right.getsockname()))
        data, sender = await waiting
        print(data, sender == left.getsockname())
        room = bytearray(8)
        waiting = asyncio.ensure_future(loop.sock_recvfrom_into(left, room))
        await asyncio.sleep(0)
        await loop.sock_sendto(right, b"second", left.getsockname())
        size, sender = await waiting
        print(size, bytes(room), sender == right.getsockname())
        print(await loop.sock_sendto(right, b"now", left.getsockname()))
        print((await loop.sock_recvfrom(left, 2))[0])


class Collect(asyncio.Protocol):
    def __init__(self, ended):
        self.data = bytearray()
        self.ended = ended

    def connection_made(self, transport):
        self.transport = transport

    def data_received(self, data):
        self.data += data

    def connection_lost(self, error):
        self.ended.set_result(error)


async def files(loop, file, content):
    collected = []

    def factory():
        collected.append(Collect(loop.create_future()))
        return collected[-1]

    server = await loop.create_server(factory, "127.0.0.1", 0)
    address = server.sockets[0].getsockname()

    transport, protocol = await loop.create_connection(asyncio.Protocol, *address)
    print(await loop.sendfile(transport, file), file.tell() == len(content))
    transport.write(b"tail")
    print(await loop.sendfile(transport, file, 10, 20), file.tell())
    transport.close()
    await asyncio.sleep(0)
    while not collected:
        await asyncio.sleep(0.001)
    print(await collected[0].ended, collected[0].data == content + b"tail" + content[10:30])

    # A file that only Python can read has no sendfile().
    transport, protocol = await loop.create_connection(asyncio.Protocol, *address)
    memory = io.BytesIO(content)
    try:
        await loop.sendfile(transport, memory, fallback=False)
    except asyncio.SendfileNotAvailableError as error:
        print(type(error).__name__, error)
    print(await loop.sendfile(transport, memory, 5), memory.tell() == len(content))
    transport.close()
    while len(collected) < 2:
        await asyncio.sleep(0.001)
    print(await collected[1].ended, collected[1].data == content[5:])

    client = socket.socket()
    client.setblocking(False)
    with client:
        await loop.sock_connect(client, address)
        print(await loop.sock_sendfile(client, file, 1, 50000))
        print(await loop.sock_sendfile(client, memory, 1, 50))
    while len(collected) < 3:
        await asyncio.sleep(0.001)
    print(await collected[2].ended, collected[2].data == content[1:50001] + content[1:51])
    for wrong in ((file, -1, None), (file, 0, 0), (file, 0.5, None)):
        try:
            await loop.sock_sendfile(client, *wrong)
        except (TypeError, ValueError) as error:
            print(type(error).__name__, error)
    server.close()
    await server.wait_closed()


async def sockets(loop):
    listener = socket.create_server(("127.0.0.1", 0))
    server = await asyncio.start_server(echo, sock=listener)
    client = socket.create_connection(listener.getsockname())
    reader, writer = await asyncio.open_connection(sock=client)
    shown = writer.get_extra_info("socket")
    print(type(shown).__name__, shown.family, shown.type, shown.fileno() == client.fileno())
    print(shown.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY) != 0)
    try:
        loop.add_reader(client, print)
    except RuntimeError as error:
        print("is used by transport <_SelectorSocketTransport" in str(error))
    writer.writelines([b"one ", memoryview(b"two "), bytearray(b"three\n")])
    print(await reader.readline())
    writer.close()
    await writer.wait_closed()
    print(client.fileno())
    server.close()
    await server.wait_closed()

    left, right = socket.socketpair()
    reader, writer = await asyncio.open_connection(sock=left)
    right.sendall(b"pair")
    right.shutdown(socket.SHUT_WR)
    print(await reader.read(), writer.get_extra_info("socket").family)
    writer.close()
    await writer.wait_closed()
    right.close()


async def echo(reader, writer):
    writer.write(await reader.readline())
    await writer.drain()
    writer.close()


CHILD = """import os, sys
sys.stdout.write(sys.stdin.read())
number = int(sys.argv[1])
os.write(number, b"by descriptor")
mask = os.umask(0)
print(oct(mask), os.getpgid(0) == os.getpid(), os.environ.get("FROM"))
"""


async def children():
    reader, writer = os.pipe()
    os.set_blocking(reader, True)
    process = await asyncio.create_subprocess_exec(
        sys.argv[1], "-c", CHILD, str(writer), stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, pass_fds=(writer,), umask=0o27, process_group=0,
        env={**os.environ, "FROM": "parent"})
    os.close(writer)
    out, errors = await process.communicate(b"input ")
    print(out, errors, process.returncode, os.read(reader, 100))
    os.close(reader)

    process = await asyncio.create_subprocess_shell("exit 3")
    print(await process.wait())
    process = await asyncio.create_subprocess_exec("/bin/sleep", "100", user=os.getuid(), group=os.getgid())
    process.terminate()
    print(await process.wait())
    try:
        await asyncio.create_subprocess_exec("/no/such/program")
    except FileNotFoundError as error:
        print(error)


async def function_in_child():
    process = await asyncio.create_subprocess_exec(
        sys.argv[1], "-c", "import os; print(os.getcwd(), os.environ['LATE'])",
        stdout=asyncio.subprocess.PIPE, preexec_fn=late)
    print((await process.communicate())[0], process.returncode)


def late():
    os.chdir("/")
    os.environ["LATE"] = "x"
    os.putenv("LATE", "set")


async def main():
    loop = asyncio.get_running_loop()
    await names(loop)
    await datagrams(loop)
    content = bytes(range(256)) * 1000
    with tempfile.TemporaryFile() as file:
        file.write(content)
        file.flush()
        file.seek(0)
        await files(loop, file, content)
    await sockets(loop)
    await children()


# First, because pcc's child can run a function only while there is one thread.
asyncio.run(function_in_child())
asyncio.run(main())
