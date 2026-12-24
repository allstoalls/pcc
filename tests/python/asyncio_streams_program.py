"""Streams, servers, transports and protocols over TCP and Unix sockets."""
import asyncio
import os
import struct
import sys
import tempfile
import threading


async def echo(reader, writer):
    while data := await reader.read(1000):
        writer.write(data)
        await writer.drain()
    writer.close()


async def reading():
    async def serve(reader, writer):
        writer.write(b"line one\nline two\nno newline|rest|0123456789")
        await writer.drain()
        await reader.read(1)
        writer.write(b"tail")
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        print(await reader.readline(), await reader.readuntil(b"two\n"), await reader.readuntil((b"|", b"newline")))
        print(await reader.readuntil(b"|"), await reader.readexactly(5), await reader.read(3), reader.at_eof())
        writer.write(b"x")
        try:
            await reader.readexactly(100)
        except asyncio.IncompleteReadError as error:
            print("IncompleteReadError", error.partial, error.expected, error)
        print(await reader.read(), reader.at_eof(), await reader.readline(), await reader.readexactly(0))
        writer.close()
        await writer.wait_closed()
        print(writer.is_closing())

        reader, writer = await asyncio.open_connection("127.0.0.1", port, limit=4)
        try:
            await reader.readuntil(b"\n")
        except asyncio.LimitOverrunError as error:
            print("LimitOverrunError", error)
        try:
            await reader.readline()
        except ValueError as error:
            print("ValueError", error)
        writer.close()
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"x")
        print([line async for line in reader])
        writer.close()

        # A read that is cancelled or out of time loses no data.
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        await reader.readuntil(b"|rest|")
        await reader.readexactly(10)
        try:
            await asyncio.wait_for(reader.read(5), 0.01)
        except TimeoutError:
            print("timed out")
        try:
            await asyncio.gather(reader.read(5), reader.read(5))
        except RuntimeError as error:
            print("RuntimeError", error)
        writer.close()
    print(server.is_serving(), server.sockets)


async def writing():
    received = []

    async def sink(reader, writer):
        await asyncio.sleep(0.02)
        received.append(len(await reader.read()))
        writer.write(b"thanks")
        writer.close()

    server = await asyncio.start_server(sink, "127.0.0.1", 0)
    async with server:
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        writer.write(b"a" * 3_000_000)
        writer.writelines([b"b" * 1000, b"", b"c" * 1000])
        print(writer.transport.get_write_buffer_size() > 0)
        await writer.drain()
        print(writer.can_write_eof())
        writer.write_eof()
        print(await reader.read(), received)
        try:
            writer.write(b"late")
        except RuntimeError as error:
            print("RuntimeError", error)
        try:
            writer.write("text")
        except TypeError as error:
            print("TypeError", error)
        print(writer.get_extra_info("peername") == server.sockets[0].getsockname(), writer.get_extra_info("nothing", 5))
        writer.close()
        await writer.wait_closed()


async def many_clients():
    server = await asyncio.start_server(echo, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]

    async def client(number):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        total = b""
        for part in range(3):
            message = b"%d-%d;" % (number, part)
            writer.write(message)
            total += await reader.readexactly(len(message))
        writer.close()
        await writer.wait_closed()
        return total

    async with server:
        print(await asyncio.gather(*[client(number) for number in range(20)]))


async def servers():
    server = await asyncio.start_server(echo, "127.0.0.1", 0, start_serving=False)
    address = server.sockets[0].getsockname()
    print(server.is_serving(), server.get_loop() is asyncio.get_running_loop())
    await server.start_serving()
    print(server.is_serving())
    serving = asyncio.create_task(server.serve_forever())
    reader, writer = await asyncio.open_connection(*address)
    writer.write(b"ping")
    print(await reader.readexactly(4))
    serving.cancel()
    try:
        await serving
    except asyncio.CancelledError:
        print("cancelled", server.is_serving(), await reader.read())
    writer.close()
    try:
        await asyncio.open_connection(*address)
    except ConnectionRefusedError as error:
        print("ConnectionRefusedError", str(error).partition("] ")[2] == f"Connect call failed {address}")
    server = await asyncio.start_server(echo, "127.0.0.1", 0)
    try:
        await asyncio.start_server(echo, "127.0.0.1", server.sockets[0].getsockname()[1])
    except OSError as error:
        print("OSError", "address already in use" in str(error))
    # wait_closed() waits for the clients too.
    reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
    writer.write(b"x")
    await reader.readexactly(1)
    server.close()
    waiting = asyncio.create_task(server.wait_closed())
    await asyncio.sleep(0.005)
    print("waits", waiting.done())
    writer.close()
    await waiting
    server = await asyncio.start_server(echo, "127.0.0.1", 0)
    reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
    writer.write(b"x")
    await reader.readexactly(1)
    server.close()
    server.close_clients()
    print(await reader.read())
    writer.close()
    server = await asyncio.start_server(echo, None, 0)
    print(sorted(len(sock.getsockname()) for sock in server.sockets))
    server.close()

    # An error of the callback closes its connection.
    reports = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(lambda loop, context: reports.append((context["message"], repr(context["exception"]))))

    async def broken(reader, writer):
        raise ValueError("broken")

    async with await asyncio.start_server(broken, "127.0.0.1", 0) as server:
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        print(await reader.read(), reports)
        writer.close()
    loop.set_exception_handler(None)


