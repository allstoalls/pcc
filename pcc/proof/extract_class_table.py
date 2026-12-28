"""Read how the runtime keeps the method table of a class with its namespace.

``python -m pcc.proof.extract_class_table`` reads every file of the runtime
and prints ``pcc/proof/class_table_source.py``: what a write leaves in the
table, and whether the writes and lookups are the transactions that
``class_table.py`` names. A test repeats this.

This translator is trusted. It compares the lines between the lock and the
unlock with the ones here, and knows a store of an attribute in a table by the
offset of the entry's function. It does not read ``py_class_setattr_raw``,
which writes the namespace of a class that no other thread has yet.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract_sole_thread import RUNTIME, without_text

CLASSES, SPECIAL = "py_class.py", "py_class_special.py"
LOCK, UNLOCK = "pcc_py_gc_minor_graph_lock()", "pcc_py_gc_minor_graph_unlock()"
ADVANCE = "_bump_class_attr_cache_epoch()"
EXCHANGE = [
    "displaced = py_dict_get(attrs, key)",
    "if create != 0:\n    py_dict_set(attrs, key, value)\nelse:\n    status = py_dict_del(attrs, key)",
    "if follow != 0 and status == 0:\n    status = _class_method_alias_follow_locked(cls, name, value)",
    ADVANCE,
]
ENTER = [
    "attrs = py_class_attrs_dict(cls, 0)",
    "current = null()",
    "if ptr_is_null(attrs) == 0:\n    current = py_dict_get(attrs, key)",
    "if ptr_eq(current, value) != 0:\n    if _class_method_alias_follow_locked(cls, name, value) != 0:\n        size: int = strlen(name) + 1\n"
    "        stable = malloc(size)\n        if ptr_is_null(stable) == 0:\n            memcpy(stable, name, size)\n"
    "            py_class_add_method(cls, stable, value)",
]
#: What ``_class_method_alias_follow_locked`` does with an entry: the attribute's, or no entry.
FOLLOW = (
    "store_ptr(methods, offset + PYCLASSMETHOD_FUNC_OFFSET, value)",
    "memmove(ptr_add(methods, offset), ptr_add(methods, offset + PYCLASSMETHOD_SIZE), tail)",
    "store_i32(cls, PYCLASSOBJECT_N_METHODS_OFFSET, count - 1)",
)
HOLD = [
    "if load_i32(entry, 8) == _class_attr_cache_epoch():\n    py_incref(payload)\n    held = payload",
]
HOLD_ALONE = (
    "pcc_container_lock(entry)\n"
    "if load_i32(entry, 8) != _class_attr_cache_epoch():\n    pcc_container_unlock(entry)\n    return null()\n"
    "held = pcc_gc_retain_plan_prepare_locked(plan, payload)\npcc_container_unlock(entry)"
)
#: The same without a lock: ``pcc_gc_retain_alone`` counts only while the process has one thread (counts_word.py).
HOLD_WITH_ONE_THREAD = (
    "if ptr_is_null(payload) == 0 and load_i32(entry, 8) == _class_attr_cache_epoch() and (pcc_gc_retain_alone(payload) != 0):\n    return payload"
)
STORED = "PYCLASSMETHOD_FUNC_OFFSET"
#: Every store in an entry: its file, its function, and whether it is one of no attribute.
STORES = {
    (CLASSES, "_class_method_alias_follow_locked"): "value",
    (CLASSES, "py_class_add_method"): "func",
    ("freestanding_class_namespace.py", "py_class_namespace_commit_locked"): "null()",
    ("freestanding_class_namespace.py", "pcc_class_abort_definition_slots"): "null()",
}


class Unsupported(Exception):
    pass


def functions_of(root, name):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), name)
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def lines_of(functions, name):
    if name not in functions:
        raise Unsupported(name)
    return [ast.unparse(line) for line in without_text(functions[name].body)]


def locked(lines):
    """The lines of the one transaction under the graph lock."""
    if lines.count(LOCK) != 1 or lines.count(UNLOCK) != 1:
        raise Unsupported("one transaction")
    return lines[lines.index(LOCK) + 1:lines.index(UNLOCK)]


def written_together(classes):
    """Whether the namespace, the table and the epoch change in one transaction, and the caller releases after it."""
    bound, deleted = lines_of(classes, "_class_attr_bind"), lines_of(classes, "py_class_delattr")
    follow = "\n".join(lines_of(classes, "_class_method_alias_follow_locked"))
    return (
        locked(lines_of(classes, "_class_attr_exchange")) == EXCHANGE and all(follow.count(line) == 1 for line in FOLLOW)
        and "_lock" not in follow
        and bound.index("stored: int = _class_attr_exchange(cls, name, value, displaced, 1)") < bound.index("_class_attr_drop_displaced(load_ptr(displaced, 0))")
        and deleted.index("rc: int = _class_attr_exchange(cls, name, null(), displaced, 1)") < deleted.index("_class_attr_drop_displaced(load_ptr(displaced, 0))")
    )


def enters_under_the_lock(classes):
    """Whether an attribute gets an entry only while the namespace has it, and the epoch then changes too."""
    added = lines_of(classes, "py_class_add_method")
    return (
        locked(lines_of(classes, "_class_method_alias_sync")) == ENTER
        and added[-1] == UNLOCK and added[-2] == ADVANCE and any(f"store_ptr(new_methods, method_off + {STORED}, func)" == line for line in added)
        and added.index(LOCK) < min(index for index, line in enumerate(added) if "PYCLASSOBJECT_METHODS_OFFSET" in line)
    )


def epoch_before_the_lookup(special):
    """Whether a record has the epoch that was read before the lookup's transaction."""
    lines = lines_of(special, "_class_special_selection")
    inside = locked(lines)
    return (
        "epoch: int = _class_attr_cache_epoch()" in lines[:lines.index(LOCK)] and "store_i32(entry, 8, epoch)" in lines[lines.index(UNLOCK):]
        and any(line.startswith("slot = _special_lookup_locked(cls, ") for line in inside) and not any("epoch" in line for line in inside)
    )


