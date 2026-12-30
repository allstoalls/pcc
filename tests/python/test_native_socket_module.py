"""CPython's socket over pcc's _socket: conversions, errors, name service."""

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
STDLIB = HERE.parent.parent / "pcc" / "stdlib"


def test_darwin_inet_rules_leave_strict_conversion_unchanged():
    spec = importlib.util.spec_from_file_location("_socket_inet", STDLIB / "_socket_inet.py")
    inet = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inet)
    assert inet.read_ipv4(b"010.0.0.1") is None
    assert inet.read_ipv4(b"010.0.0.1", True) == bytes((10, 0, 0, 1))
    assert inet.read_loose(b"010.0.0.1", darwin=True) == bytes((8, 0, 0, 1))
    assert inet.read_ipv4(b"1.2..4", True) is None
    assert inet.read_ipv6(b"00000::ffff:001.2.3.4") is None
    assert inet.read_ipv6(b"00000::ffff:001.2.3.4", True) == bytes(10) + b"\xff\xff\1\2\3\4"
    assert inet.read_ipv6(b"11111::", True) is None
    assert inet.read_loose(b"0x.1", darwin=True) == b"\0\0\0\1"
    assert inet.read_loose(b"1.0x", darwin=True) is None
    assert inet.read_loose(b"4294967297") is None
    assert inet.read_loose(b"4294967297", darwin=True) == b"\0\0\0\1"
    assert inet.read_loose(b"1.4294967297", darwin=True) is None
    assert inet.read_loose(b"18446744073709551617.2.3.4", darwin=True) == b"\1\2\3\4"


def _compile(name, folder, archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = folder / "program.py"
    main.write_text((HERE / name).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = folder / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(archive))
    return main, binary


def _run(command, folder):
    result = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=60)
    return result.returncode, result.stdout, result.stderr


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # Windows numbers its errors differently
def test_module_functions_match_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    main, binary = _compile("socket_module_program.py", tmp_path, pcc_runtime_archive, monkeypatch)
    expected = _run([sys.executable, "-B", str(main)], tmp_path)
    assert expected[0] == 0, expected[2]
    assert _run([str(binary)], tmp_path) == expected


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin", "linux"))  # Windows asks its own resolver
def test_resolver_gives_the_same_compiled(tmp_path, pcc_runtime_archive, monkeypatch):
    """The resolver of Linux programs, against files and a name server of the
    program's own. It is plain Python, so CPython runs it too."""
    main, binary = _compile("socket_names_program.py", tmp_path, pcc_runtime_archive, monkeypatch)
    for name in ("_socket_inet.py", "_socket_names.py"):
        shutil.copy(STDLIB / name, tmp_path / name)
    files = tmp_path / "etc"
    files.mkdir()
    expected = _run([sys.executable, "-B", str(main), str(files)], tmp_path)
    assert expected[0] == 0, expected[2]
    assert _run([str(binary), str(files)], tmp_path) == expected


HOSTS = """\
127.0.0.1 localhost
::1 localhost ip6-localhost
10.1.1.1 dup a
10.1.1.1 dup b
::ffff:10.2.2.2 mapped
fe80::5 six
"""
# What the GNU C library 2.41 gives gethostbyname_ex() for these lines.
IPV4_OF = {
    "localhost": ("localhost", ["ip6-localhost"], ["127.0.0.1", "127.0.0.1"]),
    "ip6-localhost": ("localhost", ["ip6-localhost"], ["127.0.0.1"]),
    "dup": ("dup", ["a", "b"], ["10.1.1.1", "10.1.1.1"]),
    "mapped": ("mapped", [], ["10.2.2.2"]),
}


@pytest.mark.parametrize("name", [*IPV4_OF, "six"])
def test_the_hosts_file_answers_as_in_the_gnu_c_library(name, tmp_path, monkeypatch):
    """Lines may repeat an address, and IPv6 lines can answer for IPv4."""
    for module in ("_socket_inet", "_socket_names"):
        spec = importlib.util.spec_from_file_location(module, STDLIB / (module + ".py"))
        loaded = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, module, loaded)
        spec.loader.exec_module(loaded)
    (tmp_path / "hosts").write_text(HOSTS)
    (tmp_path / "resolv.conf").write_text("nameserver 127.0.0.1\n")
    monkeypatch.setattr(loaded, "FOLDER", str(tmp_path) + "/")
    found = loaded._hosts_entry(name.encode(), (loaded.INET,))
    if name == "six":
        assert found is None
        return
    canonical, aliases, addresses = found
    assert (canonical.decode(), [item.decode() for item in aliases],
            [".".join(map(str, packed)) for _, packed in addresses]) == IPV4_OF[name]
