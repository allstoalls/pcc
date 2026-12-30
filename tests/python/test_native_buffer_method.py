"""A Python class's __buffer__ (PEP 688) and views of an array's characters."""

import os
import subprocess
import sys

import pytest

PROGRAM = r'''
class Exporter:
    def __init__(self, data):
        self.data = data

    def __buffer__(self, flags):
        return memoryview(self.data)


class Child(Exporter):
    pass


class Wrong:
    def __buffer__(self, flags):
        return b"x"


class Failing:
    def __buffer__(self, flags):
        raise BufferError("not now")


class Plain:
    pass


class Swapped(Exporter):
    pass


def replace(self, flags):
    print("replacement", self.data)
    return memoryview(b"after")


class Static:
    @staticmethod
    def __buffer__(flags):
        print("static")
        return memoryview(b"static")


live = Swapped(b"before")
for i in range(3):
    print(memoryview(live).tobytes())
Swapped.__buffer__ = replace
print(memoryview(live).tobytes(), memoryview(Static()).tobytes())


def show(function):
    try:
        print(repr(function()))
    except Exception as error:
        print(type(error).__name__, error)


e = Exporter(b"hello")
view = memoryview(e)
print(view.tobytes(), len(view), view.readonly, view[1], view[1:3].tobytes())
print(bytes(e), bytearray(e), bytes(Child(b"child")), str(e, "ascii"))
data = bytearray(b"abc")
view = memoryview(Child(data))
view[0] = 90
print(data, view.readonly)
show(lambda: data.append(1))
view.release()
data.append(1)
print(data, memoryview(b"0123456789")[::3].tobytes())
print(bytes(Exporter(memoryview(b"0123456789")[::3])))
for kind in (memoryview, bytes, bytearray):
    show(lambda: kind(Wrong()))
    show(lambda: kind(Failing()))
show(lambda: memoryview(Plain()))
show(lambda: bytes(Plain()))
with open("out.bin", "wb") as out:
    print(out.write(e))
    show(lambda: out.write(Plain()))
with open("out.bin", "rb") as source:
    print(source.read())
'''


@pytest.mark.integration
def test_buffer_method_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    main = tmp_path / "program.py"
    main.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], cwd=tmp_path,
                              capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    python_program_compiler(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout.splitlines() == expected.stdout.splitlines()
