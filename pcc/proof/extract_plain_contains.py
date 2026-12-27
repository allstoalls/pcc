"""Read how the runtime compares a str or a small int, and how it looks for one in a tuple.

``python -m pcc.proof.extract_plain_contains`` reads ``_tuple_has_plain``,
``py_obj_eq`` and what that asks, and the scan of a tuple in
``py_obj_contains``, all of ``py_obj_ops_compare.py``, and prints
``pcc/proof/plain_contains_source.py``. A test repeats this.

This translator is trusted. It goes through the two functions once for each
two sorts of objects, with the questions about the tags answered by the sorts,
and refuses a statement or a question that it does not know. A str has a place
and a text: ``ptr_eq`` compares both, ``py_str_eq`` the texts. A small int has
its number, which ``ptr_eq`` and ``py_int_cmp`` compare.

``py_obj_eq_value`` compares two of either first and leaves the rest to
``_eq_value_asked``: both are written, each for any two objects.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.extract_class_check import numbers_in, tree_of
from pcc.proof.ways import COMPARED, RUNTIME, Unsupported, functions_of, statements

SOURCE = "py_obj_ops_compare.py"
CONSTANTS = "py_abi_constants.py"
#: The sorts of objects, each with the parts of its constructor and its tag. ``Rest`` is any other object and no object.
SORTS = {
    "Text": (("place", "text"), "PY_TYPE_STR"), "Small": (("number",), "PY_TYPE_INT"), "Nothing": ((), "PY_TYPE_NONE"),
    "Rest": (("gap", "equal"), None),
}
#: What an object that is no str, small int or None is asked.
NOT_THESE = ("PY_TYPE_STR", "PY_TYPE_NONE")
SCAN = """
n: int = py_tuple_len(container)
if ptr_is_null(item) == 0:
    plain: int = _tuple_has_plain(container, item, n)
    if plain >= 0:
        return plain
i: int = 0
while i < n:
    el = py_tuple_get(container, i)
    equal: int = py_obj_eq(el, item)
    py_decref(el)
    if py_err_occurred() != 0:
        return 0
    if equal != 0:
        return 1
    i = i + 1
return 0
"""
HEAD = '''"""How the runtime compares a str or a small int, and how it looks for one in a tuple.

Written by ``python -m pcc.proof.extract_plain_contains``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Fn, Nat


class Item(Data):
    """An item of a tuple. ``Rest`` is one that only py_obj_eq can compare: ``equal`` is what it says."""


@dataclass(frozen=True)
class Text(Item):
    place: Nat
    text: Nat


@dataclass(frozen=True)
class Small(Item):
    number: Nat


@dataclass(frozen=True)
class Nothing(Item):
    pass


@dataclass(frozen=True)
class Rest(Item):
    gap: Bool
    equal: Bool


class Answer(Data):
    pass


@dataclass(frozen=True)
class Yes(Answer):
    pass


@dataclass(frozen=True)
class No(Answer):
    pass


@dataclass(frozen=True)
class Ask(Answer):
    pass
