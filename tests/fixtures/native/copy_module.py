"""copy: every protocol method, builtin and library values, replace()."""
import copy
import types


def err(fn):
    try:
        print('ok', fn())
    except Exception as e:
        print(type(e).__name__ + ': ' + str(e))


class A:

    def __init__(self, x):
        self.x = x
        self.me = self

    def __eq__(self, o):
        return self.x == o.x


a = A([1, [2]])
b = copy.copy(a)
c = copy.deepcopy(a)
print(b.x is a.x, b.me is a, c.x == a.x, c.x is a.x)
print(c.me is c, type(c) is A)


class H:

    def __copy__(self):
        return 'copied'

    def __deepcopy__(self, memo):
        memo['seen'] = 1
        return ('deep', type(memo).__name__)


memo = {}
print(copy.copy(H()), copy.deepcopy(H(), memo), 'seen' in memo, copy.deepcopy([H()]))


class S:
    __slots__ = ('a', 'b')


s = S()
s.a = [1]
t = copy.copy(s)
u = copy.deepcopy(s)
print(t.a is s.a, u.a, u.a is s.a, hasattr(u, 'b'))


class G:

    def __init__(self):
        self.v = 1
        self.w = 2

    def __getstate__(self):
        return {'v': 5}

    def __setstate__(self, st):
        self.got = st


g = copy.copy(G())
print(g.__dict__, copy.deepcopy(G()).__dict__)


class R:

    def __init__(self, n=0, m=0):
        self.n = n
        self.m = m

    def __reduce__(self):
        return (R, (7, 8), {'z': 1})


r = copy.copy(R())
print(r.__dict__, copy.deepcopy(R()).__dict__)


class NA:

    def __new__(cls, *a, **k):
        self = object.__new__(cls)
        self.a = a
        self.k = k
        return self

    def __getnewargs_ex__(self):
        return ((1, 2), {'q': 3})


print(copy.copy(NA()).k, copy.deepcopy(NA()).a)


class LS(list):
    pass


class DS(dict):
    pass


ls = LS([1, [2]])
ls.tag = [3]
l2 = copy.copy(ls)
l3 = copy.deepcopy(ls)
print(l2, l2.tag is ls.tag)
print(type(l2).__name__, l3)
print(l3.tag is ls.tag)
print(l3[1] is ls[1])
ds = DS(a=[1])
ds.t = 1
d2 = copy.copy(ds)
d3 = copy.deepcopy(ds)
print(d2, d2.t, type(d2).__name__)
print(d3['a'] is ds['a'])
L = [1]
L.append(L)
M = copy.deepcopy(L)
print(M[1] is M, len(M))
D = {}
D['d'] = D
E = copy.deepcopy(D)
print(E['d'] is E)
T = ([],)
T[0].append(T)
U = copy.deepcopy(T)
print(U[0][0] is U)
print(U is T)
tt = (1, (2, 3))
print(copy.deepcopy(tt) is tt)
print(copy.copy(tt) is tt)
for x in (None, 1, 2.5, 1j, 'a', b'a', ..., NotImplemented, int, len, lambda: 1, range(3), slice(1), property(), frozenset([1]), frozendict(a=1)):
    print(copy.copy(x) is x, copy.deepcopy(x) is x, end=' ')
print()
print(copy.copy(bytearray(b'ab')), copy.deepcopy({1, 2}), copy.copy({1, 2}))
err(lambda: copy.copy((i for i in 'a')))
err(lambda: copy.deepcopy(copy))
err(lambda: copy.replace(3, a=1))
print(copy.Error)
print(copy.error is copy.Error)
print(sorted(copy.__all__))


class Rep:

    def __replace__(self, /, **k):
        return k


print(copy.replace(Rep(), a=1), copy.replace(types.SimpleNamespace(a=1, b=2), b=3))
e = copy.copy(ValueError('a', 1))
print(repr(e))
print(repr(copy.deepcopy(KeyError([1]))))


class ExcA(Exception):

    def __init__(self, a, b):
        super().__init__(a, b)
        self.a = a
        self.extra = [1]


x = ExcA(1, 2)
y = copy.copy(x)
print(repr(y), y.extra is x.extra, repr(copy.deepcopy(x)))
import datetime, decimal, collections, fractions, enum, uuid, array


class Col(enum.Enum):
    RED = 1


print(copy.deepcopy([datetime.date(2020, 1, 2), decimal.Decimal('1.5'), collections.deque([1], 3), collections.OrderedDict(a=1), fractions.Fraction(1, 3), Col.RED, collections.Counter('a'), collections.defaultdict(int, a=1), array.array('i', [1])]))
print(copy.copy(Col.RED) is Col.RED)
