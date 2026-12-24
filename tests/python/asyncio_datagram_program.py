"""Datagram endpoints; the output is compared with CPython's."""

import asyncio
import os
import sys
import tempfile

AF_INET = 2
AF_UNIX = 1


class Recorder(asyncio.DatagramProtocol):
    def __init__(self, count=1):
        self.received = []
        self.count = count
        self.events = []
        self.enough = asyncio.get_running_loop().create_future()
        self.closed = asyncio.get_running_loop().create_future()

    def connection_made(self, transport):
        self.transport = transport
        self.events.append("made")

    def datagram_received(self, data, addr):
        self.received.append((data, addr))
        if len(self.received) == self.count and not self.enough.done():
            self.enough.set_result(None)

    def error_received(self, exc):
        self.events.append(type(exc).__name__)
        if not self.enough.done():
            self.enough.set_exception(exc)

    def connection_lost(self, exc):
        self.events.append("lost")
        self.closed.set_result(exc)


class Upper(Recorder):
    def datagram_received(self, data, addr):
        super().datagram_received(data, addr)
        self.transport.sendto(data.upper(), addr)


async def echo():
    loop = asyncio.get_running_loop()
    server, served = await loop.create_datagram_endpoint(
        lambda: Upper(3), local_addr=("127.0.0.1", 0))
    address = server.get_extra_info("sockname")
    client, answered = await loop.create_datagram_endpoint(
        lambda: Recorder(3), remote_addr=address)
    print(client.get_extra_info("peername") == address, server.get_extra_info("peername"))
    client.sendto(b"one")
    client.sendto(bytearray(b"two"))
    client.sendto(memoryview(b"-three-")[1:6], address)
    async with asyncio.timeout(10):
        await answered.enough
    print([data for data, _ in answered.received])
    print(all([sender == address for _, sender in answered.received]))
    print([sender == client.get_extra_info("sockname") for _, sender in served.received])
    try:
        client.sendto(b"elsewhere", ("127.0.0.1", 9))
    except ValueError as error:
        print(str(error).replace(str(address[1]), "PORT"))
    try:
        client.sendto("text")
    except TypeError as error:
        print(error)
    print(client.is_closing(), client.get_write_buffer_size())
    client.close()
    client.close()
    print(client.is_closing(), await answered.closed, answered.events)
    server.abort()
    print(await served.closed, served.events)


async def unconnected():
    # No peer: every datagram names its address.
    loop = asyncio.get_running_loop()
    first, one = await loop.create_datagram_endpoint(Recorder, local_addr=("127.0.0.1", 0))
    second, two = await loop.create_datagram_endpoint(
        lambda: Recorder(3), local_addr=("127.0.0.1", 0))
    first.sendto(b"", second.get_extra_info("sockname"))
    first.sendto(b"x" * 9000, second.get_extra_info("sockname"))
    first.sendto(b"end", second.get_extra_info("sockname"))
    async with asyncio.timeout(10):
        await two.enough
    print([len(data) for data, _ in two.received])
    second.sendto(b"back", two.received[0][1])
    async with asyncio.timeout(10):
        await one.enough
    print(one.received[0][0])
    first.close()
    second.close()
    await one.closed
    await two.closed


async def refused():
    # An ICMP answer to a connected socket's datagram arrives as an error.
    loop = asyncio.get_running_loop()
    gone, protocol = await loop.create_datagram_endpoint(Recorder, local_addr=("127.0.0.1", 0))
    address = gone.get_extra_info("sockname")
    gone.close()
    await protocol.closed
    client, protocol = await loop.create_datagram_endpoint(Recorder, remote_addr=address)
    client.sendto(b"nobody")
    try:
        async with asyncio.timeout(10):
            await protocol.enough
    except ConnectionRefusedError:
        print("refused", client.is_closing())
    client.close()
    await protocol.closed
    print(protocol.events)


async def unix():
    loop = asyncio.get_running_loop()
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        path = os.path.join(folder, "server")
        for _ in range(2):
            # The second endpoint replaces the socket file that the first left.
            server, served = await loop.create_datagram_endpoint(
                Upper, local_addr=path, family=AF_UNIX)
            client, answered = await loop.create_datagram_endpoint(
                Recorder, local_addr=path + "-client", remote_addr=path, family=AF_UNIX)
            client.sendto(b"local")
            async with asyncio.timeout(10):
                await answered.enough
            print(answered.received == [(b"LOCAL", path)],
                  served.received == [(b"local", path + "-client")])
            client.close()
            server.close()
            await answered.closed
            await served.closed
        print(sorted(os.listdir(folder)))


async def arguments():
    loop = asyncio.get_running_loop()
    for options in ({}, {"local_addr": "127.0.0.1"}, {"local_addr": ("127.0.0.1", 0, 0)},
                    {"family": AF_UNIX, "local_addr": ("127.0.0.1", 0)}):
        try:
            await loop.create_datagram_endpoint(Recorder, **options)
        except (ValueError, TypeError) as error:
            print(type(error).__name__, error)
    transport, protocol = await loop.create_datagram_endpoint(
        Recorder, local_addr=("127.0.0.1", 0), allow_broadcast=True, reuse_port=True)
    print(transport.get_extra_info("sockname")[0], protocol.events)
    transport.close()
    transport.sendto(b"late", ("127.0.0.1", 9))
    print(await protocol.closed)
    transport, protocol = await loop.create_datagram_endpoint(Recorder, family=AF_INET)
    print(transport.get_extra_info("sockname")[0])
    transport.close()
    await protocol.closed


async def failing_callback():
    loop = asyncio.get_running_loop()
    reports = []
    loop.set_exception_handler(lambda loop, context: reports.append(
        (context["message"], repr(context.get("exception")))))

    class Broken(Recorder):
        def datagram_received(self, data, addr):
            raise RuntimeError("in the protocol")

    server, protocol = await loop.create_datagram_endpoint(Broken, local_addr=("127.0.0.1", 0))
    client, other = await loop.create_datagram_endpoint(
        Recorder, remote_addr=server.get_extra_info("sockname"))
    client.sendto(b"x")
    while not reports:
        await asyncio.sleep(0.001)
    print(reports[0][1], server.is_closing())
    client.close()
    server.close()
    await other.closed
    await protocol.closed


for part in (echo, unconnected, refused, unix, arguments, failing_callback):
    print("--", part.__name__)
    asyncio.run(part())
