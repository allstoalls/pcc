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


def test_tls_waiters_share_readiness_and_retry_identical_bytes(monkeypatch):
    # Model a read that needs to write while a write needs to read.
    from pcc.stdlib import asyncio as streams

    loop = streams._Loop()
    monkeypatch.setattr(streams, "_current_loop", lambda: loop)
    monkeypatch.setattr(streams, "_fd_set_nonblocking", lambda fd: None)
    monkeypatch.setattr(streams, "_fd_sockname", lambda fd: None)
    monkeypatch.setattr(streams, "_fd_peername", lambda fd: None)
    closed = []
    monkeypatch.setattr(streams, "_fd_close", closed.append)
    transport = streams._SocketTransport(41, streams._Socket(41))
    writes = []

    class Session:
        def write(self, data, offset):
            writes.append((data, offset))
            if len(writes) < 3:
                return len(writes), 0
            return 0, len(data) - offset

        def close(self):
            closed.append("session")

    transport._tls = Session()
    reading = loop.create_future()
    transport._tls_read_want = 2
    transport._tls_wait_read(reading)
    transport.write(b"first")
    transport.write(b"second")
    assert 41 in loop._writers and 41 in loop._readers
    loop._readers[41]._run()
    assert 41 in loop._writers and 41 not in loop._readers
    assert not reading.done()
    loop._writers[41]._run()
    assert reading.done()
    assert 41 not in loop._writers and 41 not in loop._readers
    assert writes == [(b"first", 0)] * 3 + [(b"second", 0)]
    assert transport.get_write_buffer_size() == 0
    transport.abort()
    transport.abort()
    assert closed == ["session", 41]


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
    except TimeoutError:
        print("timed out")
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
    except TimeoutError:
        if mode == "shutdown":
            print("shutdown timed out")
        else:
            assert mode == "timeout"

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
    for mode in ("ok", "name", "trust"):
        root = other if mode == "trust" else ca
        reference = _exchange([sys.executable, str(source)], context, root, mode)
        assert _exchange([str(binary)], context, root, mode) == reference
    for mode, expected in (("shutdown", b"upgraded\nshutdown timed out"),
                           ("timeout", b"timed out"), ("cancel", b"cancelled"),
                           ("digest", b"provider rejected")):
        assert _exchange([str(binary)], context, ca, mode) == (expected + b"\n", b"")
