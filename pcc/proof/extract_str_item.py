"""Read how the runtime finds a character of a text that has as many characters as bytes.

``python -m pcc.proof.extract_str_item`` reads ``py_str_index``, ``_str_item``
and what they ask, all of ``py_str_accessors.py``, and prints
``pcc/proof/str_item_source.py``. A test repeats this.

This translator is trusted. It writes the three functions that count places
with integers from their statements, and refuses a statement or a question
that it does not know. What ``_utf8_byte_offset_for_codepoint`` does for a text
with other characters is ``skipped``, and the width that a byte from 128 gives
is ``wide``. The other functions must have the statements below.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, functions_of, statements

SOURCE = "py_str_accessors.py"
#: What py_str_index does for a small int, and _str_item for every index.
QUICK = """
if is_tagged_int(idx_obj) != 0:
    idx: int = untag_int(idx_obj)
    size: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
    if load_i64(s, PYSTROBJECT_CP_LEN_OFFSET) == size:
        place: int = _normalise_index(idx, size)
        if place >= 0:
            item = pcc_ascii_image_char(load_i8(s, PYSTROBJECT_DATA_OFFSET + place) & 0xFF)
            if ptr_is_null(item) == 0:
                return item
    return _str_item(s, idx)
"""
WHOLE = {
    "_str_item": """
real: int = _normalise_index(idx, _str_cp_len(s))
if real < 0:
    py_raise_owned(py_exc_new(5, cstr("string index out of range")))
    return null()
return py_str_char_at_byte(s, _utf8_byte_offset_for_codepoint(s, real))
""",
    "_str_cp_len": """
cp: int = load_i64(s, PYSTROBJECT_CP_LEN_OFFSET)
if cp >= 0:
    return cp
return _str_count_cp(s)
""",
    "py_str_char_at_byte": """
if ptr_is_null(s) == 0 and _type_of(s) != PY_TYPE_STR:
    s = py_str_payload(s)
w: int = _utf8_codepoint_byte_len(s, bo)
out = _str_from_range(ptr_add(ptr_add(s, PYSTROBJECT_DATA_OFFSET), bo), w)
if ptr_is_null(out) == 0:
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, 1)
return out
""",
    # pcc/proof/shared_text.py: for one ASCII byte this gives its object of the table.
    "_str_from_range": """
if n <= 1:
    shared = pcc_ascii_image_text(data, n)
    if ptr_is_null(shared) == 0:
        return shared
out = _str_alloc(n)
if ptr_is_null(out) != 0:
    return null()
if n > 0:
    memmove(ptr_add(out, PYSTROBJECT_DATA_OFFSET), data, n)
return out
""",
}
#: Facts of the text, by the expression that reads them.
READ = {
    "load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)": "byte_len",
    "_str_cp_len(s)": "cp_len",
    "load_i8(ptr_add(s, PYSTROBJECT_DATA_OFFSET), byte_off) & 0xFF": "byte",
}
#: A byte without its top bit is less than 128, and what is asked of one with it gives another width.
ASKED = {"b & 128 == 0": "byte < 128"}
SKIPPED = "data = ptr_add(s, PYSTROBJECT_DATA_OFFSET)"
WIDE = "if b & 224 == 192:\n    return 2"
ORDER = {ast.Lt: "{0} < {1}", ast.LtE: "{0} <= {1}", ast.Gt: "{1} < {0}", ast.GtE: "{1} <= {0}", ast.Eq: "{0} == {1}"}
HEAD = '''"""Where the runtime finds a character of a text, by its number and by its byte.

Written by ``python -m pcc.proof.extract_str_item``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Int
'''


def normal(text):
    return [ast.unparse(node) for node in ast.parse(text).body]


READ = {normal(text)[0]: name for text, name in READ.items()}


class Reader:
    def __init__(self, functions, ends):
        self.functions, self.ends = functions, ends

    def number(self, node, names):
        text = ast.unparse(node)
        if text in READ:
            return READ[text]
        match node:
            case ast.Name(id=name) if name in names:
                return names[name]
            case ast.Constant(value=int()) | ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=int())):
                return text
            case ast.BinOp(left=left, op=ast.Add(), right=right):
                return f"({self.number(left, names)} + {self.number(right, names)})"
        raise Unsupported(text)

    def question(self, node, names):
        text = ast.unparse(node)
        if text in ASKED:
            return ASKED[text]
        match node:
            case ast.BoolOp(op=op, values=values):
                return "(" + (" and " if isinstance(op, ast.And) else " or ").join(self.question(value, names) for value in values) + ")"
            case ast.Compare(left=left, ops=[op], comparators=[right]) if type(op) in ORDER:
                return ORDER[type(op)].format(self.number(left, names), self.number(right, names))
        raise Unsupported(text)

    def run(self, body, names):
        if not body:
            raise Unsupported("the end of a function without a return")
        head, rest = body[0], body[1:]
        text = ast.unparse(head)
        if text in self.ends:
            return self.ends[text]
        match head:
            case ast.Return(value=value):
                return self.number(value, names)
            case ast.AnnAssign(target=ast.Name(id=name), value=value) | ast.Assign(targets=[ast.Name(id=name)], value=value):
                return self.run(rest, {**names, name: self.number(value, names)})
            case ast.If(test=test, body=[ast.Assign(targets=[ast.Name(id=name)], value=value)], orelse=[]):
                chosen = f"({self.number(value, names)} if {self.question(test, names)} else {names[name]})"
                return self.run(rest, {**names, name: chosen})
            case ast.If(test=test, body=then, orelse=[]):
                return f"({self.run(then, names)} if {self.question(test, names)} else {self.run(rest, names)})"
        raise Unsupported(text)

    def function(self, title, name, takes, names):
        return f'\n\ndef {title}({", ".join(f"{one}: Int" for one in takes)}) -> Int:\n    """``{name}``."""\n    return {self.run(statements(self.functions[name]), names)}\n'


def translate(root=RUNTIME):
    functions = functions_of(root, SOURCE)
    for name, text in WHOLE.items():
        if [ast.unparse(node) for node in statements(functions[name])] != normal(text):
            raise Unsupported(name)
    if normal(QUICK)[0] not in [ast.unparse(node) for node in statements(functions["py_str_index"])]:
        raise Unsupported("py_str_index")
    reader = Reader(functions, {SKIPPED: "skipped", WIDE: "wide"})
    return (
        HEAD
        + reader.function("normalise_index", "_normalise_index", ("i", "cp_len"), {"i": "i", "cp_len": "cp_len"})
        + reader.function("byte_offset", "_utf8_byte_offset_for_codepoint", ("cp_idx", "byte_len", "cp_len", "skipped"), {"cp_idx": "cp_idx"})
        + reader.function("width", "_utf8_codepoint_byte_len", ("byte_off", "byte_len", "byte", "wide"), {"byte_off": "byte_off"})
    )


if __name__ == "__main__":
    sys.stdout.write(translate())
