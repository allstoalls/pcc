"""Comparisons, class methods, properties and calls on objects of a program's classes.

Each function gets its objects as plain parameters, so nothing but the object
tells the compiled code what to do. Each line runs several times: the first
time a lookup decides, and later what the place has kept.
"""
import operator

log = []
COMPARE = (operator.lt, operator.le, operator.eq, operator.ne, operator.gt, operator.ge)
SIGNS = ("<", "<=", "==", "!=", ">", ">=")


class Plain:
    pass


class Other:
    pass


class Money:
    def __init__(self, amount):
        self.amount = amount

    def __eq__(self, other):
        log.append(("eq", self.amount))
        if isinstance(other, Money):
            return self.amount == other.amount
        if isinstance(other, int):
            return self.amount == other
        return NotImplemented

    def __lt__(self, other):
        log.append(("lt", self.amount))
        if isinstance(other, Money):
            return self.amount < other.amount
        if isinstance(other, (int, float)):
            return self.amount < other
        return NotImplemented

    def __hash__(self):
        return hash(self.amount)


class Coin(Money):
    def __gt__(self, other):
        log.append(("coin gt", self.amount))
        return NotImplemented


class Loud(Money):
    def __eq__(self, other):
        log.append(("loud eq", self.amount))
        return "loud"

    def __ne__(self, other):
        log.append(("loud ne", self.amount))
        return []

    __hash__ = None


class Refuses:
    def __eq__(self, other):
        log.append("refuses eq")
        return NotImplemented

    def __ne__(self, other):
        log.append("refuses ne")
        return NotImplemented

    def __lt__(self, other):
        log.append("refuses lt")
        return NotImplemented

    def __ge__(self, other):
        log.append("refuses ge")
        return NotImplemented


class OnlyNe:
    def __ne__(self, other):
        log.append("only ne")
        return 7


class Unsure:
    def __bool__(self):
        raise ValueError("unsure")


class Odd:
    def __eq__(self, other):
        return Unsure()


class Fails:
    def __eq__(self, other):
        raise KeyError("eq")

    def __lt__(self, other):
        raise KeyError("lt")


class Wide:
    def __eq__(self, *others):
        return len(others)

    def __lt__(self, other, more=4):
        return more


class Static:
    @staticmethod
    def __eq__(other):
        return ("static", type(other).__name__)

    __lt__ = lambda self, other: ("lambda", type(other).__name__)


class Number(int):
    def __eq__(self, other):
        log.append("number eq")
        return NotImplemented

    __hash__ = int.__hash__


class Small(int):
    def __lt__(self, other):
        log.append("small lt")
        return NotImplemented


class Same(int):
    pass


class Words(str):
    def __eq__(self, other):
        log.append("words eq")
        return str.__eq__(self, other)

    __hash__ = str.__hash__


class Row(list):
    def __lt__(self, other):
        log.append("row lt")
        return NotImplemented


class Data(bytearray):
    def __lt__(self, other):
        log.append("data lt")
        return NotImplemented


class Real(float):
    def __ge__(self, other):
        log.append("real ge")
        return float.__ge__(self, other)


class Group(frozenset):
    pass


class Trouble(Exception):
    def __eq__(self, other):
        log.append("trouble eq")
        return NotImplemented


class Calm(Exception):
    pass


class Meta(type):
    def __eq__(self, other):
        log.append("meta eq")
        return NotImplemented

    __hash__ = type.__hash__


class WithMeta(metaclass=Meta):
    pass


def shown(value):
    if isinstance(value, (Plain, Other, Unsure)):
        return type(value).__name__
    return repr(value)


def refused(error, a, b, sign):
    """A short form of the one message that most pairs have."""
    if str(error) == f"'{sign}' not supported between instances of '{type(a).__name__}' and '{type(b).__name__}'":
        return "-"
    return f"{type(error).__name__}: {error}"


def answer(operation, a, b, sign):
    try:
        return shown(operation(a, b))
    except Exception as error:
        return refused(error, a, b, sign)


