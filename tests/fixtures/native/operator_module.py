"""operator: each function, the getters and the caller, with their errors."""
import copy
import operator as o


def err(fn):
    try:
        print('ok', fn())
    except Exception as e:
        print(type(e).__name__ + ': ' + str(e))


print(o.add(1, 2), o.sub(3, 1), o.mul(2, 3), o.truediv(7, 2), o.floordiv(7, 2), o.mod(7, 3), o.pow(2, 5))
print(o.neg(2), o.pos(-2), o.abs(-3), o.inv(5), o.invert(5), o.lshift(1, 4), o.rshift(16, 2), o.and_(6, 3))
print(o.or_(6, 3), o.xor(6, 3), o.not_([]), o.truth([1]), o.is_(1, 1), o.is_not(1, None), o.is_none(None))
print(o.is_not_none(1), o.lt(1, 2), o.le(1, 1), o.eq(1, 1), o.ne(1, 1), o.ge(1, 2), o.gt(1, 2))
print(o.concat([1], [2]), o.contains([1], 1), o.countOf([1, 1, 2], 1), o.indexOf([3, 4], 4), o.index(True))


class Hinted:

    def __length_hint__(self):
        return 7


print(o.length_hint([1, 2]), o.length_hint(3, 9), o.length_hint(Hinted()), o.length_hint(iter(Hinted, 1), 4))
l = [1, 2, 3]
o.setitem(l, 0, 9)
o.delitem(l, 1)
print(l, o.getitem(l, 0), o.iadd(l, [4]) is l, o.imul(2, 3))
print(o.iconcat(l, [5]), o.isub(5, 2), o.iand(6, 3))
print(o.ior(6, 1), o.ixor(6, 1), o.ilshift(1, 2))
print(o.irshift(8, 1), o.imod(7, 4), o.ipow(2, 3))
print(o.itruediv(1, 2), o.ifloordiv(7, 2))
print(o.call(lambda *a, **k: (a, k), 1, z=2))
ig = o.itemgetter(1)
print(ig([5, 6]), o.itemgetter(0, 2)('abc'), ig, o.itemgetter(1, 'a'))
print(o.itemgetter(slice(1, 3))([1, 2, 3, 4]))


class Box:
    x = [1]


a = Box()
a.me = a
ag = o.attrgetter('x')
print(ag(a) is a.x)
print(o.attrgetter('me.x', 'x')(a))
print(ag)
print(o.attrgetter('a.b', 'c'))
mc = o.methodcaller('split', 'b', maxsplit=1)
print(mc('abab'))
print(mc)
print(o.methodcaller('upper')('q'))
for f in (lambda: o.itemgetter(), lambda: o.attrgetter(), lambda: o.attrgetter(1), lambda: o.methodcaller(3), lambda: ig([]), lambda: o.indexOf([1], 5), lambda: o.length_hint(1, 'a'), lambda: o.concat(1, 2), lambda: o.index('a'), lambda: ag(3), lambda: o.length_hint(type('Z', (), {'__length_hint__': lambda s: -1})()), lambda: o.length_hint(type('Z', (), {'__length_hint__': lambda s: 'a'})())):
    err(f)
print(copy.copy(ig)([1, 2]), ig.__reduce__(), mc.__reduce__(), ag.__reduce__(), ig == o.itemgetter(1), type(ig))
print(o.itemgetter.__module__, sorted(o.__all__), o.__add__(1, 2), o.__getitem__([5], 0))
print(o.__contains__([5], 5))
