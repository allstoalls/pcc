"""Read how the runtime reads a number from its environment, and what it does with the one for the collector.

``python -m pcc.proof.extract_gc_setting`` reads ``_setting`` and the call for
``PCC_GC_THRESHOLD`` in ``pcc/runtime/py/freestanding_gc_public_collection.py``
and prints ``pcc/proof/gc_setting_source.py``. A test repeats this.

This translator is trusted. The function must have the statements below. A
text is the list of its bytes before the zero, and no text at all is the empty
list: both give ``unset``. The store of the threshold is ``threshold_set``, the
model of ``gc.set_threshold`` from ``extract_gc_shared_controls.py``, which also
knows that no other place writes the word. Integers do not wrap here:
``setting_fits`` bounds every one of them.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import Unsupported

SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py", "freestanding_gc_public_collection.py")
SETTING = '''
if ptr_is_null(raw) != 0:
    return unset
if load_i8(raw, 0) == 0:
    return unset
value: i64 = 0
i: i64 = 0
while True:
    ch: i64 = load_i8(raw, i) & 255
    if ch == 0:
        return value
    if ch < 48 or ch > 57:
        return unset
    value = value * 10 + (ch - 48)
    if value > most:
        value = most
    i = i + 1
'''
USE = '''
threshold: i64 = _setting(pcc_platform_getenv(cstr("PCC_GC_THRESHOLD")), -1, 2147483647)
if threshold >= 0:
    atomic_store_i32(global_addr("py_gc_threshold0"), 0, threshold, "release")
'''
PUBLISHED = "atomic_store_i32(global_addr('pcc_gc_config_initialized'), 0, 1, 'release')"


def translate(source=SOURCE):
    with open(source, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), os.path.basename(source))
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    if [ast.unparse(node) for node in functions["_setting"].body[1:]] != [ast.unparse(node) for node in ast.parse(SETTING).body]:
        raise Unsupported("_setting")
    config = [ast.unparse(node) for node in functions["pcc_gc_config_ensure"].body]
    read, store = [ast.unparse(node) for node in ast.parse(USE).body]
    if config.count(read) != 1 or config.count(PUBLISHED) != 1 or config[config.index(read) + 1] != store \
            or config.index(PUBLISHED) < config.index(read):
        raise Unsupported("PCC_GC_THRESHOLD")
    return TEXT


TEXT = '''"""A number from the environment, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_gc_setting``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.gc_shared_controls_source import threshold_set
from pcc.proof.prelude import monus
from pcc.proof.runtime import Int, Nat, negsuc, nonneg


def cut(value: Nat, most: Nat) -> Nat:
    return most if most < value else value


def spelled(text: list[Nat], value: Nat, unset: Int, most: Nat) -> Int:
    """The loop, from a place in the text on."""
    match text:
        case []:
            return nonneg(value)
        case [ch, *rest]:
            if ch < 48 or 57 < ch:
                return unset
            return spelled(rest, cut(value * 10 + monus(ch, 48), most), unset, most)


def setting(text: list[Nat], unset: Int, most: Nat) -> Int:
    match text:
        case []:
            return unset
        case [_, *_]:
            return spelled(text, 0, unset, most)


def threshold_at_start(old: Nat, text: list[Nat]) -> Nat:
    """The collector's threshold after the configuration has read PCC_GC_THRESHOLD."""
    return threshold_set(old, setting(text, negsuc(0), 2147483647))
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