def direct(a, b):
    """The operators themselves, as values and as conditions."""
    found = []
    for step in range(6):
        try:
            if step == 0:
                value = a < b
            elif step == 1:
                value = a <= b
            elif step == 2:
                value = a == b
            elif step == 3:
                value = a != b
            elif step == 4:
                value = a > b
            else:
                value = a >= b
            found.append(shown(value))
        except Exception as error:
            found.append(refused(error, a, b, SIGNS[step]))
    for step in range(6):
        try:
            if step == 0:
                found.append("yes" if a < b else "no")
            elif step == 1:
                found.append("yes" if a <= b else "no")
            elif step == 2:
                found.append("yes" if a == b else "no")
            elif step == 3:
                found.append("yes" if a != b else "no")
            elif step == 4:
                found.append("yes" if a > b else "no")
            else:
                found.append("yes" if a >= b else "no")
        except Exception as error:
            found.append(refused(error, a, b, SIGNS[step]))
    return found


def comparisons():
    def operands():
        return [
            Plain(), Other(), Money(3), Money(5), Coin(3), Coin(9), Loud(1), Refuses(), OnlyNe(), Odd(), Fails(), Wide(), Static(),
            Number(3), Small(3), Same(3), Words("ab"), Row([1]), Trouble("t"), Calm("c"), WithMeta(), WithMeta,
            Data(b"ab"), Real(3), Group({1}),
            None, True, 3, 2 ** 70, 2.5, 3 + 0j, "ab", b"ab", (1, 2), [1], {1: 2}, {1}, frozenset({1}), bytearray(b"ab"),
            range(3), slice(1, 2), len, Plain, ...,
        ]

    values = operands()
    for i, a in enumerate(values):
        for j, b in enumerate(values):
            if i >= 25 and j >= 25:
                continue
            del log[:]
            results = [answer(operation, a, b, sign) for operation, sign in zip(COMPARE, SIGNS)]
            first = list(log)
            del log[:]
            again = direct(a, b)
            second = list(log)
            del log[:]
            assert direct(a, b) == again and log == second, (i, j)
            assert again[:6] == results and second[:len(first)] == first, (i, j)
            print(i, j, *results, *first, again[6:] if "Unsure" in results else "".join(said[0] for said in again[6:]), len(second))


def containers():
    money = [Money(1), Money(2), Money(3)]
    del log[:]
    print(2 in money, money.index(3), money.count(2), Money(2) in {Money(1), Money(2)}, log)
    plain = [Plain(), Plain()]
    print(plain[1] in plain, plain.index(plain[1]), Plain() in plain, plain == list(plain), plain == [Plain(), Plain()])
    print(sorted([Money(3), Money(1), Money(2)])[0].amount, min(Money(8), Money(4)).amount, max([Money(8), Money(4)]).amount)
    table = {plain[0]: "a", plain[1]: "b"}
    print(table[plain[1]], plain[0] in table, Plain() in table)


def changes():
    """A class that changes while the same place compares its objects."""
    class Changing:
        pass

    def both(a, b):
        return a == b, a != b, a == 1

    a, b = Changing(), Changing()
    print(both(a, b), both(a, a))
    Changing.__eq__ = lambda self, other: "one"
    print(both(a, b), both(a, a))
    Changing.__ne__ = lambda self, other: "two"
    print(both(a, b))
    a.__eq__ = lambda other: "not asked"
    print(both(a, b))
    del Changing.__eq__
    print(both(a, b))
    del Changing.__ne__
    print(both(a, b), both(b, b))
    Changing.__eq__ = None
    try:
        both(a, b)
    except TypeError as error:
        print("TypeError", error)
    del Changing.__eq__
    class Alike:
        def __eq__(self, other):
            return "alike"

    a.__class__ = Alike
    print(both(a, b), both(b, a))


class Drops:
    held = None

    def __init__(self, name):
        self.name = name

    def __eq__(self, other):
        Drops.held = None
        return (self.name, other.name if isinstance(other, Drops) else other)

    def __del__(self):
        print("dropped", self.name)


def last_reference():
    """The method drops the other references to both operands."""
    Drops.held = [Drops("a"), Drops("b")]
    print(Drops.held[0] == Drops.held[1])
    Drops.held = [Drops("c")]
    print(Drops.held[0] == 5)
    Drops.held = [Drops("d")]
    print(5 == Drops.held[0])


