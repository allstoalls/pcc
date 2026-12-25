"""The annotations of a dataclass's __init__ in annotationlib's formats."""
import annotationlib
import dataclasses
import typing
from annotationlib import Format
from dataclasses import KW_ONLY, InitVar, dataclass


@dataclass
class A:
    x: int
    y: Missing[int] = None
    _: KW_ONLY
    seed: InitVar[str] = "s"

    def __post_init__(self, seed):
        pass


@dataclass
class B(A):
    z: list[A] | None = None


for cls in (A, B):
    for format in (Format.STRING, Format.FORWARDREF):
        print(annotationlib.get_annotations(cls.__init__, format=format))
    print(annotationlib.call_annotate_function(cls.__init__.__annotate__, Format.STRING))
try:
    A.__init__.__annotations__
except NameError as error:
    print(error)
Missing = list
print(A.__init__.__annotations__)
print(typing.get_type_hints(B.__init__))
try:
    A.__init__.__annotate__(7)
except NotImplementedError as error:
    print(type(error).__name__, error)
A.__init__.__annotations__["x"] = "changed"
print(A.__init__.__annotations__["x"], B.__init__.__annotations__["x"], A.__annotations__["x"])
print([item.type for item in dataclasses.fields(B)])


def late(cls):
    return cls


@dataclasses.dataclass
class C:
    """A dataclass that names a class that comes later."""
    after: After | None = None


made = dataclasses.dataclass(late(type("D", (), {"__annotations__": {"x": int, "s": "str"}, "s": "t"})))
print(made.__init__.__annotations__, made(3))
print(dataclasses.fields(C)[0].type)


class After:
    pass


print(C.__init__.__annotations__, annotationlib.get_annotations(C.__init__, format=Format.STRING))
