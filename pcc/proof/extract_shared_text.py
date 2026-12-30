"""Read which object the runtime gives for a text of no or one byte.

``python -m pcc.proof.extract_shared_text`` reads ``freestanding_ascii_chars.py``
and the functions that ask it, and prints ``pcc/proof/shared_text_source.py``.
A test repeats this.

This translator is trusted. It reads the bytes of the table's objects from the
words of the table, and refuses a table whose objects do not hold the byte of
their place, or nothing at the last one. The functions must have the statements
below. 129 stands for no object of the table: the text gets its own.
"""
from __future__ import annotations

import ast
import os
import struct
import sys

from pcc.proof.ways import RUNTIME, Unsupported, functions_of, statements
from pcc.runtime.py import py_abi_constants as abi

IMAGES = "freestanding_ascii_chars.py"
WORDS = 6
WHOLE = {
    IMAGES: {
        "image_at": """
out = ptr_add(global_addr("pcc_ascii_image_chars"), place * 48)
bits = global_addr("pcc_ascii_image_registered")
word: i64 = logical_shift_right_i64(place, 6) * 8
mask: i64 = 1 << (place & 63)
if (atomic_load_i64(bits, word, "acquire") & mask) != 0:
    return out
if pcc_gc_pointer_register(out) < 0:
    return null()
atomic_rmw_i64("or", bits, word, mask, "release")
return out
""",
        "ascii_image_char": """
if c < 0 or c >= 128:
    return null()
return image_at(c)
""",
        "ascii_image_text": """
if size == 0:
    return image_at(128)
if size != 1:
    return null()
return ascii_image_char(load_i8(data, 0) & 255)
""",
    },
    "py_str.py": {
        "py_str_new": """
if byte_len < 0:
    byte_len = 0
if byte_len == 0 or (byte_len == 1 and ptr_is_null(utf8) == 0):
    shared = pcc_ascii_image_text(utf8, byte_len)
    if ptr_is_null(shared) == 0:
        return shared
return _str_new(utf8, byte_len, -1)
""",
        "_str_new": """
s = null()
if 0 <= byte_len and byte_len <= 9223372036854775807 - PYSTROBJECT_SIZE - 1:
    s = pcc_gc_alloc(PYSTROBJECT_SIZE + byte_len + 1, PY_TYPE_STR, 0)
if ptr_is_null(s) != 0:
    py_raise_owned(py_exc_new(19, null()))
    return null()
store_i64(s, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)
store_i32(s, PYOBJECTHEADER_TYPE_TAG_OFFSET, PY_TYPE_STR)
store_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET, byte_len)
store_i64(s, PYSTROBJECT_CP_LEN_OFFSET, characters)
store_i64(s, PYSTROBJECT_HASH_OFFSET, -1)
store_i8(s, PYSTROBJECT_DATA_OFFSET + byte_len, 0)
if ptr_is_null(utf8) == 0 and byte_len > 0:
    memmove(ptr_add(s, PYSTROBJECT_DATA_OFFSET), utf8, byte_len)
return s
""",
    },
    "py_str_accessors.py": {
        "_str_copy": """
n: int = load_i64(s, PYSTROBJECT_BYTE_LEN_OFFSET)
cp_len: int = _str_known_cp_len(s)
out = _str_alloc(n)
if ptr_is_null(out) == 0:
    memmove(ptr_add(out, PYSTROBJECT_DATA_OFFSET), ptr_add(s, PYSTROBJECT_DATA_OFFSET), n)
    store_i64(out, PYSTROBJECT_CP_LEN_OFFSET, cp_len)
return out
""",
        "py_str_unchanged": """
if (load_i32(s, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_STR_INSTANCE_VALUE) != 0:
    return _str_copy(s)
py_incref(s)
return s
""",
    },
}
FROM_RANGE = """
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
"""
#: The sides of a concatenation that are empty.
EMPTY = """
if la == 0:
    return py_str_unchanged(b)
if lb == 0:
    return py_str_unchanged(a)
"""


def normal(text):
    return [ast.unparse(node) for node in ast.parse(text).body]


def held(root):
    """The bytes that each object of the table holds."""
    with open(os.path.join(root, IMAGES), encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), IMAGES)
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and ast.unparse(node.value).startswith("define_global_i64_array('pcc_ascii_image_chars'"):
            words = [ast.literal_eval(word) for word in node.value.args[1:]]
            break
    else:
        raise Unsupported("the table")
    objects = [struct.pack(f"<{WORDS}q", *words[at:at + WORDS]) for at in range(0, len(words), WORDS)]
    texts = []
    for data in objects:
        head = struct.unpack_from("<q", data, abi.PYOBJECTHEADER_REFCOUNT_OFFSET) + struct.unpack_from("<i", data, abi.PYOBJECTHEADER_TYPE_TAG_OFFSET)
        flags, = struct.unpack_from("<i", data, abi.PYOBJECTHEADER_FLAGS_OFFSET)
        size, = struct.unpack_from("<q", data, abi.PYSTROBJECT_BYTE_LEN_OFFSET)
        characters, = struct.unpack_from("<q", data, abi.PYSTROBJECT_CP_LEN_OFFSET)
        if head != (1, abi.PY_TYPE_STR) or flags != abi.PY_FLAG_IMMORTAL or characters != size or any(data[abi.PYSTROBJECT_DATA_OFFSET + size:]):
            raise Unsupported("an object of the table")
        texts.append(data[abi.PYSTROBJECT_DATA_OFFSET:abi.PYSTROBJECT_DATA_OFFSET + size])
    return texts


def translate(root=RUNTIME):
    for name, wanted in WHOLE.items():
        functions = functions_of(root, name)
        for title, text in wanted.items():
            if [ast.unparse(node) for node in statements(functions[title])] != normal(text):
                raise Unsupported(title)
    for name in ("py_str_accessors.py", "py_str_slice.py"):
        functions = functions_of(root, name)
        if [ast.unparse(node) for node in statements(functions["_str_from_range"])] != normal(FROM_RANGE):
            raise Unsupported(name)
        if name == "py_str_accessors.py" and "\n".join(normal(EMPTY)) not in "\n".join(ast.unparse(node) for node in functions["py_str_concat"].body):
            raise Unsupported("py_str_concat")
    if held(root) != [bytes([place]) for place in range(128)] + [b""]:
        raise Unsupported("the bytes of the table")
    return TEXT


TEXT = '''"""The object that texts of no or one byte share, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_shared_text``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat


def holds(place: Nat) -> list[Nat]:
    """The bytes of the object at this place of ``pcc_ascii_image_chars``."""
    return [place] if place < 128 else []


def picked(text: list[Nat]) -> Nat:
    """``pcc_ascii_image_text``: a place of the table, or 129 for none."""
    match text:
        case []:
            return 128
        case [byte, *rest]:
            match rest:
                case []:
                    return byte if byte < 128 else 129
                case _:
                    return 129
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
