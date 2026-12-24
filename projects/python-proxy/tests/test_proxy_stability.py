"""Offline integration tests: real TCP sockets, ephemeral loopback ports only."""
import asyncio
from contextlib import asynccontextmanager
import gc
import hashlib
import socket
import errno
import struct
import sys

import pytest

from pproxy import proto, server


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, timeout=12))


class Network:
    def __init__(self):
        self.listeners = []
        self.tasks = set()
        self.writers = []
        self.errors = []

    async def listen(self, handler, host="127.0.0.1"):
        async def accepted(reader, writer):
            task = asyncio.current_task()
            self.tasks.add(task)
            self.writers.append(writer)
            try:
                await handler(reader, writer)
            except (ConnectionError, asyncio.IncompleteReadError):
                pass
            except asyncio.CancelledError:
                raise
            except BaseException as error:
                self.errors.append(error)
            finally:
                self.tasks.discard(task)

        listener = await asyncio.start_server(accepted, host, 0)
        self.listeners.append(listener)
        return listener.sockets[0].getsockname()[1]

    async def proxy(self, remotes=(), users=()):
        async def handler(reader, writer):
            await server.stream_handler(
                reader, writer, unix=False, lbind=None,
                protos=[proto.HTTP(None), proto.Socks5(None)],
                rserver=list(remotes), cipher=None, sslserver=None,
                users=list(users), verbose=lambda message: None,
            )

        return await self.listen(handler)

    async def tcp(self, port):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        self.writers.append(writer)
        return reader, writer

    async def close(self):
        for listener in self.listeners:
            listener.close()
        for writer in self.writers:
            writer.close()
        server.close_active_channel_writers()
        pending = set(self.tasks) | set(server.ACTIVE_CHANNEL_TASKS)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        await asyncio.gather(*(w.wait_closed() for w in self.writers), return_exceptions=True)
        await asyncio.gather(*(s.wait_closed() for s in self.listeners))
        await asyncio.sleep(0)
        assert not self.errors, repr(self.errors)


@asynccontextmanager
async def network():
    assert not server.ACTIVE_CHANNEL_TASKS
    assert not server.ACTIVE_CHANNEL_WRITERS
    server.AuthTable._auth.clear()
    server.AuthTable._user.clear()
    net = Network()
    try:
        yield net
    finally:
        await net.close()
        server.AuthTable._auth.clear()
        server.AuthTable._user.clear()


async def echo(reader, writer):
    try:
        while data := await reader.read(16384):
            writer.write(data)
            await writer.drain()
    finally:
        writer.close()


def address(host, port, kind="domain"):
    if kind == "ipv4":
        encoded = b"\x01" + socket.inet_aton(host)
    elif kind == "ipv6":
        encoded = b"\x04" + socket.inet_pton(socket.AF_INET6, host)
    else:
        raw = host.encode("ascii")
        encoded = b"\x03" + bytes([len(raw)]) + raw
    return encoded + port.to_bytes(2, "big")


async def socks_reply(reader):
    header = await reader.readexactly(4)
    assert header[0] == 5 and header[2] == 0
    if header[3] == 1:
        size = 4
    elif header[3] == 4:
        size = 16
    else:
        assert header[3] == 3
        size = (await reader.readexactly(1))[0]
    await reader.readexactly(size + 2)
    return header[1]


async def tunnel(net, proxy_port, target_port, mode, payload=b"", fragmented=False, host="127.0.0.1"):
    reader, writer = await net.tcp(proxy_port)
    if mode == "http":
        request = (f"CONNECT 127.0.0.1:{target_port} HTTP/1.1\r\n"
                   f"Host: 127.0.0.1:{target_port}\r\n\r\n").encode()
    else:
        writer.write(b"\x05\x01\x00")
        await writer.drain()
        assert await reader.readexactly(2) == b"\x05\x00"
        request = b"\x05\x01\x00" + address(host, target_port, mode)
    if fragmented:
        for byte in request[:-1]:
            writer.write(bytes([byte]))
            await writer.drain()
            await asyncio.sleep(0)
        writer.write(request[-1:] + payload)
    else:
        writer.write(request + payload)
    await writer.drain()
    if mode == "http":
        response = await reader.readuntil(b"\r\n\r\n")
        assert response.split(b" ", 2)[1] == b"200", response
    else:
        assert await socks_reply(reader) == 0
    return reader, writer


