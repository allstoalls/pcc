"""``raise X from Y`` with classes, instances, None and other objects."""


class Own(Exception):
    pass


class Refuses(Exception):
    def __init__(self):
        raise LookupError("no instance")


class Elsewhere(Exception):
    def __new__(cls):
        return "not an exception"


Alias = TimeoutError
operands = {"class": KeyError, "alias": Alias, "own": Own, "instance": KeyError("k"), "none": None, "text": "text",
            "int": 3, "type": int, "refuses": Refuses}


def show(label, caught):
    print(label, type(caught).__name__, caught, "|", repr(caught.__cause__), "|", repr(caught.__context__),
          caught.__suppress_context__)


def attempt(raised, cause):
    operands["instance"] = KeyError("k")
    try:
        try:
            raise ValueError("handled")
        except ValueError:
            raise operands[raised] from operands[cause]
    except BaseException as caught:
        show(raised + " from " + cause, caught)


for raised in operands:
    for cause in operands:
        attempt(raised, cause)


def literal():
    for step in range(7):
        try:
            if step == 0:
                raise ValueError("a") from KeyError
            if step == 1:
                raise ValueError from Own
            if step == 2:
                raise Own() from int
            if step == 3:
                raise Alias from KeyError("alias")
            if step == 4:
                raise Alias from None
            if step == 5:
                raise ValueError from 1
            raise Own from Own("cause")
        except Exception as caught:
            show(step, caught)


literal()


class Holder:
    def __init__(self, error):
        self.error = error


def generator(holder):
    try:
        yield 1
    except ValueError as error:
        raise holder.error from error


steps = generator(Holder(Own))
next(steps)
try:
    steps.throw(ValueError("thrown"))
except Own as caught:
    show("generator", caught)


def order(tag, value):
    print(tag)
    return value


try:
    raise order("exception", KeyError) from order("cause", ValueError("v"))
except KeyError as caught:
    show("order", caught)

# The instance is the one that was raised, and its chain can be walked.
first = Own("first")
second = Own("second")
try:
    raise second from first
except Own as caught:
    print(caught is second, caught.__cause__ is first)
