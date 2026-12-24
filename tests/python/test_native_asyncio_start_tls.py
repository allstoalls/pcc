"""Client upgrades per https://docs.python.org/3/library/asyncio-stream.html#asyncio.StreamWriter.start_tls.

The integration test uses an explicitly pinned pcc-native-tls-v1 provider.
A CPython loopback peer acts as the independent TLS reference.
"""
import os
import socket
import ssl
import subprocess
import sys
import threading
import time

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.stdlib import ssl as native_ssl
from tests.python.test_native_asyncio_taskgroup import model


def test_native_tls_requires_peer_and_hostname_checks():
    context = native_ssl.create_default_context(cafile="/test/ca.pem")
    assert context.cafile == "/test/ca.pem"
    assert context.verify_mode == native_ssl.CERT_REQUIRED and context.check_hostname
    with pytest.raises(ValueError):
        context._start_tls(0, "")
    context.check_hostname = False
    with pytest.raises(NotImplementedError, match="hostname verification"):
        context._start_tls(0, "localhost")
    context.check_hostname = True
    context.verify_mode = native_ssl.CERT_NONE
    with pytest.raises(NotImplementedError, match="peer"):
        context._start_tls(0, "localhost")


class _Session:
    """A TLS session whose steps say what they wait for: 1 to read, 2 to write."""

    def __init__(self, handshake=(0,), reads=(), writes=(), shutdown=(0,)):
        self.steps = {"handshake": list(handshake), "read": list(reads), "write": list(writes),
                      "shutdown": list(shutdown)}
        self.written = []
        self.closed = False

    def _next(self, name):
        step = self.steps[name].pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def handshake(self):
        return self._next("handshake")

    def read(self, size):
        return self._next("read")

    def write(self, data, offset):
        self.written.append((data, offset))
        want = self._next("write")
        return want, 0 if want else len(data) - offset

    def shutdown(self):
        return self._next("shutdown")

    def close(self):
        self.closed = True


class _Protocol:
    def __init__(self):
        self.events = []

    def connection_made(self, transport):
        self.events.append("made")

    def data_received(self, data):
        self.events.append(data)

    def eof_received(self):
        self.events.append("eof")

    def connection_lost(self, exc):
        self.events.append(("lost", repr(exc)))


async def _tls_transport(model, session, **options):
    from pcc.stdlib.asyncio import sslproto

    class Context:
        def _start_tls(self, fd, hostname):
            return session

    here, peer = socket.socketpair()
    here.setblocking(False)
    protocol = _Protocol()
    loop = model.get_running_loop()
    waiter = loop.create_future()
    transport = sslproto.TLSTransport(loop, here, protocol, Context(), waiter,
                                      server_hostname="localhost", **options)
    # The loop would report the socket ready at once; the test decides.
    loop._scan = lambda timeout: time.sleep(0.001)
    return loop, here.fileno(), peer, protocol, waiter, transport


def test_tls_waiters_share_readiness_and_retry_identical_bytes(model):
    # A read that needs to write while a write needs to read.
    async def main():
        session = _Session(reads=[(2, b""), (1, b""), (1, b"")], writes=[1, 1, 0, 0])
        loop, fd, peer, protocol, waiter, transport = await _tls_transport(model, session)
        await waiter
        await model.sleep(0)
        assert protocol.events == ["made"]
        transport.write(b"first")
        transport.write(b"second")
        assert fd in loop._writers and fd in loop._readers
        assert transport.get_write_buffer_size() == 11
        loop._readers[fd]._run()
        assert session.written == [(b"first", 0)] * 2
        assert fd in loop._writers and fd in loop._readers
        loop._writers[fd]._run()
        assert fd not in loop._writers and fd in loop._readers
        loop._readers[fd]._run()
        assert session.written == [(b"first", 0)] * 3 + [(b"second", 0)]
        assert transport.get_write_buffer_size() == 0
        transport.abort()
        transport.abort()
        await model.sleep(0)
        assert session.closed and fd not in loop._readers and fd not in loop._writers
        assert protocol.events == ["made", ("lost", "None")]
        peer.close()
    model.run(main())


def test_tls_handshake_data_and_shutdown(model):
    async def main():
        # Data that the session already holds needs no readiness of the socket.
        session = _Session(handshake=[1, 2, 0], reads=[(0, b"one"), (0, b"two"), (0, b"")], shutdown=[1, 0])
        loop, fd, peer, protocol, waiter, transport = await _tls_transport(model, session)
        await model.sleep(0)
        assert fd in loop._readers and fd not in loop._writers and not waiter.done()
        loop._readers[fd]._run()
        assert fd not in loop._readers and fd in loop._writers
        loop._writers[fd]._run()
        await waiter
        for _ in range(4):
            await model.sleep(0)
        # The end of the stream closes; the shutdown waits for the peer.
        # What has arrived comes in one piece, as with CPython's SSLProtocol.
        assert protocol.events == ["made", b"onetwo", "eof"]
        assert transport.is_closing() and not session.closed
        loop._readers[fd]._run()
        await model.sleep(0)
        assert protocol.events[-1] == ("lost", "None") and session.closed
        peer.close()
    model.run(main())


