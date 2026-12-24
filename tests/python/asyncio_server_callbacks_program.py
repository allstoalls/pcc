"""A server's callback that is no coroutine and fails, and a connection that
arrives as its server closes. CPython closes both since 3.15.3."""
import asyncio


async def failing_callback():
    reports = []
    loop = asyncio.get_running_loop()
    loop.set_exception_handler(lambda loop, context: reports.append(
        (context["message"], repr(context["exception"]), type(context["transport"]).__name__)))

    def broken(reader, writer):
        raise ValueError("no coroutine")

    async with await asyncio.start_server(broken, "127.0.0.1", 0) as server:
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        print(await asyncio.wait_for(reader.read(), 5), reports)
        writer.close()


async def closed_server():
    made = []
    loop = asyncio.get_running_loop()

    class Late(asyncio.Protocol):
        def __init__(self):
            # Between the accept and the connection's transport.
            server.close()

        def connection_made(self, transport):
            made.append(transport)

    server = await loop.create_server(Late, "127.0.0.1", 0)
    reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
    try:
        print(await asyncio.wait_for(reader.read(), 5), made)
    except ConnectionResetError:
        print(b"", made)
    await asyncio.wait_for(server.wait_closed(), 5)
    writer.close()


asyncio.run(failing_callback())
asyncio.run(closed_server())
