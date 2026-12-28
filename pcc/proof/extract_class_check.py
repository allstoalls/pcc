"""Read how the runtime answers isinstance for a class and a plain object.

``python -m pcc.proof.extract_class_check`` reads ``_isinstance_known``,
``_note_class_check``, ``_instance_of_class`` and what they ask, all of
``py_obj_ops_dispatch.py`` but ``py_isinstance`` and ``py_str_check``, and prints
``pcc/proof/class_check_source.py``. A test repeats this.

This translator is trusted. It knows the conditions and statements below by
their text and refuses any other. An object is one of the builtin types with
the tags 0 to 8, or an object of a class. A class is one of the runtime's own
or none of them: ``ptr_eq(cls, global_load_ptr("pcc_type_cls_int"))`` asks for
the class of the integers.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "py_obj_ops_dispatch.py"
MEMBERS = "py_class_members.py"
STRINGS = "py_str_accessors.py"
CONSTANTS = "py_abi_constants.py"

#: What isinstance asks first, and that it asks all of it otherwise.
ONCE = """
if ptr_is_null(o) != 0:
    return 0
if ptr_is_null(cls) != 0:
    return 0
if is_tagged_int(cls) == 0 and load_i32(cls, 8) == PY_TYPE_CLASS:
    return _isinstance_known(o, cls)
return -1
"""
ASK = """
known: int = _isinstance_at_once(o, cls)
if known >= 0:
    return known
return _isinstance_asked(o, cls, hooks)
"""
#: The tags that an object may have here, with the constructor of ``Tag``, and the class that each value has.
VALUES = ("NONE", "BOOL", "INT", "FLOAT", "STR", "LIST", "DICT", "TUPLE", "SET")
#: What ``_isinstance_known`` asks. ``kind`` is a number, the others are questions about the two objects.
KNOWN = {
    "kind == 0": "(kind == 0)",
    "kind == 62": "(kind == 62)",
    "kind == 63": "(kind == 63)",
    # The class has no metaclass; another one is asked by _isinstance_asked.
    "ptr_is_null(load_ptr(cls, PYCLASSOBJECT_METACLASS_OFFSET)) == 0": "(not simple)",
    "tag <= PY_TYPE_SET": "value(tag)",
    "tag + 1 == kind": "(number(tag) + 1 == kind)",
    "kind == PY_TYPE_INT + 1": "(kind == 3)",
    "tag == PY_TYPE_BOOL": "is_bool(tag)",
    "tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE)": "(not is_object(tag))",
    "ptr_eq(own, cls) != 0": "exact",
    # Whether a class in the MRO has the mark: ``gathers``.
    "hooks & 128 == 0": "(not claims)",
}
KNOWN_NAMES = {
    "kind: int = load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET) >> 16 & 63", "tag: int = _type_of(o)",
    "member: int = -1 if kind <= PY_TYPE_BOOL + 1 or kind == PY_TYPE_STR + 1 else 1",
    "own = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))", "count: int = load_i32(own, PYCLASSOBJECT_N_MRO_OFFSET)",
    "mro = load_ptr(own, PYCLASSOBJECT_MRO_OFFSET)", "index: int = 0", "hooks: int = 0", "_note_class_check(cls)",
}
#: What an object of a class that derives from this one gets: ``member``.
MEMBER = "(Ask() if ((kind <= 2) or (kind == 5)) else Yes())"
#: Both functions go through the MRO of the object's class in the same way. This one also gathers the marks of its classes.
KNOWN_MRO = """
while index < count:
    owner = pcc_gc_load_ptr(own, ptr_add(mro, index * C_POINTER_SIZE))
    if ptr_eq(owner, cls) != 0:
        return member
    hooks = hooks | load_i32(owner, PYCLASSOBJECT_STORE_HOOKS_OFFSET)
    index = index + 1
""".strip()
#: What the whole look asks last about an object of a class: whether a class in the MRO has the mark.
CLASSES = "py_class.py"
MARK = {"_ANSWERS_CLASS": 128}
ANSWERS = """
if load_i32(global_addr('pcc_class_answers_class'), 0) == 0 or ptr_is_null(cls) != 0:
    return 0
count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
index: int = 0
while index < count:
    owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
    if load_i32(owner, PYCLASSOBJECT_STORE_HOOKS_OFFSET) & _ANSWERS_CLASS != 0:
        return 1
    index = index + 1
return 0
"""
#: A class gets its mark before the word that says that some class has one.
MARKED = [
    "atomic_rmw_i32('or', cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, _ANSWERS_CLASS, 'acq_rel')",
    "store_i32(global_addr('pcc_class_answers_class'), 0, 1)",
]
NOTE = """
tag: int = py_builtin_type_class_tag(cls)
kind: int = _CHECK_ALL
if tag == -2:
    kind = _CHECK_MRO
