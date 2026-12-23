"""``__new__`` named through a class, through super() and as a value."""


class Base:
    def __new__(cls, a, b=()):
        print("Base.__new__", cls.__name__, a, b)
        return object.__new__(cls)


class Named(Base):
    def __new__(cls, a, b, c):
        self = Base.__new__(cls, a, b)
        self.c = c
        return self


class Super(Base):
    def __new__(cls, a, b, c):
        self = super().__new__(cls, a, b=b)
        self.c = c
        return self


class Meta(type):
    def __new__(mcls, name, bases, namespace, **options):
        namespace["options"] = sorted(options)
        return super().__new__(mcls, name, bases, namespace)

    def __init__(cls, name, bases, namespace, **options):
        super().__init__(name, bases, namespace)


class Made(metaclass=Meta, flag=1):
    pass


class Plain(Exception):
    def __new__(cls, *args):
        self = BaseException.__new__(cls, *args)
        self.early = self.args
        return self


class Two(ValueError):
    def __new__(cls, a, b):
        self = super().__new__(cls, a)
        self.early = (a, b)
        return self


class Third(Two):
    def __new__(cls, a, b, c):
        self = Two.__new__(cls, a, b)
        self.c = c
        return self

    def __init__(self, a, b, c):
        super().__init__(c)


class Failed(OSError):
    def __new__(cls, *args):
        return super().__new__(cls, *args)


class Other(Exception):
    def __new__(cls, value):
        return value


def show(call, *args):
    try:
        value = call(*args)
        print(type(value).__name__, getattr(value, "__dict__", None), getattr(value, "args", None), repr(value))
    except Exception as error:
        print("raised", type(error).__name__, error)


named = Named(1, 2, 3)
print(type(named).__name__, named.c, Super(4, 5, 6).c, Base.__new__(Named, 7).__dict__)
print(Made.options, type(Made).__name__, object.__new__(Made).__class__ is Made, Made.__new__(Made).__class__ is Made)
show(Plain, 1, 2)
show(Plain)
show(Two, 1, 2)
show(Third, 1, 2, 3)
show(Failed, 2, "missing", "name")
show(Other, 5)
new = Exception.__new__
for kind in (Plain, ValueError, int, Exception, OSError, Failed, MemoryError):
    show(new, kind, 6)
show(new, 3, 6)
show(OSError.__new__, OSError, 2, "missing")
show(ValueError.__new__, Exception, 7)
show(KeyError.__new__, KeyError, "key")
allocate = super(Two, Two).__new__
show(allocate, Two, 8)
try:
    raise Third("a", "b", "c")
except Two as error:
    print(type(error).__name__, error.early, error.c, str(error), error.__traceback__ is not None)
