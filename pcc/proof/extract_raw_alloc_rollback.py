"""Bind the ordinary allocation's private raw rollback to its actual source."""
import ast
import hashlib
from pathlib import Path

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function
from pcc.proof import extract_managed_pointer_insert

ROOT = Path(extract.RUNTIME)
PINS = {
    ('py_obj.py', 'pcc_gc_alloc'): '18570384dfcca6009e96de458570868056767005e32edb255e7a752d2db707e2',
    ('freestanding_allocator.py', 'pcc_allocator_alloc_object'): '7807d2a9d15f442e4b22fed311dfebe36e3ebfe6c8947d6f1237464846e50cfd',
    ('freestanding_allocator.py', 'pcc_allocator_object_publish_fresh'): '5ee512a0550449c1e5455fa15ce482d63e095c4fd1259e22c0045ee32bf762a3',
    ('freestanding_allocator.py', 'pcc_gc_granule_object_publish'): '48d51425db39fd42b358ff070699022f2fd00a810cac5b501ca82c9e2306dbeb',
    ('freestanding_allocator.py', 'pcc_free'): 'd99788c30c7ccbc52dde0390926d34f248fffd3f2c060219e608df7ab2977cff',
    ('py_gc_backend.py', 'pcc_gc_pointer_register'): 'df2e4d6c15f87229bec80c4680dcabfac35e8fc630a2f83db6d100554b90ecc7',
    ('freestanding_gc_index_table.py', 'pcc_gc_managed_pointer_index_insert'): '458102f6fb83e6c496343abeca46de87b4affaaa40ff92e180ee014cebcb772d',
    ('freestanding_gc_index_table.py', '_managed_pointer_rehash'): '4bc4b35d77ef81697e7aed57a04918af0f418b63cd0f43a60492a749b23df142',
}


def translate(root=ROOT):
    root = Path(root)
    for (file, name), digest in PINS.items():
        tree = ast.parse((root / file).read_text())
        validate_bindings(tree, {name: ("function", name)})
        if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
            raise ValueError("unsupported raw allocation rollback source: " + name)
    tree = ast.parse((root / "py_obj.py").read_text())
    validate_bindings(tree, {"free": ("pcc.unsafe", "free"),
                             "pcc_allocator_object_publish_fresh": ("other", "pcc_allocator_object_publish_fresh"),
                             "pcc_gc_pointer_register": ("other", "pcc_gc_pointer_register")})
    body = function(tree, "pcc_gc_alloc").body
    expected = ast.parse("""published: int = pcc_allocator_object_publish_fresh(obj)
if published < 0:
    return null()
if published == 0:
    if pcc_gc_pointer_register(obj) < 0:
        free(obj)
        return null()
if load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) != 0:
    pcc_debug_note_alloc_size(obj, size)
""").body
    if sum([normalized(n) for n in body[i:i+len(expected)]] ==
           [normalized(n) for n in expected] for i in range(len(body))) != 1:
        raise ValueError("raw failure must release exactly once before returning; diagnostics follow publication")
    if extract_managed_pointer_insert.translate(root / "freestanding_gc_index_table.py") != (
            Path(__file__).with_name("managed_pointer_insert_source.py").read_text()):
        raise ValueError("changed exact managed insertion proof")
    return '''"""Private raw object allocation rollback, generated from checked source.

The cut begins after actual fresh allocation and header initialization.
The non-cell origin and valid unique private allocation are premises.
A zero cell-publication result admits raw registration; a negative
registration result has no published key (managed insertion projection).
The modeled free ends that private block. Mapping/allocator accounting
realization is checked separately; no claim about restoring unrelated
allocator caches or diagnostic rows. Other publication paths are outside
this cut, and Fault here means unmodeled, not runtime abort.
"""
from __future__ import annotations
from pcc.proof.memory import Memory, Ptr, Out, Done, Fault, Null, bind, free
from pcc.proof.runtime import Int, nonneg

def raw_rollback(m: Memory, obj: Ptr, publication: Int, registration: Int) -> Out[Ptr]:
    return (Done(m, Null()) if publication < nonneg(0) else
        (bind(free(m, obj), lambda m: lambda _: Done(m, Null()))
         if publication == nonneg(0) and registration < nonneg(0)
         else Fault()))
'''


if __name__ == "__main__":
    Path(__file__).with_name("raw_alloc_rollback_source.py").write_text(translate())
