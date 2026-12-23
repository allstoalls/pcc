"""Keywords of a class statement and of type(), compared with CPython.

The metaclass of a class gets them with its ``__prepare__``, ``__new__`` and
``__init__``; ``type.__new__`` hands its own to the parent's
``__init_subclass__``, and object's refuses any.
"""

from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

PROGRAMS = {
    "init_subclass": r'''
# keywords of an ordinary class statement reach __init_subclass__
log = []


def note(value):
    log.append(value)
    return value


class Plugin:
    registry = {}

    def __init_subclass__(cls, /, tag=None, **rest):
        super().__init_subclass__(**rest)
        cls.tag = tag
        Plugin.registry[tag] = cls.__name__


class Json(Plugin, tag=note('json')):
    log.append('body')


class Plain(Plugin):
    pass


options = {'tag': 'yaml'}


class Yaml(Plugin, **options):
    pass


class Deep(Json, tag='deep'):
    pass


print(Plugin.registry, log, Json.tag, Plain.tag, Deep.tag)
for build in (lambda: type('Made', (Plugin,), {'x': 1}, tag='made'),
              lambda: type.__new__(type, 'Raw', (Plugin,), {}, tag='raw'),
              lambda: type('Many', (Plugin,), {}, **{'tag': 'many'})):
    made = build()
    print(made.__name__, made.tag, type(made))
print(sorted(map(str, Plugin.registry)))


def refused(build):
    try:
        build()
    except TypeError as error:
        print(type(error).__name__, error)


def statement():
    class Bad(Plugin, tag='bad', other=1):
        pass


def rootless():
    class Alone(size=3):
        pass


refused(statement)
refused(rootless)
refused(lambda: type('Alone', (), {}, size=3))
refused(lambda: type('x', tag=1))
print('bad' in Plugin.registry)
''',
    "metaclass_hooks": r'''
# keywords through a metaclass's __prepare__, __new__ and __init__
class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases, **kwargs):
        print('prepare', name, sorted(kwargs.items()))
        return {}

    def __new__(mcls, name, bases, ns, **kwargs):
        print('new', name, sorted(kwargs.items()))
        kwargs.pop('meta', None)
        return super().__new__(mcls, name, bases, ns, **kwargs)

    def __init__(cls, name, bases, ns, **kwargs):
        print('init', name, sorted(kwargs.items()))
        super().__init__(name, bases, ns)


class Base(metaclass=Meta):
    def __init_subclass__(cls, size=0, **rest):
        super().__init_subclass__(**rest)
        cls.size = size
        print('subclass', cls.__name__, size)


class First(Base, meta=True, size=4):
    pass


class Second(First, **{'size': 5}):
    pass


made = Meta('Third', (Base,), {}, size=6)
print(First.size, Second.size, made.size, type(made).__name__)
try:
    class Wrong(Base, colour='red'):
        pass
except TypeError as error:
    print(error)


class Direct(type):
    def __new__(mcls, name, bases, ns, *, level):
        cls = type.__new__(mcls, name, bases, ns)
        cls.level = level
        return cls

    def __init__(cls, name, bases, ns, *, level):
        type.__init__(cls, name, bases, ns)


class Levelled(metaclass=Direct, level=9):
    pass


print(Levelled.level)
''',
    "inherited_metaclasses": r'''
# a metaclass without __new__ still hands keywords to __init_subclass__
import abc


class Quiet(type):
    pass


class Base(metaclass=Quiet):
    def __init_subclass__(cls, **kwargs):
        print(cls.__name__, kwargs)


class Child(Base, a=1, b=[2]):
    pass


class Shape(abc.ABC):
    def __init_subclass__(cls, sides, **kwargs):
        super().__init_subclass__(**kwargs)
        cls.sides = sides

    @abc.abstractmethod
    def area(self):
        ...


class Square(Shape, sides=4):
    def area(self):
        return 1


def local(count):
    class Inner(Shape, sides=count):
        area = None
    return Inner.sides


class Outer:
    if True:
        class Tri(Shape, sides=3):
            pass


print(Square.sides, Square().area(), local(6), Outer.Tri.sides)
try:
    class Missing(Shape):
        pass
except TypeError as error:
    print(error)
''',
    "forwarded_arguments": r'''
# metaclasses that forward their arguments unopened
class Direct(type):
    def __new__(mcls, *args, **kwargs):
        cls = type.__new__(mcls, *args, **kwargs)
        cls.made_by = 'direct'
        return cls

    def __init__(cls, *args, **kwargs):
        type.__init__(cls, *args)


class Super(type):
    def __new__(mcls, *args, **kwargs):
        cls = super().__new__(mcls, *args, **kwargs)
        cls.made_by = 'super'
        return cls

    def __init__(cls, *args, **kwargs):
        super().__init__(*args)


class Base:
    def __init_subclass__(cls, **kwargs):
        cls.got = kwargs


class A(Base, metaclass=Direct, x=1):
    def hello(self):
        return __class__.__name__


class B(Base, metaclass=Super, y=2):
    def hello(self):
        return super().__repr__()[:10]


print(A.made_by, A.got, A().hello(), type(A).__name__)
print(B.made_by, B.got, B().hello(), type(B).__name__)
new = type.__new__
made = new(Super, 'Made', (Base,), {'z': 3}, w=4)
print(made.z, made.got, type(made).__name__, hasattr(made, 'made_by'))
for build in (lambda: type.__new__(type), lambda: type.__new__(type, 'x', ()),
              lambda: type.__new__(type, 'x', (), {}, 1), lambda: type('x', ())):
    try:
        build()
    except TypeError as error:
        print(error)
''',
    "unpacked_type_calls": r'''
# type called with unpacked arguments
import abc

parts = ('Made', (dict,), {'x': 1})
made = type(*parts)
print(made.__name__, made.x, made(a=1), type(parts[0], *parts[1:]).__name__)


class Meta(abc.ABCMeta):
    def __new__(mcls, *args, **kwargs):
        return abc.ABCMeta.__new__(mcls, *args, **kwargs)


class Shape(metaclass=Meta):
    def __init_subclass__(cls, **kwargs):
        cls.options = kwargs

    @abc.abstractmethod
    def area(self):
        ...


class Square(Shape, sides=4):
    def area(self):
        return 2


print(type(Square).__name__, Square.options, Square().area(), sorted(Shape.__abstractmethods__))
try:
    Shape()
except TypeError as error:
    print(error)
one = (5,)
print(type(*one).__name__, type(*one, **{}).__name__)
print(type(*one) is int, type(*one) == str)
pair = {'level': 7}
print(type('Three', (Shape,), {}, **pair).options, type('Four', (Shape,), {}, deep=1, **pair).options)
for build in (lambda: type(5, a=1), lambda: type(*one, a=1), lambda: type(*one, 2), lambda: type(),
              lambda: type('Five', (Shape,), {}, level=1, **pair), lambda: type('Six', (), {}, a=1)):
    try:
        build()
    except TypeError as error:
        print(error)
''',
    "repeated_keywords": r'''
class Shape:
    def __init_subclass__(cls, level=0, **more):
        cls.level = level
        print(cls.__name__, level, more)


pair = {"level": 7}


class Meta(type):
    def __new__(mcls, name, bases, body, **more):
        return super().__new__(mcls, name, bases, body, z=1, **more)


def attempt(label, call):
    try:
        print(label, call())
    except TypeError as error:
        print(label, error)


attempt("type", lambda: type("Five", (Shape,), {}, level=1, **pair))
attempt("type ok", lambda: type("Six", (Shape,), {}, other=1, **pair).level)
attempt("type twice", lambda: type("Seven", (Shape,), {}, **pair, **pair))
attempt("new", lambda: type.__new__(type, "Eight", (Shape,), {}, level=1, **pair))
attempt("new ok", lambda: type.__new__(type, "Nine", (Shape,), {}, **pair).level)
attempt("super", lambda: Meta("Ten", (Shape,), {}, z=2))
attempt("super ok", lambda: Meta("Eleven", (Shape,), {}, y=2).level)
print(type.__new__.__name__, type.__new__.__qualname__)
make = type.__new__
attempt("value", lambda: make(type, "Twelve", (Shape,), {}, level=1, **pair))
''',

}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_class_keywords_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])
