"""TLS servers and clients of asyncio; the output must equal CPython's.

TEST_CERTIFICATES is a directory with a certificate for localhost, its key and
another certificate for localhost.
"""

import asyncio
import os
import socket
import ssl
import sys
import tempfile

DIRECTORY = os.environ['TEST_CERTIFICATES']
CERTIFICATE = os.path.join(DIRECTORY, 'localhost.pem')
KEY = os.path.join(DIRECTORY, 'localhost.key')
OTHER = os.path.join(DIRECTORY, 'other.pem')


def server_context():
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(CERTIFICATE, KEY)
    return context


def client_context(cafile=CERTIFICATE):
    return ssl.create_default_context(cafile=cafile)


async def echo(reader, writer):
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()
    writer.close()
    await writer.wait_closed()


def port_of(server):
    return server.sockets[0].getsockname()[1]


async def streams():
    context = server_context()
    server = await asyncio.start_server(echo, '127.0.0.1', 0, ssl=context)
    async with server:
        reader, writer = await asyncio.open_connection(
            '127.0.0.1', port_of(server), ssl=client_context(), server_hostname='localhost')
        writer.write(b'hello\n')
        print(await reader.readline(), writer.can_write_eof())
        data = bytes(range(256)) * 4096
        writer.write(data)
        print(await reader.readexactly(len(data)) == data)
        print(type(writer.get_extra_info('sslcontext')).__name__,
              writer.get_extra_info('peername') == ('127.0.0.1', port_of(server)))
        writer.close()
        await writer.wait_closed()
        print(await reader.read(), writer.is_closing())

        async def client(number):
            reader, writer = await asyncio.open_connection(
                '127.0.0.1', port_of(server), ssl=client_context(), server_hostname='localhost')
            for turn in range(5):
                writer.write(b'%d.%d\n' % (number, turn))
                line = await reader.readline()
            writer.close()
            await writer.wait_closed()
            return line

        print(await asyncio.gather(*(client(number) for number in range(10))))


async def server_ends():
    async def greet(reader, writer):
        writer.write(b'one line\n')
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(greet, '127.0.0.1', 0, ssl=server_context())
    async with server:
        reader, writer = await asyncio.open_connection(
            '127.0.0.1', port_of(server), ssl=client_context(), server_hostname='localhost')
        print(await reader.read(), reader.at_eof())
        writer.close()
        await writer.wait_closed()


class Recorder(asyncio.Protocol):
    def __init__(self, name, events, ended):
        self.name = name
        self.events = events
        self.ended = ended

    def record(self, *event):
        self.events.append((self.name, *event))

    def connection_made(self, transport):
        self.transport = transport
        self.record('made', transport.get_extra_info('sslcontext') is not None)
        if self.name == 'client':
            transport.write(b'question')

    def data_received(self, data):
        self.record(data)
        if self.name == 'server':
            self.transport.write(b'answer')
        else:
            self.transport.close()

    def eof_received(self):
        self.record('eof')

    def connection_lost(self, error):
        self.record('lost', error)
        self.ended.set_result(None)


async def protocols():
    loop = asyncio.get_running_loop()
    events = []
    ended = [loop.create_future(), loop.create_future()]
    server = await loop.create_server(
        lambda: Recorder('server', events, ended[0]), '127.0.0.1', 0, ssl=server_context())
    transport, protocol = await loop.create_connection(
        lambda: Recorder('client', events, ended[1]), '127.0.0.1', port_of(server),
        ssl=client_context(), server_hostname='localhost')
    print(isinstance(transport, asyncio.Transport), transport.get_protocol() is protocol)
    await asyncio.gather(*ended)
    server.close()
    await server.wait_closed()
    for name in ('server', 'client'):
        print([event[1:] for event in events if event[0] == name])


async def unix_sockets():
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, 'socket')
        server = await asyncio.start_unix_server(echo, path, ssl=server_context())
        async with server:
            reader, writer = await asyncio.open_unix_connection(
                path, ssl=client_context(), server_hostname='localhost')
            writer.write(b'over a unix socket\n')
            print(await reader.readline())
            writer.close()
            await writer.wait_closed()


async def upgrade():
    async def serve(reader, writer):
        writer.write(b'plain %s' % await reader.readline())
        await writer.drain()
        await writer.start_tls(server_context())
        writer.write(b'secret %s' % await reader.readline())
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, '127.0.0.1', 0)
    async with server:
        reader, writer = await asyncio.open_connection('127.0.0.1', port_of(server))
        writer.write(b'one\n')
        print(await reader.readline())
        await writer.start_tls(client_context(), server_hostname='localhost')
        writer.write(b'two\n')
        print(await reader.readline(), await reader.read())
        writer.close()
        await writer.wait_closed()


