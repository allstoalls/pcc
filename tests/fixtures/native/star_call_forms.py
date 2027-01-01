"""Argument names that a function refuses, str.format with unpacked operands, calls of decorated functions, and dict(**m)."""


def two(a, b, /, c, *, d=4):
    return a, b, c, d


def one(a, /, c=3):
    return a, c


def shown(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


print(shown(lambda: two(a=1, b=2, c=3)))
print(shown(lambda: two(b=1, a=2, c=3)))
print(shown(lambda: two(c=1, zz=2, b=3)))
print(shown(lambda: two(1, 2, 3, c=1, b=3)))
print(shown(lambda: two(1, b=3, c=1)))
print(shown(lambda: one(c=1, a=2)))
print(shown(lambda: one(1, a=2)))
print(shown(lambda: one(1, **{"zz": 2, 3: 4})))
print(shown(lambda: one(1, **{3: 4, "zz": 2})))
print(shown(lambda: one(1, zz=2)))
print(shown(lambda: two(**{"b": 1, "c": 2, "zz": 3})))


class Spec:
    def __init__(self, name):
        self.name = name

    def __format__(self, spec):
        print("format", self.name, spec)
        return "<" + self.name + ">"

    def __repr__(self):
        return "Spec(" + self.name + ")"


def log(name, value):
    print("eval", name)
    return value


def items(*names):
    print("iterate")
    for name in names:
        yield Spec(name)


def fail():
    yield 1
    raise KeyError("stop")


class Mapping:
    def keys(self):
        print("keys")
        return ["a", "b"]

    def __getitem__(self, key):
        print("item", key)
        return key * 2


i = 3
t = (1, 2)
d = {"a": 1, "b": 2}
print("{}{}".format(*items("x", "y")))
print("{}|{:>4}|{!r}".format(log("first", 1), *items("x", "y")))
print("{1}|{k}|{0}".format(*items("x", "y"), k=log("k", 5)))
print("{2}|{k}|{0}".format(log("first", 1), *items("x", "y"), k=log("k", 5)))
print("{a}-{b}".format(**d), "{a!r:>3}{b:03}".format(**d), "{a}{0}{b}".format(*t, **d), "{a}{0}{1}".format(7, *t, **d))
print("{a}-{b}".format(**Mapping()), "{{{a}}}".format(**d), "{}".format(*["solo"]), "{a}".format(**{"a": "solo"}))
print(shown(lambda: "{a}{z}".format(**d)), shown(lambda: "{a}".format(**5)), shown(lambda: "{a}".format(**{1: 2})), shown(lambda: "{a}".format(**None)))
print(shown(lambda: "{} {}".format(i, *(1, 2, 3))), shown(lambda: "{5}".format(i, *t)), shown(lambda: "{}{}{}".format(i, *[1])), shown(lambda: "{} {}".format(*fail())))
print(shown(lambda: "{}{}".format(i, *7)), shown(lambda: "{}".format(*None)), shown(lambda: "{x[0]}{y.real}".format(**{"x": [1], "y": 2})), shown(lambda: "{:{}}".format(*(5, 6))))
print("{:{w}}|".format(i, w=5), "{a:{b}}|".format(**{"a": 1, "b": 4}), "{}{a}".format(*t, a=i), "{}{a}".format(i, **d), "{a}{b}".format(a=1, **{"b": 2}))
text = "{}"
print(text.format(*t), text.format(**d) if False else 0, "".format(*t), "none".format(**d), "{}".format(*(Spec("q"),)))


def forward(function):
    def wrapper(*args, **names):
        print("call", args, names)
        return function(*args, **names)
    return wrapper


def twice(function):
    return lambda *args: (function(*args), function(*args))


@forward
def deco(a, b=2):
    return a + b


@twice
@forward
def number(a: int) -> int:
    return a


class Holder:
    def __init__(self, function):
        self.function = function
        self.calls = 0

    def __call__(self, *args, **names):
        self.calls += 1
        return self.function(*args, **names), self.calls


@Holder
def counted(a, b=1):
    return a * b


print(deco(1), deco(1, 3), deco(a=4), deco(*t), deco(**d), number(3), number(*[4]), counted(2), counted(3, b=4), counted(*t), counted.calls)
print(shown(lambda: deco()), shown(lambda: counted(1, 2, 3)))
values = [deco(n, b=n) for n in range(2)]
print(values, dict(**d), dict(a=3, **{"b": 1}), dict(**{"a": 1}, **{"c": 2}), shown(lambda: dict(**{"a": 1}, **{"a": 2})), shown(lambda: dict(**{1: 2})), shown(lambda: dict(**5)))


class Table(dict):
    pass


print(dict(**Mapping()), dict(**Table(a=1)), type(dict(**Table(a=1))).__name__, Table(**d), type(Table(**d)).__name__, dict(d, **{"z": 1}), dict(**{}))
same = {"k": []}
copy = dict(**same)
print(copy is same, copy["k"] is same["k"])


class Big:
    def __init__(self, value):
        self.value = value

    def __gt__(self, other):
        print("gt", self.value, other.value)
        return self.value > other.value

    def __lt__(self, other):
        print("lt", self.value, other.value)
        return self.value < other.value


print(max(*t), min(*t), max(0, *t), min(5, *t, *[3, -1]), max(*[[4, 9, 2]]), min(*["cab"]), max(*"cab"), max(*(n * n for n in (2, -3, 1))), max(1.5, *t))
print(max(*[Big(1), Big(3)]).value, min(Big(2), *(Big(0), Big(5))).value, max(*[1, 2], key=lambda n: -n), max(*[[]], default=8), max(*t, **{"key": lambda n: -n}))
print(shown(lambda: max(*[])), shown(lambda: min(*())), shown(lambda: max(*[3])), shown(lambda: max(*[[]])), shown(lambda: max(*[1, "a"])), shown(lambda: min(*5)), shown(lambda: max(1, *5)), shown(lambda: max(*fail())))


def largest(rows):
    total = max(*rows) + 1
    for row in rows:
        total += max(0, *[row, row + 1])
    return total


print(largest([3, 1, 2]), sum(max(*pair) for pair in ((1, 2), (4, 3))))


class Loud(str):
    def __hash__(self):
        return str.__hash__(self)

    def __eq__(self, other):
        print("eq")
        return str.__eq__(self, other)


extra = {"b": 9, "c": 3}
print(dict(d, **extra), d, extra, dict({}, **extra), dict([("a", 1)], **extra), dict(Table(a=5), **extra), dict({1: 2}, **extra), dict(d, **{}))
print(list(dict({"b": 1, "a": 2}, **{"a": 3, "z": 4}).items()), shown(lambda: dict(d, **{1: 2})), shown(lambda: dict(5, **extra)), shown(lambda: dict(d, **5)))
print(dict({Loud("b"): 1}, **extra), dict(Mapping(), **extra), dict(d, x=1, **extra), dict(*[d], **extra))
base = {"list": []}
made = dict(base, **{"other": base})
print(made is base, made["list"] is base["list"], made["other"] is base, len(base))
