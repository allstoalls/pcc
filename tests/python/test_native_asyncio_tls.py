"""TLS servers and clients of asyncio against CPython's.

The tests use an explicitly pinned pcc-native-tls-v1 provider that has the
server and the client operations; see pcc/stdlib/ssl.py.
"""
import os
import socket
import ssl
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline import compile_python

HERE = Path(__file__).parent

SERVER = '''
import asyncio
import os
import ssl

DIRECTORY = os.environ["TEST_CERTIFICATES"]


async def answer(reader, writer):
    writer.write(b"got " + await reader.readline())
    writer.close()


async def main():
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    try:
        context.load_cert_chain(os.path.join(DIRECTORY, "missing.pem"))
    except FileNotFoundError:
        print("no such certificate")
    context.load_cert_chain(os.path.join(DIRECTORY, "localhost.pem"), os.path.join(DIRECTORY, "localhost.key"))
    if os.environ["TEST_MODE"] == "client certificate":
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_verify_locations(os.path.join(DIRECTORY, "other.pem"))
    if os.environ["TEST_MODE"] == "wrong key":
        context.load_cert_chain(os.path.join(DIRECTORY, "localhost.pem"), os.path.join(DIRECTORY, "other.key"))
    try:
        server = await asyncio.start_server(answer, "127.0.0.1", 0, ssl=context)
    except ssl.SSLError as error:
        print("refused:", str(error).split("/")[0])
        return
    print(server.sockets[0].getsockname()[1], flush=True)
    async with server:
        await asyncio.to_thread(input)


asyncio.run(main())
'''


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    directory = tmp_path_factory.mktemp("certificates")
    for name in ("localhost", "other"):
        subprocess.run(["openssl", "req", "-newkey", "rsa:2048", "-x509", "-nodes", "-days", "2",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-keyout", str(directory / f"{name}.key"), "-out", str(directory / f"{name}.pem")],
                       check=True, timeout=30, capture_output=True)
    return directory


@pytest.mark.integration
@pytest.mark.pcc_gate(env="PCC_TLS_PROVIDER_LIBRARY")
def test_tls_program_matches_cpython(tmp_path, certificates, pcc_runtime_archive, monkeypatch):
    monkeypatch.setenv("TEST_CERTIFICATES", str(certificates))
    main = tmp_path / "program.py"
    main.write_text((HERE / "asyncio_tls_program.py").read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, expected.stderr)


def _ask(port, context, **options):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
        with context.wrap_socket(raw, **options) as channel:
            channel.sendall(b"a line\n")
            answer = channel.recv(100)
            assert channel.recv(100) == b""
            return answer, channel.selected_alpn_protocol()


@pytest.mark.integration
@pytest.mark.pcc_gate(env="PCC_TLS_PROVIDER_LIBRARY")
def test_tls_server_answers_cpython_clients(tmp_path, certificates, pcc_runtime_archive, monkeypatch):
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    source, binary = tmp_path / "server.py", tmp_path / "server.bin"
    source.write_text(SERVER, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, TEST_CERTIFICATES=str(certificates))

    def context():
        return ssl.create_default_context(cafile=str(certificates / "localhost.pem"))

    def serve(mode, exchange):
        with subprocess.Popen([str(binary)], env=dict(environment, TEST_MODE=mode), stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
            killer = threading.Timer(60, process.kill)
            killer.start()
            try:
                assert process.stdout.readline() == "no such certificate\n"
                exchange(int(process.stdout.readline()))
            finally:
                output, errors = process.communicate("\n")
                killer.cancel()
            assert (process.returncode, output, errors) == (0, "", "")

    def plain(port):
        assert _ask(port, context(), server_hostname="localhost") == (b"got a line\n", None)
        unnamed = context()
        unnamed.check_hostname = False
        assert _ask(port, unnamed) == (b"got a line\n", None)
        web = context()
        web.set_alpn_protocols(["h2", "http/1.1"])
        assert _ask(port, web, server_hostname="localhost") == (b"got a line\n", "http/1.1")
        for version in (ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3):
            fixed = context()
            fixed.minimum_version = fixed.maximum_version = version
            assert _ask(port, fixed, server_hostname="localhost")[0] == b"got a line\n"

    def with_certificate(port):
        with pytest.raises(OSError):
            _ask(port, context(), server_hostname="localhost")
        known = context()
        known.load_cert_chain(certificates / "other.pem", certificates / "other.key")
        assert _ask(port, known, server_hostname="localhost")[0] == b"got a line\n"

    serve("plain", plain)
    serve("client certificate", with_certificate)
    for mode, changed, message in (
            ("wrong key", {}, "refused: the TLS provider cannot use the certificate '"),
            ("plain", {"PCC_TLS_PROVIDER_LIBRARY": ""},
             "refused: native TLS requires PCC_TLS_PROVIDER_LIBRARY and PCC_TLS_PROVIDER_SHA256")):
        result = subprocess.run([str(binary)], env=dict(environment, TEST_MODE=mode, **changed),
                                capture_output=True, text=True, timeout=60)
        assert (result.returncode, result.stdout, result.stderr) == (
            0, f"no such certificate\n{message}\n", "")