elif tag >= PY_TYPE_NONE and tag <= PY_TYPE_TUPLE:
    kind = tag + 1
atomic_rmw_i32('or', cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, kind << _CHECK_SHIFT, 'relaxed')
"""
CHECKS = {"_CHECK_SHIFT": 16, "_CHECK_ALL": 62, "_CHECK_MRO": 63}
#: py_isinstance for an object of a class: whether ``cls`` is that class or in its MRO. For a value it answers 0 at the third test.
IN_MRO = """
obj = obj
cls = cls
if not _ptr_can_have_header(obj):
    return 0
tag: int = load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag == PY_TYPE_EXC:
    if py_exc_matches(obj, cls) != 0:
        return 1
    return 0
if tag == PY_TYPE_CLASS:
    obj_cls = _metaclass(obj)
elif tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
    return 0
elif tag >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(tag) != 0:
    return 1 if pcc_capi_type_native_base_issubclass(pcc_capi_cext_type_for_object(obj), cls) > 0 else 0
else:
    obj_cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
if ptr_is_null(obj_cls) != 0:
    return 0
if not _ptr_is_class_of_validated_instance(obj_cls):
    return 0
if ptr_eq(obj_cls, cls) != 0:
    return 1
n_mro: int = load_i32(obj_cls, PYCLASSOBJECT_N_MRO_OFFSET)
mro = load_ptr(obj_cls, PYCLASSOBJECT_MRO_OFFSET)
i: int = 0
while i < n_mro:
    m = pcc_gc_load_ptr(obj_cls, ptr_add(mro, i * C_POINTER_SIZE))
    if ptr_eq(m, cls) != 0:
        return 1
    i = i + 1
return 0
"""
#: py_str_check: a str, or an object of a class whose instances hold one. A value of another builtin type holds none.
IS_STR = """
if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
    return 0
if load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:
    return 1
return 0 if ptr_is_null(py_str_payload(value)) != 0 else 1
"""
SUBCLASS = "if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:\n    return py_isinstance(o, cls)\nreturn 0"
#: What a call answers.
CALLS = {
    "_builtin_subclass_instance(o, cls, tag)": "of_object(tag, exact or inside)",
    "py_isinstance(o, cls)": "of_object(tag, exact or inside)",
    "py_str_check(o)": "(is_str(tag) or of_object(tag, holds_str))",
}
#: Statements of _instance_of_class that answer nothing.
QUIET = {
    "tag: int = _type_of(o)", "cls_tag: int = py_builtin_type_class_tag(cls)",
    "pcc_diagnostics_runtime_log_event_code(7, 9, _type_of(o), _type_of(cls), o)",
}
#: After the ladder of _instance_of_class, and before the question of what the object claims.
AFTER = "if matched != 0 or _answers_dunder_class(o) == 0:\n    return matched"
SAME = "ptr_eq(cls, global_load_ptr('"


class Unsupported(Exception):
    pass


def tree_of(root, name):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        return ast.parse(handle.read(), name).body


def functions_of(body):
    return {item.name: item for item in body if isinstance(item, ast.FunctionDef)}


def statements(function):
    body = function.body
    return body[1:] if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) else body


def text_of(function):
    return "\n".join(ast.unparse(line) for line in statements(function))


def wants(function, text):
    if text_of(function) != text.strip("\n"):
        raise Unsupported(function.name)


def numbers_in(body):
    return {
        item.targets[0].id: item.value.value for item in body
        if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name) and isinstance(item.value, ast.Constant)
        and isinstance(item.value.value, int)
    }


def class_tags(function):
    """``py_builtin_type_class_tag``: the cache word of each of the runtime's own classes, and the tag that it answers."""
    found = {}
    for line in statements(function)[1:-1]:
        test = ast.unparse(line.test)
        if not test.startswith("ptr_eq(value, global_load_ptr('") or not test.endswith("')) != 0") or line.orelse:
            raise Unsupported(test)
        found[test.split("'")[1]] = ast.unparse(line.body[0].value)
    if ast.unparse(statements(function)[-1]) != "return -2":
        raise Unsupported("the end of py_builtin_type_class_tag")
    return found


def known(node):
    text = ast.unparse(node)
    if text in KNOWN:
        return KNOWN[text]
    if isinstance(node, ast.BoolOp):
        word = " and " if isinstance(node.op, ast.And) else " or "
        return "(" + word.join(known(value) for value in node.values) + ")"
    raise Unsupported(text)


def known_answer(node):
    if isinstance(node, ast.IfExp):
        return f"({known_answer(node.body)} if {known(node.test)} else {known_answer(node.orelse)})"
    return {"1": "Yes()", "0": "No()", "-1": "Ask()", "member": MEMBER}[ast.unparse(node)]


