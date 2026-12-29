"""The compiler passes what the plain annotations of its own functions say.

The native compiler checks a parameter annotated ``str`` or ``list`` at every
call; CPython does not. A ``None`` handed to a ``str`` parameter therefore
passes every hosted test and stops the finished Stage1 compiler at its first
program. Compiling under a profile hook shows such a call in seconds.
"""
from __future__ import annotations

import inspect
import os
from pathlib import Path
import sys

from pcc.frontends.python.pipeline import compile_python


CHECKED = {
    "str": str, "int": int, "bool": bool, "list": list, "dict": dict, "tuple": tuple, "set": set, "bytes": bytes,
}

PROGRAM = '''
import asyncio
from dataclasses import dataclass


@dataclass
class Point:
    x: int
    y: int = 2

    @property
    def total(self):
        return self.x + self.y

    @classmethod
    def origin(cls):
        return cls(0, 0)

    @staticmethod
    def name():
        return "point"


class Named(Point):
    def __init__(self, x, *rest, **named):
        super().__init__(x)
        self.rest = rest
        self.named = named


def count(limit):
    for value in range(limit):
        yield value


def adder(step):
    def add(value, *, scale=1):
        nonlocal step
        step += 1
        return value * scale + step
    return add


async def wait(value):
    await asyncio.sleep(0)
    return value


def main():
    add = adder(3)
    values = [add(value, scale=2) for value in count(4) if value]
    point = Named(1, 2, 3, kind="named")
    try:
        {"a": 1}["b"]
    except KeyError as error:
        print(f"{error!r:>10}", values, point.total, Point.origin(), Point.name(), point.rest, point.named)
    finally:
        print(asyncio.run(wait(5)), sorted({3, 1, 2}, key=lambda value: -value), max(*values, 0))


main()
'''


def _parameters(frame):
    """The checked parameters of the function that ``frame`` runs."""
    code = frame.f_code
    if "<locals>" in code.co_qualname:
        return ()
    found = frame.f_globals.get(code.co_qualname.split(".")[0])
    for part in code.co_qualname.split(".")[1:]:
        found = inspect.getattr_static(found, part, None)
    if isinstance(found, property):
        found = found.fget
    found = inspect.unwrap(getattr(found, "__func__", found))
    if getattr(found, "__code__", None) is not code:
        return ()
    names = code.co_varnames[:code.co_argcount + code.co_kwonlyargcount]
    result = []
    for name, annotation in found.__annotations__.items():
        text = annotation if isinstance(annotation, str) else getattr(annotation, "__name__", "")
        kind = CHECKED.get(text.split("[")[0]) if "|" not in text else None
        if name in names and kind is not None:
            result.append((name, kind))
    return tuple(result)


def test_a_compilation_passes_annotated_types(tmp_path, host_compiler):
    # sys.setprofile observes this interpreter, not a routed pcc1 process.
    source = tmp_path / "program.py"
    source.write_text(PROGRAM, encoding="utf-8")
    root = str(Path(__file__).resolve().parents[2] / "pcc") + os.sep
    known: dict = {}
    wrong = set()

    def check(frame, event, _argument):
        code = frame.f_code
        if event != "call" or not code.co_filename.startswith(root):
            return
        if code not in known:
            known[code] = _parameters(frame)
        for name, kind in known[code]:
            value = frame.f_locals.get(name)
            if not isinstance(value, kind):
                wrong.add(f"{code.co_qualname}({name}: {kind.__name__}) got {type(value).__name__} "
                          f"from {frame.f_back.f_code.co_qualname}")

    before = sys.getprofile()
    sys.setprofile(check)
    try:
        compile_python(str(source), str(tmp_path / "program.ll"), emit_llvm_only=True, ir_scaffold_mode="on")
    finally:
        sys.setprofile(before)
    assert sum(1 for parameters in known.values() if parameters) > 300
    assert sorted(wrong) == []
