# The __dataclass_fields__ mapping of a dataclass, read from the class, an instance and a method.
import dataclasses
from dataclasses import dataclass, field


@dataclass
class Point:
    x: int
    y: int = 2
    tags: list = field(default_factory=list, repr=False)

    def names(self):
        return list(self.__dataclass_fields__)

    @classmethod
    def described(cls):
        return {name: (one.type, one.init, one.repr) for name, one in cls.__dataclass_fields__.items()}


@dataclass(kw_only=True)
class Colored(Point):
    color: str = "red"

    def copy_with(self, **changes):
        state = {name: getattr(self, name) for name in self.__dataclass_fields__}
        state.update(changes)
        return type(self)(**state)


class Plain(Point):
    pass


class Other:
    pass


made = dataclasses.make_dataclass("Made", [("a", int), ("b", str, "z")])
print(Point(1).names(), Point.described())
print(list(Colored.__dataclass_fields__), list(Point.__dataclass_fields__), list(Plain.__dataclass_fields__))
print(Point.__dataclass_fields__["y"].default, Point.__dataclass_fields__["y"] is dataclasses.fields(Point)[1])
print(list(made.__dataclass_fields__), hasattr(Other, "__dataclass_fields__"), hasattr(Other(), "__dataclass_fields__"))
print(Colored(x=1).copy_with(color="blue", y=5), getattr(Plain(3), "__dataclass_fields__").keys())
try:
    Other.__dataclass_fields__
except AttributeError as error:
    print(error)
