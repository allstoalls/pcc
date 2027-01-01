"""What a class statement does after its body, and what a metaclass's or a
base's methods see, when those come from this module or another one."""
from __future__ import annotations

import re
import subprocess
import sys

import pytest

from tests.python.test_unproven_receiver_field_access import _ir, _run_both


_HOOKS_LIB = '''
class Meta(type):
    def __init__(cls, name, bases, ns, **kw):
        type.__init__(cls, name, bases, ns)
        print("Meta.__init__", name, sorted(k for k in ns if k[0] != "_"))
    def __call__(cls, *a):
        print("Meta.__call__", cls.__name__)
        return type.__call__(cls, *a)
    def __len__(cls):
        return 42


class Base(metaclass=Meta):
    def __init_subclass__(cls):
        print("init_subclass", cls.__name__)
        for k, v in list(cls.__dict__.items()):
            if type(v) is int and k[0] != "_":
                setattr(cls, k, v * 10)


class Field:
    def __set_name__(self, owner, name):
        self.owner = owner.__name__
        self.name = name
    def __get__(self, obj, owner=None):
        return self if obj is None else (self.owner, self.name)


class Loud:
    def __set_name__(self, owner, name):
        raise ValueError("no " + name)
'''

_HOOKS = '''
from lib import Base, Field, Loud, Meta


class Sub(Base):
    A = 1
    B = "b"
    f = Field()


class Plain:
    f = Field()
    g = f


class Here:
    def __set_name__(self, owner, name):
        print("Here", owner.__name__, name, sorted(k for k in owner.__dict__ if k[0] != "_"))


class Uses:
    a = Here()
    b = 2


print(Sub.A, Sub.A + 1, Sub.B, type(Sub) is Meta, len(Sub))
s = Sub()
print(s.f, s.A, Plain().f, Plain.f.name)
try:
    class Bad:
        x = Loud()
except Exception as e:
    print(type(e).__name__, e, getattr(e, "__notes__", None))

Dyn = type("Dyn", (), {"q": Field()})
print(Dyn().q)


class M2(type):
    def __new__(m, n, b, d):
        print("M2.__new__", n)
        return type.__new__(m, n, b, d)


class IB:
    def __init_subclass__(cls):
        print("IB.init_subclass", cls.__name__)


class Both(IB, metaclass=M2):
    h = Here()


class Kid(Both):
    k = Here()
'''

_METACLASSES_LIB = '''
class NewMeta(type):
    def __new__(m, name, bases, ns):
        ns["tag"] = "made by " + m.__name__
        return type.__new__(m, name, bases, ns)


class InitMeta(type):
    def __init__(cls, name, bases, ns, **kw):
        super().__init__(name, bases, ns)
        cls.seen = name

    def __call__(cls, *args, **kw):
        made = super().__call__(*args, **kw)
        made.via = cls.seen
        return made

    def __getitem__(cls, key):
        return cls.seen + str(key)

    @property
    def upper(cls):
        return cls.seen.upper()


class Based(metaclass=InitMeta):
    def __init__(self, x=0):
        self.x = x


class Other(metaclass=type):
    pass
'''

_METACLASSES = '''
import lib
from lib import Based, InitMeta, NewMeta, Other


class A(metaclass=NewMeta):
    v = 1


class B(Based):
    v = 2

    def __init__(self, x):
        super().__init__(x)
        self.y = x + 1


class C(B, Other):
    w = 3


class D(lib.Based):
    pass


class E(metaclass=InitMeta):
    pass


class Quiet(InitMeta):
    def __repr__(cls):
        return "Quiet:" + cls.seen


class F(B, metaclass=Quiet):
    pass


class G(F):
    v = 9


print(A.tag, A.v, type(A) is NewMeta)
for cls in (Based, B, C, D, F, G):
    made = cls(4)
    print(cls.seen, type(cls).__name__, cls[1], cls.upper, made.via, made.x, getattr(made, "y", None))
print(B.v, C.v, C.w, G.v, B(5).v, B(6).via, E().via, E.seen)
B.v = 7
print(B.v, C.v, B(1).v, G, isinstance(G, Quiet), isinstance(B, Quiet), isinstance(B, InitMeta))
T = type("T", (B,), {"v": 1})
print(type(T).__name__, T(3).via, T.upper)
for bad in (lambda: B(), lambda: B.nothing):
    try:
        bad()
    except Exception as e:
        print(type(e).__name__, e)
'''

