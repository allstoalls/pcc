"""The module ``typing`` used as a value."""
import typing
import typing as t
from typing import Any, Optional

NAMES = ("Any", "Optional", "Union", "List", "Callable", "Generic", "TypeVar", "Protocol")


def look(module, names):
    return [getattr(module, name) for name in names]


class Holder:
    module = typing

    def read(self, name, default=None):
        return getattr(self.module, name, default)


for name in NAMES:
    print(name, getattr(typing, name))
print(look(typing, ("Any", "Optional")) == [Any, Optional], look(t, ["Literal"]))
print(typing is t, typing.__name__, type(typing).__name__, repr(typing).startswith("<module 'typing'"))
print(getattr(typing, "missing", "no such name"), hasattr(typing, "Missing"), hasattr(typing, "Final"))
try:
    getattr(typing, "mis" + "sing")
except AttributeError as error:
    print(error)
print(typing.__all__)
names = dir(typing)
print(names == sorted(names), [name for name in ("Any", "Optional", "get_type_hints", "missing") if name in names])
print([name for name in typing.__all__ if not hasattr(typing, name)])
print(Holder().read("ClassVar"), Holder().read("other", 3), Holder.module is typing)
print(typing.Optional[int], getattr(t, "Dict")[str, int], (typing or None).Sequence[str])
print(typing.TYPE_CHECKING, getattr(typing, "TYPE_" + "CHECKING"))
modules = {"typing": typing, "t": t}
print(sorted(modules), modules["typing"].get_args(modules["t"].Union[int, str]))


def local():
    import typing as inner

    return inner.List[int], getattr(inner, "Tu" + "ple"), inner is typing


print(local())
T = typing.TypeVar("T")


class Box(typing.Generic[T]):
    value: typing.Optional[T] = None


print(Box.__orig_bases__, Box[int], getattr(typing, "get_" + "type_hints")(Box))
print(getattr(typing, "NewType")("Age", int)(3), getattr(typing, "cast")(str, 4))
for name in ("runtime_checkable", "get_origin"):
    print(getattr(typing, name).__name__)