async def settled():
    for _ in range(100):
        if not server.ACTIVE_CHANNEL_TASKS:
            return
        await asyncio.sleep(0.005)
    assert not server.ACTIVE_CHANNEL_TASKS, "Tunnel tasks retained after close"


@pytest.mark.parametrize("mode", ["domain", "ipv4", "http"])
@pytest.mark.parametrize("fragmented", [False, True])
def test_fragmented_handshake_preserves_pipelined_binary_payload(mode, fragmented):
    async def scenario():
        async with network() as net:
            target = await net.listen(echo)
            proxy = await net.proxy()
            payload = bytes(range(256)) * 8
            reader, writer = await tunnel(net, proxy, target, mode, payload, fragmented)
            assert await reader.readexactly(len(payload)) == payload
            writer.close()
            await settled()
    run(scenario())


@pytest.mark.parametrize("mode", ["domain", "http"])
def test_concurrent_large_transfers_are_not_truncated_or_mixed(mode):
    async def scenario():
        async with network() as net:
            target = await net.listen(echo)
            proxy = await net.proxy()
            async def transfer(index):
                reader, writer = await tunnel(net, proxy, target, mode)
                payload = hashlib.sha256(str(index).encode()).digest() * 32768
                async def send():
                    for offset in range(0, len(payload), 8192):
                        writer.write(payload[offset:offset + 8192])
                        await writer.drain()
                sending = asyncio.create_task(send())
                try:
                    received = await reader.readexactly(len(payload))
                    assert hashlib.sha256(received).digest() == hashlib.sha256(payload).digest()
                    await sending
                finally:
                    sending.cancel()
                    await asyncio.gather(sending, return_exceptions=True)
                    writer.close()
            await asyncio.gather(*(transfer(index) for index in range(8)))
            await settled()
    run(scenario())


@pytest.mark.parametrize("mode", ["domain", "http"])
@pytest.mark.parametrize("close_side", ["client", "upstream"])
def test_peer_close_releases_both_forwarding_tasks(mode, close_side):
    async def scenario():
        async with network() as net:
            peer = asyncio.Future()
            async def target_handler(reader, writer):
                peer.set_result((reader, writer))
            target = await net.listen(target_handler)
            proxy = await net.proxy()
            reader, writer = await tunnel(net, proxy, target, mode)
            remote_reader, remote_writer = await peer
            if close_side == "client":
                writer.close()
                assert await remote_reader.read(1) == b""
                remote_writer.close()
            else:
                remote_writer.close()
                assert await reader.read(1) == b""
                writer.close()
            # EOF is a directional FIN. The remaining application endpoint
            # must finish its write side before the whole tunnel is closed.
            await settled()
    run(scenario())


async def tunnel_released(deadline):
    for _ in range(int(deadline / 0.01)):
        if not server.ACTIVE_CHANNEL_TASKS and not server.ACTIVE_CHANNEL_WRITERS:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("Half-closed tunnel retained after its remaining direction idled")


