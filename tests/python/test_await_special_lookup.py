"""Await expressions use the type protocol and take an iterator directly."""

import subprocess
import sys


PROGRAM = """
class OnlyNext:
    def __next__(self):
        raise StopIteration(17)


class Next(OnlyNext):
    def __iter__(self):
        raise AssertionError("await called __iter__")


class Wait:
    def __init__(self, result):
        self.result = result

    def __await__(self):
        return self.result


class Reject:
    def __get__(self, obj, owner):
        raise LookupError("binding")


class Broken:
    __await__ = Reject()


class Missing:
    pass


async def test(obj):
    try:
        print("answer", await obj)
    except (TypeError, LookupError) as error:
        print(type(error).__name__, str(error))


def drive(obj):
    task = test(obj)
    try:
        print("pause", task.send(None))
        task.send(None)
    except StopIteration:
        pass


def replacement(self):
    yield 3
    return "replaced"


def run():
    ok = Wait(OnlyNext())
    ok.__await__ = lambda: iter(())
    drive(ok)
    drive(Wait(Next()))
    drive(Wait(iter((5,))))
    drive(Wait([]))
    drive(Wait(1))
    drive(Broken())
    bad = Missing()
    bad.__await__ = lambda: iter(())
    drive(bad)
    Wait.__await__ = replacement
    drive(ok)


run()
"""


def test_await_uses_type_and_next_slot(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "await_slot.py"
    binary = tmp_path / "await_slot"
    source.write_text(PROGRAM)
    oracle = subprocess.run([sys.executable, "-I", "-S", str(source)], check=True,
                            capture_output=True, text=True, timeout=15)
    lines = oracle.stdout.splitlines()
    assert lines[:4] == ["answer 17", "answer 17", "pause 5", "answer None"]
    assert "LookupError binding" in lines
    assert lines[-2:] == ["pause 3", "answer replaced"]
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
    assert (native.returncode, native.stdout, native.stderr) == (0, oracle.stdout, oracle.stderr)
