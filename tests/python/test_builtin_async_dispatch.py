"""Builtins aiter and anext use special-method lookup, not attribute reads."""
import subprocess
import sys

import pytest


PROGRAM = """\
class IterSlot:
    def __get__(self, obj, cls):
        print("iter slot", obj is it, cls is Iterator)
        return lambda: obj

class NextSlot:
    def __get__(self, obj, cls):
        print("next slot", obj is it, cls is Iterator)
        return obj.value

class Iterator:
    __aiter__ = IterSlot()
    __anext__ = NextSlot()

    async def value(self):
        return 41

class WithClass:
    @classmethod
    def __aiter__(cls):
        return cls()

    @staticmethod
    async def __anext__():
        raise StopAsyncIteration

class Bad:
    __module__ = "elsewhere"
    def __aiter__(self):
        return 1

class BrokenSlot:
    def __get__(self, obj, cls):
        raise AttributeError("broken slot")

class Broken:
    __aiter__ = BrokenSlot()
    __anext__ = BrokenSlot()

class Callback:
    def __aiter__(self):
        raise AttributeError("iterator callback")

    def __anext__(self):
        raise AttributeError("next callback")

def complete(waited):
    try:
        waited.send(None)
    except StopIteration as stop:
        print(stop.value)

def failed(operation, item):
    try:
        operation(item)
    except (AttributeError, TypeError) as exc:
        print(type(exc).__name__, str(exc))

it = Iterator()
it.__aiter__ = None
it.__anext__ = None
print(aiter(it) is it)
complete(anext(it))
first = aiter
step = anext
print(first(it) is it)
complete(step(it))
complete(anext(aiter(WithClass()), 17))
failed(aiter, Bad())
failed(aiter, 1)
failed(anext, 1)

class Live:
    def __aiter__(self):
        return self

    async def __anext__(self):
        print("old")
        return 10


async def changed(self):
    print("changed")
    raise StopAsyncIteration


live = Live()
pending = anext(live)
Live.__anext__ = changed
complete(pending)
complete(anext(live, 20))
complete(anext(live, 21))
Live.__anext__ = NextSlot()
live.value = it.value
complete(anext(live))
failed(aiter, Broken())
failed(anext, Broken())
failed(aiter, Callback())
failed(anext, Callback())
"""


def execute(tmp_path, *command):
    result = subprocess.run(command, cwd=tmp_path, capture_output=True, timeout=30, text=True)
    assert (result.returncode, result.stderr) == (0, ""), result.stdout + result.stderr
    return result.stdout


def test_direct_anext_uses_one_owned_operand_and_respects_rebinding():
    from tests.python.test_shared_call_binding import _emit, _function

    direct = _function(_emit("def probe(source):\n    return anext(source)\n"))
    assert direct.count("@py_builtin_anext(") == 1
    assert "@py_tuple_new(" not in direct
    shadow = _function(_emit("def probe(anext, source):\n    return anext(source)\n"))
    assert "@py_builtin_anext(" not in shadow
    assert "@py_obj_call_" in shadow


def test_builtin_async_reference(tmp_path):
    rows = execute(tmp_path, sys.executable, "-B", "-c", PROGRAM).splitlines()
    assert rows[:8] == ["iter slot True True", "True", "next slot True True", "41"] * 2
    assert rows[8:10] == [
        "17", "TypeError elsewhere.Bad.__aiter__() must return an async iterator, not int",
    ]
    assert rows[12:20] == ["old", "10", "changed", "20", "changed", "21", "next slot False False", "41"]
    assert rows[-4:] == [
        "AttributeError object Broken does not have __aiter__ method",
        "AttributeError object Broken does not have __anext__ method",
        "AttributeError iterator callback", "AttributeError next callback",
    ]


@pytest.mark.integration
def test_async_dispatch_matches_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "app.py"
    source.write_text(PROGRAM)
    exe = tmp_path / "program"
    expected = execute(tmp_path, sys.executable, "-B", str(source))
    python_program_compiler(str(source), str(exe), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    assert execute(tmp_path, str(exe)) == expected