_METACLASS_NAMESPACE = '''
log = []


def note(x):
    log.append(x)
    return x


class Field:
    def __set_name__(self, owner, name):
        log.append(("set", owner.__name__, name))


class M(type):
    def __new__(m, name, bases, ns):
        log.append(("new", name, sorted(k for k in ns if k[:2] != "__")))
        return type.__new__(m, name, bases, ns)


class P(type):
    @classmethod
    def __prepare__(m, name, bases):
        return {"early": 1}

    def __new__(m, name, bases, ns):
        log.append(("new", name, sorted(k for k in ns if k[:2] != "__")))
        return type.__new__(m, name, bases, dict(ns))


class Root:
    def __init_subclass__(cls, **kw):
        log.append(("sub", cls.__name__, sorted(k for k in cls.__dict__ if k[:2] != "__")))


class A(Root, metaclass=M):
    x = note(1)
    f = Field()
    x = note(2)

    def method(self):
        return self.x

    @staticmethod
    def st():
        return 3

    @property
    def prop(self):
        return "p"


class B(A):
    g = Field()

    def own(self):
        return 1


class C(Root, metaclass=P):
    h = Field()
    z = note("z")

    def m(self):
        return self.z


for item in log:
    print(item)
print(A.x, A().method(), A.st(), A().prop, B().own(), C.early, C().m())
'''

_CLASS_METHODS = '''
class Base:
    _mask_ = 0

    @classmethod
    def raw(cls, value):
        return value, cls.__name__, cls._mask_, value & cls._mask_

    @classmethod
    def one(cls, value):
        return iter([value & cls._mask_])

    @classmethod
    def thru(cls, value):
        return cls.raw(value)

    @classmethod
    def two(cls, value):
        return list(cls.one(value))

    @classmethod
    def three(cls, value):
        return cls.one(value)

    @classmethod
    def ident(cls, value):
        return cls


class D(Base):
    v = 6


D._mask_ = 7
print(D._mask_, D.raw(6), D.thru(6), D.two(6), list(D.three(6)), D.ident(1).__name__)
d = D()
print(d.raw(6), d.thru(6), Base.thru(6), type(d).thru(6))


class Shape:
    made = 0

    def __new__(cls, *args):
        cls.count()
        return super().__new__(cls)

    def __init_subclass__(cls):
        cls.count()

    def __class_getitem__(cls, key):
        return cls.tag(key)

    @classmethod
    def count(cls):
        cls.made += 1

    @classmethod
    def tag(cls, key="k", *, sep="-"):
        return cls.__name__ + sep + str(key)

    @staticmethod
    def add(a, b=2):
        return a + b

    def area(self, scale=1):
        return (type(self).__name__, scale)

    @classmethod
    def use(cls, obj):
        return cls.area(obj), cls.area(obj, 3), cls.add(1), cls.add(1, b=5), cls.tag(), cls.tag(sep="/", key=4)

    @classmethod
    def swap(cls, other):
        cls = other
        return cls.tag("s")

    @classmethod
    def later(cls):
        def inner(x):
            return cls.tag(x)
        return inner(1), [cls.tag(i) for i in range(2)], (lambda: cls.tag("l"))()

    @classmethod
    def gen(cls):
        yield cls.tag(1)
        yield cls.tag(2)


class Square(Shape):
    pass


class Cube(Square):
    pass


print(Shape.made, Square.made, Cube.made)
s = Square()
print(Shape.made, Square.made, Cube.made, Square[3], Cube["x"], Shape[0])
print(Square.use(s), Cube.use(s), s.use(s))
print(Square.swap(Cube), Cube.swap(Shape), Cube.later(), s.later(), list(Cube.gen()))


class Meta(type):
    def label(cls, n=1):
        return cls.__name__ + str(n)

    def both(cls):
        return cls.label(), cls.label(2), cls.kind()

    @classmethod
    def kind(mcs):
        return mcs.__name__


class One(metaclass=Meta):
    pass


class Two(One):
    pass


class Three(One):
    @staticmethod
    def label(n=1):
        return "own%d" % n


print(One.both(), Two.both(), Three.both())
'''

_METACLASS_METHODS = '''
class Meta(type):
    def label(cls, n=1):
        return cls.__name__ + str(n)

    def direct(cls):
        return cls.label(2)

    def value(cls):
        f = cls.label
        return f(3)


class One(metaclass=Meta):
    pass


def look(c):
    return c.label(4), c.label()


def attempt(f):
    try:
        print(f())
    except Exception as e:
        print(type(e).__name__, e)


attempt(lambda: One.label())
attempt(lambda: getattr(One, "label")())
attempt(lambda: look(One))
attempt(lambda: One.value())
attempt(lambda: One.direct())
f = One.label
attempt(lambda: f(5))
'''

