"""collections: Counter, ChainMap, deque, OrderedDict and the User classes."""
import collections, copy
from collections import *


def err(fn):
    try:
        print('ok', fn())
    except Exception as e:
        print(type(e).__name__ + ': ' + str(e))


c = Counter('abracadabra')
d = Counter(a=1, b=5)
print(c, c.most_common(2), c.most_common(), c.total(), sorted(c.elements()), c['zz'], 'zz' in c)
print(c + d, c - d, c & d, c | d, c ^ d if hasattr(Counter, '__xor__') else '', +Counter(a=-1, b=2))
print(-Counter(a=-1, b=2))
print(c == Counter('abracadabra'), c != d, d <= c, Counter(a=1) < Counter(a=2), Counter(a=1) >= Counter(b=0))
print(Counter(a=0) == Counter())
c.subtract('aaa')
print(c)
c.subtract(b=1)
c.update('xx')
c.update({'y': 3}, z=1)
print(c)
del c['nope']
del c['x']
print(c)
c += Counter(q=2)
c -= Counter(q=1)
print(c)
c &= Counter(a=1, q=1)
print(c)
c |= Counter(k=4)
print(c)
print(c.copy())
print(type(c.copy()))
print(repr(Counter()))
print(Counter(None))
print(Counter([1, 1, 2]))
c ^= Counter(k=1) if hasattr(Counter, '__ixor__') else c
print(c)
err(lambda: Counter.fromkeys('a'))
err(lambda: Counter(1, 2))
err(lambda: Counter(a=1) + 3)
err(lambda: Counter(a=1) < 3)
print(c.__reduce__())
print(copy.copy(c))
print(copy.deepcopy(c))
print(Counter[int])
print(Counter(a=1, b='x'))
m = ChainMap({'a': 1}, {'a': 2, 'b': 3})
print(m, m['a'], m['b'], list(m), len(m), dict(m), m.maps, m.parents, m.new_child({'c': 1}), m.new_child(z=1))
print(m.get('q'), 'b' in m, bool(ChainMap()))
m['b'] = 9
print(m.maps)
del m['b']
err(lambda: m.pop('b'))
err(lambda: m['q'])
print(m.pop('a'), m.maps)
err(m.popitem)
m.clear()
print(m | {'z': 1})
print({'z': 1} | m)
print(type(m | {}).__name__)
print(ChainMap.fromkeys('ab', 1))
print(m.copy())
print(copy.copy(m))
m |= {'y': 2}
print(m)


class CM2(ChainMap):

    def __missing__(self, k):
        return k * 2


print(CM2()['ab'], CM2())
p = namedtuple('P', 'x y z', defaults=[8, 9])
print(p(1), p(1, 2)._asdict(), p._fields, p._field_defaults)
print(p(1)._replace(x=5), p._make([1, 2, 3]), p.__doc__)
print(p.x.__doc__, p.__match_args__, p(1) == (1, 8, 9))
print(p.__slots__, p.__module__)
err(lambda: p())
err(lambda: p(1)._replace(q=1))
err(lambda: namedtuple('A', 'x x'))
err(lambda: namedtuple('A', '_x'))
err(lambda: namedtuple('A', 'def'))
print(namedtuple('A', 'def x x _y', rename=True)._fields)
err(lambda: namedtuple('A', 'x', defaults=[1, 2]))
err(lambda: p._make([1]))
print(p(1).__getnewargs__())
print(copy.copy(p(1)))
print(copy.replace(p(1), y=0))


class PP(namedtuple('PP', 'a b')):

    def s(self):
        return self.a + self.b


