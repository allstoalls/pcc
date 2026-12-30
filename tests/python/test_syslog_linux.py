"""syslog of a static Linux program writes to the logger's socket itself."""
import _socket
import importlib.util
import os
import re
import socket
import subprocess
from pathlib import Path

import pytest

_MODULE = Path(__file__).resolve().parents[2] / "pcc" / "stdlib" / "_syslog_linux.py"
_STAMP = rb"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) [ 123]\d \d\d:\d\d:\d\d "

pytestmark = pytest.mark.pcc_gate(platforms=("darwin", "linux"))


@pytest.fixture
def port(monkeypatch, tmp_path):
    monkeypatch.setattr(_socket, "SOCK_CLOEXEC", getattr(_socket, "SOCK_CLOEXEC", 0), raising=False)
    spec = importlib.util.spec_from_file_location("pcc_syslog_linux", _MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.chdir(tmp_path)  # the path of a socket is short
    module._PATH = "log"
    yield module
    module.close_log()


def _listener(kind):
    listener = socket.socket(socket.AF_UNIX, kind)
    listener.bind("log")
    listener.settimeout(10)
    return listener


def test_messages_have_the_form_of_glibc(port, capfd):
    with _listener(socket.SOCK_DGRAM) as logger:
        port.open_log(b"name", 1 | 32, 2 << 3)
        port.write_log(3, b"100% %s sent")
        port.write_log(6 | 19 << 3, b"second")
        port.write_log(1 << 20 | 5, b"third")
        port.open_log(None, 0, 1 << 3)
        port.write_log(7, b"fourth")
        texts = [logger.recv(1000) for _ in range(5)]
    own = rb"name\[%d\]: " % os.getpid()
    for text, (priority, rest) in zip(texts, (
            (19, own + rb"100% %s sent"), (158, own + b"second"),
            (19, own + rb"syslog: unknown facility/priority: 100005"), (21, own + b"third"), (15, rb"[^/]*: fourth"))):
        assert re.fullmatch(rb"<%d>" % priority + _STAMP + rest, text), text
    assert capfd.readouterr().err.splitlines()[0] == f"name[{os.getpid()}]: 100% %s sent"


def test_the_mask_and_a_missing_logger_drop_messages(port):
    assert port.set_mask(0) == 0xFF and port.set_mask(1 << 3) == 0xFF and port.set_mask(0) == 1 << 3
    port.write_log(3, b"nobody listens")
    with _listener(socket.SOCK_DGRAM) as logger:
        port.write_log(4, b"masked")
        port.write_log(3, b"sent")
        assert logger.recv(1000).endswith(b": sent")
    os.unlink("log")
    with _listener(socket.SOCK_DGRAM) as logger:
        port.write_log(3, b"after a restart")
        assert logger.recv(1000).endswith(b": after a restart")


def test_a_stream_ends_each_message_with_a_null(port):
    with _listener(socket.SOCK_STREAM) as logger:
        logger.listen(1)
        port.write_log(3, b"one")
        port.write_log(3, b"two")
        connection, _ = logger.accept()
        with connection:
            connection.settimeout(10)
            data = b""
            while data.count(b"\0") < 2:
                data += connection.recv(1000)
    assert [part.rpartition(b": ")[2] for part in data.split(b"\0")] == [b"one", b"two", b""]


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",))
def test_a_program_writes_its_messages(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, binary = tmp_path / "program.py", tmp_path / "program"
    source.write_text("""import syslog
syslog.openlog("name", syslog.LOG_PID | syslog.LOG_PERROR, syslog.LOG_MAIL)
syslog.syslog(syslog.LOG_ERR, "100% sent")
syslog.closelog()
""")
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0 and ran.stdout == ""
    assert re.fullmatch(r"name\[\d+\]: 100% sent\n", ran.stderr), ran.stderr
