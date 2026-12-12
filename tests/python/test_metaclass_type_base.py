"""A metaclass is a class deriving from type, as in CPython 3.15.

``class Meta(type)`` keeps type as its base, so Meta.__bases__ is
(type,), its MRO ends type, object, and isinstance(cls, type) holds for
the classes it makes. Calling a metaclass builds a class through
type.__new__ and then runs the metaclass's __init__, as a class
statement with ``metaclass=`` does; super() in a metaclass method
reaches type.__init__ and type.__call__ with the class as receiver; and
type.__new__ refuses a first argument that is not a subtype of type.
pcc once dropped the type base, so Meta's MRO read (Meta, object), the
classes it made were not instances of type, the metaclass __init__ never
ran and super().__init__ inside it did not compile. The program must
print CPython 3.15's output.
"""

import os
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python


_PROGRAM = '''class Meta(type):
    def __new__(mcls, name, bases, ns):
        ns["tag"] = name.lower()
        return super().__new__(mcls, name, bases, ns)

    def describe(cls):
        return "class " + cls.__name__


class Base(metaclass=Meta):
    pass


class Child(Base):
    pass


print(Meta.__bases__, Meta.__mro__)
print(type(Base) is Meta, type(Child) is Meta, Base.tag, Child.tag)
print(isinstance(Base, type), isinstance(Base, Meta), issubclass(Meta, type))
print(Child.describe(), type.__name__ in [b.__name__ for b in Meta.__mro__])
print(Meta.__name__, Meta.__qualname__, type(Meta) is type)


class Plain(type):
    pass


print(Plain.__bases__, issubclass(Plain, type), isinstance(Plain, type))
P2 = Plain("P2", (), {"x": 1})
print(type(P2) is Plain, P2.x, P2.__name__, isinstance(P2, type))


class InitMeta(type):
    created = []

    def __init__(cls, name, bases, ns):
        super().__init__(name, bases, ns)
        InitMeta.created.append(name)


class InitBase(metaclass=InitMeta):
    pass


Made = InitMeta("Made", (InitBase,), {"k": 7})
print(InitMeta.created, type(Made) is InitMeta, Made.k, issubclass(Made, InitBase))


class SubMeta(InitMeta):
    pass


class Deep(metaclass=SubMeta):
    pass


print(type(Deep) is SubMeta, isinstance(Deep, InitMeta), issubclass(SubMeta, type), SubMeta.__mro__)


class Singleton(type):
    instances = {}

    def __call__(cls, *args, **kwargs):
        if cls not in Singleton.instances:
            Singleton.instances[cls] = super().__call__(*args, **kwargs)
        return Singleton.instances[cls]


class Config(metaclass=Singleton):
    def __init__(self, value):
        self.value = value


print(Config(1) is Config(2), Config(3).value)

Explicit = type.__new__(Meta, "Explicit", (), {"z": 2})
print(type(Explicit) is Meta, Explicit.z, Explicit.__name__)
try:
    type.__new__(int, "Z", (), {})
except TypeError as error:
    print("TypeError", error)


print(type(type) is type, type(int) is type, isinstance(int, type), isinstance(Meta, type))
'''

_EXPECTED = """(<class 'type'>,) (<class '__main__.Meta'>, <class 'type'>, <class 'object'>)
True True base child
True True True
class Child True
Meta Meta True
(<class 'type'>,) True True
True 1 P2 True
['InitBase', 'Made'] True 7 True
True True True (<class '__main__.SubMeta'>, <class '__main__.InitMeta'>, <class 'type'>, <class 'object'>)
True 1
True 2 Explicit
TypeError type.__new__(int): int is not a subtype of type
True True True True
"""


@pytest.fixture(scope="module")
def metaclass_program(tmp_path_factory):
    work = tmp_path_factory.mktemp("metaclass_type_base")
    path = work / "metaclass_type_base.py"
    path.write_text(_PROGRAM, encoding="utf-8")
    executable = work / "metaclass_type_base.out"
    compile_python(str(path), str(executable), backend="self",
                   ir_scaffold_mode="on")
    return executable


def test_metaclass_keeps_type_base_and_runs_its_hooks(metaclass_program):
    run = subprocess.run(
        [str(metaclass_program)], capture_output=True, text=True, timeout=60,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout == _EXPECTED