print(PP(1, 2).s(), PP(1, 2), hash(PP(1, 2)) == hash((1, 2)))
o = OrderedDict([('a', 1), ('b', 2), ('c', 3)])
o.move_to_end('a')
print(o, o.popitem(last=False))
print(list(reversed(o)))
print(o == {'c': 3, 'a': 1})
print(o == OrderedDict([('a', 1), ('c', 3)]))
o.move_to_end('a', last=False)
print(o)
print(o | {'z': 1})
print(OrderedDict.fromkeys('ab'))
print(o.copy())
print(list(reversed(o.items())))
print(o.setdefault('n', 4))
err(lambda: o.move_to_end('zz'))
err(lambda: OrderedDict().popitem())
dd = defaultdict(list, a=[1])
dd['b'].append(2)
print(dd, dd.default_factory, dd.copy(), dd | {'q': 1})
print(copy.copy(dd), dd.get('no'), type({} | dd).__name__)
dd.default_factory = None
err(lambda: dd['zz'])
err(lambda: defaultdict(3))
q = deque([1, 2, 3], maxlen=3)
q.append(4)
q.appendleft(0)
q.rotate(1)
print(q, q.maxlen, q + deque([1]))
print(q * 2, q.index(3), q.count(3))
print(list(reversed(q)), q.copy())
print(q == deque(q), q < deque([9]))
q.extend([7, 8])
q.extendleft([5, 6])
q.insert(1, 3) if len(q) < 3 else None
print(q)
q.remove(6)
q.insert(1, 'i')
print(q)
err(lambda: q.insert(0, 1))
err(lambda: q.remove(99))
err(lambda: deque().pop())
err(lambda: deque(maxlen=-1))
err(lambda: q[10])
q[0] = 2
del q[1]
q.reverse()
q.clear()
print(q)
print(bool(q))


class UD(UserDict):

    def __setitem__(self, k, v):
        self.data[k] = v * 2

    def __missing__(self, k):
        return 'miss ' + str(k)


u = UD({'a': 1}, b=2)
print(u, u['a'], u['zz'], len(u), 'a' in u, 'zz' in u, u.get('zz', 0), dict(u), u.data)
print(u | {'c': 1}, {'c': 1} | u, type(u | {}).__name__, u == {'a': 2, 'b': 4})
print(isinstance(u, collections.abc.MutableMapping), isinstance(u, dict))
u.update(d=4)
u |= {'e': 1}
del u['a']
print(u)
print(u.copy())
print(copy.copy(u))
print(UserDict.fromkeys('ab', 1))
print(sorted(u.items()))
print(u.pop('b'))
print(u.setdefault('n', 1))
print(sorted(u))
err(lambda: UserDict()['x'])
l = UserList([3, 1, 2])
l.append(5)
l.sort()
print(l, l[0], l[1:3], type(l[1:3]).__name__, l + [1], [1] + l)
print(l * 2, 2 * l, len(l), 3 in l, l == [1, 2, 3, 5], l < [2])
print(l.index(3), l.count(1), l.data, UserList('ab'))
print(UserList(l), isinstance(l, list))
print(isinstance(l, collections.abc.MutableSequence))
l += [9]
l *= 2
l.insert(0, 7)
l.reverse()
l.pop()
l.remove(9)
l.extend(UserList([1]))
l[0] = 'z'
del l[1]
print(l)
print(l.copy())
print(copy.copy(l))
l.clear()
print(l)
err(lambda: l[1])
s = UserString('Hello')
print(s, repr(s), s.upper(), type(s.upper()).__name__, s + ' x', 'y ' + s, s * 2, s[1])
print(s[1:3], len(s), 'ell' in s, s == 'Hello', s < 'I', hash(s) == hash('Hello'))
print(int(UserString('12')), float(UserString('1.5')), s.replace('l', 'L'))
print(s.split('l'), s.join(['a', 'b']), s.encode(), s % (), UserString('%s!') % 'a')
print(s.find('l'), s.startswith('He'), s.center(9, '*'), s.zfill(8), s.partition('l'))
print(s.isalpha(), s.swapcase(), s.casefold(), s.format())
print(UserString('{x}').format_map({'x': 1}), s.translate({72: 'J'}))
print(s.removeprefix('He'), s.removesuffix('lo'), s.count('l'), s.index('l'))
print(isinstance(s, str), UserString(5), sorted(s), s.maketrans('a', 'b'), s.title())
print(s.splitlines(), s.rsplit('l', 1))
err(lambda: s.index('q'))
print(sorted(collections.__all__))
print(collections.abc.__name__)
# The elements are hashed before they are looked up.
err(lambda: Counter([[1]]))
err(lambda: Counter([{1: 2}]))


class Settings(UserDict):
    pass


settings = Settings(a=1)
other = settings.copy()
other['b'] = 2
print(type(other).__name__, other, settings)
