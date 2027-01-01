"""What ``self.name()`` and ``cls.name()`` call in a method that runs on an object of another class."""
import functools
import types


class Lender:
    def helper(self):
        return "lender"

    def call(self):
        return self.helper()

    def later(self):
        return lambda: self.helper()

    def each(self):
        for _ in range(1):
            yield self.helper()


class Borrower:
    call = Lender.call
    later = Lender.later
    each = Lender.each

    def helper(self):
        return "borrower"


class Empty:
    pass


class Child(Lender):
    pass


def attempt(label, call, *args):
    try:
        print(label, call(*args))
    except (AttributeError, TypeError) as error:
        print(label, type(error).__name__, error)


def ways_to_borrow():
    made = Borrower()
    attempt("body", made.call)
    attempt("closure", lambda: made.later()())
    attempt("generator", lambda: list(made.each()))
    attempt("class call", lambda: Lender.call(made))
    attempt("MethodType", types.MethodType(Lender.call, made))
    attempt("partial", functools.partial(Lender.call, made))
    name = "".join(["ca", "ll"])
    attempt("computed", lambda: getattr(Lender, name)(made))
    attempt("dict", lambda: Lender.__dict__[name](made))
    attempt("func", lambda: Lender().call.__func__(made))
    for value in (Empty(), 5, None, "text", (Lender,)):
        attempt("other", Lender.call, value)
    attempt("child", Child().call)
    attempt("self", Lender().call)


ways_to_borrow()


class Wide:
    made = 0

    def one(self, a, b=2):
        return ("lender", a, b)

    def ratio(self):
        return 0.5

    def size(self) -> int:
        return 3

    def nothing(self):
        Wide.made += 1

    @staticmethod
    def plain(a):
        return "lender plain", a

    @classmethod
    def kind(cls, a):
        return cls.__name__, a

    def _hidden(self):
        return "lender hidden"

    def use_one(self):
        return self.one(1), self.one(1, b=3), self.one(a=5)

    def use_nested(self):
        return self.one(self.one(self.one(0)), self.plain(1))

    def use_ratio(self):
        return self.ratio()

    def use_size(self):
        return self.size()

    def use_nothing(self):
        self.nothing()
        return self.nothing()

    def use_plain(self):
        return self.plain(7)

    def use_kind(self):
        return self.kind(8)

    def use_lambda(self):
        return self.one(lambda: 1)[0], self.one([x for x in range(3)])

    def use_text(self):
        return f"{self.ratio()} {self.one(1)}"

    def use_sum(self):
        return self.ratio() * 2 + self.size()

    def use_condition(self):
        if self.size():
            return "yes"
        return "no"

    def use_try(self):
        try:
            return self.one(1 // 0)
        except ZeroDivisionError as error:
            return type(error).__name__, self.one("handler")

    def use_loop(self):
        total = []
        for index in range(3):
            total.append(self.one(index))
        return total

    @property
    def view(self):
        return self.one("view")


class WideChild(Wide):
    pass


class Narrow:
    view = Wide.view
    made = 10

    def one(self, b, a="other"):
        return ["borrower", a, b]

    def ratio(self):
        return 2.5

    def size(self):
        return 30

    def nothing(self):
        return "something"

    def plain(self, a):
        return "borrower plain", type(self).__name__, a

    def kind(self, a):
        return "borrower kind", a


class Anything:
    """Not one of the names, and some that are no functions."""
    one = 5

    def __getattr__(self, name):
        return lambda *args, **names: (name, args, sorted(names))


USES = ("use_one", "use_nested", "use_ratio", "use_size", "use_nothing", "use_plain", "use_kind",
        "use_lambda", "use_text", "use_sum", "use_condition", "use_try", "use_loop")


def kinds_of_methods():
    for turn in range(3):
        for value in (Wide(), WideChild(), Narrow()):
            for name in USES:
                attempt(name, getattr(Wide, name), value)
        print(Wide().view, WideChild().view, Narrow().view)
    for name in USES:
        if name not in ("use_ratio", "use_size", "use_sum", "use_text", "use_condition"):
            attempt(name, getattr(Wide, name), Anything())
    for name in USES:
        for value in (7, None, "text", (Wide,), Wide, [1]):
            attempt(name, getattr(Wide, name), value)


kinds_of_methods()


class Made(type):
    def helper(cls):
        return "made " + cls.__name__

    def call(self):
        return self.helper()


class Plain(metaclass=Made):
    pass


class Maker:
    @classmethod
    def helper(cls):
        return "lender", cls.__name__

    @classmethod
    def make(cls):
        return cls.helper()

    @staticmethod
    def given(self):
        return self.helper()

    def up(self):
        return super().__repr__()[:3], self.helper()


class MakerChild(Maker):
    pass


class Taker:
    make = Maker.__dict__["make"]
    given = Maker.__dict__["given"]

    @classmethod
    def helper(cls):
        return "borrower", cls.__name__


class Items(list):
    def helper(self):
        return len(self)

    def call(self):
        return self.helper()


class Failure(Exception):
    def helper(self):
        return self.args

    def call(self):
        return self.helper()


class Worse(Failure):
    pass


class OtherFailure(Exception):
    call = Failure.call

    def helper(self):
        return "other"


def local(number):
    class Inner:
        def helper(self):
            return number

        def call(self):
            return self.helper()

    return Inner


class Ring:
    def name(self):
        return type(self).__name__

    def call(self):
        return self.name()


def kinds_of_receivers():
    for turn in range(3):
        attempt("meta", Plain.call)
        attempt("make", Maker.make)
        attempt("make", MakerChild.make)
        attempt("make", Taker.make)
        attempt("func", Maker.make.__func__, Taker)
        attempt("given", Maker.given, Maker())
        attempt("given", Maker.given, Taker())
        attempt("up", MakerChild().up)
        attempt("items", Items([1, 2]).call)
        attempt("items", Items.call, [1, 2])
        attempt("failure", Failure(1).call)
        attempt("failure", Worse(2).call)
        attempt("failure", Failure.call, OtherFailure(3))
        attempt("failure", OtherFailure(3).call)
        attempt("failure", Failure.call, ValueError(4))
        first, second = local(1), local(2)
        attempt("local", first().call)
        attempt("local", second().call)
        attempt("local", first.call, second())
    kinds = [type("Ring" + str(index), (Ring,), {}) for index in range(20)]
    print([kind().call() for kind in kinds for _ in range(2)])
    strange = type("Strange", (), {"name": lambda self: "strange"})
    print([Ring.call(strange()) for _ in range(3)], Ring().call())


kinds_of_receivers()


class Base:
    @classmethod
    def leaf(cls, text, times=2):
        return cls.__name__ + text * times

    @staticmethod
    def still(text):
        return "still " + text

    @classmethod
    def tree(cls, text):
        return cls.leaf(cls.leaf(text)), cls.still(text), [cls.leaf(text, times=1)]

    @classmethod
    def build(cls):
        self = cls()
        return cls.still(self.go())

    def go(self):
        return "go"


class Sub(Base):
    def go(self):
        return "sub go"


class Lent:
    tree = Base.__dict__["tree"]
    build = Base.__dict__["build"]

    @classmethod
    def leaf(cls, text, times=0):
        return [cls.__name__, text, times]

    @staticmethod
    def still(text):
        return "lent still", text

    def go(self):
        return "lent go"


for _ in range(2):
    for kind in (Base, Sub, Lent):
        print(kind.tree("x"), kind.build())
for value in (5, "text", None, Base()):
    attempt("tree", Base.tree.__func__, value, "x")
