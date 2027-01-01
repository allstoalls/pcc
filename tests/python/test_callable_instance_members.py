"""Calls of an instance whose ``__call__`` is not a plain function.

Data model 3.3.6 and 3.3.12: ``x(...)`` is ``type(x).__call__(x, ...)`` with
the member bound as its type binds it, so a classmethod gets the class, a
staticmethod nothing, and another callable object is called as it is.
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

pytestmark = pytest.mark.integration

PROGRAM = '''
class Target:
    def __call__(self, *args, **more):
        return "target", args, more


class ByClass:
    @classmethod
    def __call__(cls, a=0, b=None, **more):
        return cls.__name__, a, b, more


class ByStatic:
    @staticmethod
    def __call__(a=0, *rest, **more):
        return a, rest, more


class ByObject:
    __call__ = Target()


class ByProperty:
    @property
    def __call__(self):
        return lambda *args: (type(self).__name__, args)


class Bound:
    def __get__(self, instance, owner):
        return lambda *args: (type(instance).__name__, owner.__name__, args)


class ByDescriptor:
    __call__ = Bound()


class SubClass(ByClass):
    pass


class SubStatic(ByStatic):
    pass


class Refused:
    __call__ = None


class Failing:
    @classmethod
    def __call__(cls, *args):
        raise ValueError(cls.__name__, args)


class Without:
    pass


class Holder:
    pass


def show(call, *args):
    try:
        print(call(*args))
    except Exception as error:
        print(type(error).__name__, error)


def attribute(holder):
    print(holder.f(1, 2))
    print(holder.f(1))
    print(holder.f())
    print(holder.f(3), holder.f(*(1, 2)))


def direct(value):
    print(value(1), value(1, 2), value(), [value][0](5), list(map(value, [1, 2])), sorted([2, 1], key=value))


for kind in (ByClass, ByStatic, ByObject, ByProperty, ByDescriptor, SubClass, SubStatic, Refused, Failing, Without):
    value = kind()
    holder = Holder()
    holder.f = value
    print(kind.__name__, callable(value), callable(holder.f))
    show(attribute, holder)
    show(direct, value)
for kind in (ByClass, ByStatic, ByObject, SubClass):
    holder = Holder()
    holder.f = kind()
    print(holder.f(1, k=2), holder.f(k=3), holder.f(**{"z": 1}))
'''

# The instance is a global of another module, as a library's entry points are.
MODULES = {
    "codec/__init__.py": "",
    "codec/base.py": '''
class Stream:
    def __init__(self, data, spec=None, **options):
        self.seen = (data, spec, sorted(options.items()))


class Decoder:
    STREAM = Stream

    @classmethod
    def __call__(cls, data, spec=None, **options):
        return cls.__name__, cls.STREAM(data, spec, **options).seen


decode = Decoder()
''',
    "codec/strict.py": '''
from codec import base


class Strict(base.Stream):
    pass


class Decoder(base.Decoder):
    STREAM = Strict


decode = Decoder()
''',
    "main.py": '''
import codec.base
from codec import strict


def load(data):
    from codec.strict import decode
    return decode(data)


print(codec.base.decode("a"), codec.base.decode("a", 1), codec.base.decode("a", spec=1), codec.base.decode("a", k=1))
print(strict.decode("a"), strict.decode("a", 1), strict.decode("a", spec=1), strict.decode("a", k=1))
print(load("a"), callable(strict.decode))
call = strict.decode
print(call("a"), call(*("a",)), call(**{"data": "b"}))
''',
}


@pytest.mark.parametrize("files", ({"main.py": PROGRAM}, MODULES), ids=("kinds", "modules"))
def test_the_member_is_bound_as_its_type_binds_it(tmp_path, python_program_compiler, pcc_runtime_archive, files):
    assert_same_as_cpython(tmp_path, files, python_program_compiler, pcc_runtime_archive)
