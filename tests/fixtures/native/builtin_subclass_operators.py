"""Operators and comparisons that a class inherits from a builtin type."""
import enum
import functools
import gc
import operator
import threading
import weakref


class Number(int):
    pass


class Real(float):
    pass


class Text(str):
    pass


class Data(bytes):
    pass


class Buffer(bytearray):
    pass


class Items(list):
    pass


class Pair(tuple):
    pass


class Table(dict):
    pass


class Names(set):
    pass


class Fixed(frozenset):
    pass


BASES = (Number, Real, Text, Data, Buffer, Items, Pair, Table, Names, Fixed)
asked = []


def value_text(value):
    """The class and the builtin value, whatever repr the class has."""
    for base in (set, frozenset):
        if isinstance(value, base):
            return type(value).__name__ + " " + str(sorted(base.__iter__(value), key=str))
    return type(value).__name__ + " " + repr(value)


def shown(work, *arguments):
    try:
        text = value_text(work(*arguments))
    except Exception as error:
        text = type(error).__name__ + ": " + str(error)
    if asked:
        text += " asked " + " ".join(asked)
        asked.clear()
    return text


def own(name, answer):
    def method(self, *others):
        asked.append(name)
        return answer
    return method


# ---- every operator on every pair of builtin subclasses
BINARY = [("+", operator.add, operator.iadd), ("-", operator.sub, operator.isub), ("*", operator.mul, operator.imul),
          ("/", operator.truediv, operator.itruediv), ("//", operator.floordiv, operator.ifloordiv), ("%", operator.mod, operator.imod),
          ("|", operator.or_, operator.ior), ("&", operator.and_, operator.iand), ("^", operator.xor, operator.ixor),
          ("<<", operator.lshift, operator.ilshift), (">>", operator.rshift, operator.irshift), ("**", operator.pow, operator.ipow),
          ("divmod", divmod, None)]
COMPARISONS = [("<", operator.lt), ("<=", operator.le), ("==", operator.eq), ("!=", operator.ne), (">", operator.gt), (">=", operator.ge)]
VALUES = {Number: 7, Real: 2.5, Text: "ab", Data: b"ab", Buffer: bytearray(b"ab"), Items: [1, 2], Pair: (1, 2),
          Table: {1: 2}, Names: {1, 2}, Fixed: frozenset((1, 2))}
RIGHT = [3, -2, True, 0.5, 2j, "b", b"b", bytearray(b"ab"), [1, 3], (1, 2), {1: 3}, {2, 3}, frozenset((1,)), None]
for name, binary, inplace in BINARY:
    for cls in BASES:
        texts = []
        for right in RIGHT + [other(VALUES[other]) for other in BASES]:
            texts.append(shown(binary, cls(VALUES[cls]), right))
            texts.append(shown(binary, right, cls(VALUES[cls])))
            if inplace is not None:
                changed = cls(VALUES[cls])
                texts.append(shown(inplace, changed, right) + "/" + value_text(changed))
        kept = [text for text in texts if "unsupported operand" not in text]
        print(name, cls.__name__, len(texts), len(kept), "; ".join(kept))
        print("  refused", [text.partition("for ")[2] for text in texts if "unsupported operand" in text][::7])
for name, compare in COMPARISONS:
    for cls in BASES:
        print(name, cls.__name__, " ".join(
            shown(compare, *pair).replace("bool ", "").split(":")[0]
            for right in RIGHT + [other(VALUES[other]) for other in BASES]
            for pair in ((cls(VALUES[cls]), right), (right, cls(VALUES[cls])))))

# ---- one operand
for cls in (Number, Real, Text, Items):
    for sign in (1, -1) if cls in (Number, Real) else (1,):
        value = cls(sign * VALUES[cls]) if cls in (Number, Real) else cls(VALUES[cls])
        print(cls.__name__, shown(operator.neg, value), shown(operator.pos, value), shown(operator.invert, value), shown(abs, value))