async def failures():
    handled = []

    async def handler(reader, writer):
        handled.append(await reader.readline())
        writer.close()

    server = await asyncio.start_server(
        handler, '127.0.0.1', 0, ssl=server_context(), ssl_handshake_timeout=0.2)
    port = port_of(server)
    for options in ({'ssl': client_context(), 'server_hostname': 'elsewhere'},
                    {'ssl': client_context(OTHER), 'server_hostname': 'localhost'},
                    {'ssl': True, 'server_hostname': 'localhost'}):
        try:
            await asyncio.open_connection('127.0.0.1', port, **options)
        except ssl.SSLCertVerificationError as error:
            print(type(error).__name__, isinstance(error, OSError))

    # A client without TLS, one that says nothing and one that leaves.
    reader, writer = await asyncio.open_connection('127.0.0.1', port)
    writer.write(b'GET / HTTP/1.0\r\n\r\n')
    try:
        answer = await reader.read()
    except ConnectionResetError:
        answer = b''
    print(b'HTTP' in answer)
    writer.close()
    started = asyncio.get_running_loop().time()
    reader, writer = await asyncio.open_connection('127.0.0.1', port)
    try:
        answer = await reader.read()
    except ConnectionResetError:
        answer = b''
    print(answer, 0.1 < asyncio.get_running_loop().time() - started < 5)
    writer.close()
    reader, writer = await asyncio.open_connection('127.0.0.1', port)
    writer.close()

    # The server goes on.
    reader, writer = await asyncio.open_connection(
        '127.0.0.1', port, ssl=client_context(), server_hostname='localhost')
    writer.write(b'still here\n')
    print(await reader.read(), handled)
    writer.close()
    server.close()
    await server.wait_closed()

    # A server that never answers.
    async def silent(reader, writer):
        await reader.read()
        writer.close()

    server = await asyncio.start_server(silent, '127.0.0.1', 0)
    async with server:
        try:
            await asyncio.wait_for(asyncio.open_connection(
                '127.0.0.1', port_of(server), ssl=client_context(),
                server_hostname='localhost'), 0.1)
        except TimeoutError:
            print('timeout')
        try:
            await asyncio.open_connection(
                '127.0.0.1', port_of(server), ssl=client_context(),
                server_hostname='localhost', ssl_handshake_timeout=0.1)
        except ConnectionAbortedError as error:
            print(error)
        try:
            await asyncio.open_connection('127.0.0.1', port_of(server), server_hostname='x')
        except ValueError as error:
            print(error)
    for options in ({'ssl': True}, {'ssl_handshake_timeout': 1}):
        try:
            await asyncio.start_server(silent, '127.0.0.1', 0, **options)
        except (TypeError, ValueError) as error:
            print(type(error).__name__, error)


async def details():
    # A client with a certificate, one without checks, and what each side
    # tells about its connection.
    seen = asyncio.Queue()

    async def handler(reader, writer):
        connection = writer.get_extra_info('ssl_object')
        peer = writer.get_extra_info('peercert')
        await seen.put((type(connection).__name__, connection.server_side, bool(peer) and peer['subject'],
                        connection.selected_alpn_protocol(), await reader.read()))
        writer.close()

    context = server_context()
    context.set_alpn_protocols(['h2', 'http/1.1'])
    context.verify_mode = ssl.CERT_OPTIONAL
    context.load_verify_locations(OTHER)
    server = await asyncio.start_server(handler, '127.0.0.1', 0, ssl=context)
    async with server:
        known = client_context()
        known.load_cert_chain(OTHER, os.path.join(DIRECTORY, 'other.key'))
        known.set_alpn_protocols(['http/1.1'])
        known.maximum_version = ssl.TLSVersion.TLSv1_2
        careless = ssl.create_default_context()
        careless.check_hostname = False
        careless.verify_mode = ssl.CERT_NONE
        for client, name in ((known, 'localhost'), (careless, '')):
            reader, writer = await asyncio.open_connection('127.0.0.1', port_of(server), ssl=client,
                                                           server_hostname=name)
            connection = writer.get_extra_info('ssl_object')
            print(writer.get_extra_info('cipher') == connection.cipher(), writer.get_extra_info('compression'),
                  writer.get_extra_info('peercert').get('subject'), connection.version(), connection.server_hostname,
                  writer.get_extra_info('socket').family.name)
            # A file goes through the TLS connection in pieces.
            with tempfile.TemporaryFile() as file:
                file.write(b'from a file')
                print(await asyncio.get_running_loop().sendfile(writer.transport, file, 5))
            try:
                await asyncio.get_running_loop().sendfile(writer.transport, file, fallback=False)
            except RuntimeError as error:
                print(str(error).partition(' object at')[0])
            writer.close()
            await writer.wait_closed()
            print(await seen.get())

    # The loop's socket functions take plain sockets only.
    loop = asyncio.get_running_loop()
    with careless.wrap_socket(socket.socket()) as wrapped:
        for call in (loop.sock_recv(wrapped, 1), loop.sock_connect(wrapped, ('127.0.0.1', 1)),
                     loop.create_connection(asyncio.Protocol, sock=wrapped)):
            try:
                await call
            except TypeError as error:
                print(error)
    for wrong in (None, 'context'):
        try:
            await loop.start_tls(writer.transport, asyncio.Protocol(), wrong)
        except TypeError as error:
            print(error)


async def cut_off():
    # The client goes without saying goodbye.
    result = asyncio.get_running_loop().create_future()

    async def handler(reader, writer):
        try:
            result.set_result(await reader.read())
        except OSError as error:
            result.set_result(type(error).__name__)
        writer.close()

    server = await asyncio.start_server(handler, '127.0.0.1', 0, ssl=server_context())
    async with server:
        reader, writer = await asyncio.open_connection(
            '127.0.0.1', port_of(server), ssl=client_context(), server_hostname='localhost')
        writer.write(b'half a mess')
        await writer.drain()
        await asyncio.sleep(0.05)
        writer.transport.abort()
        print(await result)


PARTS = {'streams': streams, 'server_ends': server_ends, 'protocols': protocols,
         'unix_sockets': unix_sockets, 'upgrade': upgrade, 'failures': failures,
         'details': details, 'cut_off': cut_off}


def main():
    for name in sys.argv[1:] or list(PARTS):
        print('--', name, flush=True)
        asyncio.run(PARTS[name]())


main()