def checked_and_counted_together(classes):
    """Whether the epoch is checked and the attribute counted in one transaction that a writer waits for, or by the only thread."""
    lines = lines_of(classes, "_attr_res_hold")
    alone = [line for line in lines if line.startswith("if _fields_lock_themselves() != 0:")]
    inside = "\n".join(ast.unparse(line) for line in ast.parse(alone[0]).body[0].body) if len(alone) == 1 else ""
    waits = "\n".join(lines_of(classes, "_class_attr_drop_displaced"))
    others = [line for line in lines if "retain_alone" in line or "return payload" in line]
    return others[1:] == [HOLD_WITH_ONE_THREAD] and locked(lines) == HOLD and HOLD_ALONE in inside and 0 <= waits.find("pcc_container_lock_drain()") < waits.find("\npy_decref(displaced)")


def nobody_else_enters(root):
    """Whether no other function stores in an entry of a table."""
    found = {}
    for name in sorted(os.listdir(root)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(root, name), encoding="utf-8") as handle:
            text = handle.read()
        if STORED not in text:
            continue
        for function in ast.parse(text, name).body:
            for node in ast.walk(function):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or not node.func.id.startswith(("store", "atomic_store", "atomic_rmw", "memcpy")):
                    continue
                if any(isinstance(part, ast.Name) and part.id == STORED for argument in node.args[:2] for part in ast.walk(argument)):
                    place = (name, getattr(function, "name", ""))
                    if place in found:
                        return False
                    found[place] = ast.unparse(node.args[2])
    return found == STORES


def translate(root=RUNTIME):
    classes, special = functions_of(root, CLASSES), functions_of(root, SPECIAL)
    parts = [HEADER]
    for title, value in (
        (written_together, written_together(classes)), (enters_under_the_lock, enters_under_the_lock(classes)),
        (epoch_before_the_lookup, epoch_before_the_lookup(special)), (checked_and_counted_together, checked_and_counted_together(classes)),
        (nobody_else_enters, nobody_else_enters(root)),
    ):
        parts.append(f'\n\ndef {title.__name__}() -> Bool:\n    """{title.__doc__}"""\n    return {value}\n')
    return "".join(parts)


HEADER = '''"""How a write of a class leaves its method table, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_class_table``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def keeps_an_entry(entry: Bool, function: Bool) -> Bool:
    """``_class_method_alias_follow_locked``: an entry follows a function, and goes for anything else."""
    return entry and function
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
