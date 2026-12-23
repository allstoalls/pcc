"""Names a function binds again keep one slot and one owner each.

A parameter starts as the caller's reference. Binding it again by any statement
or by ``:=`` must not release that reference, and a parameter an inner function
captures lives in a cell the activation owns (Python reference 4.2.1, 6.12).
``except ... as name`` binds the same variable as the rest of the function: a
path without an exception still reads the earlier value, and leaving the
handler deletes it (8.4.1).
"""
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

REBOUND_PARAMETERS = r'''
import sys

LOG = []


class Token:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        LOG.append("del " + self.name)

    def __enter__(self):
        return Token("entered " + self.name)

    def __exit__(self, *info):
        return False


def by_walrus(x):
    if (x := Token("walrus")):
        return x.name


def by_chain(x):
    y = x = Token("chain")
    return y is x


def by_walrus_chain(x, y):
    return (x := (y := Token("nested"))).name, x is y


def by_with(x):
    with x as x:
        return x.name


def by_except(x):
    try:
        raise ValueError(x.name)
    except ValueError as x:
        return str(x)


def by_import(x):
    import sys as x
    return x is sys


def by_def(x):
    def x():
        return "def"
    return x()


def by_class(x):
    class x:
        pass
    return x.__name__


def by_del(x):
    name = x.name
    del x
    return name


def by_for(x):
    for x in [Token("loop1"), Token("loop2")]:
        pass
    return x.name


def by_unpack(x, y):
    x, (y, _) = Token("u1"), [Token("u2"), Token("u3")]
    return x.name, y.name


def by_comp(x):
    return [(x := Token("comp")).name for _ in range(2)], x.name


def by_match(x):
    match [x, Token("matched")]:
        case [_, x]:
            return x.name


def branch(x, flag):
    if flag:
        x = Token("branch")
    return x.name


def check(call, *args):
    LOG.clear()
    kept = Token("kept")
    try:
        result = call(kept, *args)
    except Exception as error:
        result = type(error).__name__, str(error)
    print(call.__name__, result, kept.name, sorted(LOG))
    del kept
    print("   ", sorted(LOG))


def main():
    for call in (by_walrus, by_chain, by_with, by_except, by_import, by_def, by_class, by_del, by_for, by_comp, by_match):
        check(call)
    check(by_walrus_chain, 1)
    check(by_unpack, 1)
    check(branch, True)
    check(branch, False)


main()
'''

CAPTURED_PARAMETERS = r'''
import gc

LOG = []


class Token:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        LOG.append("del " + self.name)


def plain(token):
    def body():
        return token.name
    return body


def rebinding(token):
    def body():
        nonlocal token
        token = Token("new " + token.name)
        return token.name
    return body


def early(token, stop):
    if stop:
        return token.name
    def body():
        return token
    return body


def raising(token):
    def body():
        return token
    raise ValueError(token.name)


def not_returned(token):
    def body():
        return token.name
    return body() + "!"


def scalars(a: int, b: float, c: bool, d: str):
    def body():
        return a + 1, b * 2, c, d
    return body


def nested(token):
    def middle():
        def inner():
            return token.name
        return inner
    return middle


def generator(token):
    def body():
        return token.name
    yield body()
    yield body


def looped(token):
    calls = []
    for i in range(3):
        def body(k=i):
            return token.name, k
        calls.append(body)
    return [c() for c in calls]


class Box:
    def __init__(self, token):
        def read():
            return token.name
        self.read = read

    def make(self, token, extra=None):
        def read():
            return token.name, extra
        return read

    @staticmethod
    def static(token):
        return lambda: token.name


def check(name, call):
    LOG.clear()
    try:
        result = call()
    except ValueError as error:
        result = "ValueError", str(error)
    print(name, result, LOG)


def main():
    check("plain", lambda: plain(Token("a"))())
    check("rebinding", lambda: rebinding(Token("b"))())
    check("early", lambda: early(Token("c"), True))
    check("late", lambda: early(Token("c2"), False)().name)
    check("raising", lambda: raising(Token("d")))
    check("not returned", lambda: not_returned(Token("e")))
    check("scalars", lambda: scalars(2 ** 70, 1.5, True, "s")())
    check("scalars", lambda: scalars(1, 1.5, False, "s")())
    check("nested", lambda: nested(Token("f"))()())
    check("generator", lambda: [x if isinstance(x, str) else x() for x in generator(Token("g"))])
    check("looped", lambda: looped(Token("h")))
    check("init", lambda: Box(Token("i")).read())
    check("method", lambda: Box(Token("j")).make(Token("k"), Token("l"))()[0])
    check("static", lambda: Box.static(Token("m"))())
    kept = Token("kept")
    check("kept", lambda: plain(kept)())
    print(kept.name)
    LOG.clear()
    gc.collect()
    print(LOG)


main()
'''

