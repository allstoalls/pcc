"""types: the runtime's types by their CPython names."""
import copy
import sys
import types
from types import *


def err(fn):
    try:
        print('ok', fn())
    except Exception as e:
        print(type(e).__name__ + ': ' + str(e))


def f(a):

    def g():
        return a
    return g


def gen():
    yield 1


async def co():
    return 1


async def ag():
    yield 1


class C:
    __slots__ = ('sl',)

    def m(self):
        return 1

    @property
    def p(self):
        return 2


class D:
    pass


names = sorted(types.__all__)
print(names, len(names))
for n in names:
    v = getattr(types, n)
    print(n, v if isinstance(v, type) else type(v).__name__)
c = co()
print(type(c) is CoroutineType, isinstance(c, CoroutineType), type(c).__name__)
c.close()
a = ag()
print(type(a) is AsyncGeneratorType, type(a).__name__)
print(type(gen()) is GeneratorType, isinstance(gen(), GeneratorType), isinstance(iter([]), GeneratorType))
print(type(f) is FunctionType is LambdaType, type(C().m) is MethodType)
print(type(len) is BuiltinFunctionType is BuiltinMethodType, type([].append) is BuiltinMethodType)
print(type(f.__code__) is CodeType, type(types) is ModuleType)
try:
    raise ValueError
except ValueError as e:
    tb = e.__traceback__
print(type(tb) is TracebackType, type(tb.tb_frame) is FrameType, type(sys._getframe()) is FrameType)
print(type(object.__init__) is WrapperDescriptorType, type(object().__str__) is MethodWrapperType)
print(type(str.join) is MethodDescriptorType)
print(type(C.__dict__['sl']) is MemberDescriptorType)
print(isinstance(f, FunctionType), isinstance(len, FunctionType), isinstance(C.m, FunctionType))
print(isinstance(C().m, (FunctionType, MethodType)), isinstance(None, NoneType), type(...) is EllipsisType)
print(type(NotImplemented) is NotImplementedType, type(int | str) is UnionType, type(list[int]) is GenericAlias)
print(isinstance(int | None, UnionType))
print(MethodType(lambda s, x: (s, x), 5)(6), MethodType(f, 1).__self__, MethodType(f, 1).__func__ is f)
err(lambda: MethodType(1, 2))
err(lambda: MethodType(f, None))
cell = CellType(5)
print(cell.cell_contents, CellType(5) == CellType(5), CellType() == CellType())
print(CellType(3) < CellType(4))
cell.cell_contents = 6
print(cell.cell_contents)
err(lambda: CellType().cell_contents)


s = SimpleNamespace(b=1, a='x')
print(s, s.b, s == SimpleNamespace(a='x', b=1), s != SimpleNamespace())
print(vars(s), SimpleNamespace({'a': 1}, b=2), SimpleNamespace([('q', 1)]))
print(copy.replace(s, b=5), s.__reduce__(), copy.copy(s))
print(copy.deepcopy(s) == s)
s.c = s
print(s)
del s.c
err(lambda: s.zz)
err(lambda: SimpleNamespace(1))
err(lambda: SimpleNamespace({1: 2}))
err(lambda: SimpleNamespace(1, 2))
err(lambda: s < s)
err(lambda: hash(s))
err(lambda: s == 3)
err(lambda: SimpleNamespace({'a': 1}, {'b': 1}))


class NS(SimpleNamespace):
    pass


print(NS(a=1), NS(a=1) == SimpleNamespace(a=1), type(copy.replace(NS(a=1), a=2)).__name__)
d = {'a': 1, 'b': 2}
m = MappingProxyType(d)
print(m, m['a'], 'a' in m, len(m), list(m), m.get('q'))
print(m.get('q', 3), list(m.items()), list(m.keys()))
print(list(m.values()), m == d, m == MappingProxyType(d))
print(m != {}, m | {'c': 1}, {'c': 1} | m, m.copy())
print(type(m.copy()).__name__, list(reversed(m)), repr(m))
print(str(m), bool(MappingProxyType({})))
d['z'] = 3
print(m['z'])
print(type(m))


def seti():
    m['a'] = 1


def deli():
    del m['a']


def ior():
    global m
    m |= {}


def sa():
    m.x = 1