_TYPE_INIT = '''
class M(type):
    def a(cls, x):
        return type.__instancecheck__(cls, x)
    def b(cls):
        f = type.__init__
        return f(cls, 1)
    def c(cls, *r):
        return type.__init__(cls, *r)
class B(metaclass=M):
    pass
print(B.a(B()))
print(B.b())
for r in ((), (1,), (1, 2), (1, 2, 3)):
    try:
        print(B.c(*r))
    except TypeError as e:
        print(e)
'''

_BUILTIN_DESCRIPTORS = '''
class K:
    @property
    def name(self):
        return 5

    @classmethod
    def cm(cls, x=1):
        return cls.__name__, x

    @staticmethod
    def st(x=2):
        return x


p, cm, st = K.__dict__["name"], K.__dict__["cm"], K.__dict__["st"]
k = K()


def attempt(f):
    try:
        print(f())
    except Exception as e:
        print(type(e).__name__, e)


for f in (lambda: p.__get__(), lambda: p.__get__(1, 2, 3), lambda: p.__get__(None, None), lambda: p.__get__(None),
          lambda: p.__get__(None, K) is p, lambda: p.__get__(k), lambda: p.__get__(k, K), lambda: p.__set__(k, 1),
          lambda: p.__set__(k), lambda: p.__delete__(k), lambda: p.__delete__(), lambda: p.__get__(k, x=1),
          lambda: property().__set__(k, 1), lambda: cm.__get__(k)(), lambda: cm.__get__(None, K)(4),
          lambda: st.__get__(k)(), lambda: st.__get__(None, K)(5), lambda: cm.__func__(int), lambda: st.__func__(8),
          lambda: hasattr(cm, "__set__"), lambda: hasattr(st, "__delete__"), lambda: hasattr(p, "__set__"),
          lambda: hasattr(p, "nothing")):
    attempt(f)
'''

_CLASS_FORMAT = '''
class I(int):
    pass


class S(str):
    def __str__(self):
        return "S!"


class F:
    def __format__(self, spec):
        return "F" + spec

    def __str__(self):
        return "f"

    def __repr__(self):
        return "r"

    def __len__(self):
        return 0

    def __hash__(self):
        return 1

    def __eq__(self, other):
        return True


def attempt(f):
    try:
        print(f())
    except Exception as e:
        print(type(e).__name__, e)


for c in (I, S, F, int, str):
    attempt(lambda: f"{c}")
    attempt(lambda: format(c))
    attempt(lambda: "{} {!r}".format(c, c))
    attempt(lambda: (str(c), repr(c), "%s" % c))
    attempt(lambda: format(c, ">3"))
    attempt(lambda: (bool(c), c == c, c == 3, c in {c: 1}))
class FM(type):
    def __format__(cls, spec):
        return "meta " + cls.__name__ + spec


class FC(metaclass=FM):
    def __format__(self, spec):
        return "inst"


attempt(lambda: (f"{FC}", f"{FC:q}", f"{FC()}", format(FC, "z")))
attempt(lambda: (f"{I(3):>4}", f"{S('a')}", f"{F():x}"))
'''


# The class is what the metaclass's __new__ returned, with the metaclass that
# class has: type(...) makes one of type, and then no __init__ runs.
_RETURNED_CLASS = '''
class Plain(type):
    def __new__(m, name, bases, ns):
        print("Plain.__new__", name)
        return type(name, bases, dict(ns))

    def __init__(cls, name, bases, ns):
        print("never", name)


class P(metaclass=Plain):
    x = 1

    def f(self):
        return self.x


print(type(P) is type, P().f(), P.__name__)


class Kept(type):
    def __new__(m, name, bases, ns):
        return super().__new__(m, name, bases, ns)

    def __init__(cls, name, bases, ns):
        print("init", name)
        super().__init__(name, bases, ns)


class K(metaclass=Kept):
    pass


class L(K):
    pass


print(type(K) is Kept, type(L) is Kept, isinstance(K, Kept))


class Given(type):
    pass


class G(metaclass=Given):
    pass


print(type(G) is Given)


class Swap(type):
    def __new__(m, name, bases, ns):
        return Given(name, bases, dict(ns))


class W(metaclass=Swap):
    y = 2


print(type(W) is Given, W.y)
'''


