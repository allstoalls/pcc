"""Lines that running frames report. The expected text is CPython's."""
import asyncio
import contextlib
import functools
import sys
import threading
import traceback


def caller(depth=1):
    """``name:line`` of the frames below this one, the caller first."""
    names = []
    frame = sys._getframe(depth)
    while frame is not None:
        names.append("%s:%d" % (frame.f_code.co_name, frame.f_lineno))
        frame = frame.f_back
    return names


def show(label, expected=2):
    print(label, *caller(2)[:expected])


def straight(value):
    show("first")
    value = value + 1
    show("second")
    show(
        "over lines",
    )
    pair = [caller()[0],
            caller()[0],
            value]
    print(pair)
    return caller()[0]


def branches(flag):
    if flag and caller()[0]:
        show("then")
    elif not caller():
        show("never")
    else:
        show("else")
    for index in range(2):
        show("loop")
    while flag:
        flag = False
        show("while")
    show("after")


def errors():
    try:
        show("try")
        raise ValueError("x")
    except ValueError:
        show("except")
    finally:
        show("finally")
    show("done")


class Number:
    def __init__(self, value):
        self.value = value
        show("init")

    def __add__(self, other):
        show("add")
        return self.value + other

    def __bool__(self):
        show("bool")
        return True

    def __getattr__(self, name):
        show("getattr " + name)
        return name

    def __getitem__(self, key):
        show("getitem")
        return key

    def __eq__(self, other):
        show("eq")
        return True

    def __hash__(self):
        show("hash")
        return 1

    def __iter__(self):
        show("iter")
        yield 1
        show("iter again")
        yield 2

    def __str__(self):
        show("str")
        return "number"

    def __enter__(self):
        show("enter")
        return self

    def __exit__(self, *exc):
        show("exit")
        return False

    @property
    def double(self):
        show("property")
        return self.value * 2

    @classmethod
    def make(cls):
        show("classmethod")
        return cls(3)

    @staticmethod
    def free():
        show("staticmethod")


def operators():
    number = Number(1)
    number + 2
    if number:
        number.missing
    number[1]
    number == 3
    {number: 1}
    for item in number:
        show("item")
    str(number)
    f"{number}"
    with number as same:
        show("with")
        same.double
    Number.make()
    Number.free()


def numbers():
    show("generator start")
    yield 1
    show("generator middle")
    got = yield 2
    show("generator sent")
    yield from inner_numbers()
    show("generator end")


def inner_numbers():
    show("inner", 3)
    yield got_line()


def got_line():
    return caller()[0].split(":")[0]


def generators():
    items = numbers()
    print(next(items))
    print(next(items))

    print(items.send("x"))
    for item in items:
        print(item)
    print([caller()[0].rsplit(":")[-1] for _ in range(2)])
    print(sum(int(caller()[0].rsplit(":")[-1]) for _ in range(2)))


async def child():
    show("child", 2)
    await asyncio.sleep(0)
    show("child resumed", 2)
    return caller()[0]


async def parent():
    show("parent", 1)
    print(await child())
    show("parent resumed", 1)
    async with Section():
        show("section", 1)


class Section:
    async def __aenter__(self):
        show("aenter")

    async def __aexit__(self, *exc):
        show("aexit")


def decorate(function):
    show("decorate", 1)

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        show("wrapper")
        return function(*args, **kwargs)

    return wrapper


@decorate
def decorated(first, second=caller()[0]):
    show("decorated")
    return second


@contextlib.contextmanager
def managed():
    show("managed in", 1)
    yield
    show("managed out", 1)


def closures():
    def nested():
        show("nested")
        return caller()[0]

    print(nested())
    with managed():
        show("inside")


def recursive(depth):
    if depth:
        return recursive(depth - 1)
    return caller()[0:4]


def threaded():
    done = []

    def work():
        done.append(caller()[0])
        done.append(caller()[0])

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    print(done)


def stacks():
    for entry in traceback.extract_stack()[-2:]:
        print(entry.name, entry.lineno, entry.line)
    print(traceback.format_stack(limit=1)[0].splitlines()[-1])


def silent():
    frame = sys._getframe(); print(frame.f_lineno)


show("module", 1)
print(straight(1))
branches(1)
branches(0)
errors()
operators()
generators()
asyncio.run(parent())
print(decorated(1).split(":")[0])
closures()
print(recursive(3))
threaded()
stacks()
silent()
for number in range(2):
    show("module loop", 1)
if show("module test", 1) is None:
    show("module end", 1)
