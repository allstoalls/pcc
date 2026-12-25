"""The forms that annotationlib gives of annotations in source that runs."""
import annotationlib
import re  # source that runs can import what the program links

SOURCE = r'''
import re
from annotationlib import Format, get_annotations, call_annotate_function, call_evaluate_function

def plain(value):
    return re.sub(r" at 0x\w+", "", repr(value))

def show(name, thing):
    for form in (Format.VALUE, Format.FORWARDREF, Format.STRING):
        try:
            found = get_annotations(thing, format=form)
        except Exception as error:
            found = type(error).__name__ + ": " + str(error)
        print(name, form.name, plain(found))

def known(a: int, *b: list[int], c: "text" = 1, **d: dict[str, list[float]]) -> None: ...
def missing(a: Missing, b: list[Missing], c: Missing | None, d: package.Name[int, "x"], *e: Missing) -> Missing(1, k=2): ...
def operators(a: M + 1, b: -M, c: M[1:2, ...], d: (M, 1), e: [M], f: {"k": M}, g: M < 3, h: M @ int): ...

class Known:
    local = int
    a: local
    b: "Known"
    c: list[local] = None

class Unknown:
    local = str
    a: local
    b: Missing
    c: list[Missing]
    if local:
        d: int
    if not local:
        e: Never

def outer():
    inside = int
    class Nested:
        x: inside
        y: later
        z: list[later]
    def nested(x: inside, y: later): ...
    show("nested class", Nested)
    show("nested function", nested)
    later = str
    show("nested class later", Nested)

class Generic[T: Missing]:
    x: T
    y: list[T] | Missing
    def method[U = Missing](self, u: U, t: T, m: Missing) -> "text": ...

type Alias[T] = list[T] | Missing

class Watched:
    def __init_subclass__(cls):
        print("own cells", [name for name in cls.__dict__ if "cell" in name], cls.__name__)

class Kind(type):
    def __new__(meta, name, bases, names):
        print("given cells", sorted(key for key in names if "cell" in key))
        return super().__new__(meta, name, bases, names)

class Annotated(Watched):
    x: Missing
    def own(self):
        return __class__

class Made(metaclass=Kind):
    x: int
    y: Missing
    def own(self):
        return __class__

print(Annotated().own(), Made().own())

for one in (known, missing, operators, Known, Unknown, Generic, Generic.method):
    show(one.__name__, one)
outer()
for evaluate in (Alias.evaluate_value, Generic.__type_params__[0].evaluate_bound,
                 Generic.method.__type_params__[0].evaluate_default):
    for form in (Format.FORWARDREF, Format.STRING):
        print(form.name, call_evaluate_function(evaluate, form))
for form in (1, 2, 3, 4):
    try:
        print(form, known.__annotate__(form))
    except NotImplementedError as error:
        print(form, type(error).__name__, error)
print(missing.__globals__ is globals(), missing.__annotate__.__globals__ is globals())
found = get_annotations(missing, format=Format.FORWARDREF)["a"]
Missing = int
print(plain(found), found.evaluate(), get_annotations(missing, format=Format.FORWARDREF)["b"])
del Missing
'''

names = {"__name__": "running"}
exec(SOURCE, names)
print(annotationlib.get_annotations(names["missing"], format=annotationlib.Format.STRING))
exec("x: int\ny: Missing\nif x_is_there:\n    z: list[Missing]\nelse:\n    w: int\n", module := {"x_is_there": True})
for form in (annotationlib.Format.FORWARDREF, annotationlib.Format.STRING):
    print(form.name, annotationlib.call_annotate_function(module["__annotate__"], form))
exec("from __future__ import annotations\ndef f(a: Missing, b: list[int]): ...\n", names)
print(annotationlib.get_annotations(names["f"], format=annotationlib.Format.FORWARDREF))