print(shown(pow, Number(3), 4, 5), shown(pow, 3, Number(4), 5), shown(pow, 3, 4, Number(5)), shown(pow, Number(3), Number(-1), Number(7)))
print(shown(pow, Number(3), 2.5, 5), shown(pow, Real(3), 2, 5), shown(pow, Text("a"), 2, 5), shown(pow, Number(3), 4, None))
print(shown(operator.neg, Number(2 ** 70)), shown(operator.sub, Number(2 ** 70), 1), shown(operator.mul, Number(2 ** 40), Number(2 ** 40)))
print(shown(operator.floordiv, Number(7), 0), shown(divmod, Real(7), 0.0), shown(operator.mod, 7, Number(0)), shown(operator.truediv, 1, Number(0)))
nan = Real("nan")
print(nan == nan, nan != nan, nan < nan, Real(-0.0) * 1, -Real(0.0), Number(1) == True, Real(2) == 2 + 0j)

# ---- repetition: the count and its errors, by the operator and by the member
for value in (Text("ab"), Data(b"ab"), Buffer(b"ab"), Items([1]), Pair((1,))):
    for count in (0, -1, True, Number(2), 10 ** 30, Number(10 ** 30), 2.5, "a", None, [1]):
        base = type(value).__mro__[1]
        print(type(value).__name__, shown(operator.mul, value, count), shown(operator.mul, count, value),
              shown(base.__mul__, value, count), shown(base(value).__rmul__, count), shown(operator.mul, base(value), count))
changed = Items([1, 2])
same = changed
changed *= 2
changed *= Number(2)
print(changed is same, changed, shown(list.__imul__, changed, 0) , shown(list.__imul__, changed, 2.5), changed)
changed = Buffer(b"ab")
changed *= True
changed += changed[:1]
print(type(changed), changed, shown(operator.imul, changed, 2.5), shown(operator.iadd, changed, 5), shown(operator.iadd, changed, changed))
changed = Items([1, 2])
changed += changed
changed += (3,)
changed += Text("xy")
print(changed, shown(operator.iadd, changed, 5), type(changed))


# ---- formatting
class Template(str):
    def __rmod__(self, other):
        asked.append("rmod")
        return "answered"


class Raw(bytes):
    def __rmod__(self, other):
        asked.append("rmod")
        return "answered"


plain, template = "".join(("ab", "c")), Text("abc")
print(plain % () is plain, template % () is template, template % {} is template, type(Text("") % ()), type(Text("%%") % ()))
print(shown(operator.mod, Text("%s-%s"), (1, Text("x"))), shown(operator.mod, Text("%(k)s"), Table(k=5)), shown(operator.mod, Text("%d"), Number(5)))
print(shown(operator.mod, Text("a"), 5), shown(operator.mod, Text("%s"), Pair((1, 2))), shown(operator.mod, Data(b"%s"), Data(b"x")))
print(shown(operator.mod, "%s", Template("x")), shown(operator.mod, Text("%s"), Template("x")), shown(operator.mod, b"%s", Template("x")))
print(shown(operator.mod, b"%s", Raw(b"x")), shown(operator.mod, bytearray(b"%s"), Raw(b"x")), shown(operator.mod, "%r", Raw(b"x")))
print(shown(operator.mod, b"ab", Buffer(b"c")), shown(operator.mod, b"ab", bytearray(b"c")), shown(operator.mod, b"ab", Data(b"c")),
      shown(operator.mod, "ab", Buffer(b"c")))


# ---- a method of the class, of either operand, and in which order
def variant(base, **methods):
    return type("Own" + base.__name__, (base,), {name: own(name, answer) for name, answer in methods.items()})


