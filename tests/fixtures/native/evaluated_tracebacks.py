"""Tracebacks and frames of source that a program runs with exec().

Python Language Reference 4.4 and the data model's frame and traceback objects.
``tests/python/test_compile_matches_cpython.py`` uses SOURCES too.
"""

import sys
import types

SOURCES = [
    'def f():\n'
    '    raise ValueError\n'
    'try:\n'
    '    f()\n'
    'except ValueError:\n'
    '    raise',
    'def f():\n'
    '    raise ValueError\n'
    'try:\n'
    '    f()\n'
    'except ValueError as e:\n'
    '    raise e',
    'def f():\n'
    '    raise\n'
    'try:\n'
    '    1/0\n'
    'except ZeroDivisionError:\n'
    '    f()',
    'def f():\n'
    '    raise\n'
    'f()',
    'try:\n'
    '    try:\n'
    '        1/0\n'
    '    finally:\n'
    '        x = 1\n'
    'finally:\n'
    '    y = 2',
    'try:\n'
    '    1/0\n'
    'finally:\n'
    "    {}['a']",
    'class M:\n'
    '    def __enter__(self): return 1\n'
    '    def __exit__(self, *a):\n'
    '        raise KeyError(1)\n'
    'with M():\n'
    '    1/0',
    'class M:\n'
    '    def __enter__(self): 1/0\n'
    '    def __exit__(self, *a): pass\n'
    'with M():\n'
    '    pass',
    'class M:\n'
    '    def __enter__(self): return 1\n'
    '    def __exit__(self, *a): return False\n'
    'with M() as m, M() as n:\n'
    '    x = 1\n'
    '    1/0',
    'class M:\n'
    '    def __enter__(self): return 1\n'
    '    def __exit__(self, *a): return False\n'
    'def f():\n'
    '    with M():\n'
    '        try:\n'
    '            1/0\n'
    '        except KeyError:\n'
    '            pass\n'
    'f()',
    'def g():\n'
    '    try:\n'
    '        yield 1\n'
    '    except KeyError:\n'
    '        1/0\n'
    'h = g()\n'
    'next(h)\n'
    'h.throw(KeyError)',
    'def g():\n'
    '    try:\n'
    '        yield 1\n'
    '    finally:\n'
    '        x = 1\n'
    'h = g()\n'
    'next(h)\n'
    'h.throw(KeyError)',
    'def g():\n'
    '    x = yield 1\n'
    '    raise x\n'
    'h = g()\n'
    'next(h)\n'
    'h.send(KeyError())',
    'def a():\n'
    '    yield 1\n'
    '    raise KeyError\n'
    'def b():\n'
    '    try:\n'
    '        yield from a()\n'
    '    except KeyError as e:\n'
    '        raise ValueError from e\n'
    'list(b())',
    'def a():\n'
    '    return (yield from b())\n'
    'def b():\n'
    '    yield 1\n'
    '    return c(\n'
    '      1)\n'
    'def c(n):\n'
    '    raise KeyError\n'
    'x = [i for i in a()]',
    'async def f():\n'
    '    raise KeyError\n'
    'async def g():\n'
    '    await f()\n'
    'c = g()\n'
    'c.send(None)',
    'async def f():\n'
    '    raise KeyError\n'
    'async def g():\n'
    '    try:\n'
    '        await f()\n'
    '    except KeyError:\n'
    '        raise\n'
    'c = g()\n'
    'c.send(None)',
    'async def a():\n'
    '    yield 1\n'
    '    1/0\n'
    'async def b():\n'
    '    async for x in a():\n'
    '        pass\n'
    'b().send(None)',
    'class C:\n'
    '    def __init__(self):\n'
    '        self.x\n'
    'C()',
    'class C:\n'
    '    @property\n'
    '    def x(self):\n'
    '        return self._x\n'
    'C().x',
    'class C:\n'
    '    x = 1\n'
    '    class D:\n'
    '        y = 1/0',
    'x = [1/n for n in (1, 0)]',
    'x = list(1/n for n in (1, 0))',
    'def f():\n'
    '    return [g(n) for n in (1, 0)]\n'
    'def g(n):\n'
    '    return 1/n\n'
    'f()',
    'sorted([3, 1], key=lambda n: 1 // 0)',
    'def d(f):\n'
    '    raise KeyError\n'
    '@d\n'
    'def g(): pass',
    'x = (1 +\n'
    '     2 +\n'
    '     None)',
    'x = [1,\n'
    '     2,\n'
    '     y]',
    'f = lambda: (1,\n'
    '  z)\n'
    'f()',
    'def f(a, b): pass\n'
    'f(1)',
    'def f(a, b): pass\n'
    'f(1,\n'
    '  2, 3)',
    'import nosuchmodule_x',
    'from os import nosuch',
    'for i in 5:\n'
    '    pass',
    'for i in [1]:\n'
    '    i.x',
    'while True:\n'
    '    1/0',
    'if 1/0:\n'
    '    pass',
    'if 0:\n'
    '    pass\n'
    'elif 1/0:\n'
    '    pass',
    "assert 0, 'x'",
    "assert 1/0, 'x'",
    'del x',
    'def f():\n'
    '    del x\n'
    '    x = 1\n'
    'f()',
    'def f():\n'
    '    global q\n'
    '    q\n'
    'f()',
    'def f():\n'
    '    x = 1\n'
    '    def g():\n'
    '        return x\n'
    '    del x\n'
    '    g()\n'
    'f()',
    'a = b = c',
    'a = {}\n'
    "a['x']['y'] = 1",
    'a = 1\n'
    'a.b = 2',
    'a = 1\n'
    'a.b += 2',
    'a = 1\n'
    "a += 'x'",
    'a, b = 1, 2, 3',
    'a, *b, c = 1,',
    'match 1/0:\n'
    '    case 1: pass',
    'match 1:\n'
    '    case x if x/0: pass',
    'class A:\n'
    '    __match_args__ = 5\n'
    'match A():\n'
    '    case A(1): pass',
    'try:\n'
    '    1/0\n'
    'except (KeyError, 5):\n'
    '    pass',
    'try:\n'
    '    1/0\n'
    'except foo:\n'
    '    pass',
    'try:\n'
    '    raise KeyError\n'
    'except KeyError as e:\n'
    '    try:\n'
    '        raise ValueError\n'
    '    except ValueError as f:\n'
    '        raise TypeError',
    'def f():\n'
    '    try:\n'
    '        raise KeyError\n'
    '    except KeyError:\n'
    '        g()\n'
    'def g():\n'
    '    try:\n'
    '        raise ValueError\n'
    '    except ValueError:\n'
    '        raise TypeError from None\n'
    'f()',
    'def f(n):\n'
    '    if n:\n'
    '        try:\n'
    '            f(n - 1)\n'
    '        except KeyError as e:\n'
    '            raise KeyError(n) from e\n'
    '    raise KeyError(0)\n'
    'f(3)',
    'try:\n'
    "    raise ExceptionGroup('g', [KeyError(1), ValueError(2)])\n"
    'except* KeyError:\n'
    '    pass',
    'try:\n'
    "    raise ExceptionGroup('g', [KeyError(1), ValueError(2)])\n"
    'except* KeyError:\n'
    '    raise TypeError',
    'def f():\n'
    "    raise ExceptionGroup('g', [KeyError(1), ValueError(2)])\n"
    'try:\n'
    '    f()\n'
    'except* KeyError:\n'
    '    raise',
    'raise 5',
    'raise KeyError from 5',
    'raise KeyError(1/0)',
    'e = KeyError(1)\n'
    'try:\n'
    '    raise e\n'
    'except KeyError:\n'
    '    pass\n'
    'raise e',
    'def f(e):\n'
    '    raise e\n'
    'e = KeyError(1)\n'
    'for i in range(3):\n'
    '    try:\n'
    '        f(e)\n'
    '    except KeyError:\n'
    '        pass\n'
    'raise e',
    "exec('1/0')",
    "eval('1/0')",
    "exec('def f():\\n  1/0\\nf()')",
    "exec('x = (')",
    "eval('1 +')",
    "compile('a b', 'n', 'exec')",
    'try:\n'
    '    1/0\n'
    'except ZeroDivisionError:\n'
    "    eval('1 +')",
    'def f(*, a): pass\n'
    'f(b=1)',
    'print(1, foo=2)',
    "int('x')",
    '[].pop()',
    "''.join([1])",
    'max()',
    "f'{1/0}'",
    "f'{x!r:>{y}}'",
    'x = 1\n'
    'x()',
    'x = 1\n'
    'x[0]',
    '[][1]',
    "{}['a']",
    "-'a'",
    "'a' + 1",
    "1 < 'a'",
    'not_defined.foo',
    'import sys\n'
    'sys.exit(3)',
    'with 5: pass',
    "with open('/nonexistent') as f: pass",
    'class A(B): pass',
    'class A(metaclass=5): pass',
    'class A(int, str): pass',
    'class A(x=1): pass',
    'class A:\n'
    '    def __init_subclass__(cls):\n'
    '        1/0\n'
    'class B(A):\n'
    '    pass',
    'class D:\n'
    '    def __set_name__(self, o, n):\n'
    '        1/0\n'
    'class B:\n'
    '    x = D()',
    'def f():\n'
    '    try:\n'
    '        return 1/0\n'
    '    finally:\n'
    '        return_ = 5\n'
    'f()',
    'for i in (1,):\n'
    '    try:\n'
    '        1/0\n'
    '    except KeyError:\n'
    '        pass\n'
    '    else:\n'
    '        pass',
    "x = {'a': 1,\n"
    "     'b': 2,\n"
    "     'c': foo}",
    'x = dict(a=1,\n'
    '         b=foo())',
    'x = foo(\n'
    '    1,\n'
    '    2)',
    'class It:\n'
    '    def __iter__(self): return self\n'
    '    def __next__(self): 1/0\n'
    'for x in It():\n'
    '    pass',
    'class It:\n'
    '    def __iter__(self): return self\n'
    '    def __next__(self): 1/0\n'
    'a, b = It()',
    'class It:\n'
    '    def __iter__(self): return self\n'
    '    def __next__(self): 1/0\n'
    'x = [*It()]',
    'class A:\n'
    '    def __eq__(self, o): 1/0\n'
    'A() == 1',
    'class A:\n'
    '    def __add__(self, o): 1/0\n'
    'x = (A()\n'
    '  + 1)',
    'class A:\n'
    '    def __bool__(self): 1/0\n'
    'if A(): pass',
    'class A:\n'
    '    def __bool__(self): 1/0\n'
    'x = A() and 1',
    'class A:\n'
    '    def __getattr__(self, o): 1/0\n'
    'A().x',
    'class A:\n'
    '    def __call__(self, o): 1/0\n'
    'A()(1)',
    'class A:\n'
    '    def __del__(self): pass\n'
    'x = A()\n'
    'x.y',
    'yield_ = (n for n in 5)',
]