class Shape:
    sides = 4
    made = 0

    def __init__(self, size):
        self._size = size

    def plain(self, a):
        return ("plain", self._size, a)

    def keyword(self, a, b=2, c=3):
        return ("keyword", self._size, a, b, c)

    def rest(self, *items):
        return ("rest", self._size, items)

    def named(self, a, **more):
        return ("named", a, more)

    def only(self, a, *, key=9):
        return ("only", a, key)

    def add(self, a):
        return ("add", self._size, a)

    def get(self, a, b=None):
        return ("get", self._size, a, b)

    def pop(self):
        return ("pop", self._size)

    def update(self, *a, **k):
        return ("update", a, k)

    def count(self, a):
        return ("count", a)

    @classmethod
    def build(cls, a):
        return (cls.__name__, cls.sides, a)

    @classmethod
    def build_many(cls, a, b=5, *rest, **more):
        return (cls.__name__, a, b, rest, more)

    @classmethod
    def nothing(cls):
        return cls.__name__

    @staticmethod
    def fixed(a):
        return ("fixed", a)

    @staticmethod
    def two(a, b=8):
        return ("two", a, b)

    @staticmethod
    def zero():
        return "zero"

    @property
    def size(self):
        return self._size

    @size.setter
    def size(self, value):
        if value < 0:
            raise ValueError("negative")
        self._size = value

    @size.deleter
    def size(self):
        print("deleted", self._size)
        self._size = 0

    @property
    def read_only(self):
        return ("read only", self._size)

    @property
    def broken(self):
        return self.does_not_exist

    computed = property(lambda self: ("lambda", self._size))
    empty = property()
    of_length = property(len)

    def __len__(self):
        return self._size


class Square(Shape):
    sides = 44

    @classmethod
    def build(cls, a):
        return ("square", super().build(a))

    @property
    def size(self):
        return ("square", super().size)


class Falls(Shape):
    """A property that fails asks __getattr__."""

    def __getattr__(self, name):
        return ("fallback", name)


class Hooks(Shape):
    def __setattr__(self, name, value):
        log.append(("set", name, value))
        object.__setattr__(self, name, value)

    def __getattribute__(self, name):
        log.append(("get", name))
        return object.__getattribute__(self, name)


class Slots:
    __slots__ = ("_size",)

    def __init__(self, size):
        self._size = size

    @property
    def size(self):
        return ("slots", self._size)

    @size.setter
    def size(self, value):
        self._size = value

    @classmethod
    def build(cls, a):
        return ("slots", a)


def calls(o, a):
    found = []
    for step in range(20):
        try:
            if step == 0:
                value = o.plain(a)
            elif step == 1:
                value = o.keyword(a)
            elif step == 2:
                value = o.keyword(a, 7)
            elif step == 3:
                value = o.keyword(a, c=a)
            elif step == 4:
                value = o.rest(a, a)
            elif step == 5:
                value = o.rest()
            elif step == 6:
                value = o.named(a, x=1)
            elif step == 7:
                value = o.only(a)
            elif step == 8:
                value = o.add(a)
            elif step == 9:
                value = (o.get(a), o.get(a, 1), o.pop(), o.update(a), o.update(), o.count(a))
            elif step == 10:
                value = o.build(a)
            elif step == 11:
                value = (o.build_many(a), o.build_many(a, 1), o.build_many(a, 1, 2), o.build_many(a, x=3))
            elif step == 12:
                value = o.nothing()
            elif step == 13:
                value = (o.fixed(a), o.two(a), o.two(a, a), o.zero())
            elif step == 14:
                value = o.plain()
            elif step == 15:
                value = o.build()
            elif step == 16:
                value = o.fixed()
            elif step == 17:
                value = o.fixed(a, a)
            elif step == 18:
                value = o.build(a, a)
            else:
                value = o.missing(a)
            found.append(value)
        except Exception as error:
            found.append(f"{type(error).__name__}: {error}")
    return found