@pytest.mark.parametrize("mode", ["domain", "http"])
@pytest.mark.parametrize("eof_side", ["client", "upstream"])
def test_idle_half_closed_tunnel_is_released(monkeypatch, mode, eof_side):
    """One side sends EOF; the other never sends more and never closes. On the
    t-liuhuan proxy, 60 such tunnels (client socket already CLOSED, upstream in
    FIN_WAIT_2) held 120 of 256 descriptors after nine days, until accept() and
    even /etc/hosts lookups failed with EMFILE. Like HAProxy's client-fin and
    server-fin timeouts, a half-closed tunnel ends after an idle period."""
    monkeypatch.setattr(server, "HALF_CLOSE_IDLE_TIMEOUT", 0.3, raising=False)

    async def scenario():
        async with network() as net:
            peer = asyncio.Future()

            async def target_handler(reader, writer):
                peer.set_result((reader, writer))
                await asyncio.Event().wait()

            target = await net.listen(target_handler)
            proxy = await net.proxy()
            reader, writer = await tunnel(net, proxy, target, mode)
            remote_reader, remote_writer = await peer
            if eof_side == "client":
                writer.write(b"request")
                writer.write_eof()
                assert await remote_reader.read() == b"request"
                # The upstream holds its side open; the client must be released.
                assert await asyncio.wait_for(reader.read(), 3) == b""
            else:
                remote_writer.write(b"response")
                remote_writer.write_eof()
                assert await reader.read() == b"response"
                # The client holds its side open; the upstream must be released.
                assert await asyncio.wait_for(remote_reader.read(), 3) == b""
            await tunnel_released(3)
    run(scenario())


@pytest.mark.parametrize("mode", ["domain", "http"])
def test_half_closed_tunnel_stays_open_while_data_flows(monkeypatch, mode):
    """The half-close deadline counts idle time, not the tunnel's age: a reply
    streamed after the client's EOF for longer than the deadline is delivered."""
    monkeypatch.setattr(server, "HALF_CLOSE_IDLE_TIMEOUT", 0.3, raising=False)
    chunks = [b"chunk%02d" % index for index in range(10)]

    async def scenario():
        async with network() as net:
            async def stream_after_eof(reader, writer):
                assert await reader.read() == b"request"
                for chunk in chunks:
                    await asyncio.sleep(0.1)
                    writer.write(chunk)
                    await writer.drain()
                writer.close()

            target = await net.listen(stream_after_eof)
            proxy = await net.proxy()
            reader, writer = await tunnel(net, proxy, target, mode)
            writer.write(b"request")
            writer.write_eof()
            assert await asyncio.wait_for(reader.read(), 5) == b"".join(chunks)
            await settled()
    run(scenario())


def test_completed_tunnels_release_writer_registry():
    async def scenario():
        async with network() as net:
            target = await net.listen(echo)
            proxy = await net.proxy()
            for _ in range(5):
                reader, writer = await tunnel(net, proxy, target, "domain", b"ok")
                assert await reader.readexactly(2) == b"ok"
                writer.close()
                await settled()
            assert server.ACTIVE_CHANNEL_WRITERS == [], "Closed writers remain globally rooted"
    run(scenario())


@pytest.mark.parametrize("mode", ["domain", "http"])
def test_success_reply_waits_for_actual_upstream_connection(mode):
    async def scenario():
        async with network() as net:
            gate, entered = asyncio.Event(), asyncio.Event()
            class DelayedRoute(server.ProxyDirect):
                async def open_connection(self, *args, **kwargs):
                    entered.set()
                    await gate.wait()
                    return await super().open_connection(*args, **kwargs)
            target = await net.listen(echo)
            proxy = await net.proxy([DelayedRoute()])
            pending = asyncio.create_task(tunnel(net, proxy, target, mode))
            try:
                await entered.wait()
                done, _ = await asyncio.wait([pending], timeout=0.05)
                assert not done, "Proxy reported success before connecting to destination"
                gate.set()
                reader, writer = await pending
                writer.write(b"ready")
                await writer.drain()
                assert await reader.readexactly(5) == b"ready"
            finally:
                gate.set()
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
    run(scenario())


@pytest.mark.parametrize("error,expected", [
    (socket.gaierror(socket.EAI_NONAME, "controlled DNS failure"), 4),
    (ConnectionRefusedError(61, "controlled refusal"), 5),
    (TimeoutError("controlled timeout"), 4),
    (OSError(errno.ENETUNREACH, "controlled network unreachable"), 3),
    (PermissionError(errno.EACCES, "controlled denial"), 2),
])
def test_socks_destination_failure_is_not_reported_as_success(error, expected):
    async def scenario():
        async with network() as net:
            class FailedRoute(server.ProxyDirect):
                async def open_connection(self, *args, **kwargs):
                    raise error
            proxy = await net.proxy([FailedRoute()])
            reader, writer = await net.tcp(proxy)
            writer.write(b"\x05\x01\x00")
            await writer.drain()
            assert await reader.readexactly(2) == b"\x05\x00"
            writer.write(b"\x05\x01\x00" + address("unused.test", 443))
            await writer.drain()
            assert await socks_reply(reader) == expected
            assert await reader.read() == b""
    run(scenario())