HANDLER_NAMES = r'''
LOG = []


class Token:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        LOG.append("del " + self.name)


def local_replaced():
    x = Token("local")
    try:
        raise ValueError("v")
    except ValueError as x:
        LOG.append("in handler")
    LOG.append("after")


def local_kept(flag):
    x = Token("kept")
    try:
        if flag:
            raise ValueError("v")
    except ValueError as x:
        LOG.append(str(x))
    return x.name


def parameter_kept(x, flag):
    try:
        if flag:
            raise ValueError("v")
    except ValueError as x:
        LOG.append(str(x))
    return x.name


def reassigned(x):
    try:
        raise ValueError("v")
    except ValueError as x:
        x = Token("inside")
        LOG.append(x.name)
    try:
        return x
    except NameError as error:
        return type(error).__name__


def looped(x):
    for i in range(3):
        try:
            if i % 2 == 0:
                raise ValueError(str(i))
            x = Token("loop" + str(i))
        except ValueError as x:
            LOG.append(str(x))
    try:
        return x
    except NameError as error:
        return type(error).__name__


def check(name, call):
    LOG.clear()
    try:
        result = call()
    except Exception as error:
        result = type(error).__name__
    print(name, result, LOG)


def main():
    argument = Token("argument")
    check("local replaced", local_replaced)
    check("local kept", lambda: local_kept(False))
    check("local gone", lambda: local_kept(True))
    check("parameter kept", lambda: parameter_kept(argument, False))
    check("parameter gone", lambda: parameter_kept(argument, True))
    check("reassigned", lambda: reassigned(argument))
    check("looped", lambda: looped(argument))


main()
'''

HANDLER_NAMES_IN_OTHER_SCOPES = r'''
LOG = []
shared = "before"


class Token:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        LOG.append("del " + self.name)


def globally(flag):
    global shared
    try:
        if flag:
            raise ValueError("g")
    except ValueError as shared:
        LOG.append(str(shared))
        LOG.append(read())


def read():
    try:
        return "read " + str(shared)
    except NameError as error:
        return type(error).__name__


def captured(x):
    def body():
        try:
            return str(x)
        except NameError as error:
            return type(error).__name__
    try:
        raise ValueError("c")
    except ValueError as x:
        LOG.append(body())
    return body()


def scalar(flag):
    x = 1.5
    n = 7
    try:
        if flag:
            raise ValueError("s")
    except ValueError as x:
        LOG.append(str(x))
    try:
        if flag:
            raise ValueError("n")
    except ValueError as n:
        LOG.append(str(n))
    try:
        return x + n
    except NameError as error:
        return type(error).__name__


def in_body():
    try:
        x = 2.5
        y = Token("y")
        z = 3
    except ValueError as x:
        pass
    except TypeError as y:
        pass
    except KeyError as z:
        pass
    return x * 2, y.name, z + 1


def generator(flag):
    x = Token("gen")
    try:
        yield x.name
        if flag:
            raise ValueError("y")
    except ValueError as x:
        yield str(x)
    try:
        yield x.name
    except NameError as error:
        yield type(error).__name__


def nested():
    e = "outer"
    try:
        raise ValueError("one")
    except ValueError as e:
        try:
            raise KeyError("two")
        except KeyError as e:
            LOG.append(str(e))
        try:
            LOG.append(str(e))
        except NameError as error:
            LOG.append(type(error).__name__)


def kept():
    try:
        raise ValueError("kept")
    except ValueError as e:
        saved = e
    return str(saved)


def finally_(x):
    try:
        try:
            raise ValueError("f")
        except ValueError as x:
            return str(x)
    finally:
        LOG.append("finally")


class Box:
    def method(self, x, flag):
        try:
            if flag:
                raise ValueError("m")
        except ValueError as x:
            LOG.append(str(x))
        try:
            return x.name
        except NameError as error:
            return type(error).__name__


def check(name, call):
    LOG.clear()
    try:
        result = call()
    except Exception as error:
        result = type(error).__name__, str(error)
    print(name, result, LOG)


def main():
    argument = Token("argument")
    check("global kept", lambda: globally(False))
    print(read())
    check("captured", lambda: captured("cap"))
    check("scalar kept", lambda: scalar(False))
    check("scalar gone", lambda: scalar(True))
    check("in body", in_body)
    check("generator kept", lambda: list(generator(False)))
    check("nested", nested)
    check("kept", kept)
    check("finally", lambda: finally_(argument))
    check("method kept", lambda: Box().method(argument, False))
    check("method gone", lambda: Box().method(argument, True))
    check("global gone", lambda: globally(True))
    print(read())


main()
'''

DELETED_GLOBALS = r'''
a = 1
b = 2
c = 3


def drop():
    global a, b, c
    try:
        pass
    finally:
        del a
    if not b:
        pass
    else:
        del b
    for _ in ():
        pass
    else:
        del c


def show(call):
    try:
        print(call())
    except NameError as error:
        print(type(error).__name__, error)


show(lambda: (a, b, c))
drop()
show(lambda: a)
show(lambda: b)
show(lambda: c)
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program", [
    ("rebound", REBOUND_PARAMETERS),
    ("captured", CAPTURED_PARAMETERS),
    ("handlers", HANDLER_NAMES),
    ("scopes", HANDLER_NAMES_IN_OTHER_SCOPES),
    ("deleted", DELETED_GLOBALS),
])
def test_compiled_program_matches_cpython(tmp_path, name, program):
    source = tmp_path / (name + ".py")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / name
    compile_python(str(source), str(binary))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert actual.returncode == 0, actual.stderr
    assert actual.stdout == expected.stdout