@pytest.mark.parametrize("ending", ["error", "timeout", "shutdown"])
def test_tls_failures_reach_the_waiter_and_the_protocol(model, ending):
    async def main():
        steps = {"error": {"handshake": [native_ssl.SSLError("refused")]}, "timeout": {"handshake": [1]},
                 "shutdown": {"reads": [(1, b"")], "shutdown": [1]}}[ending]
        session = _Session(**steps)
        loop, fd, peer, protocol, waiter, transport = await _tls_transport(
            model, session, ssl_handshake_timeout=0.02, ssl_shutdown_timeout=0.02)
        if ending == "shutdown":
            await waiter
            transport.close()
            await model.sleep(0.05)
            assert protocol.events == ["made", ("lost", "TimeoutError('SSL shutdown timed out')")]
        else:
            with pytest.raises(native_ssl.SSLError if ending == "error" else ConnectionAbortedError):
                await waiter
            await model.sleep(0)
            # The protocol was never connected.
            assert protocol.events == []
        assert session.closed and fd not in loop._readers and fd not in loop._writers
        peer.close()
    model.run(main())


CLIENT = '''
import asyncio
import os
import ssl

async def main():
    mode = os.environ["TEST_MODE"]
    port = int(os.environ["TEST_PORT"])
    hostname = "wrong.test" if mode == "name" else "localhost"
    context = ssl.create_default_context(cafile=os.environ["TEST_CA"])
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"upgrade")
    await writer.drain()
    assert await reader.readexactly(1) == b"S"
    try:
        if mode == "cancel":
            task = asyncio.create_task(writer.start_tls(context, server_hostname=hostname))
            await asyncio.sleep(0.05)
            task.cancel()
            await task
        else:
            timeout = 0.1 if mode == "timeout" else 5.0
            await writer.start_tls(context, server_hostname=hostname, ssl_handshake_timeout=timeout,
                                   ssl_shutdown_timeout=0.15 if mode == "shutdown" else 5.0)
    except ssl.SSLCertVerificationError:
        print("certificate rejected")
    except ssl.SSLError:
        print("provider rejected")
    except ConnectionAbortedError as error:
        print(error)
    except asyncio.CancelledError:
        print("cancelled")
    else:
        assert mode in ("ok", "shutdown")
        writer.write(b"x" * 80000)
        await writer.drain()
        assert await reader.readexactly(1) == b"a"
        assert await reader.readexactly(4) == b"bcde"
        print("upgraded")
        writer.close()
    assert writer.is_closing()
    try:
        await writer.wait_closed()
    except ssl.SSLCertVerificationError:
        print("verification error on close")
    except (TimeoutError, ConnectionAbortedError) as error:
        print("on close", type(error).__name__, error)

asyncio.run(main())
'''


def _exchange(command, context, ca, mode):
    errors = []
    with socket.socket() as listener:
        listener.settimeout(10)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)

        def serve():
            try:
                with listener.accept()[0] as sock:
                    sock.settimeout(5)
                    assert sock.recv(7, socket.MSG_WAITALL) == b"upgrade"
                    sock.sendall(b"S")
                    if mode in ("timeout", "cancel", "digest"):
                        while sock.recv(4096):
                            pass
                        return
                    with context.wrap_socket(sock, server_side=True) as channel:
                        assert mode in ("ok", "shutdown")
                        data = b""
                        while len(data) < 80000:
                            block = channel.recv(16384)
                            assert block
                            data += block
                        assert data == b"x" * 80000
                        channel.sendall(b"abcde")
                        if mode == "shutdown":
                            # Keep the TCP connection open without replying to close_notify.
                            time.sleep(0.5)
                        else:
                            channel.unwrap().close()
            except ssl.SSLError as error:
                if mode not in ("name", "trust"):
                    errors.append(error)
            except BaseException as error:
                errors.append(error)

        peer = threading.Thread(target=serve)
        peer.start()
        env = dict(os.environ, TEST_MODE=mode, TEST_CA=str(ca),
                   TEST_PORT=str(listener.getsockname()[1]))
        if mode == "digest":
            env["PCC_TLS_PROVIDER_SHA256"] = "0" * 64
        try:
            result = subprocess.run(command, env=env, timeout=15, capture_output=True)
        finally:
            peer.join(11)
        assert result.returncode == 0, (mode, result.stdout, result.stderr)
        assert not peer.is_alive() and not errors, (mode, errors)
        return result.stdout, result.stderr


@pytest.mark.integration
@pytest.mark.pcc_gate(env="PCC_TLS_PROVIDER_LIBRARY")
def test_native_start_tls_matches_cpython(tmp_path, pcc_runtime_archive):
    assert os.environ.get("PCC_TLS_PROVIDER_LIBRARY")
    assert os.environ.get("PCC_TLS_PROVIDER_SHA256")
    source = tmp_path / "client.py"
    binary = tmp_path / "client"
    source.write_text(CLIENT)
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ca = tmp_path / "ca.pem"
    other = tmp_path / "other.pem"
    for cert in (ca, other):
        subprocess.run(["openssl", "req", "-newkey", "rsa:2048", "-x509", "-nodes",
                        "-days", "1", "-subj", "/CN=localhost", "-addext",
                        "subjectAltName=DNS:localhost", "-keyout", str(cert) + ".key",
                        "-out", str(cert)], check=True, timeout=15, capture_output=True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(ca, str(ca) + ".key")
    for mode in ("ok", "name", "trust", "shutdown"):
        root = other if mode == "trust" else ca
        reference = _exchange([sys.executable, str(source)], context, root, mode)
        assert _exchange([str(binary)], context, root, mode) == reference
    # CPython reports the lost connection to wait_closed() since 3.15.3.
    late = b"SSL handshake is taking longer than 0.1 seconds: aborting the connection\n"
    for mode, expected in (("timeout", late + b"on close ConnectionAbortedError " + late),
                           ("cancel", b"cancelled\n"), ("digest", b"provider rejected\n")):
        if mode != "digest" and sys.version_info >= (3, 15, 3):
            assert _exchange([sys.executable, str(source)], context, ca, mode) == (expected, b"")
        assert _exchange([str(binary)], context, ca, mode) == (expected, b"")