def properties(o, a):
    found = []
    for step in range(8):
        try:
            if step == 0:
                value = o.size
            elif step == 1:
                o.size = a
                value = o.size
            elif step == 2:
                value = o.read_only
            elif step == 3:
                o.read_only = a
                value = "stored"
            elif step == 4:
                value = o.broken
            elif step == 5:
                value = (o.computed, o.of_length)
            elif step == 6:
                value = o.empty
            else:
                o.size = -1
                value = "stored"
            found.append(value)
        except Exception as error:
            found.append(f"{type(error).__name__}: {error}")
    return found


def objects():
    hooks = Hooks(4)
    for o in (Shape(1), Square(2), Falls(3), hooks, Slots(5), Shape(6), 7, "text", [1], {"a": 1}, {1}, None, Shape, Square):
        first = calls(o, 10)
        assert calls(o, 10) == first
        print(type(o).__name__, first)
    print(len(log), log[:12], log[-6:])
    del log[:]
    for o in (Shape(1), Square(2), Falls(3), hooks, Slots(5), Shape(6), 7):
        print(type(o).__name__, properties(o, 30), properties(o, 31))
    print(len(log), log[:12], log[-6:])


def own_attributes():
    """What an instance, a subclass or the class gets while the places know it."""
    def ask(o):
        return o.build(1), o.fixed(2), o.plain(3), o.nothing(), o.size

    o = Shape(1)
    for _ in range(3):
        print(ask(o))
    o.build = lambda a: ("own build", a)
    o.fixed = lambda a: ("own fixed", a)
    o.plain = lambda a: ("own plain", a)
    o.nothing = len
    o.__dict__["size"] = "hidden"
    try:
        print(ask(o))
    except TypeError as error:
        print("TypeError", error)
    del o.nothing
    print(ask(o), ask(Shape(2)))

    class Later(Shape):
        pass

    later = Later(5)
    print(ask(later))
    Later.build = classmethod(lambda cls, a: ("new build", cls.__name__, a))
    Later.fixed = staticmethod(lambda a: ("new fixed", a))
    Later.size = property(lambda self: ("new size", self._size))
    print(ask(later))
    Later.build = lambda self, a: ("method", self._size, a)
    Later.size = 12
    print(ask(later))
    later.size = 13
    print(ask(later), Later.size)
    del Later.build, Later.fixed, Later.size
    print(ask(later))
    later.__class__ = Square
    print(ask(later))
    Later.build = classmethod(dict)
    try:
        print(Later(1).build([(1, 2)]))
    except TypeError as error:
        print("TypeError", error)
    Later.build = classmethod(property(lambda cls: 1))
    try:
        print(Later(1).build(1))
    except TypeError as error:
        print("TypeError", error)


class Replaces:
    """A method, a getter and a setter that remove themselves while they run."""

    def __init__(self):
        self.text = "kept"

    @classmethod
    def once(cls, a):
        del Replaces.once
        return (cls.__name__, a)

    @property
    def value(self):
        del Replaces.value
        return self.text

    @property
    def stored(self):
        return self.text

    @stored.setter
    def stored(self, value):
        def stored(self):
            return "replaced"

        Replaces.stored = property(stored)
        self.text = value


class Spy:
    """A data descriptor, and one that only reads."""

    def __get__(self, obj, owner):
        log.append(("read", obj is None, owner.__name__))
        return self if obj is None else obj.kept

    def __set__(self, obj, value):
        log.append(("store", value))
        obj.kept = value
        return "ignored"

    def __delete__(self, obj):
        log.append("delete")
        del obj.kept


class Reads:
    def __get__(self, obj, owner):
        if obj is None:
            return "class"
        raise AttributeError("nothing here")


class Watched:
    spy = Spy()
    reads = Reads()

    def __init__(self):
        self.kept = "first"


def descriptors():
    def run(o):
        found = [o.spy]
        o.spy = len(found)
        found.append(o.spy)
        try:
            found.append(o.reads)
        except AttributeError as error:
            found.append(str(error))
        del o.spy
        found.append(hasattr(o, "kept"))
        return found

    del log[:]
    print(run(Watched()), run(Watched()), log)
    print(Watched.reads, Watched.spy is Watched.__dict__["spy"])