# ``metaclass=`` with a class of another module, by its own name or through the
# module, and with a value only the statement computes.
_METACLASS_EXPRESSIONS_LIB = '''
class Tag(type):
    def __init__(cls, name, bases, ns):
        cls.tag = "tag " + name
        super().__init__(name, bases, ns)

    def shout(cls):
        return cls.__name__.upper()


class Loud(type):
    def __new__(m, name, bases, ns):
        return super().__new__(m, name + "!", bases, dict(ns, made=len(ns) > 0))
'''

_METACLASS_EXPRESSIONS = '''
import abc

import lib
from lib import Loud


class Plain(type):
    pass


def pick(flag):
    return lib.Tag if flag else Plain


class A(metaclass=lib.Tag):
    pass


class B(metaclass=pick(True)):
    pass


class C(metaclass=Plain if A.tag == "" else lib.Tag):
    x = 1


for c in (A, B, C):
    print(type(c).__name__, c.tag, c.shout())


class D(metaclass=lib.Loud):
    pass


class E(metaclass=Loud):
    pass


print(D.__name__, D.made, E.__name__, E.made, type(D) is type(E))


class F(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    def f(self): ...


print(type(F).__name__, sorted(F.__abstractmethods__))


def local(flag):
    class Q(metaclass=pick(flag)):
        z = 3
    return type(Q).__name__, Q.z


print(local(True), local(False))
'''


def _write(tmp_path, main, lib=""):
    (tmp_path / "main.py").write_text(main.lstrip(), encoding="utf-8")
    if not lib:
        return ["main"]
    (tmp_path / "lib.py").write_text(lib.lstrip(), encoding="utf-8")
    return ["main", "lib"]


@pytest.mark.integration
@pytest.mark.parametrize("main, lib", (
    (_HOOKS, _HOOKS_LIB),
    (_METACLASSES, _METACLASSES_LIB),
    (_METACLASS_NAMESPACE, ""),
    (_CLASS_METHODS, ""),
    (_METACLASS_METHODS, ""),
    (_TYPE_INIT, ""),
    (_BUILTIN_DESCRIPTORS, ""),
    (_CLASS_FORMAT, ""),
    (_RETURNED_CLASS, ""),
    (_METACLASS_EXPRESSIONS, _METACLASS_EXPRESSIONS_LIB),
), ids=("set_name", "metaclass_of_another_module", "namespace_of_a_metaclass_new", "class_methods",
        "metaclass_methods", "type_init", "builtin_descriptors", "format_of_a_class",
        "class_a_metaclass_returned", "metaclass_expressions"))
def test_class_creation_matches_cpython(tmp_path, threaded_pcc_runtime_archive, main, lib):
    _run_both(tmp_path, _write(tmp_path, main, lib), threaded_pcc_runtime_archive)


def _inherited_modules(tmp_path):
    """3.3.3.2-6: select the inherited metaclass before executing the body."""
    names = _write(tmp_path, '''
import lib
from lib import Base
from bridge import Middle as Alias

seed = "module"
class Kid(Base):
    pass
class Qualified(lib.Base):
    seen = seed
class Again(Qualified):
    seen = seed
class Leaf(Alias):
    seen = seed

for cls in (Kid, Qualified, Again, Leaf):
    print(cls.stamp, cls.seen, type(cls) is lib.Meta)
''', '''
from hooks import Meta
class Base(metaclass=Meta):
    seen = seed
''')
    (tmp_path / "hooks.py").write_text('''
class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        print("prepare", name)
        return {"seed": name + "!"}
    def __new__(mcls, name, bases, ns):
        print("new", name, ns.get("seen", "-"))
        ns["stamp"] = name
        return super().__new__(mcls, name, bases, ns)
    def __init__(cls, name, bases, ns):
        print("init", name, cls.stamp)
        super().__init__(name, bases, ns)
''', encoding="utf-8")
    (tmp_path / "bridge.py").write_text("import lib\nclass Middle(lib.Base):\n    seen = seed\n", encoding="utf-8")
    return [*names, "bridge", "hooks"]


def test_inherited_metaclass_selects_the_namespace_route(tmp_path):
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.owned_ir_validation import verify_ir_bundle

    names = _inherited_modules(tmp_path)
    reference = subprocess.run([sys.executable, str(tmp_path / "main.py")], capture_output=True, text=True, timeout=15)
    assert (reference.returncode, reference.stderr) == (0, "")
    assert reference.stdout.splitlines()[-4:] == [
        "Kid Base! True", "Qualified Qualified! True", "Again Again! True", "Leaf Leaf! True"]
    text = _ir(tmp_path, names)
    verify_ir_bundle(text, target=host_target_triple())
    for name, count in (("lib", 1), ("bridge", 1), ("main", 4)):
        unit = text.split("; ---- module: " + name + " ----")[1].split("; ---- module:")[0]
        calls = re.findall(r"call [^\n]*@py_(metaclass_for_bases|metaclass_prepare|class_namespace_find|metaclass_call)\(", unit)
        # Every body reads __name__ for its __module__, and then seed.
        expected = ["metaclass_for_bases", "metaclass_prepare", "class_namespace_find", "class_namespace_find", "metaclass_call"] * count
        if name == "main":
            expected.pop(3)  # Kid's body is just pass.
        assert calls == expected
        assert not re.search(r"call [^\n]*@py_class_new\(", unit)
        assert not re.search(r"call [^\n]*@py_class_metaclass_init\(", unit)


