"""What the names a class body reads resolve to, and when.

A name the body binds comes from the class namespace, then from the module's
globals and the builtins, never from an enclosing function; other names keep
the ordinary lookup. A ``def`` in a compound statement evaluates its defaults
where it stands, and only when it runs.
"""
import pytest

from tests.python.test_unproven_receiver_field_access import _functions, _run_both, _write


PROGRAMS = {
    "enclosing_function_names": r'''
def attempt(tag, f):
    try:
        print(tag, f())
    except NameError as e:
        print(tag, type(e).__name__, e)


v = "global"


def scope(v):
    class R:
        w = v

        def get(self):
            return v, self.w
    return R().get()


def own(v):
    class R:
        v = v
    return R.v


def own2(u):
    class R:
        u = u
    return R.u


def cell(v):
    class R:
        v = v

        def get(self):
            return u
    u = 1
    return R.v, lambda: v


def late(c):
    class R:
        if c:
            v = 1
        w = v
    return R.w


attempt("scope", lambda: scope(3))
attempt("own", lambda: own(3))
attempt("own2", lambda: own2(3))
attempt("cell", lambda: cell(3)[0])
attempt("late", lambda: late(0))
attempt("late1", lambda: late(1))


class D:
    x = 5
    if x:
        def f(self, a=x, *, b=[x]):
            return a, b


print(D().f())
''',
    "global_and_late_names": r'''
f = "global f"
v = "global v"


def outer(f, v):
    class C:
        global f

        def m(self, a=f):
            return a

        if a_flag:
            def n(self, a=f, *, b=(f, 1)):
                return a, b
    return C().m(), C().n(), f


a_flag = True
print(outer("local f", 0))


def late(v, flag):
    class R:
        def early(self, a=v):
            return a
        first = [v, [v for _ in range(1)]]
        if flag:
            v = "class v"
        w = v

        def later(self, a=v, *rest, k=v):
            return a, k

        v = "end"
        x = v
    return R().early(), R.first, R.w, R().later(), R.x


print(late("local v", True))
print(late("local v", False))
''',
    "assignment_expressions": r'''
source = "global source"


def parent(source, flag):
    class Child:
        value = (inner := source)
        both = (first := 1) + first
        if flag:
            late = "class late"
        again = (late := late_value) + "!"
        deep = [source, (source := "class source"), source]
        after = source
        if (size := len(deep)) > 2 and (big := size * 2):
            shown = [size, big]
        while (size := size - 1):
            last = size
        text = f"{(formatted := size)}!"
        (alone := [size])

        def method(self, a=(default := 7)):
            return a, self.default
    return Child


late_value = "written"
c = parent("local source", True)
print(c.value, c.inner, c.both, c.first, c.late, c.again, c.deep, c.after)
print(c.shown, c.size, c.big, c.last, c.text, c.formatted, c.alone, c().method())


class Meta(type):
    def __new__(mcls, name, bases, ns):
        cls = super().__new__(mcls, name, bases, ns)
        cls.keys = sorted(k for k in ns if not k.startswith("__"))
        return cls


class Made(metaclass=Meta):
    r = [s := 4, s + 1]
    both = (first := 1) + first
    if (n := len(r)) and first:
        m = (k := n) + k


print(Made.keys, Made.r, Made.both, Made.n, Made.m)


def shared():
    count = 0

    class Counts:
        global total
        nonlocal count
        x = [count := 5, total := 6, count + total]
    return Counts.x, count, hasattr(Counts, "count")


print(shared(), total)
''',
    "definition_defaults": r'''
def say(x):
    print("say", x)
    return x


class C:
    if say(0):
        def f(self, a=say("never")):
            return a
    else:
        def f(self, a=say("else")):
            return a
    fs = []
    for i in range(3):
        def g(self, n=i, *, k=[i]):
            return n, k
        fs.append(g)


print(C().f(), C().g(), [h(None) for h in C.fs], C.f.__defaults__)
''',
    "unpacking_and_defaults": r'''
class N:
    c = True
    if c:
        x = 5

        def f(self, a=x, *, b=[x]):
            return a, b
    y = z = [x]
    (p, q), *rest = (1, 2), 3, 4
    d = {}
    d["k"] = y
    d["k"].append(q)


print(N().f(), N.y is N.z, N.p, N.q, N.rest, N.d)


class M(type):
    def __init__(cls, name, bases, ns):
        super().__init__(name, bases, ns)
        cls.size = len([k for k in ns if not k.startswith("__")])


class O(metaclass=M):
    a = 1
    if a:
        b = 2
    del a

    def f(self):
        return self.b


print(O.size, O().f(), hasattr(O, "a"))


def scope(v):
    class R:
        u = v
        if u:
            w = v * 2

        def get(self):
            return v, self.w
    return R().get()


print(scope(3))
''',
    "builtin_names": r'''
class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        return {}

    def __new__(mcls, name, bases, ns):
        return super().__new__(mcls, name, bases, dict(ns))


class K(metaclass=Meta):
    constants = [NotImplemented, Ellipsis, __name__]
    types = [int, object, type, property, slice]
    functions = [len, sorted, print, getattr]
    errors = [ValueError, OSError, KeyboardInterrupt]
    if True:
        again = [NotImplemented, len, int, ValueError]
        try:
            [][1]
        except (IndexError, KeyError) as e:
            caught = type(e).__name__
        try:
            {}["k"]
        except LookupError:
            looked = True
    s = sorted([3, 1, 2], reverse=True)
    m = max(1, 2, key=lambda x: -x)
    i = isinstance(3, (int, str))
    p = sum(x for x in range(4))


print(K.constants, [t.__name__ for t in K.types + K.errors])
print([f.__name__ for f in K.functions], K.functions[0] is len, K.types[0] is int)
print(K.again[0] is NotImplemented, K.again[1] is len, K.again[3] is ValueError)
print(K.caught, K.looked, K.s, K.m, K.i, K.p)
''',
}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_class_body_names_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    _run_both(tmp_path, _write(tmp_path, "same", PROGRAMS[name], ""), threaded_pcc_runtime_archive)