def known_outcome(body):
    head, rest = body[0], body[1:]
    text = ast.unparse(head)
    if text in KNOWN_NAMES:
        return known_outcome(rest)
    if text == KNOWN_MRO:
        return f"({MEMBER} if inside else {known_outcome(rest)})"
    if isinstance(head, ast.Return):
        return known_answer(head.value)
    if isinstance(head, ast.If) and not head.orelse:
        return f"({known_outcome(head.body + rest)} if {known(head.test)} else {known_outcome(rest)})"
    raise Unsupported(text)


class Ladder:
    """``_instance_of_class`` for a class of the values, or one that is none of the runtime's own."""

    def __init__(self, own, numbers, is_sync):
        self.own, self.numbers, self.is_sync = own, numbers, is_sync

    def asks(self, node):
        """A checked question, or False for one that no such class or object answers with yes."""
        text = ast.unparse(node)
        if isinstance(node, ast.BoolOp):
            parts = [self.asks(value) for value in node.values]
            if isinstance(node.op, ast.And):
                return "False" if "False" in parts else "(" + " and ".join(parts) + ")"
            parts = [part for part in parts if part != "False"]
            return "(" + " or ".join(parts) + ")" if parts else "False"
        if text.startswith(SAME) and text.endswith("')) != 0"):
            name = self.own[text.split("'")[1]]  # a class that py_builtin_type_class_tag does not know is refused
            return f"is_{name[8:].lower()}(of)" if name[8:] in VALUES[:-1] else "False"
        if text == "is_tagged_int(o) == 0 and pcc_capi_is_cext_type_tag(load_i32(o, 8)) != 0":
            return "False"
        if text in ("pcc_capi_is_cext_type_tag(load_i32(o, 8)) != 0", "ptr_eq(py_coroutine_class(), cls) != 0", "_is_sync_tag(tag) != 0"):
            return "False"
        if text in ("is_tagged_int(o) == 0", "ptr_is_null(cls) == 0"):
            return "True"
        if text == "tag == cls_tag":
            return "same_tag(tag, of)"
        for left, thing in (("tag == ", "tag"), ("cls_tag == ", "of")):
            if text.startswith(left):
                name = text[len(left):]
                if name == "-6" or name[8:] == "SET" and thing == "of":
                    return "False"
                if name[8:] in VALUES:
                    return f"is_{name[8:].lower()}({thing})"
                number = self.numbers[name]
                if number <= 8 or number == self.numbers["PY_TYPE_INSTANCE"] or self.numbers["PY_TYPE_USER_CLASS_START"] <= number < self.numbers[
                    "PY_TYPE_CEXT_TAG_BASE"
                ]:
                    raise Unsupported(text)
                return "False"
        raise Unsupported(text)

    def answer(self, node):
        if isinstance(node, ast.IfExp):
            return f"({self.answer(node.body)} if {self.asks(node.test)} else {self.answer(node.orelse)})"
        text = ast.unparse(node)
        return CALLS[text] if text in CALLS else {"1": "True", "0": "False"}[text]

    def outcome(self, body):
        head, rest = body[0], body[1:]
        text = ast.unparse(head)
        if text in QUIET:
            return self.outcome(rest)
        if isinstance(head, ast.Return):
            return self.answer(head.value)
        if isinstance(head, ast.If):
            test = self.asks(head.test)
            other = self.outcome(head.orelse + rest)
            return other if test == "False" else f"({self.outcome(head.body + rest)} if {test} else {other})"
        raise Unsupported(text)