@pytest.mark.parametrize("mode", ["domain", "http"])
@pytest.mark.parametrize("upstream_protocol", ["socks5", "http"])
def test_two_proxy_chain_preserves_payload(mode, upstream_protocol):
    async def scenario():
        async with network() as net:
            target = await net.listen(echo)
            exit_port = await net.proxy()
            remote = server.proxies_by_uri(f"{upstream_protocol}://127.0.0.1:{exit_port}")
            entry = await net.proxy([remote])
            data = bytes(range(256)) * 2048
            reader, writer = await tunnel(net, entry, target, mode, data)
            assert await reader.readexactly(len(data)) == data
            writer.close()
            await settled()
            assert not server.ACTIVE_CHANNEL_WRITERS
    run(scenario())


def test_socks_chain_preserves_destination_dns_failure():
    async def scenario():
        async with network() as net:
            class FailedRoute(server.ProxyDirect):
                async def open_connection(self, *args, **kwargs):
                    raise socket.gaierror(socket.EAI_NONAME, "controlled DNS failure")
            exit_port = await net.proxy([FailedRoute()])
            entry = await net.proxy([server.proxies_by_uri(f"socks5://127.0.0.1:{exit_port}")])
            reader, writer = await net.tcp(entry)
            writer.write(b"\x05\x01\x00")
            await writer.drain()
            assert await reader.readexactly(2) == b"\x05\x00"
            writer.write(b"\x05\x01\x00" + address("unused.test", 443))
            await writer.drain()
            assert await socks_reply(reader) == 4
            assert await reader.read() == b""
            await settled()
    run(scenario())


@pytest.mark.parametrize("status", [407, 403, 502])
def test_http_upstream_rejection_never_becomes_socks_success(status):
    async def scenario():
        async with network() as net:
            async def reject(reader, writer):
                await reader.readuntil(b"\r\n\r\n")
                writer.write(f"HTTP/1.1 {status} Rejected\r\nContent-Length: 0\r\n\r\n".encode())
                await writer.drain()
                writer.close()
            exit_port = await net.listen(reject)
            entry = await net.proxy([server.proxies_by_uri(f"http://127.0.0.1:{exit_port}")])
            reader, writer = await net.tcp(entry)
            writer.write(b"\x05\x01\x00")
            await writer.drain()
            assert await reader.readexactly(2) == b"\x05\x00"
            writer.write(b"\x05\x01\x00" + address("unused.test", 443))
            await writer.drain()
            assert await socks_reply(reader) != 0
            assert await reader.read() == b""
    run(scenario())


@pytest.mark.parametrize("partial", [b"", b"C", b"CONNE", b"\x05", b"\x05\x01", b"\x05\x01\x00\x05\x01\x00\x03\x05ab"])
def test_abandoned_handshake_does_not_break_next_client(partial):
    async def scenario():
        async with network() as net:
            proxy = await net.proxy()
            target = await net.listen(echo)
            _, abandoned = await net.tcp(proxy)
            abandoned.write(partial)
            await abandoned.drain()
            abandoned.close()
            await abandoned.wait_closed()
            reader, writer = await tunnel(net, proxy, target, "domain", b"healthy")
            assert await reader.readexactly(7) == b"healthy"
            writer.close()
            await settled()
            assert not server.ACTIVE_CHANNEL_WRITERS
    run(scenario())


@pytest.mark.parametrize("mode", ["domain", "http"])
def test_established_tunnel_survives_handshake_timeout(monkeypatch, mode):
    async def scenario():
        async with network() as net:
            target = await net.listen(echo)
            proxy = await net.proxy()
            reader, writer = await tunnel(net, proxy, target, mode)
            monkeypatch.setattr(server, "SOCKET_TIMEOUT", 0.05)
            await asyncio.sleep(0.2)
            writer.write(b"still-alive")
            await writer.drain()
            assert await reader.readexactly(11) == b"still-alive"
    run(scenario())


