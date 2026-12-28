"""Read how the entry of an environment variable is found.

``python -m pcc.proof.extract_env_first_byte`` reads ``_env_entry_matches``
and ``_env_lookup_locked`` of ``pcc/runtime/py/freestanding_platform_env.py``
and prints ``pcc/proof/env_first_byte_source.py``. A test repeats this.

This translator is trusted. A byte is the number that ``load_i8`` gives plus
128, so it is not negative; ``any_byte`` is ``first < 0``: Windows, or a name
that begins with a byte above 127. A name has at least one byte, which
``_env_valid_name_len`` sees to in every caller.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import Unsupported

SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py", "freestanding_platform_env.py")
EXPECTED = {
    "_env_entry_matches": '''
if ptr_is_null(entry):
    return 0
windows: i64 = 1 if load_i8(target_sys_platform(), 0) == 119 else 0
offset: i64 = 0
while offset < name_len:
    left: i64 = load_i8(entry, offset)
    right: i64 = load_i8(name, offset)
    if windows:
        if 97 <= left <= 122: left = left - 32
        if 97 <= right <= 122: right = right - 32
    if left != right:
        return 0
    offset = offset + 1
if load_i8(entry, name_len) == 61:
    return 1
return 0
''',
    "_env_lookup_locked": '''
count = atomic_load_i64(
    global_addr("pcc_platform_env_count"), 0, "relaxed"
)
entries = global_load_ptr("pcc_platform_env_entries")
first: i64 = -1 if load_i8(target_sys_platform(), 0) == 119 else load_i8(name, 0)
index: i64 = 0
while index < count:
    entry = load_ptr(entries, index * 8)
    if ptr_is_null(entry) == 0 and (first < 0 or load_i8(entry, 0) == first):
        if _env_entry_matches(entry, name, name_len) != 0:
            return ptr_add(entry, name_len + 1)
    index = index + 1
return null()
''',
}
LENGTH = "length = _env_cstr_len(name, 1048576)\nif length <= 0:\n    return -1"
CALLERS = {"pcc_platform_getenv", "pcc_platform_getenv_copy"}


def translate(source=SOURCE):
    with open(source, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), os.path.basename(source))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for name, text in EXPECTED.items():
        body = [node for node in functions[name].body if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]
        if [ast.unparse(node) for node in body] != [ast.unparse(node) for node in ast.parse(text).body]:
            raise Unsupported(name)
    if [ast.unparse(node) for node in functions["_env_valid_name_len"].body[:2]] != [ast.unparse(node) for node in ast.parse(LENGTH).body]:
        raise Unsupported("_env_valid_name_len")
    asking = {name for name, node in functions.items() if any(isinstance(call, ast.Call) and ast.unparse(call.func) == "_env_lookup_locked" for call in ast.walk(node))}
    if asking != CALLERS or any(
        [ast.unparse(node) for node in functions[name].body if "name_len" in ast.unparse(node)][:2] != [
            "name_len = _env_valid_name_len(name)", ast.unparse(ast.parse(f"if name_len < 0:\n    return {'null()' if name == 'pcc_platform_getenv' else '-1'}").body[0])]
        for name in CALLERS
    ):
        raise Unsupported("a name without a byte")
    return TEXT


TEXT = '''"""How the entry of an environment variable is found, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_env_first_byte``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def upper(byte: Nat) -> Nat:
    """``a`` to ``z`` are 97 to 122, here with 128 more."""
    return (byte - 32 if 32 <= byte else 0) if (225 <= byte and byte <= 250) else byte


def alike(windows: Bool, left: Nat, right: Nat) -> Bool:
    return upper(left) == upper(right) if windows else left == right


def same_from(windows: Bool, entry: Fn[Nat, Nat], name: Fn[Nat, Nat], offset: Nat, rest: Nat) -> Bool:
    match rest:
        case 0:
            return True
        case _:
            return alike(windows, entry(offset), name(offset)) and same_from(windows, entry, name, offset + 1, rest - 1)


def matches(windows: Bool, entry: Fn[Nat, Nat], name: Fn[Nat, Nat], size: Nat) -> Bool:
    return same_from(windows, entry, name, 0, size) and entry(size) == 189


def asked(any_byte: Bool, windows: Bool, entry: Fn[Nat, Nat], name: Fn[Nat, Nat], size: Nat) -> Bool:
    """What the lookup does with an entry: it asks ``matches`` only when the first byte can be the same."""
    return matches(windows, entry, name, size) if (True if any_byte else entry(0) == name(0)) else False
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