err(seti)
err(deli)
err(ior)
err(sa)
err(lambda: m['zz'])
err(lambda: MappingProxyType(3))
err(lambda: MappingProxyType([1]))
err(lambda: MappingProxyType())
err(lambda: hash(m))
err(lambda: m < m)
err(lambda: hash(MappingProxyType(frozendict(a=1))) == hash(frozendict(a=1)))
print(isinstance(m, dict), type(object.__dict__) is MappingProxyType, type(NS.__dict__) is MappingProxyType)
print(MappingProxyType[int, str])
match m:
    case {'a': 1, **rest}:
        print('matched', rest)


class Meta(type):

    @classmethod
    def __prepare__(mcls, name, bases, **kw):
        print('prep', name, bases, kw)
        return {'prepared': 1}

    def __new__(mcls, name, bases, ns, **kw):
        print('new', name, sorted(ns), kw)
        return super().__new__(mcls, name, bases, ns)

    def __init__(cls, name, bases, ns, **kw):
        super().__init__(name, bases, ns)


X = new_class('X', (), {'metaclass': Meta, 'z': 1}, lambda ns: ns.update(q=5))
print(X.q, X.prepared)
print(type(X).__name__)
print(X.__module__ in ('types', 'abc', '__main__'))


class Ent:

    def __mro_entries__(self, bases):
        return (int, NS)[:1]


Y = new_class('Y', (Ent(),))
print(Y.__bases__, len(Y.__orig_bases__))
print(isinstance(Y(3), int), resolve_bases((Ent(), str)))
print(resolve_bases((int,)))
print(get_original_bases(Y)[0].__class__.__name__)
print(get_original_bases(int), get_original_bases(NS))


class G1(list[int]):
    pass


print(get_original_bases(G1), G1.__bases__)
err(lambda: get_original_bases(3))
print(prepare_class('Q', (X,), {'k': 1})[2])
print(prepare_class('Q')[0])
print(prepare_class('W', (int,), {'metaclass': lambda *a: 1})[1:])


class M2(type):
    pass


class Z2(metaclass=M2):
    pass


err(lambda: prepare_class('Q', (X, Z2)))
err(lambda: resolve_bases((type('E', (), {'__mro_entries__': lambda s, b: 3})(),)))
err(lambda: new_class('Sub', (X,), {}).prepared)
err(lambda: new_class('K', (), {'bad': 1}))


class DA:

    @DynamicClassAttribute
    def v(self):
        """doc v"""
        return 'inst'

    @v.setter
    def v(self, x):
        print('set', x)

    @v.deleter
    def v(self):
        print('del')


o = DA()
print(o.v, DA.__dict__['v'].__doc__)
o.v = 3
del o.v
err(lambda: DA.v)


class DB:

    @DynamicClassAttribute
    def w(self):
        return 1


def setw():
    DB().w = 1


def delw():
    del DB().w


err(setw)
err(delw)


@types.coroutine
def tc():
    x = (yield 1)
    return x


u = tc()
print(u.send(None))
try:
    u.send('r')
except StopIteration as e:
    print('stop', e.value)


@types.coroutine
def plain():
    return iter([])


print(tc.__code__.co_flags & 256, plain.__name__, plain.__wrapped__ is not None)
err(lambda: types.coroutine(3))


class PG:

    def __init__(self):
        self.n = 0

    def send(self, v):
        self.n += 1
        return self.n

    def throw(self, *a):
        raise a[0]

    def close(self):
        print('closed')

    def __iter__(self):
        return self

    def __next__(self):
        return self.send(None)


@types.coroutine
def pgw():
    return PG()


w = pgw()
print(type(w).__name__, w.send(None), next(w))
w.close()
g = GenericAlias(list, (int,))
print(g, g.__origin__, g.__args__, g.__parameters__, g == list[int], hash(g) == hash(list[int]), g(), dict[str, int], tuple[()], tuple[int, ...], list[int].append, type(g), isinstance(g, type), list[list[int]], *list[int])
err(lambda: g[int])
err(lambda: isinstance([], g))
err(lambda: issubclass(list, g))
un = int | str | None
print(un, un.__args__, un == None | str | int, int | int, isinstance(3, un))
print(isinstance(2.0, un), issubclass(bool, un), un | float)
print(hash(un) == hash(str | None | int), type(un))
err(lambda: int | 3)
err(lambda: isinstance(3, list[int] | int))
err(lambda: un())
mod = ModuleType('mm', 'doc')
print(mod, mod.__doc__, mod.__name__, sorted(vars(mod)))
mod.x = 1
print(mod.x)
err(lambda: mod.y)
err(lambda: ModuleType())
mod.__getattr__ = lambda n: 'ga ' + n
print(mod.y)
