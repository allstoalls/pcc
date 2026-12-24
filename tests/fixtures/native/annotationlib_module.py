import annotationlib
import types
import typing
from annotationlib import Format, ForwardRef, get_annotations


_print = print


def print(*values, end="\n"):
    """The addresses in the text of an object differ from run to run."""
    parts = " ".join([str(value) for value in values]).split(" at 0x")
    for index in range(1, len(parts)):
        parts[index] = parts[index].lstrip("0123456789abcdef")
    _print("".join(parts), end=end)


def show(label, call):
    try:
        print(label, call())
    except Exception as error:
        print(label, type(error).__name__, error)


def undefined(a: int, b: Missing, c: list[Missing], d: "text", e: Missing | None, *args: Missing.attr,
              **kwargs: dict[str, Missing]) -> tuple[Missing, int]:
    pass


class Node:
    left: Node | None
    right: Absent[Node, int]
    plain: int = 3
    text: "Node"


class Child(Node):
    pass


def outer():
    local = float

    def inner(x: local, y: later) -> cell_of:
        return x

    cell_of = bytes
    later_kept = [inner]
    return inner


def expressions(a: Missing + 1, b: 2 * (Missing - 3), c: -Missing ** 2, d: Missing(1, key=None)[2:3], e: Missing < 4,
                f: (Missing, 1), g: Missing[1, 2:3], h: [Missing, {1: Missing}], i: not_known.name[()], j: ~(Missing | 1)):
    pass


def generic[T: Missing](x: T, y: Undefined[T]) -> T:
    return x


print([f.name for f in Format], Format.VALUE == 1, annotationlib.__all__)
for format in (Format.FORWARDREF, Format.STRING):
    show("undefined", lambda: get_annotations(undefined, format=format))
    show("Node", lambda: get_annotations(Node, format=format))
    show("Child", lambda: get_annotations(Child, format=format))
    show("generic", lambda: list(get_annotations(generic, format=format)))
    show("module", lambda: get_annotations(types.ModuleType("empty"), format=format))
show("undefined", lambda: get_annotations(undefined))
show("Node", lambda: get_annotations(Node))
show("number", lambda: get_annotations(3))
show("eval_str", lambda: get_annotations(outer, eval_str=True, format=Format.STRING))
show("fake", lambda: get_annotations(outer, format=Format.VALUE_WITH_FAKE_GLOBALS))
for name, value in get_annotations(expressions, format=Format.STRING).items():
    print(name, value)
for name, value in get_annotations(expressions, format=Format.FORWARDREF).items():
    print(name, value)

inner = outer()
print(get_annotations(inner, format=Format.STRING))
print(get_annotations(inner, format=Format.FORWARDREF))

refs = get_annotations(undefined, format=Format.FORWARDREF)
ref = refs["b"]
print(type(ref) is ForwardRef, ref.__forward_arg__, ref.__owner__ is undefined, ref.__forward_module__)
show("unresolved", ref.evaluate)
print(ref.evaluate(format=Format.FORWARDREF) is ref, ref.evaluate(format=Format.STRING))
Missing = types.SimpleNamespace
print(ref.evaluate(), refs["c"], refs["e"])
print(refs["args"].evaluate(globals={"Missing": types.SimpleNamespace(attr=int)}))
show("undefined", lambda: get_annotations(undefined))


def text(a: "int", b: "list[str]", c: "*tuple[int, ...]"):
    pass


print(get_annotations(text), get_annotations(text, eval_str=True))
print(get_annotations(text, eval_str=True, globals={"int": 1, "list": {"s": 2}, "str": "s", "tuple": tuple}))

made = ForwardRef("list[Late]", owner=Node)
print(made, made == ForwardRef("list[Late]", owner=Node), made == ForwardRef("list[Late]"), hash(made) == hash(made))
show("late", made.evaluate)
print(made.evaluate(format=Format.FORWARDREF), made.evaluate(globals={"Late": int}), made.evaluate(locals={"Late": str}))
show("bad", ForwardRef("1 +").evaluate)
show("not text", lambda: ForwardRef(3))
show("keyword", ForwardRef("None").evaluate)
print(ForwardRef("int", module="builtins", is_class=True), ForwardRef("len").evaluate())
print(typing.ForwardRef is ForwardRef, ForwardRef.__module__)


def own(format):
    if format == Format.STRING:
        return {"x": "from own"}
    if format == Format.VALUE:
        return {"x": int, "y": "s"}
    raise NotImplementedError


class Holder:
    pass


holder = Holder()
holder.__annotate__ = own
print(annotationlib.call_annotate_function(own, Format.STRING), annotationlib.call_annotate_function(own, Format.FORWARDREF))
print(get_annotations(holder, format=Format.STRING), get_annotations(holder, format=Format.FORWARDREF))


class Meta(type):
    def __new__(meta, name, bases, namespace):
        annotate = annotationlib.get_annotate_from_class_namespace(namespace)
        if annotate is None:
            print(name, None)
        else:
            print(name, annotationlib.call_annotate_function(annotate, Format.FORWARDREF),
                  annotationlib.call_annotate_function(annotate, Format.STRING))
        return super().__new__(meta, name, bases, namespace)


class WithMeta(metaclass=Meta):
    a: int
    b: Nowhere


class WithoutAnnotations(metaclass=Meta):
    pass


for value in (int, len, print, outer, Node, Node | None, ..., "text", 3, list[int], typing.Any, [].append, types.ModuleType):
    print(annotationlib.type_repr(value), end="; ")
print()
print(annotationlib.annotations_to_string({"a": int, "b": "text", "c": Node, "d": None}))
