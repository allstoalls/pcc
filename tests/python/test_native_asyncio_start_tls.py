"""Client upgrades per https://docs.python.org/3/library/asyncio-stream.html#asyncio.StreamWriter.start_tls.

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
        print("connection rejected")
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
                    if mode in ("timeout", "cancel"):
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
        try:
            result = subprocess.run(command, env=env, timeout=15, capture_output=True)
        finally:
            peer.join(11)
        assert result.returncode == 0, (mode, result.stdout, result.stderr)
        assert not peer.is_alive() and not errors, (mode, errors)
        return result.stdout, result.stderr


@pytest.mark.integration
# The program's loader refuses OpenSSL on Linux: libssl needs libcrypto, which
# needs C functions pcc's C library lacks. Windows opens no OpenSSL either.
@pytest.mark.pcc_gate(platforms=("darwin",))
def test_native_start_tls_matches_cpython(tmp_path, pcc_runtime_archive):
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
                           ("cancel", b"cancelled\n")):
        if sys.version_info >= (3, 15, 3):
            assert _exchange([sys.executable, str(source)], context, ca, mode) == (expected, b"")
        assert _exchange([str(binary)], context, ca, mode) == (expected, b"")