def entries(error):
    """(function, line) of each frame of the source, the outermost first."""
    found = []
    at = error.__traceback__
    while at is not None:
        code = at.tb_frame.f_code
        if code.co_filename in ("<s>", "<string>"):
            found.append((code.co_name, at.tb_lineno))
        at = at.tb_next
    return found


def chain(error):
    seen = []
    while error is not None and error not in seen:
        seen.append(error)
        error = error.__cause__ or error.__context__
    return seen


def run(source, **names):
    names["print"] = shown = []
    names["print"] = lambda *values: shown.append(values)
    try:
        exec(compile(source, "<s>", "exec"), names)
    except BaseException as error:
        return [(type(found).__name__, entries(found)) for found in chain(error)], shown
    return "no error", shown


def tracebacks():
    for source in SOURCES:
        print(repr(source), run(source)[0])


def compiled(call, *args):
    return call(*args)


def look(depth):
    return sys._getframe(depth + 1)


FRAMES = """\
import sys
f = sys._getframe()
print(f.f_lineno, f.f_code.co_name, f.f_globals is globals(), f.f_locals is globals())
print(f.f_back.f_code.co_name, f.f_back.f_back.f_code.co_name)
def g(a, b=2):
    c = [a]
    def inner():
        return c
    f = sys._getframe()
    del a
    print(sorted(f.f_locals), f.f_back.f_lineno, f.f_lineno, f.f_back.f_back.f_code.co_name)
    f.f_locals['c'] = 5
    f.f_locals['new'] = 6
    f.f_locals.update({'b': 7})
    try:
        f.clear()
    except RuntimeError as error:
        print(error)
    return b, c, inner(), f
b, c, d, f = g(1)
names = f.f_locals
print(b, c, d, names['new'], sorted(names), f.f_back.f_lineno, f.f_lineno, len(names), 'a' in names, 'c' in names)
print(names == dict(names), names | {'x': 1} == dict(names, x=1), names.get('a'), names.pop('new'), names.setdefault('y', 3))
for call in (lambda: names['a'], lambda: names.pop('c'), lambda: names.__delitem__('c'), lambda: names.pop('q')):
    try:
        call()
    except (KeyError, ValueError) as error:
        print(type(error).__name__, error)
f.clear()
print(dict(f.f_locals), type(f).__name__, repr(f).startswith('<frame at 0x'), repr(f).endswith(", file '<s>', line 18, code g>"))
"""


