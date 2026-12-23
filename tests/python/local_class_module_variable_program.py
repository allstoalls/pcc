"""A module variable with the name of a class made inside a function."""


class Base:
    def who(self):
        return "base"


def make(base, tag):
    class Protocol(base):
        label = tag

        def who(self):
            return super().who() + "/" + self.label
    return Protocol


def conditional():
    class Guarded:
        pass
    return Guarded


def publish():
    global Shared

    class Local:
        value = 3

    def build():
        class Shared:
            value = 4
        return Shared

    Shared = build()
    return Local


def reads_module_names():
    return Protocol.label, Guarded.__name__, Shared.value, isinstance(Protocol(), Base)


Protocol = make(Base, "first")
print(Protocol.__mro__[1] is Base, Protocol.__name__, Protocol.__qualname__, Protocol().who())
print(isinstance(Protocol(), Protocol), issubclass(Protocol, Base), Protocol.label)
Other = make(Base, "second")
print(Other is Protocol, Other.label, Protocol.label, Other().who(), type(Other()) is Other)
if len(Protocol.label) == 5:
    Guarded = conditional()
print(Guarded.__name__, Guarded.__qualname__, Guarded() is not None)
Kept = publish()
print(Kept.value, Kept.__name__, Shared.value, Shared.__qualname__)
print(reads_module_names())
Protocol = 7
print(Protocol + 1, Other().who())
