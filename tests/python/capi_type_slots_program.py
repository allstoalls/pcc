import operator
import typeprobe
from typeprobe import Base, Child, Partial, Mixin, Both, Front, Bare


def show(label, call):
    try:
        value = call()
    except Exception as error:
        print(label, type(error).__name__ + ":", error)
    else:
        print(label, value)


def operators(a, b):
    show(" +", lambda: a + b)
    show(" -", lambda: a - b)
    show(" *", lambda: a * b)
    show(" %", lambda: a % b)
    show(" divmod", lambda: divmod(a, b))
    show(" **", lambda: a ** b)
    show(" pow", lambda: pow(a, b, 7))
    show(" <<", lambda: a << b)
    show(" >>", lambda: a >> b)
    show(" &", lambda: a & b)
    show(" ^", lambda: a ^ b)
    show(" |", lambda: a | b)
    show(" //", lambda: a // b)
    show(" /", lambda: a / b)
    show(" @", lambda: a @ b)


def compare(a, b):
    show(" <", lambda: a < b)
    show(" <=", lambda: a <= b)
    show(" ==", lambda: a == b)
    show(" !=", lambda: a != b)
    show(" >", lambda: a > b)
    show(" >=", lambda: a >= b)


def unary(a):
    show(" -a", lambda: -a)
    show(" +a", lambda: +a)
    show(" ~a", lambda: ~a)
    show(" abs", lambda: abs(a))
    show(" bool", lambda: (bool(a), not a))
    show(" int", lambda: int(a))
    show(" float", lambda: float(a))
    show(" index", lambda: operator.index(a))
    show(" range", lambda: list(range(a)))


def inplace(make, b):
    x = make(3); x += b; print(" +=", x)
    x = make(3); x -= b; print(" -=", x)
    x = make(3); x *= b; print(" *=", x)
    x = make(3); x %= b; print(" %=", x)
    x = make(3); x **= b; print(" **=", x)
    x = make(3); x <<= b; print(" <<=", x)
    x = make(3); x >>= b; print(" >>=", x)
    x = make(3); x &= b; print(" &=", x)
    x = make(3); x ^= b; print(" ^=", x)
    x = make(3); x |= b; print(" |=", x)
    x = make(3); x //= b; print(" //=", x)
    x = make(3); x /= b; print(" /=", x)
    x = make(3); x @= b; print(" @=", x)


def assign(a, name, value):
    setattr(a, name, value)
    return getattr(a, name)


def store(a, key, value):
    a[key] = value
    return a.link


def remove(a, key):
    del a[key]
    return a.link


def protocol(a):
    show(" repr", lambda: repr(a))
    show(" str", lambda: str(a))
    show(" format", lambda: f"{a} {a!r} {[a]}")
    show(" percent", lambda: "%s %r" % (a, a))
    show(" hash", lambda: hash(a) if 0 <= hash(a) < 100000 else "by address")
    show(" len", lambda: len(a))
    show(" item", lambda: a[1])
    show(" key", lambda: a["k"])
    show(" slice", lambda: a[1:2])
    show(" tuple key", lambda: a[1, 2])
    show(" missing", lambda: a[77])
    show(" set", lambda: store(a, "k", 5))
    show(" del", lambda: remove(a, "k"))
    show(" in", lambda: (3 in a, 4 in a))
    show(" iter", lambda: list(a))
    show(" unpack", lambda: [*a])
    show(" call", lambda: a(1, x=2))
    show(" call none", lambda: a())
    show(" method", lambda: a.method(1))
    show(" make", lambda: a.make(1))
    show(" plain", lambda: a.plain(1))
    show(" twice", lambda: a.twice)
    show(" kind", lambda: a.kind)
    show(" set twice", lambda: assign(a, "twice", 6))
    show(" set value", lambda: assign(a, "value", 3))
    show(" set extra", lambda: assign(a, "extra", 2))
    show(" set link", lambda: assign(a, "link", "x"))
    show(" set fixed", lambda: assign(a, "fixed", 3))
    show(" set kind", lambda: assign(a, "kind", 3))
    show(" set other", lambda: assign(a, "other", 3))
    show(" no attribute", lambda: a.nothing)
    show(" isinstance", lambda: (isinstance(a, Base), isinstance(a, Mixin), isinstance(a, object)))
    show(" type", lambda: (type(a).__name__, type(a).__module__, type(a).__bases__, type(a).__mro__))


for kind in (Base, Child, Partial, Both, Front):
    print("==", kind, kind.__name__)
    show(" slots", lambda: typeprobe.slots(kind))
    show(" mro", lambda: typeprobe.mro_names(kind))
    protocol(kind(3))
    operators(kind(3), 2)
    operators(2, kind(3))
    operators(kind(3), Base(4))
    operators(Base(4), kind(3))
    compare(kind(3), kind(3))
    compare(kind(3), Base(4))
    compare(kind(3), 3)
    unary(kind(3))
    unary(kind(0))
    inplace(kind, 2)
print("== mixin")
show("only", lambda: Both(1).only())
show("only", lambda: Front(1).only())
show("only", lambda: Base(1).only())
show("bare", lambda: repr(Bare()).split(" at ")[0])
show("bare", lambda: str(Bare()).split(" at ")[0])
show("bare", lambda: hash(Bare()) != 0)
show("bare", lambda: Bare() == Bare())
show("bare", lambda: Bare() + 1)
show("bare", lambda: -Bare())
show("bare", lambda: Bare()[0])
show("bare", lambda: len(Bare()))
show("bare", lambda: Bare()())
show("bare", lambda: list(Bare()))
show("bare", lambda: 1 in Bare())
show("bare", lambda: Bare() < Bare())
show("bare", lambda: bool(Bare()))
show("bare", lambda: int(Bare()))
print("== builtin types in C")
for kind in (int, float, bool, str, bytes, complex, tuple, list, dict, object, type, slice, memoryview, type(3), type(2.5), Base):
    show("token", lambda: typeprobe.is_token(kind))
print("== functions of the operator module")
a = Base(3)
for function in (operator.add, operator.sub, operator.mul, operator.mod, operator.pow, operator.lshift, operator.rshift,
                 operator.and_, operator.xor, operator.or_, operator.floordiv, operator.truediv, operator.matmul,
                 operator.iadd, operator.ipow, operator.imatmul, operator.getitem, operator.contains, operator.eq, operator.lt):
    show(" " + function.__name__, lambda: function(a, 2))
for function in (operator.neg, operator.pos, operator.invert, operator.not_, operator.truth):
    show(" " + function.__name__, lambda: function(a))