@pytest.mark.integration
def test_inherited_metaclass_matches_cpython(tmp_path, threaded_pcc_runtime_archive):
    _run_both(tmp_path, _inherited_modules(tmp_path), threaded_pcc_runtime_archive)


def _method_parameter_modules(tmp_path):
    # Like ctypes.CDLL.__init__, the method defines a class derived from
    # another module and uses self as the receiver in its body (4.2.2).
    return _write(tmp_path, '''
from lib import Base

class Owner:
    def __init__(self, number):
        self.number = number

    def build(self):
        class Local(Base):
            seen = self.number
        class Shadow(Base):
            seen = self.number
        return Local.seen, Shadow.seen, self.number

print(Owner(17).build())
''', '''
class Alternate:
    number = 31

class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        if name == "Shadow":
            return {"self": Alternate()}
        return {}

class Base(metaclass=Meta):
    pass
''')


def test_prepared_class_checks_its_mapping_before_borrowing_an_outer_parameter(tmp_path):
    names = _method_parameter_modules(tmp_path)
    reference = subprocess.check_output([sys.executable, str(tmp_path / "main.py")], timeout=15)
    assert reference.split() == [b"(17,", b"31,", b"17)"]
    unit = _ir(tmp_path, names).split("; ---- module: main ----")[1].split("; ---- module:")[0]
    assert len(re.findall(r"call [^\n]*@py_class_namespace_find\(", unit)) >= 2


@pytest.mark.integration
def test_method_parameter_in_a_prepared_class_matches_cpython(tmp_path, threaded_pcc_runtime_archive):
    _run_both(tmp_path, _method_parameter_modules(tmp_path), threaded_pcc_runtime_archive)


def _replaced_base_modules(tmp_path):
    """A decorator can replace an unrelated class by one with a metaclass.
    Keep the runtime diagnostic when this was not known before the body."""
    return _write(tmp_path, "from lib import Base\n\n\nclass Kid(Base):\n    pass\n", '''
class Meta(type):
    def __new__(m, name, bases, ns):
        return type.__new__(m, name, bases, dict(ns, made=1))


class Replacement(metaclass=Meta):
    pass


def replace(cls):
    return Replacement


@replace
class Base:
    body = "__module__" in locals()
''')


def test_a_dynamic_layout_alone_keeps_the_unseen_metaclass_check(tmp_path):
    text = _ir(tmp_path, _replaced_base_modules(tmp_path))
    unit = text.split("; ---- module: main ----")[1].split("; ---- module:")[0]
    assert re.search(r"call [^\n]*@py_class_metaclass_init\([^\n]*i64 1\)", unit)


@pytest.mark.integration
def test_a_skipped_metaclass_new_is_an_error(tmp_path, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python_multi

    names = _replaced_base_modules(tmp_path)
    native = tmp_path / "native"
    compile_python_multi([str(tmp_path / (name + ".py")) for name in names], str(native),
                         entry_module="main", module_names=names, backend="self",
                         ir_scaffold_mode="on", runtime_archive=str(threaded_pcc_runtime_archive))
    ran = subprocess.run([str(native)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 1
    assert ran.stderr.rstrip().endswith(
        "NotImplementedError: the statement of class 'Kid' finds its metaclass 'Meta' only when it runs, "
        "too late to call its __new__")


def test_a_function_as_metaclass_is_called(tmp_path):
    source = tmp_path / "main.py"
    source.write_text("def make(name, bases, ns):\n    return 42\n\n\nclass G(metaclass=make):\n    pass\n",
                      encoding="utf-8")
    from pcc.frontends.python.pipeline import compile_python

    # test_metaclass_class_body.py runs such a class natively.
    compile_python(str(source), str(tmp_path / "main.ll"), emit_llvm_only=True, ir_scaffold_mode="on")
    assert (tmp_path / "main.ll").read_text(encoding="utf-8").count("@py_metaclass_call(") == 2