class Recorder(asyncio.Protocol):
    def __init__(self, log, name):
        self.log = log
        self.name = name
        self.closed = asyncio.get_running_loop().create_future()

    def connection_made(self, transport):
        self.transport = transport
        self.log.append((self.name, "made"))

    def data_received(self, data):
        self.log.append((self.name, data))
        if self.name == "server":
            self.transport.write(data.upper())

    def eof_received(self):
        self.log.append((self.name, "eof"))

    def connection_lost(self, exc):
        self.log.append((self.name, "lost", exc))
        self.closed.set_result(None)


class Buffered(asyncio.BufferedProtocol):
    def __init__(self):
        self.buffer = bytearray(4)
        self.received = b""
        self.closed = asyncio.get_running_loop().create_future()

    def get_buffer(self, sizehint):
        return self.buffer

    def buffer_updated(self, nbytes):
        self.received += self.buffer[:nbytes]

    def connection_lost(self, exc):
        self.closed.set_result(None)


async def protocols():
    loop = asyncio.get_running_loop()
    log = []
    server = await loop.create_server(lambda: Recorder(log, "server"), "127.0.0.1", 0)
    address = server.sockets[0].getsockname()
    transport, protocol = await loop.create_connection(lambda: Recorder(log, "client"), *address)
    print(transport.get_protocol() is protocol, transport.is_reading(), transport.is_closing())
    transport.write(b"hello")
    await asyncio.sleep(0.02)
    transport.pause_reading()
    transport.write(b"paused")
    await asyncio.sleep(0.02)
    print(log[-1], transport.is_reading())
    transport.resume_reading()
    await asyncio.sleep(0.02)
    transport.close()
    await protocol.closed
    await asyncio.sleep(0.01)
    print([entry for entry in log if entry[0] == "client"])
    print([entry for entry in log if entry[0] == "server"])
    server.close()

    async def send(reader, writer):
        writer.write(b"filled in small pieces")
        writer.close()

    async with await asyncio.start_server(send, "127.0.0.1", 0) as server:
        transport, protocol = await loop.create_connection(Buffered, *server.sockets[0].getsockname())
        await protocol.closed
        print(protocol.received)

    # abort() drops what is not sent.
    async with await asyncio.start_server(echo, "127.0.0.1", 0) as server:
        log = []
        transport, protocol = await loop.create_connection(lambda: Recorder(log, "client"),
                                                           *server.sockets[0].getsockname())
        transport.abort()
        await protocol.closed
        print(log)
    for arguments in ({}, {"host": "127.0.0.1", "port": 1, "server_hostname": "x"}):
        try:
            await loop.create_connection(asyncio.Protocol, **arguments)
        except ValueError as error:
            print("ValueError", error)


async def unix_sockets():
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "socket")
        server = await asyncio.start_unix_server(echo, path)
        print(server.sockets[0].getsockname() == path)
        reader, writer = await asyncio.open_unix_connection(path)
        writer.write(b"over a path")
        print(await reader.readexactly(11), writer.get_extra_info("peername") == path)
        writer.close()
        await writer.wait_closed()
        server.close()
        await server.wait_closed()
        print(os.path.exists(path))
        try:
            await asyncio.open_unix_connection(path)
        except FileNotFoundError as error:
            print("FileNotFoundError", error)


async def reset_before_accept():
    async def reset(port):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        # SO_LINGER with no time: closing resets the connection.
        level, option = (1, 13) if sys.platform == "linux" else (0xffff, 0x80)
        writer.get_extra_info("socket").setsockopt(level, option, struct.pack("ii", 1, 0))
        writer.transport.abort()
        await asyncio.sleep(0)

    async def serve(reader, writer):
        try:
            data = await reader.read(100)
        except ConnectionResetError:
            data = b""
        writer.write(data)
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server:
        # This loop does not run while the connection comes and goes.
        thread = threading.Thread(target=lambda: asyncio.run(reset(port)))
        thread.start()
        thread.join()
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"after a reset")
        print(await reader.read())
        writer.close()
        await writer.wait_closed()


async def fed_reader():
    reader = asyncio.StreamReader()
    asyncio.get_running_loop().call_soon(reader.feed_data, b"one\ntwo")
    print(await reader.readline())
    reader.feed_eof()
    print(await reader.read(-1), reader.at_eof())
    failing = asyncio.StreamReader()
    failing.set_exception(LookupError("fed"))
    try:
        await failing.read()
    except LookupError as error:
        print("LookupError", error, failing.exception() is error)
    try:
        asyncio.StreamReader(limit=0)
    except ValueError as error:
        print("ValueError", error)


scenarios = [reading, writing, many_clients, servers, protocols, reset_before_accept, fed_reader]
if sys.platform != "win32":
    scenarios.append(unix_sockets)
for scenario in scenarios:
    print("==", scenario.__name__)
    asyncio.run(scenario())
