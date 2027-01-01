"""An annotated name may hold a value of another type: the annotation is a hint.

https://docs.python.org/3/reference/simple_stmts.html#annotated-assignment-statements
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython, run


PROGRAM = '''
class R:
    pass


class M:
    value: R = 42
    other: str = 7
    third: "list[int]" = None


def f():
    x: R = 5
    y: str = 3
    return x, y


z: R = 9
print(M.value, M.other, M.third, f(), z)


def g(a: R = 5, b: R = 6):
    return a, b


print(g(), g(1, 2))


class N:
    text: str = 7
    count: int = "many"
    ratio: float = None
    r: R = "r"
    items: list = {1: 2}
    def show(self):
        return self.text, self.count, self.ratio, self.r, self.items
    def more(self):
        self.text = "t"; self.count = 3; self.r = R()
        return self.text.upper(), self.count + 1


n = N()
print(n.show(), n.more(), n.text, n.count, N.text, N.count, len(n.items))


def k(flag):
    x: int = None
    if flag:
        x = 3
    y: str = None
    z: R = "text"
    if flag:
        z = 4
    w: dict = [1, 2]
    w.append(3)
    v: float = "1.5"
    return x, y, z, w, v, z == 4


print(k(True), k(False))
total: int = "a"
total = total + "b"
print(total)


def loop():
    s: str = 0
    for i in range(4):
        s = s + i
    return s


print(loop())


class Q:
    def __init__(self, a: int = None, b: str = None):
        self.a: int = a
        self.b: str = 5
        self.c: R = [1]
    def get(self):
        return self.a, self.b + 1, self.c + [2]


print(Q().get(), Q(4).get())
'''


PARAMETERS = '''
import dataclasses


def flag(x: bool):
    return x


def optional_flag(x: bool = None):
    return x is None, x


def branch(x: bool = False):
    if x:
        return "yes", x
    return "no", x


def optional_int(x: int = None):
    return x is None, x


def optional_float(x: float = None):
    return x is None, x


def result(x) -> bool:
    return x


def both(x, y) -> bool:
    return x and y


def test(x, y) -> bool:
    return not x or isinstance(y, int) or x == y


class K:
    def __init__(self, flag: bool = None, rate: float = None, count: int = None, name: str = None):
        self.flag = flag
        self.rate = rate
        self.count = count
        self.name = name

    def method(self, flag: bool = None, *, rate: float = None):
        return flag, rate, self.flag, self.rate


@dataclasses.dataclass
class Point:
    x: float = 0.0
    ok: bool = False
    n: int = 0


for value in (None, "s", "", 0, 5, 2.5, True, [1], b""):
    print(flag(value), flag(x=value), optional_flag(value), branch(value), result(value), both(value, [2]), test(value, 1))
    for function in (flag, optional_flag, branch, result):
        print(function(value), end=" ")
    print(Point(value, value, value), dataclasses.asdict(Point(ok=value)))
print(optional_flag(), branch(), optional_int(), optional_int(3), optional_float(), optional_float(1), optional_float(2.5))
k = K()
print(k.flag, k.rate, k.count, k.name, k.method(), k.method("x", rate=3), K(1, 2, 3, "a").__dict__)
'''
FLOAT_PARAMETER = '''
def scale(x: float) -> float:
    return x * 2.0


def call(function, value):
    return function(value)


for value in (1, 1.5, True, None, "s", [1]):
    for take in (lambda v: scale(v), lambda v: call(scale, v)):
        try:
            print(take(value))
        except TypeError as error:
            print(error)
'''
FIELDS = '''
class Model:
    a: int
    b: str
    c: float
    d: bool

    def __init__(self, a, b, c, d):
        self.__dict__.update(a=a, b=b, c=c, d=d)


class Other:
    name = "n"

    def __repr__(self):
        return "Other()"

    def __call__(self):
        return "called"

    def __getitem__(self, at):
        return at

    def __bool__(self):
        return False


o = Other()
m = Model(o, o, o, o)
print(m.a.name, m.b.name, m.c.name, m.d.name, getattr(m.a, "name"), hasattr(m.c, "name"))
print(m.a[1], m.b["x"], m.c[2], m.d[3], m.a(), m.b(), m.c(), m.d())
print(m.a, m.b, m.c, m.d, f"{m.a} {m.c}", m.a is o, m.c is o, m.d is o, type(m.a).__name__, isinstance(m.c, Other))
print(bool(m.a), not m.c, 1 if m.d else 2, m.a or "z", m.c or "z", {"a": m.a, "c": m.c}, [*m.a[(1, 2)]])
n = Model(None, None, None, None)
print(n.a, n.c, n.a or 1, n.c or 2, bool(n.d), [n.a, n.b, n.c, n.d], isinstance(n.a, int), type(n.c))
'''


@pytest.mark.parametrize("program", (PROGRAM, PARAMETERS, FIELDS), ids=("variables", "parameters", "fields"))
def test_the_value_decides(tmp_path, pcc_runtime_archive, python_program_compiler, program):
    assert_same_as_cpython(tmp_path, {"main.py": program}, python_program_compiler, pcc_runtime_archive)


def test_a_float_parameter_takes_numbers(tmp_path, pcc_runtime_archive, python_program_compiler):
    assert run(tmp_path, {"main.py": FLOAT_PARAMETER}, python_program_compiler, pcc_runtime_archive) == (
        "2.0\n2.0\n3.0\n3.0\n2.0\n2.0\n" + "".join(
            2 * ("must be real number, not " + name + "\n") for name in ("NoneType", "str", "list")))
