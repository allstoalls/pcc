"""enum: every class, function and flag of the module."""
import enum, copy
from enum import *


def err(fn):
    try:
        print('ok', fn())
    except Exception as e:
        print(type(e).__name__ + ': ' + str(e))


print(sorted(enum.__all__), len(enum.__all__))


class Color(Enum):
    """colors"""
    RED = 1
    GREEN = 2
    CRIMSON = 1

    @property
    def low(self):
        return self.name.lower()

    @classmethod
    def first(cls):
        return cls.RED

    @staticmethod
    def st():
        return 'st'


print(Color.RED, repr(Color.RED), Color.RED.name, Color.RED.value, Color(1), Color['GREEN'], list(Color))
print(len(Color), Color.CRIMSON is Color.RED, Color.__members__, Color.RED in Color, 1 in Color, 9 in Color)
print('RED' in Color.__members__, Color.RED.low, Color.first(), Color.st(), Color.__doc__, type(Color), Color)
print(bool(Color.RED), hash(Color.RED) == hash('RED'), list(reversed(Color)))
err(lambda: Color(3))
err(lambda: Color['X'])
err(lambda: Color.X)


def seta():
    Color.RED = 5


def dela():
    del Color.RED


err(seta)
err(dela)
err(lambda: Color.RED < Color.GREEN)
err(lambda: Color.RED.GREEN)
print(copy.copy(Color.RED) is Color.RED, copy.deepcopy(Color.RED) is Color.RED, Color.RED == 1)
print(Color.RED != Color.GREEN, {Color.RED: 1}[Color.CRIMSON], f'{Color.RED}', '%s' % Color.RED)
print(format(Color.RED, '>12'), Color.RED.__class__, dir(Color.RED), dir(Color))


class Shape(Enum):
    _ignore_ = ['tmp']

    def _generate_next_value_(name, start, count, last):
        return name.lower() + str(count)
    tmp = 3
    SQ = auto()
    CI = auto()


print([m.value for m in Shape], hasattr(Shape, 'tmp'))


class Auto(Enum):

    @staticmethod
    def _generate_next_value_(name, start, count, last):
        return (name, start, count, list(last))
    A = auto()
    B = auto()

    @classmethod
    def _missing_(cls, value):
        return cls.A if value == '?' else None


print([m.value for m in Auto], Auto('?'))
err(lambda: Auto('!'))


class Planet(Enum):
    EARTH = (5.9, 6.3)
    MARS = (0.6, 3.3)

    def __init__(self, mass, radius):
        self.mass = mass
        self.radius = radius

    @property
    def dens(self):
        return round(self.mass / self.radius, 2)


print(Planet.EARTH.mass, Planet.MARS.dens, Planet((0.6, 3.3)), Planet(0.6, 3.3))


class New(bytes, Enum):

    def __new__(cls, value, label):
        o = bytes.__new__(cls, [value])
        o._value_ = value
        o.label = label
        return o
    A = (1, 'la')
    B = (2, 'lb')


print(New.A, New.B.label, New(2), New.A == b'\x01')


class Num(IntEnum):
    ONE = 1
    TWO = 2


print(Num.ONE, repr(Num.ONE), Num.ONE + 1, Num.ONE < Num.TWO, Num.ONE == 1, sorted([Num.TWO, Num.ONE]))
print([10, 20, 30][Num.ONE], f'{Num.TWO}', '%d' % Num.TWO, isinstance(Num.ONE, int), Num(2))
print(Num.TWO.to_bytes(1, 'big'), {1: 'a'}[Num.ONE])


class St(StrEnum):
    A = auto()
    BC = auto()
    Z = 'zed'


print(St.A, repr(St.BC), St.BC == 'bc', St.Z.upper(), 'x' + St.A, list(St), f'{St.Z:>5}', St('zed'))


def bads():

    class B(StrEnum):
        X = 1


err(bads)


class Perm(Flag):
    R = 4
    W = 2
    X = 1
    RWX = 7


p = Perm.R | Perm.W
print(p, repr(p), p.value, p.name, Perm.R in p, Perm.X in p, list(p), len(p), ~p)
print(p & Perm.R, p ^ Perm.R, bool(p & Perm.X), Perm(0), repr(Perm(0)), Perm(7))
print(list(Perm), Perm(3), Perm.RWX, Perm.R | Perm.W | Perm.X is Perm.RWX, ~Perm.R)
err(lambda: Perm(8))
err(lambda: Perm.R | 1)
err(lambda: 3 in Perm)


class IP(IntFlag):
    R = 4
    W = 2
    X = 1


print(IP.R | IP.W, repr(IP.R | 8), IP.R | 1, IP(9), ~IP.R, IP.R + 1, IP(0), IP.R & 6, (IP.R | IP.W).name)
print(-1 & IP.R, IP(-1), list(IP(6)))
for b in (STRICT, CONFORM, EJECT, KEEP):
    F = Flag('F', 'A B', boundary=b)
    try:
        v = F(9)
        print(b, repr(v), type(v).__name__)
    except Exception as e:
        print(b, type(e).__name__, str(e).splitlines()[0])
