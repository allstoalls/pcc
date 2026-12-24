"""Operators and other special methods of a class come from its metaclass."""
import operator


class Meta(type):
    def __add__(cls, other): return "add", cls.__name__, other
    def __radd__(cls, other): return "radd", cls.__name__, other
    def __sub__(cls, other): return "sub", cls.__name__, other
    def __mul__(cls, other): return "mul", cls.__name__, other
    def __rmul__(cls, other): return "rmul", cls.__name__, other
    def __truediv__(cls, other): return "truediv", cls.__name__, other
    def __rtruediv__(cls, other): return "rtruediv", cls.__name__, other
    def __floordiv__(cls, other): return "floordiv", cls.__name__, other
    def __mod__(cls, other): return "mod", cls.__name__, other
    def __pow__(cls, other, m=None): return "pow", cls.__name__, other, m
    def __matmul__(cls, other): return "matmul", cls.__name__, other
    def __and__(cls, other): return "and", cls.__name__, other
    def __xor__(cls, other): return "xor", cls.__name__, other
    def __lshift__(cls, other): return "lshift", cls.__name__, other
    def __rshift__(cls, other): return "rshift", cls.__name__, other
    def __divmod__(cls, other): return "divmod", cls.__name__, other
    def __imul__(cls, other): return "imul", cls.__name__, other
    def __neg__(cls): return "neg", cls.__name__
    def __pos__(cls): return "pos", cls.__name__
    def __invert__(cls): return "invert", cls.__name__
    def __abs__(cls): return "abs", cls.__name__
    def __lt__(cls, other): return cls.__name__ < getattr(other, "__name__", "")
    def __ge__(cls, other): return "ge"
    def __contains__(cls, item): return item == 5
    def __len__(cls): return 7
    def __bool__(cls): return cls.__name__ != "Falsy"
    def __iter__(cls): return iter((cls.__name__, 1))
    def __getitem__(cls, key): return "item", key
    def __setitem__(cls, key, value): print("set item", key, value)
    def __delitem__(cls, key): print("del item", key)
    def __int__(cls): return 11
    def __index__(cls): return 12
    def __float__(cls): return 1.5
    def __round__(cls, n=None): return "round", n
    def __format__(cls, spec): return "format " + spec
    def __enter__(cls): return "entered"
    def __exit__(cls, *a): print("exit", a[0])


class Or(type):
    def __or__(cls, other): return "or", cls.__name__, other
    def __ror__(cls, other): return "ror", cls.__name__, other


class A(metaclass=Meta): pass
class Falsy(metaclass=Meta): pass
class B(A): pass
class C(metaclass=Or): pass
class Plain: pass


def show(f, *a):
    try: print(repr(f(*a)))
    except TypeError as e: print("TypeError", e)


for name in ("add", "sub", "mul", "truediv", "floordiv", "mod", "pow", "matmul", "and_", "xor", "lshift", "rshift", "lt", "ge"):
    f = getattr(operator, name); show(f, A, 3); show(f, 3, A); show(f, A, "s"); show(f, B, Falsy) if name != "lt" else None
print(A + 1, 1 + A, A - 1, A * 3, 3 * A, A / 2, 2 / A, A // 2, A % 2, A ** 2, A @ 2, A & 2, A ^ 2, A << 2, A >> 2, divmod(A, 2), pow(A, 2, 3), -A, +A, ~A, abs(A))
print(A < B, A >= 1, 5 in A, 6 in A, len(A), bool(A), bool(Falsy), not Falsy, list(A), A[1], A["x", 2])
for f in (int, operator.index, float, round, lambda c: round(c, 2), lambda c: format(c, "spec"), lambda c: f"{c:x}", lambda c: [*range(20)][c], lambda c: "abc"[c:], lambda c: bytes(c), lambda c: range(c)[-1], lambda c: "%d" % c, lambda c: chr(c), lambda c: [0] * c, lambda c: complex(c), hex): show(f, A); show(f, Plain) if f is not bytes else None
A[1] = 2; del A[1]; x = A; x *= 4; print(x)
with A as e: print(e)
show(operator.mul, Plain, 3); show(operator.mul, 3, Plain); show(operator.add, Plain, Plain); show(operator.neg, Plain); show(operator.mul, int, 3); show(len, Plain)
show(lambda: 5 - A); show(lambda: A | 3); print(C | 3, 3 | C, C | int, Plain | C, (Plain | int) is not None)
print({A: 1}[A], A == A, A != B, hash(A) == hash(A), isinstance(A, Meta), type(A) is Meta, [1, 2] * 2, "ab" * 2)


class Equal(type):
    def __eq__(cls, other): return isinstance(other, Equal) and cls.tag == other.tag
    def __hash__(cls): return hash(cls.tag)


class Unhashable(type):
    def __eq__(cls, other): return "same"


class Sub(Meta):
    def __radd__(cls, other): return "sub radd", cls.__name__, other
    def __gt__(cls, other): return "sub gt"


class One(metaclass=Equal): tag = 1
class Uno(metaclass=Equal): tag = 1
class Two(metaclass=Equal): tag = 2
class U(metaclass=Unhashable): pass
class D(metaclass=Sub):
    def __int__(self): return 5
    def __eq__(self, other): return "instance"
    def __add__(self, other): return "instance"


print(One == Uno, One != Uno, One == Two, One != Two, {One: "a"}.get(Uno), {One, Uno, Two} == {Uno, Two}, One in [Uno], hash(One) == hash(1))
print(U == 5, U == U, U != U, 5 == U); show(hash, U); show(lambda: {U: 1})
print(A + D, A < D, D + A, D == D, D == A); show(int, Plain); show(int, One); show(abs, Plain); show(lambda: pow(Plain, 2, 3)); show(lambda: 2 ** D)
print(hash(Plain) != 0, hash(show) != 0, len({hash(c) for c in (Plain, A, B, int, str, show, len)}), sorted([B, A, Falsy]) == [A, B, Falsy])
print(C | C, C | A, int | C, C | None, None | C, Plain | None, A | int)