def test_socks_ipv6_destination():
    async def scenario():
        async with network() as net:
            try:
                target = await net.listen(echo, host="::1")
            except OSError as error:
                if error.errno in (errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL):
                    pytest.skip("IPv6 loopback unavailable")
                raise
            proxy = await net.proxy()
            reader, writer = await tunnel(net, proxy, target, "ipv6", b"ipv6", host="::1")
            assert await reader.readexactly(4) == b"ipv6"
    run(scenario())


BLACKHOLE_IPV6 = "2001:db8::1"


def resolve_dual_stack_with_blackholed_ipv6(loop, attempts):
    """Make "dual.test" resolve the way getaddrinfo orders a dual-stack name,
    IPv6 first, then IPv4 loopback. Connecting to the IPv6 address never
    completes, like a path that drops SYNs without any error; every other
    address connects normally."""
    original_getaddrinfo, original_connect = loop.getaddrinfo, loop.sock_connect

    async def getaddrinfo(host, port, *, family=0, type=0, proto=0, flags=0):
        if host != "dual.test":
            return await original_getaddrinfo(host, port, family=family, type=type,
                                              proto=proto, flags=flags)
        infos = [(socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
                  (BLACKHOLE_IPV6, int(port), 0, 0)),
                 (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "",
                  ("127.0.0.1", int(port)))]
        return [info for info in infos if family in (0, info[0])]

    async def sock_connect(sock, address):
        if address[0] == BLACKHOLE_IPV6:
            attempts.append(address)
            await asyncio.Event().wait()
        return await original_connect(sock, address)

    loop.getaddrinfo, loop.sock_connect = getaddrinfo, sock_connect


@pytest.mark.parametrize("hop", ["target", "upstream"])
def test_blackholed_ipv6_address_falls_back_to_ipv4(hop):
    """RFC 8305 Happy Eyeballs: a silently dropped IPv6 attempt must not hold
    the connection until the 60-second deadline. Covers both outbound hops:
    the direct connection to the target and the connection to an upstream proxy."""
    async def scenario():
        loop, attempts = asyncio.get_running_loop(), []
        resolve_dual_stack_with_blackholed_ipv6(loop, attempts)
        async with network() as net:
            target = await net.listen(echo)
            if hop == "target":
                proxy, host = await net.proxy(), "dual.test"
            else:
                exit_port = await net.proxy()
                proxy = await net.proxy([server.proxies_by_uri(f"socks5://dual.test:{exit_port}")])
                host = "127.0.0.1"
            started = loop.time()
            reader, writer = await asyncio.wait_for(
                tunnel(net, proxy, target, "domain", b"dual", host=host), 5)
            assert await reader.readexactly(4) == b"dual"
            assert loop.time() - started < 2
            assert attempts and attempts[0][0] == BLACKHOLE_IPV6
    run(scenario())


def test_happy_eyeballs_is_requested_only_from_loops_that_support_it():
    loop = asyncio.new_event_loop()
    try:
        assert server.happy_eyeballs(loop) == {"happy_eyeballs_delay": server.HAPPY_EYEBALLS_DELAY}
    finally:
        loop.close()
    assert server.happy_eyeballs(asyncio.AbstractEventLoop()) == {}