def frames():
    exec(compile(FRAMES, "<s>", "exec"), {"__name__": "source"})
    print(run("def f():\n    return look(0).f_lineno, look(1).f_lineno, look(1).f_code.co_name\n\nprint(f())",
              look=look))
    print(run("def f():\n    return compiled(\n        look, 1).f_code.co_name, look(0).f_globals['__name__']\n"
              "\nprint(f())", look=look, compiled=compiled, __name__="module"))
    print(run("def f():\n    yield look(0).f_lineno\n    yield look(0).f_lineno, look(1).f_code.co_name\n"
              "print(*f())", look=look)[1][0][0])
    print(run("compiled(lambda n: 1 // n,\n   0)", compiled=compiled))
    code = compile("def f(a):\n    return a", "<c>", "exec")
    print(type(code).__name__, isinstance(code, types.CodeType), isinstance(look(0), types.FrameType))
    names = {}
    exec(code, names)
    print(names["f"](look(0)).f_code.co_name)


ALIASES = """\
a, b, c, d = globals, locals, vars, dir
print(a() is globals(), b() is globals())
def f(x):
    return sorted(b()), sorted(c()), d(), a() is globals(), list(map(eval, ['x', 'x + 1']))
print(f(4))
"""


def aliases():
    """Builtins that look at their caller, called through a value."""
    exec(ALIASES, {})


def deep():
    names = {}
    exec(compile("def f(n):\n    if n:\n        f(n - 1)\n    raise KeyError", "<s>", "exec"), names)
    for depth in (1, 300):
        try:
            names["f"](depth)
        except KeyError as error:
            found = entries(error)
            print(len(found), found[-2:], found[0])
    exec(compile("def f():\n    return f()", "<s>", "exec"), names)
    try:
        names["f"]()
    except RecursionError as error:
        found = entries(error)
        print(len(found) > 500, found[0], found[-1])


if __name__ == "__main__":
    tracebacks()
    frames()
    aliases()
    deep()
