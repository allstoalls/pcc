# __dataclass_params__ and the mark of a generated __repr__.
import dataclasses
from dataclasses import dataclass


@dataclass
class Plain:
    a: int = 1


@dataclass(order=True, unsafe_hash=True, kw_only=True)
class Ordered:
    a: int = 1


@dataclass(frozen=True, slots=True, repr=False, match_args=False)
class Frozen:
    a: int = 1


@dataclass
class Written:
    a: int = 1

    def __repr__(self):
        return "written"


class Derived(Plain):
    pass


@dataclass(eq=False)
class Second(Plain):
    b: int = 2


def generated(value):
    return hasattr(value.__repr__, "__wrapped__") and "__create_fn__" in value.__repr__.__wrapped__.__qualname__


for cls in (Plain, Ordered, Frozen, Written, Derived, Second, dataclasses.make_dataclass("Made", ["x"], order=True)):
    print(cls.__name__, cls.__dataclass_params__, dataclasses.is_dataclass(cls), "__dataclass_params__" in cls.__dict__)
for value in (Plain(), Ordered(), Written(), Derived(), Second()):
    print(value, generated(value), value.__dataclass_params__ is type(value).__dataclass_params__)
print(hasattr(object, "__dataclass_params__"), Plain().__repr__.__wrapped__(Plain(5)))
