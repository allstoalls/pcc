"""Exceptions no code can handle: sys.unraisablehook gets each of them."""
import atexit
import sys
import weakref


class Owner:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        raise ValueError("in del", self.name)


class Plain:
    pass


def callback(reference):
    raise LookupError("in callback")


def steps():
    try:
        yield 1
    finally:
        print("closing")


def failing_steps():
    try:
        yield 1
    except GeneratorExit:
        pass
    raise KeyError("in generator")


def make_all():
    owner = Owner("a")
    del owner
    target = Plain()
    reference = weakref.ref(target, callback)
    del target
    started = steps()
    next(started)
    del started
    started = failing_steps()
    next(started)
    del started


def hook(args):
    print(type(args).__name__, len(args), args.exc_type is type(args.exc_value), args.exc_value,
          args.exc_traceback.tb_frame.f_code.co_name, args.err_msg.split("<")[0], args.object)
    try:
        args.missing
    except AttributeError:
        print("no such field")


def broken_hook(args):
    raise RuntimeError("the hook fails")


make_all()  # the default report, on stderr
sys.unraisablehook = hook
make_all()
sys.unraisablehook = broken_hook
Owner("b")
sys.unraisablehook = None
Owner("c")
sys.unraisablehook = sys.__unraisablehook__
try:
    sys.unraisablehook((1, 2))
except TypeError as error:
    print(error)
try:
    raise OSError("pending")
except OSError as error:
    Owner("d")
    print(repr(error), sys.exc_info()[1] is error)


def at_exit():
    raise OSError("in exit function")


atexit.register(at_exit)
