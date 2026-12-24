"""The name and obj that a failed lookup gives its AttributeError or NameError."""
import operator
import sys


class Kit:
    kept = 1

    def __init__(self):
        self.value = 2

    def missing(self):
        return self.absent

    def __repr__(self):
        return "<kit>"


class Slotted:
    __slots__ = ("place",)

    def __repr__(self):
        return "<slotted>"


class Answers:
    def __getattr__(self, name):
        raise AttributeError("mine")

    def __repr__(self):
        return "<answers>"

    @property
    def asks(self):
        return [].size

    @property
    def fails(self):
        raise AttributeError("inner", name="given")


class Refuses:
    @property
    def fails(self):
        raise AttributeError("inner")

    empty = property()

    @property
    def fixed(self):
        return 1

    def __repr__(self):
        return "<refuses>"


class OwnError(AttributeError):
    pass


class Raises:
    def __getattr__(self, name):
        raise OwnError(name)

    def __repr__(self):
        return "<raises>"


def show(call):
    try:
        print("no error", call())
    except (AttributeError, NameError) as error:
        obj = getattr(error, "obj", "none")
        if type(obj) is type(sys):
            obj = obj.__name__
        elif type(obj) is object:
            obj = "an object"
        print(type(error).__name__, error, "|", error.name, "|", obj)


def store(target, name):
    setattr(target, name, 1)


def remove(target, name):
    delattr(target, name)


def unbound():
    print(later)
    later = 1


def deleted():
    global gone
    del gone


def cell():
    held = 1

    def inner():
        return held
    del held
    return inner()


for call in (lambda: Kit().missing(), lambda: Kit().absent, lambda: Kit().absent(), lambda: Kit.absent,
             lambda: Slotted().place, lambda: Slotted().absent, lambda: (5).absent, lambda: "text".absent(),
             lambda: [1].push(2), lambda: {}.absent, lambda: None.absent, lambda: len.absent,
             lambda: getattr(Kit(), "from getattr"), lambda: getattr(3.5, "from getattr"),
             lambda: operator.attrgetter("value.deep")(Kit()), lambda: sys.absent, lambda: object().absent,
             lambda: Answers().absent, lambda: Answers().absent(), lambda: Answers().fails, lambda: Answers().asks,
             lambda: Refuses().fails, lambda: Refuses().empty, lambda: Raises().absent):
    show(call)
for target, name in ((Kit(), "absent"), (Kit, "absent"), (Slotted(), "absent"), (Slotted(), "place"), (5, "absent"),
                     ([], "absent"), (Refuses(), "fixed"), (object(), "absent"), (slice(1), "absent")):
    show(lambda: remove(target, name))
    if target is not Kit and type(target) is not Kit:
        show(lambda: store(target, name)) if name != "place" else None
show(unbound)
show(deleted)
show(cell)
show(lambda: undefined_name)
show(lambda: undefined_name())
try:
    class Body:
        undefined_in_body
except NameError as error:
    print(error, error.name)
try:
    class Body:
        del undefined_in_body
except NameError as error:
    print(error, error.name)
try:
    undefined_at_the_top
except NameError as error:
    print(error, error.name)
print(hasattr(Kit(), "absent"), getattr(Kit(), "absent", "default"), hasattr(5, "absent"))
error = AttributeError("plain")
print(error.name, error.obj, error.args)
try:
    raise error
except AttributeError as again:
    print(again.name, again.obj)
try:
    Answers().given
except AttributeError as first:
    kept = first
    kept.name = "changed"
print(kept.name, kept.obj, vars(kept))
