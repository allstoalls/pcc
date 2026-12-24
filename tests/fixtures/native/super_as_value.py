_safe_super = super


class Base:
    def __new__(cls, *a, **k):
        print("base new", cls.__name__, a, k)
        return object.__new__(cls)

    def hello(self):
        return "hello"


class Child(Base):
    def __new__(cls, /, *args, **kw):
        bases = (cls,)
        new = type(cls.__name__, bases, {"__doc__": cls.__doc__})
        instance = _safe_super(Child, cls).__new__(new)
        return instance

    def __init__(self, name=None):
        _safe_super(Child, self).__init__()
        self.name = name

    def hello(self):
        return _safe_super(Child, self).hello() + " " + self.name


class Grand(Child):
    pass


print(Child("x").hello(), Grand("y").hello(), type(Grand("z")).__mro__[1:])
def through(kind, value):
    return _safe_super(kind, value)
print(through(Child, Child("q")).hello())
print(super is _safe_super)
