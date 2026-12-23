"""co_flags' generator, coroutine and async generator bits, and inspect's
predicates on them, for every way a program can define a function."""
import contextlib
import functools
import inspect
import sys


def show(label, function):
    print(label, hex(function.__code__.co_flags & 0x2A0), inspect.isgeneratorfunction(function),
          inspect.iscoroutinefunction(function), inspect.isasyncgenfunction(function))


class Context:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return False

    def __iter__(self):
        yield 1

    async def __aiter__(self):
        yield 1


def plain():
    return 1


def generator():
    yield 1


def delegating():
    yield from range(3)


async def coroutine():
    return 1


async def ticks(count):
    for value in range(count):
        yield value


async def awaits():
    """Its awaits, async loops and async with blocks are no yields."""
    await coroutine()
    async with Context() as context:
        pass
    async for value in ticks(3):
        pass
    try:
        await coroutine()
    finally:
        pass
    return [value async for value in ticks(3)], context


async def awaiting_generator():
    await coroutine()
    async for value in ticks(2):
        yield value


for function in (plain, generator, delegating, coroutine, ticks, awaits, awaiting_generator):
    show(function.__name__, function)


# A yield belongs to the innermost function.
def holds_generator():
    def inner():
        yield 1
    return inner


async def holds_async_generator():
    async def inner():
        yield 1
    return inner


def holds_yielding_lambda():
    return lambda: (yield 1)


def holds_generator_expression():
    return (value for value in range(3))


show("holds_generator", holds_generator)
show("holds_generator()", holds_generator())
show("holds_async_generator", holds_async_generator)
show("holds_yielding_lambda", holds_yielding_lambda)
show("holds_yielding_lambda()", holds_yielding_lambda())
show("holds_generator_expression", holds_generator_expression)
show("lambda", lambda: 1)
module_lambda = lambda: (yield 1)
show("yielding lambda", module_lambda)


class Methods:
    def method(self):
        return 1

    def generator(self):
        yield 1

    async def coroutine(self):
        return 1

    async def async_generator(self):
        yield 1

    @staticmethod
    async def static(value=[1]):
        return value

    @staticmethod
    def static_generator():
        yield 1

    @classmethod
    async def of_class(cls):
        yield cls

    @property
    def prop(self):
        yield 1

    async def __call__(self):
        return 1


for name in ("method", "generator", "coroutine", "async_generator", "static", "static_generator", "of_class"):
    show("Methods." + name, getattr(Methods, name))
    show("Methods()." + name, getattr(Methods(), name))
show("Methods.prop.fget", Methods.prop.fget)
show("Methods().__call__", Methods().__call__)
show("Context.__aenter__", Context.__aenter__)
show("Context.__iter__", Context.__iter__)
show("Context.__aiter__", Context.__aiter__)


# One name, several definitions.
def many():
    return 1

first = many

def many():
    yield 1

second = many

async def many():
    return 1

third = many

async def many():
    yield 1

for index, function in enumerate((first, second, third, many)):
    show("many " + str(index), function)

if len(sys.argv) > 100:
    def branch():
        return 1
else:
    async def branch():
        return 1

show("branch", branch)


# A wrapper keeps its own kind whatever name and module it shows.
def plain_wrapper(function):
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        return function(*args, **kwargs)
    return wrapper


def async_wrapper(function):
    @functools.wraps(function)
    async def wrapper(*args, **kwargs):
        return function(*args, **kwargs)
    return wrapper


@plain_wrapper
async def wrapped_coroutine():
    return 1


@async_wrapper
def wrapped_plain():
    return 1


@contextlib.contextmanager
def managed():
    yield 1


for function in (wrapped_coroutine, wrapped_plain, managed):
    show(function.__name__, function)
    show(function.__name__ + ".__wrapped__", function.__wrapped__)


# Captures, defaults evaluated at the definition, docstrings.
def make(limit):
    base = [limit]

    async def counter(step=len(base)):
        """Counts."""
        for value in range(limit):
            yield value * step

    async def total(start=base[0], *rest, scale=1, **options):
        """Adds."""
        return start + limit

    def numbers(start=base[0]):
        """Yields."""
        yield start + limit

    return counter, total, numbers


for function in make(3):
    show(function.__qualname__, function)
    print(hex(function.__code__.co_flags & 0xC), function.__doc__)

for step in range(2):
    async def redefined(value=[step]):
        return value

    def regenerated(value=[step]):
        yield value

    show("redefined", redefined)
    show("regenerated", regenerated)


def answers(value):
    print(inspect.isgeneratorfunction(value), inspect.iscoroutinefunction(value), inspect.isasyncgenfunction(value))


for function in (first, second, third, many):
    answers(functools.partial(function))
answers(functools.partial(functools.partial(third, 1), 2))
for value in (len, Methods, Methods(), 1, None, "text"):
    answers(value)


@inspect.markcoroutinefunction
def marked():
    return third()


show("marked", marked)