'''


class Object:
    def __init__(self, sort, name):
        self.sort, self.name = sort, name

    def part(self, field):
        return f"{self.name}_{field}"

    def pattern(self, used):
        fields = SORTS[self.sort][0]
        return f"{self.sort}({', '.join(self.part(f) if self.part(f) in used else '_' for f in fields)})"


class Asked(str):
    """A Bool of the model that the runtime has as a number: not 0 when it holds."""


class Compared(str):
    """A Bool of the model that the runtime has as an order: 0 when it holds."""


class Size(str):
    """A natural number of the model."""


OTHER_TAG = object()


def given(args, got):
    return {arg.arg: one for arg, one in zip(args, got, strict=True)}


class Reader:
    def __init__(self, root):
        self.functions = functions_of(root, SOURCE)
        self.numbers = numbers_in(tree_of(root, CONSTANTS))

    def value(self, node, names):
        match node:
            case ast.Constant(value=int() as number):
                return number
            case ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=int() as number)):
                return -number
            case ast.Name(id=name) if name in names:
                return names[name]
            case ast.Name(id=name) if name in self.numbers:
                return self.numbers[name]
            case ast.Call(func=ast.Name(id=called), args=args):
                return self.call(called, args, names)
            case ast.Compare(left=left, ops=[op], comparators=[right]):
                return self.compared(node, left, op, right, names)
            case ast.BoolOp(op=op, values=values):
                return self.joined(isinstance(op, ast.And), values, names)
        raise Unsupported(ast.unparse(node))

    def joined(self, every, values, names):
        """Python's ``and`` and ``or``: a question after a known answer that settles them is not asked."""
        left = []
        for node in values:
            said = self.value(node, names)
            if isinstance(said, bool):
                if said is not every:
                    if left:
                        raise Unsupported(ast.unparse(node))
                    return said
                continue
            if not isinstance(said, Asked):
                raise Unsupported(ast.unparse(node))
            left.append(said)
        return Asked(f"({(' and ' if every else ' or ').join(left)})") if left else every

    def compared(self, node, left, op, right, names):
        a, b = self.value(left, names), self.value(right, names)
        if a is OTHER_TAG:
            if isinstance(right, ast.Name) and right.id in NOT_THESE and isinstance(op, (ast.Eq, ast.NotEq)):
                return isinstance(op, ast.NotEq)
        elif isinstance(a, Asked) and b == 0 and isinstance(op, (ast.Eq, ast.NotEq)):
            return a if isinstance(op, ast.NotEq) else Asked(f"(not {a})")
        elif isinstance(a, Compared) and b == 0 and isinstance(op, ast.Eq):
            return Asked(a)
        elif isinstance(a, Size) and isinstance(b, Size) and isinstance(op, ast.Eq):
            return Asked(f"({a} == {b})")
        elif isinstance(a, int) and isinstance(b, int):
            return COMPARED[type(op)](a, b)
        raise Unsupported(ast.unparse(node))

    def call(self, called, args, names):
        text = f"{called}({', '.join(map(ast.unparse, args))})"
        got = [self.value(arg, names) for arg in args]
        objects = [one for one in got if isinstance(one, Object)]
        if not objects:
            if called == "pcc_capi_is_cext_type_tag" and isinstance(got[0], int) and got[0] < self.numbers["PY_TYPE_CEXT_TAG_BASE"]:
                return 0
            if called not in self.functions or not all(isinstance(each, int) for each in got):
                raise Unsupported(text)
            return self.inside(called, got, names)
        one, sorts = objects[0], [each.sort for each in objects]
        match called:
            case "ptr_eq" if len(objects) == 2:
                other = objects[1]
                if sorts[0] != sorts[1]:
                    return 0
                if one.sort == "Rest":
                    raise Unsupported(text)
                same = [f"{one.part(f)} == {other.part(f)}" for f in SORTS[one.sort][0]]
                return Asked(f"({' and '.join(same)})") if same else 1
            case "ptr_is_null":
                return Asked(one.part("gap")) if one.sort == "Rest" else 0
            case "is_tagged_int":
                return int(one.sort == "Small")
            case "load_i32" if ast.unparse(args[1]) == "PYOBJECTHEADER_TYPE_TAG_OFFSET" and one.sort != "Small":
                return OTHER_TAG if one.sort == "Rest" else self.numbers[SORTS[one.sort][1]]
            case "load_i64" if ast.unparse(args[1]) == "PYSTROBJECT_BYTE_LEN_OFFSET" and one.sort == "Text":
                return Size(f"size({one.part('text')})")
            case "py_str_eq" if sorts == ["Text", "Text"]:
                return Asked(f"({one.part('text')} == {objects[1].part('text')})")
            case "py_int_cmp" if sorts == ["Small", "Small"]:
                return Compared(f"({one.part('number')} == {objects[1].part('number')})")
            case "_eq_value_asked" if "Rest" in sorts:
                return Asked(next(each for each in objects if each.sort == "Rest").part("equal"))
            case "_type_of" | "_class_has_methods" | "py_obj_eq_value" | "_eq_value_asked":
                return self.inside(called, got, names)
        raise Unsupported(text)

    def inside(self, called, got, names):
        function = self.functions[called]
        known = {name: answer for name, answer in names.items() if name.startswith("asked ")}
        return self.run(statements(function), {**known, **given(function.args.args, got)}, lambda said: said, None)

    def run(self, body, names, returned, past):
        """What these statements answer: ``returned`` gives the text for the value of a ``return``, ``past`` the one for the end."""
        if not body:
            if past is None:
                raise Unsupported("the end of a function without a return")
            return past
        first, rest = body[0], body[1:]
        match first:
            case ast.Return(value=ast.IfExp(test=test, body=then, orelse=other)):
                return self.run([ast.If(test, [ast.Return(then)], [ast.Return(other)])], names, returned, past)
            case ast.Return(value=value):
                return returned(self.value(value, names))
            case ast.AnnAssign(target=ast.Name(id=name), value=value) | ast.Assign(targets=[ast.Name(id=name)], value=value):
                return self.run(rest, {**names, name: self.value(value, names)}, returned, past)
            case ast.If(test=test, body=then, orelse=other):
                said = self.value(test, names)
                # A question has the same answer each time that a way asks it.
                said = names.get(f"asked {said}", said)
                if isinstance(said, bool) or said in (0, 1):
                    return self.run((then if said else other) + rest, names, returned, past)
                yes, no = (self.run(way + rest, {**names, f"asked {said}": answer}, returned, past) for way, answer in ((then, True), (other, False)))
                if isinstance(yes, int) or isinstance(no, int):
                    yes, no = (("True" if part == 1 else "False") if isinstance(part, int) else part for part in (yes, no))
                return Asked(yes if yes == no else f"({yes} if {said} else {no})")
        raise Unsupported(ast.unparse(first).split("\n")[0])

    def equal(self, a, b):
        """``py_obj_eq``."""
        if a.sort == "Rest":
            return a.part("equal")
        return self.said("py_obj_eq", a, b)

    def said(self, function, a, b):
        said = self.inside(function, (a, b), {})
        return ("True" if said == 1 else "False") if isinstance(said, int) else str(said)

    def look(self):
        """The parts of ``_tuple_has_plain``: what comes before its loop, and one step of the loop."""
        function = self.functions["_tuple_has_plain"]
        *before, count, loop, last = statements(function)
        if ([ast.unparse(count), ast.unparse(last)] != ["index: int = 0", "return 0"] or not isinstance(loop, ast.While)
                or ast.unparse(loop.test) != "index < count" or ast.unparse(loop.body[-1]) != "index = index + 1"
                or ast.unparse(loop.body[0]) != "other = load_ptr(container, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)"):
            raise Unsupported("the loop of _tuple_has_plain")
        return before, loop.body[1:-1]


ANSWERS = {1: "Yes()", 0: "No()", -1: "Ask()"}


def answered(value):
    if value not in ANSWERS or isinstance(value, str):
        raise Unsupported(f"_tuple_has_plain returns {value}")
    return Asked(ANSWERS[value])


def compared(reader, title, function):
    """What this function says of any two objects."""
    text = f'def {title}(a: Item, b: Item) -> Bool:\n    """``{function}``."""\n    match a:\n'
    for sort in SORTS:
        a, inner = Object(sort, "a"), []
        for other in SORTS:
            b = Object(other, "b")
            # With another object both say what _eq_value_asked says of it.
            inner.append((b, next((each.part("equal") for each in (a, b) if each.sort == "Rest" and function == "_eq_value_asked"), None)
                          or reader.said(function, a, b)))
        body = "".join(f"\n                case {b.pattern(said)}:\n                    return {said}" for b, said in inner)
        text += f"        case {a.pattern(' '.join(said for _, said in inner))}:\n            match b:{body}\n"
    return text


def translate(root=RUNTIME):
    reader = Reader(root)
    contains = [node for node in statements(reader.functions["py_obj_contains"]) if isinstance(node, ast.If) and ast.unparse(node.test) == "tag == PY_TYPE_TUPLE"]
    if len(contains) != 1 or "\n".join(map(ast.unparse, contains[0].body)) != SCAN.strip("\n"):
        raise Unsupported("the scan of a tuple in py_obj_contains")
    before, step = reader.look()
    equals, looks = [], []
    for sort in SORTS:
        a = Object(sort, "a")
        other = Object(sort, "other")
        if sort == "Rest":
            equals.append(f"        case {a.pattern({'a_equal'})}:\n            return a_equal")
        else:
            inner = []
            for wanted in ("Text", "Small"):
                b = Object(wanted, "b")
                said = reader.equal(a, b)
                inner.append((b, said))
            used = " ".join(said for _, said in inner)
            body = "".join(f"\n                case {b.pattern(said)}:\n                    return {said}" for b, said in inner)
            equals.append(f"        case {a.pattern(used)}:\n            match b:{body}\n                case _:\n                    return False")
        inner = []
        for wanted in ("Text", "Small"):
            item = Object(wanted, "item")
            names = {"item": item, "other": other}
            for line in before:
                if isinstance(line, ast.AnnAssign):
                    names[line.target.id] = reader.value(line.value, names)
                elif reader.run([line], names, answered, "past") != "past":
                    raise Unsupported("_tuple_has_plain leaves a str or a small int before its loop")
            inner.append((item, reader.run(step, names, answered, Asked("plain(rest, item, size)"))))
        used = " ".join(said for _, said in inner)
        body = "".join(f"\n                        case {item.pattern(said)}:\n                            return {said}" for item, said in inner)
        looks.append(
            f"                case {other.pattern(used)}:\n                    match item:{body}\n                        case _:\n                            return Ask()"
        )
    for sort in ("Nothing", "Rest"):
        names, ends = {"item": Object(sort, "item")}, "past"
        for line in before:
            if isinstance(line, ast.AnnAssign):
                names[line.target.id] = reader.value(line.value, names)
            elif ends == "past":
                ends = reader.run([line], names, answered, "past")
        if ends != "Ask()":
            raise Unsupported("_tuple_has_plain looks for an object that is no str and no small int")
    return "\n\n".join([
        HEAD,
        compared(reader, "value", "py_obj_eq_value"),
        compared(reader, "asked", "_eq_value_asked"),
        'def equal(a: Item, b: Item) -> Bool:\n    """``py_obj_eq`` where ``b`` is a str or a small int."""\n    match a:\n' + "\n".join(equals) + "\n",
        'def scan(items: list[Item], item: Item) -> Bool:\n    """The scan that ``py_obj_contains`` makes with ``py_obj_eq``."""\n    match items:\n'
        "        case []:\n            return False\n        case [other, *rest]:\n            return True if equal(other, item) else scan(rest, item)\n",
        'def plain(items: list[Item], item: Item, size: Fn[Nat, Nat]) -> Answer:\n    """``_tuple_has_plain``. ``size`` is the length of a text."""\n    match items:\n'
        "        case []:\n            return No()\n        case [other, *rest]:\n            match other:\n" + "\n".join(looks) + "\n",
    ])


if __name__ == "__main__":
    sys.stdout.write(translate())