for base, value, other, op, names in (
        (int, 7, 3, operator.sub, ("__sub__", "__rsub__")), (float, 2.5, 3, operator.truediv, ("__truediv__", "__rtruediv__")),
        (int, 7, 2j, operator.add, ("__add__", "__radd__")), (float, 2.5, 2j, operator.mul, ("__mul__", "__rmul__")),
        (list, [1], 2, operator.mul, ("__mul__", "__rmul__")), (list, [1], [2], operator.add, ("__add__", "__radd__")),
        (tuple, (1,), 2, operator.mul, ("__mul__", "__rmul__")), (bytearray, b"a", b"b", operator.add, ("__add__", "__radd__")),
        (set, {1}, {2}, operator.sub, ("__sub__", "__rsub__")), (frozenset, {1}, {2}, operator.or_, ("__or__", "__ror__")),
        (dict, {1: 2}, {3: 4}, operator.or_, ("__or__", "__ror__")), (int, 7, 3, operator.lt, ("__lt__", "__gt__"))):
    for answer in ("told", NotImplemented):
        for chosen in (names[:1], names[1:], names):
            cls = variant(base, **{name: answer for name in chosen})
            lower = type("Lower", (cls,), {})
            print(base.__name__, op.__name__, answer == "told", len(chosen), shown(op, cls(value), other), "|", shown(op, other, cls(value)), "|",
                  shown(op, cls(value), cls(value)), "|", shown(op, base(value), lower(value)), "|", shown(op, lower(value), cls(value)))


class Reflects:
    def __radd__(self, other):
        asked.append("radd")
        return "sum"

    def __rmul__(self, other):
        asked.append("rmul")
        return "product"

    __rsub__ = __ror__ = __rmod__ = __radd__


class Index:
    def __index__(self):
        asked.append("index")
        return 2


for cls in BASES:
    print(cls.__name__, *(shown(op, cls(VALUES[cls]), right) for op in (
        operator.add, operator.mul, operator.sub, operator.or_, operator.iadd, operator.imul) for right in (Reflects(), Index())))
for value in ([1], (1,), "a", b"a", bytearray(b"a")):
    print(shown(operator.add, value, Reflects()), shown(operator.mul, value, Reflects()), shown(operator.mul, value, Index()),
          shown(operator.mul, Index(), value), shown(operator.imul, value, Reflects()), shown(operator.iadd, value, Reflects()))


class Doubling(list):
    def __mul__(self, count):
        asked.append("mul")
        return "own product"


changed = Doubling([1])
changed *= 2
print(changed, asked)
asked.clear()


# ---- which class of the MRO has the method, and a method that comes later or goes
class Before:
    def __sub__(self, other):
        return "before"

    def __eq__(self, other):
        return "same"

    __hash__ = None


class First(Before, int):
    pass


class Last(int, Before):
    pass


class Deeper(Last):
    __slots__ = ()


print(First(7) - 2, Last(7) - 2, Deeper(7) - 2, First(7) == 7, Last(7) == 7, Deeper(7) != 7, 9 - First(7), 9 - Deeper(7))
class Late(int):
    pass


for _ in range(3):
    print(Late(7) - 2, 9 - Late(7), Late(7) < 9, -Late(7), end=" ")
Late.__sub__ = lambda self, other: "assigned"
Late.__rsub__ = lambda self, other: "reflected"
Late.__lt__ = lambda self, other: "less"
Late.__neg__ = lambda self: "negated"
print(Late(7) - 2, 9 - Late(7), Late(7) < 9, 9 > Late(7), -Late(7), end=" ")
del Late.__sub__, Late.__rsub__, Late.__lt__, Late.__neg__
print(Late(7) - 2, 9 - Late(7), Late(7) < 9, -Late(7))


class Counted(int):
    def __new__(cls, value, *rest):
        return super().__new__(cls, value)

    def __sub__(self, other):
        return Counted(super().__sub__(other))

    def __eq__(self, other):
        return super().__eq__(other)

    __hash__ = int.__hash__


print(value_text(Counted(9) - 2 - 3), Counted(4) == 4, Counted(4) != 4, {Counted(4): 1}[4], value_text(9 - Counted(2)))


class NoneMethod(int):
    __sub__ = None
    __rsub__ = None
    __neg__ = None


print(shown(operator.sub, NoneMethod(3), 1), shown(operator.sub, 1, NoneMethod(3)), shown(operator.neg, NoneMethod(3)), NoneMethod(3) + 1)


