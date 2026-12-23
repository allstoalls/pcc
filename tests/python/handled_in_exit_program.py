"""The exception a with statement or finally unwinds is the handled one; every line must agree with CPython."""
import asyncio
import sys


def names(error):
    out = []
    while error is not None:
        out.append(type(error).__name__)
        error = error.__context__
    return out


def attempts():
    for kind in (IndexError, KeyError):
        try:
            raise kind("x")
        except kind as error:
            print("caught", names(error), names(sys.exception()))
        print("between", names(sys.exception()))


class Manager:
    def __init__(self, result=True, error=None, again=False):
        self.result, self.error, self.again = result, error, again

    def __enter__(self):
        print("enter", names(sys.exception()))
        return self

    def __exit__(self, kind, value, trace):
        print("exit", kind and kind.__name__, sys.exception() is value, sys.exc_info()[0] is kind)
        attempts()
        if self.again:
            raise
        if self.error is not None:
            raise self.error
        return self.result

    async def __aenter__(self):
        return self.__enter__()

    async def __aexit__(self, kind, value, trace):
        await asyncio.sleep(0)
        return self.__exit__(kind, value, trace)


def run(manager, fail=True):
    try:
        with manager:
            if fail:
                raise ValueError("body")
    except BaseException as error:
        print("left", names(error), error.args)
    print("after", names(sys.exception()))


async def run_async(manager):
    try:
        async with manager:
            raise ValueError("body")
    except BaseException as error:
        print("left", names(error), error.args)
    print("after", names(sys.exception()))


async def leave_async():
    for step in range(3):
        async with Manager():
            if step == 0:
                continue
            break
    print("step", step)
    async with Manager(error=KeyError("exit")):
        return "returned"


class Unprintable:
    def __str__(self):
        raise ValueError("no text")


def shows():
    try:
        print(Unprintable())
        return "not reached"
    except ValueError as error:
        return error.args


def nested():
    with Manager(result=False, error=KeyError("outer")):
        with Manager(result=False, error=IndexError("inner")):
            raise ValueError("body")


def finish():
    try:
        raise ValueError("first")
    finally:
        attempts()


run(Manager())
run(Manager(result=False))
run(Manager(error=RuntimeError("replaced")))
run(Manager(again=True))
run(Manager(), fail=False)
for function in (nested, finish):
    try:
        function()
    except Exception as error:
        print(function.__name__, names(error))
try:
    raise OSError("around")
except OSError:
    run(Manager(result=False))
    run(Manager(error=RuntimeError("replaced")))
    print("around", names(sys.exception()))
asyncio.run(run_async(Manager()))
asyncio.run(run_async(Manager(error=RuntimeError("replaced"))))
asyncio.run(run_async(Manager(result=False)))
asyncio.run(run_async(Manager(again=True)))
try:
    asyncio.run(leave_async())
except KeyError as error:
    print("left async", names(error))
print(shows())
print("end", names(sys.exception()))
