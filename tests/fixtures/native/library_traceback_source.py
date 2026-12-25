"""traceback of source files that a program runs: source and caret lines."""
import os
import runpy
import sys
import traceback

SOURCE = '''import sys


class Matrix:
    def __init__(self, rows):
        self.rows = rows

    def ratio(self, first, second):
        return self.rows[first] / self.rows[second]

    def row(self, index):
        return self.rows[index]["name"]


def call(function, *arguments):
    return function(*arguments)


def add(left, right):
    return (left
            + right)


def wide(text):
    return "\u6f22\u5b57" + text + 1


def nested(value):
    return call(
        add,
        value, None,
    )


def rethrow():
    try:
        {}["key"]
    except KeyError as error:
        raise ValueError("no key") from error


def items(count):
    for item in range(count):
        yield 10 // (1 - item)


def attribute():
    return Matrix([]).rwos


def unpack():
    first, second = [1]


def listed():
    return [1 // number for number in (1, 0)]


def asserted(flag):
    assert flag, "flag is " + repr(flag)


ACTIONS = [
    lambda: Matrix([1, 0]).ratio(0, 1), lambda: Matrix([1]).row(0), lambda: add(1, "a"), lambda: wide("b"),
    lambda: nested(1), rethrow, lambda: list(items(3)), attribute, unpack, listed, lambda: asserted(0),
    lambda: call(call, 3), lambda: undefined + 1, lambda: sys.missing,
]
'''
with open("run_module.py", "w", encoding="utf-8") as file:
    file.write(SOURCE)
try:
    namespace = runpy.run_path("run_module.py")
    sys.path.insert(0, os.getcwd())
    module = __import__("run_" + "module")
    for actions in (namespace["ACTIONS"], module.ACTIONS[:3]):
        for action in actions:
            try:
                action()
            except Exception as error:
                print("".join(traceback.format_exception(error)).replace(os.getcwd(), "DIR"))
                last = traceback.extract_tb(error.__traceback__)[-1]
                print(last.name, last.lineno, last.end_lineno, last.colno, last.end_colno)
    try:
        module.add(1, None)
    except TypeError as error:
        print(repr("".join(traceback.format_exception(error, colorize=True)[-2:])))
finally:
    os.remove("run_module.py")
