"""Namespace access, dynamic code and import dispatch on fixed local inputs."""

import math
import sys

MODULE_VALUE = 7


def record(i):
    return i + 1


def import_module(count: int) -> int:
    total = 0
    for i in range(count):
        total += __import__("math") is math
    return total


def call_breakpoint(count: int) -> int:
    total = 0
    previous = sys.breakpointhook
    sys.breakpointhook = record
    try:
        for i in range(count):
            total += breakpoint(i)
    finally:
        sys.breakpointhook = previous
    return total


def call_compile(count: int) -> int:
    total = 0
    for i in range(count):
        code = compile("7 + 4", "expr.py", "eval")
        total += code.co_filename == "expr.py"
    return total


def call_eval(count: int) -> int:
    total = 0
    code = compile("x + 1", "expr.py", "eval")
    scope = {"x": 2}
    for i in range(count):
        total += eval(code, scope)
    return total


def call_exec(count: int) -> int:
    total = 0
    code = compile("x += 1", "expr.py", "exec")
    scope = {"x": 0}
    for i in range(count):
        exec(code, scope)
        total += scope["x"]
    return total


def call_globals(count: int) -> int:
    total = 0
    for i in range(count):
        total += globals()["MODULE_VALUE"]
    return total


def call_locals(count: int) -> int:
    total = 0
    for i in range(count):
        total += locals()["i"]
    return total


CASES = {
    "core.builtin.__import__": (import_module, 64),
    "core.builtin.breakpoint": (call_breakpoint, 2080),
    "core.builtin.compile": (call_compile, 64),
    "core.builtin.eval": (call_eval, 192),
    "core.builtin.exec": (call_exec, 2080),
    "core.builtin.globals": (call_globals, 448),
    "core.builtin.locals": (call_locals, 2016),
}
