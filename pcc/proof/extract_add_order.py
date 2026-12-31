"""Read which case of ``py_obj_add`` takes two objects.

``python -m pcc.proof.extract_add_order`` reads ``py_obj_add`` of
``py_obj_ops_dispatch.py`` and what it asks of the tags of its operands, and
prints ``pcc/proof/add_order_source.py``. A test repeats this.

This translator is trusted. It writes each ``if`` of the function that comes
after the one for two operands of one tag, in their order, as a question about
the tags of two objects that are no small ints and no null, and its number for
an answer. It refuses a question that it does not know.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.extract_class_check import numbers_in, tree_of
from pcc.proof.ways import RUNTIME, Unsupported, functions_of, statements

SOURCE = "py_obj_ops_dispatch.py"
CONSTANTS = "py_abi_constants.py"
EXTENSIONS = "py_capi_type_runtime.py"
#: The case for two operands of one tag, with the call for each tag.
SAME = {"PY_TYPE_STR": "py_str_concat", "PY_TYPE_LIST": "py_list_concat", "PY_TYPE_TUPLE": "py_tuple_concat"}
#: The last ones refuse: an operand that no case before took, by the tag of the left one.
REFUSED = {"PY_TYPE_STR": "text_refused", "PY_TYPE_LIST": "list_refused", "PY_TYPE_TUPLE": "tuple_refused"}
BEGIN = ["at: int = _type_of(a)", "bt: int = _type_of(b)"]
#: They stand in a function of their own, which is the last thing the function does.
LAST = "_add_by_sequence"
#: Whether a tag is one of an extension's types: there are ``extensions`` of them.
EXTENSION = """
count: int = atomic_load_i32(global_addr('pcc_capi_cext_type_count'), 0, 'acquire')
offset: int = type_tag - PY_TYPE_CEXT_TAG_BASE
if offset >= 0 and offset < count:
    return 1
return 0
"""
ORDER = {ast.Lt: "{0} < {1}", ast.LtE: "{0} <= {1}", ast.Gt: "{1} < {0}", ast.GtE: "{1} <= {0}", ast.Eq: "{0} == {1}", ast.NotEq: "not ({0} == {1})"}


class Reader:
    def __init__(self, root):
        self.functions = functions_of(root, SOURCE)
        self.numbers = numbers_in(tree_of(root, CONSTANTS))

    def number(self, node, names):
        match node:
            case ast.Name(id=name) if name in names:
                return names[name]
            case ast.Name(id=name) if name in self.numbers:
                return str(self.numbers[name])
            case ast.Constant(value=int() as value) if value >= 0:
                return str(value)
            case ast.Call(func=ast.Name(id="load_i32"), args=[ast.Name(id=name), ast.Constant(value=8)]) if name in names:
                return names[name]
        raise Unsupported(ast.unparse(node))

    def question(self, node, names):
        """The question of an ``if``, or of a call that answers 1 or 0 and is compared with 0."""
        match node:
            case ast.BoolOp(op=op, values=values):
                return "(" + (" and " if isinstance(op, ast.And) else " or ").join(self.question(value, names) for value in values) + ")"
            case ast.Compare(left=ast.Call(func=ast.Name(id=called), args=args), ops=[op], comparators=[ast.Constant(value=0)]) if called != "load_i32":
                said = self.asked(called, args, names)
                return said if isinstance(op, ast.NotEq) else f"(not {said})"
            case ast.Compare(left=left, ops=[op], comparators=[right]):
                return f"({ORDER[type(op)].format(self.number(left, names), self.number(right, names))})"
        raise Unsupported(ast.unparse(node))

    def asked(self, called, args, names):
        if called == "is_tagged_int":
            return "False"
        if called == "pcc_capi_is_cext_type_tag":
            return f"extension({self.number(args[0], names)}, extensions)"
        if called not in ("_plain_float_pair", "_has_class_operators", "_complex_numeric_pair"):
            raise Unsupported(called)
        function = self.functions[called]
        given = [self.number(arg, names) for arg in args]
        return self.answer(statements(function), dict(zip([arg.arg for arg in function.args.args], given, strict=True)))

    def answer(self, body, names):
        head, rest = body[0], body[1:]
        match head:
            case ast.Return(value=ast.Constant(value=value)) if value in (0, 1):
                return str(value == 1)
            case ast.Return(value=ast.IfExp(test=test, body=then, orelse=other)):
                return self.answer([ast.If(test, [ast.Return(then)], []), ast.Return(other)], names)
            case ast.If(test=test, body=then, orelse=[]):
                return f"({self.answer(then, names)} if {self.question(test, names)} else {self.answer(rest, names)})"
        raise Unsupported(ast.unparse(head))


def translate(root=RUNTIME):
    reader = Reader(root)
    if [ast.unparse(node) for node in statements(functions_of(root, EXTENSIONS)["pcc_capi_is_cext_type_tag"])] != [
        ast.unparse(node) for node in ast.parse(EXTENSION).body
    ]:
        raise Unsupported("pcc_capi_is_cext_type_tag")
    _null, *first, same = (body := statements(reader.functions["py_obj_add"]))[:4]
    wanted = "if at == bt:\n" + "\n".join(f"    if at == {tag}:\n        return {call}(a, b)" for tag, call in SAME.items())
    if [ast.unparse(node) for node in first] != BEGIN or ast.unparse(same) != wanted:
        raise Unsupported("the case for two operands of one tag")
    begin, *last = statements(reader.functions[LAST])
    if ast.unparse(begin) != BEGIN[0] or ast.unparse(body[-1]) != f"return {LAST}(a, b)":
        raise Unsupported("the last cases of py_obj_add")
    body = body[:-1] + last
    text, refused, names = "", {}, {"a": "at", "b": "bt", "at": "at", "bt": "bt"}
    cases = [node for node in body[4:] if isinstance(node, ast.If)]
    for number, node in enumerate(cases):
        if node.orelse:
            raise Unsupported(ast.unparse(node.test))
        text += f"    if {reader.question(node.test, names)}:\n        return {number}\n"
        for tag in REFUSED:
            if ast.unparse(node.test) == f"at == {tag}":
                refused[tag] = number
    if set(refused) != set(REFUSED) or not isinstance(body[-1], ast.Return) or len(cases) != len(body) - 5:
        raise Unsupported("the last cases of py_obj_add")
    base = reader.numbers["PY_TYPE_CEXT_TAG_BASE"]
    return f'''"""Which case of ``py_obj_add`` takes two objects with these tags.

Written by ``python -m pcc.proof.extract_add_order``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def extension(tag: Nat, extensions: Nat) -> Bool:
    """``pcc_capi_is_cext_type_tag``."""
    return {base} <= tag and tag < {base} + extensions


def case_of(at: Nat, bt: Nat, extensions: Nat) -> Nat:
    """The first ``if`` after the one for two operands of one tag that takes them, by its number."""
{text}    return {len(cases)}
''' + "".join(
        f'\n\ndef {REFUSED[tag]}() -> Nat:\n    """The ``if`` that refuses every operand after a {tag[8:].lower()}."""\n    return {refused[tag]}\n'
        f'\n\ndef {tag[8:].lower()}_tag() -> Nat:\n    return {reader.numbers[tag]}\n' for tag in SAME
    )


if __name__ == "__main__":
    sys.stdout.write(translate())