fe = Enum('Animal', 'ANT BEE CAT', start=5)
print(list(fe), fe.__module__, Enum('Q', ['A', 'B']))
print(list(Enum('Q', {'A': 'x'})), list(Enum('Q', [('A', 7)])))
print(IntEnum('I', 'A B').B + 1, Enum('T', 'A', type=str).A.value)
print(Enum('QN', 'A', qualname='X.QN', module='mo').A.__class__.__qualname__)


@unique
class U(Enum):
    A = 1
    B = 2


def nu():

    @unique
    class U2(Enum):
        A = 1
        B = 1


err(nu)


def vf():

    @verify(CONTINUOUS)
    class V(IntEnum):
        A = 1
        B = 3


err(vf)


def vn():

    @verify(NAMED_FLAGS)
    class V(Flag):
        A = 1
        B = 6


err(vn)


class Mem(Enum):
    A = member(3)
    F = member(lambda: 1)
    n = nonmember(4)

    def meth(self):
        return 'm'

    class Inner:
        pass


print(list(Mem) and [m.name for m in Mem], Mem.n, Mem.A.value, Mem.A.meth())


class Prop(Enum):
    A = 1

    @enum.property
    def B(self):
        return 'prop b'
    name2 = enum.property(lambda self: self._name_ + '2')


print(Prop.A.B, Prop.A.name2)
err(lambda: Prop.B)


class PM(Enum):

    @enum.property
    def value(self):
        return 'v:' + str(self._value_)
    A = 1


print(PM.A.value, PM.A._value_)


class Sh(Enum):
    X = 1

    def __str__(self):
        return 'sh ' + self.name

    def __format__(self, s):
        return 'fmt' + s


print(Sh.X, f'{Sh.X:a}', [Sh.X])


class Data(Enum):
    A = 1

    def __eq__(self, o):
        return True
    __hash__ = None


print(Data.A == 5)
print(show_flag_values(5), enum.bin(10), enum.bin(~10), enum.bin(5, 8))


class GP(Flag):
    A = 1
    B = 2


gp = global_enum(GP)
print(repr(gp.A | gp.B), gp.A, A, repr(B))


class GI(IntEnum):
    GA = 1


print(global_enum(GI).GA, repr(GI.GA), global_enum_repr(GI.GA), global_flag_repr(GP.A | GP.B))
print(global_str(GI.GA))


class Adder(Enum):
    A = 1


Adder.B = 0
print(Adder.B)


class AA(Enum):
    A = 1
    B = 2
    C = A
    _add = 1


print(AA.C, AA._add, [n for n in AA.__members__])


class Al(Enum):
    A = 1

    def __init__(self, v):
        self._add_alias_('ALT')
        self._add_value_alias_('one')


print(Al.ALT, Al('one'))


class Tup(tuple, Enum):
    A = (1, 2)


print(Tup.A, Tup.A[1], Tup.A.value)


class HasDict(Enum):
    A = {'k': 1}
    B = [1]


print(HasDict({'k': 1}), HasDict([1]))
print(isinstance(Color, EnumType), EnumType is EnumMeta, EnumType.__name__, issubclass(IntFlag, ReprEnum))
print(ReprEnum, FlagBoundary.STRICT, list(FlagBoundary), EnumCheck.UNIQUE, repr(EnumCheck.UNIQUE))
ed = EnumDict('nm')
ed['A'] = 1
print(ed, ed.member_names, ed._member_names)


def dup():
    ed['A'] = 2


err(dup)
print(Color.RED.__reduce_ex__(2), Color.RED.__objclass__ if hasattr(Color.RED, '__objclass__') else None)
print(Color._member_names_, Color._member_map_, Color._value2member_map_, Color._member_type_)
print(Color._use_args_ if hasattr(Color, '_use_args_') else None)
from enum import *
import enum


class M(type):
    pass


class WithM(metaclass=M):
    pass


class BelowM(WithM):
    pass


class Color(Enum):
    RED = 1


print(isinstance(WithM, M), isinstance(BelowM, M), isinstance(Color, EnumType), isinstance(Color, enum.EnumType))
print(isinstance(Color, EnumMeta))


def f(x):
    return (isinstance(x, M), isinstance(x, EnumType), isinstance(x, type))


print(f(WithM), f(Color), f(1))
print(repr(Color._use_args_))
import sys
print(sys.__dict__['maxsize'] == sys.maxsize, vars(sys) is sys.__dict__, sys.__name__)
print(type(sys.__dict__).__name__)


def g():
    glob = sys.__dict__
    return ('maxsize' in glob, glob['__name__'])


print(g())