def replaced():
    def run(o):
        found = []
        for step in range(6):
            try:
                if step % 3 == 0:
                    found.append(o.once(step))
                elif step % 3 == 1:
                    found.append(o.value)
                else:
                    o.stored = step
                    found.append((o.stored, o.text))
            except AttributeError as error:
                found.append(str(error))
        return found

    print(run(Replaces()))


class Basket:
    """Methods with the names of those of builtin containers and strings."""

    def __init__(self):
        self.text = "basket"

    def add(self, a):
        return ("add", self.text, a)

    def append(self, a, b="default"):
        return ("append", a, b)

    def update(self, a):
        return ("update", a)

    def get(self, a, default=None, *, last=7):
        return ("get", a, default, last)

    def pop(self, *items):
        return ("pop", items)

    def insert(self, a, b):
        return ("insert", a, b)

    def remove(self, a):
        raise KeyError(a)

    @classmethod
    def copy(cls, a=1):
        return ("copy", cls.__name__, a)

    @staticmethod
    def index(a, b=2, c=3):
        return ("index", a, b, c)

    def count(self, a):
        del Basket.count
        self.text = "counted"
        return ("count", a)

    @property
    def extend(self):
        return lambda a: ("extend", self.text, a)


def shared_names():
    def drop(a):
        del Basket.add
        return a

    def run(o, a, more):
        found = []
        for step in range(22):
            try:
                if step == 0:
                    got = o.add(a)
                elif step == 1:
                    got = o.add([a])
                elif step == 2:
                    got = o.add(more[0])
                elif step == 3:
                    got = o.append(a)
                elif step == 4:
                    got = o.append(more[0])
                elif step == 5:
                    got = o.update(more)
                elif step == 6:
                    got = o.update(more + more)
                elif step == 7:
                    got = o.get(a), o.get(a, 1), o.get(a, more[0])
                elif step == 8:
                    got = o.get()
                elif step == 9:
                    got = o.pop()
                elif step == 10:
                    got = o.pop(a)
                elif step == 11:
                    got = o.insert(0, a)
                elif step == 12:
                    got = o.remove(a)
                elif step == 13:
                    got = o.copy()
                elif step == 14:
                    got = o.copy(a), o.copy(more[0])
                elif step == 15:
                    got = o.index(a)
                elif step == 16:
                    got = o.index(a, 0), o.index(more[0], 0, 9)
                elif step == 17:
                    got = o.count(a)
                elif step == 18:
                    got = o.extend(more)
                elif step == 19:
                    got = o.add(undefined)
                elif step == 20:
                    got = o.discard(undefined)
                else:
                    got = o.add(drop(a)) if type(o) is Basket else o.update(a, a)
                found.append(sorted(got, key=repr) if type(got) in (set, frozenset) else got)
            except Exception as error:
                found.append(f"{type(error).__name__}: {error}")
        return found

    class Bag(set):
        def add(self, a):
            return super().add((a, a))

    kept = Basket.add, Basket.count
    for o in (Basket(), Basket(), {1, 2}, [1, 2], {1: 2}, Bag(), frozenset([1]), bytearray(b"ab"), (1, 2), "text", 5, None, Basket()):
        print(type(o).__name__, run(o, 1, [3, 4]))
        print(sorted(o, key=repr) if type(o) in (set, Bag) else "" if type(o) is Basket else o)
        Basket.add, Basket.count = kept
    o = Basket()
    o.add = o.update = o.append = lambda a: ("own", a)
    print(run(o, 1, [3, 4]))
    Basket.add, Basket.count = kept


def many():
    """Enough rounds for a count that is wrong by one to show."""
    shape, square, text = Shape(1), Square(2), "x" * 50
    basket = Basket()
    total = 0
    for i in range(3000):
        for o in (shape, square):
            shape.size = i
            total += len(o.build(text)) + len(o.fixed(text)) + (o == shape) + (o != 3) + (shape == text)
            total += o.keyword(text)[3] + len(o.rest(text, i)) + len(o.add(text))
            total += len(basket.add(text)) + len(basket.update(o)) + len(basket.append(text + text)) + len(basket.get(o))
    print(total, shape.size, square.size, text == "x" * 50, Shape.sides)


comparisons()
containers()
changes()
last_reference()
objects()
own_attributes()
descriptors()
replaced()
shared_names()
many()