class Meta(type):
    def __mul__(cls, other):
        return cls.__name__ + " times " + repr(other)

    def __rmul__(cls, other):
        return repr(other) + " times " + cls.__name__

    def __radd__(cls, other):
        return repr(other) + " plus " + cls.__name__


class Made(metaclass=Meta):
    pass


print(Made * [1], [1] * Made, "a" + Made, Items([1]) * Made, Pair((1,)) + Made, Number(3) * Made)


# ---- the operands stay while a method of an item runs
class Clears:
    def __init__(self, where, number):
        self.where, self.number = where, number

    def __hash__(self):
        return 1

    def __eq__(self, other):
        for held in self.where:
            held.clear()
        self.where.clear()
        gc.collect()
        return self is other


for op in (operator.sub, operator.or_, operator.and_, operator.xor, operator.isub, operator.ior, operator.iand, operator.ixor):
    where = []
    where += [Names([Clears(where, 1)]), Names([Clears(where, 2)])]
    left, right = where
    try:
        result = op(left, right)
        print(op.__name__, type(result).__name__)
    except RuntimeError as error:
        print(op.__name__, "Names")
where = []
where += [Items([Clears(where, 1)] * 3), Items([Clears(where, 2)] * 3)]
print(type(where[0] == where[1]))


class Grows:
    def __init__(self, items):
        self.items = items

    def __index__(self):
        self.items[:] = [5, 6]
        gc.collect()
        return 2


items = Items([1, 2, 3])
print(items * Grows(items), items)
plain = [1, 2, 3]
print(Grows(plain) * plain, plain)


# ---- what uses the operators
numbers = [Number(value) for value in (5, 3, 9, 1)]
print(sorted(numbers), max(numbers), sum(numbers), sum([Real(0.5), 1]), Number(3) in [1, 2, 3], [Text("a")].index("a"),
      sorted([Text("b"), "a", Text("c")]), functools.reduce(operator.mul, numbers), Pair((1, 2)) in {(1, 2): 3})


class Colour(enum.IntFlag):
    RED = 1
    GREEN = 2


class Level(enum.IntEnum):
    LOW = 1
    HIGH = 5


print(Colour.RED | Colour.GREEN, Colour.RED | 2, ~Colour.RED, Colour.RED & 3, Level.HIGH - Level.LOW, Level.LOW < Level.HIGH, 7 % Level.HIGH, -Level.HIGH)


held, kept = Real(6), Items([1, 2])
proxy, sequence = weakref.proxy(held), weakref.proxy(kept)
print(proxy - 2, 8 - proxy, shown(lambda: [1] * proxy), proxy == 6, proxy < 7, -proxy, sequence + [3], [3] + kept, sequence * 2, sequence == [1, 2])


def declared(number: int, text: str, data: bytes, items: list, real: float):
    """Operands of known types on one side."""
    return (number - Number(2), Number(9) - number, text + Text("x"), data + Data(b"y"), items + Items([3]), real * Real(2), items * Number(2),
            text * Number(2), number * Items([4]), text == Text("t"), number < Number(9), shown(lambda: data + Reflects()), shown(lambda: text + Reflects()),
            shown(lambda: items + Reflects()), shown(lambda: number * Reflects()), shown(lambda: text % Template("x")), shown(lambda: items * Reflects()))


print(declared(7, "t", b"d", [1], 1.5))

failures = []


def compute(start):
    total = Number(start)
    seen = Names()
    items = Items()
    for step in range(3000):
        total = Number(total - 1 + Number(3) * 2 - 5)
        seen |= Names((step % 5,))
        items += Items((step,))
        items = Items(items[-3:])
        if not (total == start and total < start + 1 and -total == -start):
            failures.append(total)
    if (seen, items) != ({0, 1, 2, 3, 4}, [2997, 2998, 2999]):
        failures.append((seen, items))


threads = [threading.Thread(target=compute, args=(number,)) for number in range(4)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print("threads", failures)
