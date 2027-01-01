"""Functions that another function imports: as a value, each is the one object of the module that defines it."""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

CLIENT = """
SIZE = 7


def made():
    print("made")
    return [1]


def plain(a, b=2):
    return a + b


def sized(*, size: int = SIZE, more=made()):
    return size, more


def other(x=SIZE):
    return x


def counted():
    \"\"\"Counts.\"\"\"
    return 1


def rows():
    yield 1
    yield 2


async def later(x):
    return x + 1
"""

PACKAGE = """
from typing import Any


def __getattr__(name: str) -> Any:
    if name == "plain":
        from package.client import plain

        return plain
    elif name == "sized":
        from package.client import sized

        return sized
    elif name == "other":
        from package.client import other as renamed

        return renamed
    raise AttributeError(name)
"""

MAIN = """
import asyncio

import package
from package import client


def handlers():
    from package.client import counted, other as renamed

    def inner():
        return counted(), counted.__doc__, renamed(4)

    table = {"a": renamed, "b": counted}
    return inner(), table["a"](5), table["b"] is client.counted, renamed.__name__


def called():
    from package.client import counted, sized
    return counted() + counted(), sized(size=3)


def generated():
    from package.client import rows
    return list(rows()), rows is client.rows


def loop(n):
    for i in range(n):
        from package.client import plain as add
        yield add(i), add is client.plain


def waits():
    from package.client import later

    async def run():
        call = later
        return await later(1), await call(2), call is client.later

    return asyncio.run(run())


def marked():
    from package.client import counted
    return counted.mark


print(package.plain is client.plain, package.sized is client.sized, package.other is client.other)
print(package.plain(1), package.sized(), package.other(), package.sized.__kwdefaults__, package.sized.__module__)
client.other.__defaults__ = (9,)
print(package.other(), handlers(), called(), generated(), list(loop(3)), waits())
client.counted.mark = "x"
print(marked())
"""


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_the_value_is_the_object_of_the_module(tmp_path, python_program_compiler, pcc_runtime_archive):
    (tmp_path / "package").mkdir()
    files = {"package/__init__.py": PACKAGE, "package/client.py": CLIENT, "main.py": MAIN}
    shown = assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)
    assert shown.startswith("made\nTrue True True\n")