def translate(root=RUNTIME):
    body = tree_of(root, SOURCE)
    here = functions_of(body)
    numbers = numbers_in(tree_of(root, CONSTANTS))
    if [numbers["PY_TYPE_" + name] for name in VALUES] != list(range(9)):
        raise Unsupported("the tags of the values")
    checks = numbers_in(body)
    if {name: checks[name] for name in CHECKS} != CHECKS:
        raise Unsupported("the numbers of a class")
    classes = tree_of(root, CLASSES)
    if {name: numbers_in(classes)[name] for name in MARK} != MARK:
        raise Unsupported("the mark of a class")
    wants(functions_of(classes)["_answers_dunder_class"], ANSWERS)
    marks = [
        [ast.unparse(line) for line in node.body[:2]] for node in ast.walk(functions_of(classes)["_note_class_store_hook"]) if isinstance(node, ast.If)
    ]
    if MARKED not in marks:
        raise Unsupported("_note_class_store_hook")
    wants(here["_note_class_check"], NOTE)
    wants(here["_builtin_subclass_instance"], SUBCLASS)
    wants(functions_of(tree_of(root, MEMBERS))["py_isinstance"], IN_MRO)
    wants(functions_of(tree_of(root, STRINGS))["py_str_check"], IS_STR)
    wants(here["_isinstance_at_once"], ONCE)
    wants(here["_obj_isinstance"], ASK)
    if "matched: int = _instance_of_class(o, cls)\n" + AFTER not in text_of(here["_isinstance_asked"]):
        raise Unsupported("_isinstance_asked")
    sync = {}
    exec(compile(ast.Module([here["_is_sync_tag"]], []), SOURCE, "exec"), dict(numbers), sync)
    objects = [numbers["PY_TYPE_INSTANCE"], numbers["PY_TYPE_USER_CLASS_START"], numbers["PY_TYPE_CEXT_TAG_BASE"] - 1]
    if any(sync_of(sync["_is_sync_tag"], numbers, tag) for tag in list(range(9)) + objects):
        raise Unsupported("_is_sync_tag")
    own = class_tags(here["py_builtin_type_class_tag"])
    for name in VALUES[:-1]:
        if own["pcc_type_cls_" + name.lower()] != "PY_TYPE_" + name:
            raise Unsupported(name)
    ladder = Ladder(own, numbers, sync).outcome(statements(here["_instance_of_class"]))
    return (
        HEADER
        + "".join(f"\n\n@dataclass(frozen=True)\nclass {name}(Tag):\n    pass\n" for name in KINDS)
        + "".join(
            f"\n\ndef is_{name[:-3].lower()}(tag: Tag) -> Bool:\n    match tag:\n        case {name}():\n            return True\n"
            "        case _:\n            return False\n" for name in KINDS
        )
        + match("number", [numbers["PY_TYPE_" + name] for name in VALUES] + [numbers["PY_TYPE_INSTANCE"]], "The tag as a number.")
        + match("noted", [numbers["PY_TYPE_" + name] + 1 for name in VALUES[:-1]] + [checks["_CHECK_ALL"], checks["_CHECK_MRO"]],
                "``_note_class_check``, for the class of the values with this tag, or a class of the program.")
        + REST
        + f'\n\ndef known(kind: Nat, tag: Tag, simple: Bool, exact: Bool, inside: Bool, claims: Bool) -> Answer:\n'
        + f'    """``_isinstance_known``."""\n    return {known_outcome(statements(here["_isinstance_known"]))}\n'
        + f'\n\ndef ladder(of: Tag, tag: Tag, exact: Bool, inside: Bool, holds_str: Bool) -> Bool:\n'
        + f'    """``_instance_of_class``."""\n    return {ladder}\n'
    )


def match(title, values, text):
    cases = "".join(f"        case {name}():\n            return {value}\n" for name, value in zip(KINDS, values, strict=True))
    return f'\n\ndef {title}(tag: Tag) -> Nat:\n    """{text}"""\n    match tag:\n{cases}'


def sync_of(function, numbers, tag):
    function.__globals__.update(numbers)
    return function(tag)


#: The constructors of ``Tag``.
KINDS = tuple(name.capitalize() + "Tag" for name in VALUES) + ("ObjectTag",)
HEADER = '''"""How the runtime answers isinstance, translated from its source.

Written by ``python -m pcc.proof.extract_class_check``. Do not edit: change the
runtime and write it again. ``exact`` says that the class is the object's own
class, ``inside`` that it is in the MRO there, ``holds_str`` that the object
holds a str, ``simple`` that the class has no metaclass, and ``claims`` that a
class in the MRO lets its objects claim another class.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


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
    """_instance_of_class has to look."""


class Tag(Data):
    """The type of a value; ``ObjectTag`` is an object of a class.

    As the class that isinstance asks for, a tag stands for the class of these
    values, and ``ObjectTag`` for one that is none of the runtime's own.
    """
'''
REST = '''

def value(tag: Tag) -> Bool:
    return not is_object(tag)


def of_object(tag: Tag, answer: Bool) -> Bool:
    """What an object of a class answers; a builtin value says no."""
    return answer if is_object(tag) else False


def same_tag(tag: Tag, of: Tag) -> Bool:
    """The class is one of the values that no question before has named: None."""
    return number(tag) == number(of)


def gathers(marks: list[Bool], hooks: Bool) -> Bool:
    """The loop of ``_isinstance_known``: ``hooks`` after the classes with these marks."""
    match marks:
        case []:
            return hooks
        case [mark, *rest]:
            return gathers(rest, hooks or mark)


def answers(marks: list[Bool]) -> Bool:
    """The loop of ``pcc_class_answers_dunder_class``: whether one of these classes has the mark."""
    match marks:
        case []:
            return False
        case [mark, *rest]:
            return True if mark else answers(rest)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
