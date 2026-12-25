"""init=False, and fields inherited through a class that is no dataclass."""
from dataclasses import dataclass, field, fields, replace


@dataclass(init=False)
class NoInit:
    x: int = 1
    y: str = "y"


class Base:
    def __init__(self, seed):
        self.seed = seed


@dataclass(init=False)
class Inherits(Base):
    x: int = 1


@dataclass(init=False)
class Needs:
    x: int


@dataclass
class A:
    a: int
    b: list = field(default_factory=list)
    c: str = "c"


class Middle(A):
    def __post_init__(self):
        self.made = True


class Second(Middle):
    pass


@dataclass
class B(Second):
    d: int = 4
    c: str = "own"


print(NoInit(), NoInit.__doc__, "__init__" in NoInit.__dict__, NoInit.__init__ is object.__init__)
print(Inherits(3), Inherits(3).seed, Inherits.__init__ is Base.__init__)
try:
    NoInit(1)
except TypeError as error:
    print(error)
made = Needs()
print(hasattr(made, "x"))
made.x = 5
print(made, made == made, Needs.__match_args__)
b = B(1)
b.b.append(2)
print(b, B(1), b.made, B(1, [], "z", 9), [f.name for f in fields(B)])
print(B.__doc__, B.__match_args__, replace(b, a=7))
try:
    B()
except TypeError as error:
    print(error)
