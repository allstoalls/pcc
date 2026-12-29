"""CPython's ssl over pcc's _ssl and the system's OpenSSL: contexts, the
errors, handshakes in memory and over sockets, callbacks and sessions."""

import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = Path(__file__).with_name("ssl_module_program.py")


@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    directory = tmp_path_factory.mktemp("certificates")
    for name in ("localhost", "other"):
        subprocess.run(["openssl", "req", "-newkey", "rsa:2048", "-x509", "-nodes", "-days", "2",
                        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                        "-keyout", str(directory / f"{name}.key"), "-out", str(directory / f"{name}.pem")],
                       check=True, timeout=30, capture_output=True)
    subprocess.run(["openssl", "pkey", "-in", str(directory / "localhost.key"), "-aes256", "-passout", "pass:sesame",
                    "-out", str(directory / "secret.key")], check=True, timeout=30, capture_output=True)
    return directory


@pytest.mark.integration
# The program's loader refuses OpenSSL on Linux: libssl needs libcrypto, which
# needs C functions pcc's C library lacks. Windows opens no OpenSSL either.
@pytest.mark.pcc_gate(platforms=("darwin",))
def test_program_matches_cpython(tmp_path, certificates, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))

    def run(*command):
        result = subprocess.run([*command, str(certificates), str(tmp_path)], cwd=tmp_path, capture_output=True,
                                text=True,
                                timeout=60)
        return result.returncode, result.stdout, result.stderr

    expected = run(sys.executable, "-B", str(main))
    assert expected[0] == 0, expected[2]
    assert run(str(binary)) == expected
