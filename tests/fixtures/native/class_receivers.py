"""What ``cls`` is in class methods and metaclass methods, and what classmethod binds."""
import functools
import types


class A:
    @classmethod
    def make(cls):
        return cls.build() + " " + cls.build("x")

    @classmethod
    def build(cls, tag="-"):
        return cls.__name__ + tag

    @classmethod
    def describe(cls, item):
        return cls.show(item)

    def show(self, mark="!"):
        return type(self).__name__ + mark

    def __new__(cls, *args):
        cls.count(1)
        return super().__new__(cls)

    @classmethod
    def count(cls, n):
        print("count", cls.__name__, n)


class B(A):
    pass


print(A.make(), B.make(), B().make())
print(A.describe(A()), B.describe(B()))


class Meta(type):
    def known(cls):
        return "known " + cls.__name__

    def ask(cls):
        return cls.known() + " / " + cls.label()

    def label(cls):
        return "label " + cls.__name__

    def attr(cls):
        return cls.size

    def put(cls, value):
        cls.size = value
        return cls

    def __len__(cls):
        return 7

    def total(cls):
        return len(cls) + cls.size


class One(metaclass=Meta):
    size = 3


class Two(One):
    size = 4

    @classmethod
    def label(cls):
        return "own label " + cls.__name__


print(One.ask(), Two.ask(), One.attr(), Two.attr(), One.put(9) is One, One.size, Two.size, One.total(), Two.total())


class Pair:
    def __init__(self, a, b=0, *, c=1):
        self.a = a
        self.b = b
        self.c = c


class Maker:
    make = classmethod(Pair)
    part = classmethod(functools.partial(Pair, 8))


class Child(Maker):
    pass


p = Child.make(b=3, c=9)
print(p.a is Child, p.b, p.c)
print(Maker.make().b, Maker.make(4).b, Child().make(5, c=6).c)
q = Maker.part(c=2)
print(q.a, q.b is Maker, q.c)
m = types.MethodType(Pair, "me")
print(m(2).a, m(b=7).b, type(m).__name__)


class Broken:
    broken = classmethod(3)


try:
    Broken.broken()
except TypeError as e:
    print(e)
for value in (-1, 10 ** 30, "text", None, True, 1.5, (1, 2)):
    Broken.broken = classmethod(value)
    for owner in (Broken, Broken()):
        try:
            owner.broken(1)
        except TypeError as e:
            print(e)
try:
    Maker.make(1, 2, 3)
except TypeError as e:
    print(e)
for i in range(2000):
    Child.make(b=i)


class Caller:
    def __call__(self, *args):
        return args[1:], args[0].__name__


class Holder:
    call = classmethod(Caller())
    __class_getitem__ = classmethod(Pair)


print(Holder.call(1, 2), Holder[3].a is Holder, Holder[3].b)


class Static:
    """A static function of a builtin type takes no receiver from an instance."""
    table = str.maketrans
    raw_table = bytes.maketrans
    allocate = object.__new__
    from_hex = bytes.fromhex
    keys = dict.fromkeys
    size = len


static = Static()
print(static.table("a", "b"), Static.table({"a": 1}), static.raw_table(b"a", b"b")[97])
print(type(static.allocate(Static)).__name__, static.from_hex("41"), static.keys("ab"), static.size([1]))