@pytest.mark.parametrize("hop", ["target", "upstream"])
def test_outbound_connections_work_under_uvloop(hop):
    """main() installs uvloop whenever it is importable, and uvloop accepts fewer
    create_connection options than asyncio. Covers success and a refused connect."""
    uvloop = pytest.importorskip("uvloop")

    async def scenario():
        async with network() as net:
            target = await net.listen(echo)
            remotes = []
            if hop == "upstream":
                remotes = [server.proxies_by_uri(f"socks5://127.0.0.1:{await net.proxy()}")]
            proxy = await net.proxy(remotes)
            reader, writer = await tunnel(net, proxy, target, "domain", b"loop")
            assert await reader.readexactly(4) == b"loop"
            with socket.socket() as unused:
                unused.bind(("127.0.0.1", 0))
                reader, writer = await net.tcp(proxy)
                writer.write(b"\x05\x01\x00")
                assert await reader.readexactly(2) == b"\x05\x00"
                writer.write(b"\x05\x01\x00" + address("127.0.0.1", unused.getsockname()[1]))
                assert await socks_reply(reader) != 0

    with asyncio.Runner(loop_factory=uvloop.new_event_loop) as runner:
        runner.run(asyncio.wait_for(scenario(), timeout=12))


def reset_after_handshake(loop, port, reset_sent):
    """Let outbound connects to port finish the TCP handshake, then hold them
    until the peer has reset the connection, so asyncio builds the transport on
    an already reset socket. A busy event loop or a flapping network path opens
    the same window between connect completion and transport setup."""
    original_connect = loop.sock_connect

    async def sock_connect(sock, address):
        await original_connect(sock, address)
        if address[1] == port:
            await reset_sent.wait()
            await asyncio.sleep(0.05)

    loop.sock_connect = sock_connect


def orphaned_transports(loop):
    """Descriptor numbers still registered to an open transport whose socket is closed."""
    return [fd for fd, transport in list(loop._transports.items())
            if not transport.is_closing()
            and transport.get_extra_info("socket").fileno() == -1]


@pytest.mark.parametrize("hop", ["target", "upstream"])
def test_reset_during_transport_setup_does_not_poison_descriptor(hop):
    """macOS rejects TCP_NODELAY on a socket the peer already reset, so asyncio
    fails while building the transport. CPython 3.15 then closes the socket but
    leaves the half-built transport registered for its descriptor number until
    the cyclic collector runs; any socket that reuses the number fails with
    "File descriptor N is used by transport". After a network change the live
    8082 proxy failed nearly every new connection this way until restarted.
    The collector is paused because only its timing hides the stale entry."""
    async def scenario():
        loop, reset_sent = asyncio.get_running_loop(), asyncio.Event()

        async def reset_on_accept(reader, writer):
            writer.get_extra_info("socket").setsockopt(
                socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            writer.transport.abort()
            reset_sent.set()

        async with network() as net:
            target = await net.listen(echo)
            reset_port = await net.listen(reset_on_accept)
            reset_after_handshake(loop, reset_port, reset_sent)
            if hop == "target":
                failing = healthy = await net.proxy()
                destination = reset_port
            else:
                exit_port = await net.proxy()
                failing = await net.proxy([server.proxies_by_uri(f"socks5://127.0.0.1:{reset_port}")])
                healthy = await net.proxy([server.proxies_by_uri(f"socks5://127.0.0.1:{exit_port}")])
                destination = target
            reader, writer = await net.tcp(failing)
            writer.write(b"\x05\x01\x00")
            await writer.drain()
            assert await reader.readexactly(2) == b"\x05\x00"
            writer.write(b"\x05\x01\x00" + address("127.0.0.1", destination, "ipv4"))
            await writer.drain()
            reply = await socks_reply(reader)
            if sys.platform == "darwin":
                assert reply == 1  # EINVAL from TCP_NODELAY: general failure
            assert reset_sent.is_set()
            assert not orphaned_transports(loop)
            for attempt in range(4):
                reader, writer = await tunnel(net, healthy, target, "ipv4", b"after%d" % attempt)
                assert await reader.readexactly(6) == b"after%d" % attempt

    collecting = gc.isenabled()
    gc.disable()
    try:
        run(scenario())
    finally:
        if collecting:
            gc.enable()


def test_builtin_echo_sends_socks_reply_before_payload():
    async def scenario():
        async with network() as net:
            proxy = await net.proxy()
            reader, writer = await tunnel(net, proxy, 1, "domain", b"echo", host="echo")
            assert await reader.readexactly(4) == b"echo"
            writer.close()
            await settled()
            assert not server.ACTIVE_CHANNEL_WRITERS
    run(scenario())
