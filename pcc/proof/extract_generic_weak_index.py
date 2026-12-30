"""Bind the generic directory's real 16-byte key/node table.
Do not silently reuse the managed-pointer-only source binding.
"""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_managed_pointer_remove import translate as managed_source
from pcc.proof.extract_weak_directory_selection import translate as weak_source

ROOT=Path(extract.RUNTIME)
PINS = {'freestanding_gc_index_table.py': {'pcc_gc_index_py_hash_ptr': 'cb9de918b0b3e265742832a1135a557d0ff732b4f16e2cd4c6c0c58a919a2838',
                                    'pcc_gc_index_py_find_slot': '7c66abeaaff3efaf4004aba5d77db7fa2e8b47b3c6f12ed4b2f11454b713d7ef',
                                    'pcc_gc_index_py_find': '0a1f33b431ce82219c58b97d5220a1870ae0f6e0f992e0d826e5f458cc6015af',
                                    'pcc_gc_index_py_remove': '75120c08eb8543bc8a68b8f0e652dc5a79e2c5b9198fbecde1bb1dd69c590e79',
                                    'pcc_gc_index_py_insert': 'f3b44e7c4f8e42a52c9f3da7b5648a740a63b122968800e59f6546285f82d0c6',
                                    'pcc_gc_index_py_rehash_slots': '36762141f120abf249a2624949318dd0afbc8adb0973ee3ec0ada648b5268438',
                                    'pcc_gc_index_py_rehash_capacity': '4f4ae2089dd3834948352f146dbac89881dab24a171c6d2439d176bb99064e05',
                                    'pcc_gc_index_py_next_pow2': '7d5254b1199d830d5580a42c81a373a6ebe46d47b3e49bbdc5b182c4e60222a8',
                                    '_index_table_publish': 'b994082b218710ed4c9c8c1b2ab4a0e654204d74da20135136c35760d8bc3acf',
                                    '_index_table_release': '102ff5d75f1c23407ebc18c3182e02740fe6eb19f957ad0aab5c2ac9d0fe7643',
                                    '_index_published_cell': '4e40768f959d71f033d714c0bb5122a4e7392e4de0acec35b43665f372c945bf',
                                    'pcc_gc_index_py_clear': '6545c43ff3bf69900a0e9e0e29d1f928574a651bc9232c2751afc3e58646b3da'},
 'py_weakref.py': {'_target_directory_set_head_locked': '2a8a3d3a3771171b9df6191c7f97c9dcd1866c3479d8bd51cd4b39868082d3b5',
                   '_target_directory_link_locked': '4569ee6c8a55135433815da52ef3cf503d197db4fbad04d28050ade20211e22d',
                   '_target_directory_disable_locked': '3cb52ac14532cb7367dded61ce5921eee5179d5750f6f63b1afe18811d69d2ee',
                   '_target_directory_step_back_locked': '9c64551fcc3badf7c26beed49747b95c2eef2ab9871b48c71b8afcdba94e92bd',
                   '_target_directory_unlink_locked': '1db1f72e523d2caea1bdd3d9e654dc0070c199ac065bb15e177eaa953d733b65',
                   '_target_directory_drop_locked': '76e864628f5b662dd25075349590455e37256c078ef2511c2d62b8c99863d62f',
                   '_link_main': '0d1b5c674334d948214131a3b9cb0753ed69c46fc7c325531e0864c740741938',
                   '_unlink': '8d0b2c32dcc544fdcad3ffdfa88de179f31265b09e9ca0f4bdd292417e112413',
                   '_defer_weakref': 'fe3919286b8591643ee41f1103df08fb72b3c7342be6b17f3db5352fe080a681',
                   '_restore_late_refs': '1b018b6ce029f96e2a14e4231f7fa9b93deae303fab6405b63241464628e0ff4'}}

def translate(root=ROOT):
    weak_source(root)
    managed_source(Path(root)/"freestanding_gc_index_table.py")
    for file,hashes in PINS.items():
        tree=ast.parse((Path(root)/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in hashes})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported generic weak table source: "+name)
    return r'''
"""Generic weak target/reverse table backshift association.

The generic table has two words per slot. Under its graph lease the key
scan has the same cyclic hole decisions as the separately checked
managed-pointer scan. Each physical move copies BOTH words before moving
the logical hole; termination clears BOTH and decrements count/used.
The saved removed node is the old value of the first hole. The key-only
scan is reused as mathematics, not as a source binding for this table.
Exact valid nonfull geometry and initial key-to-value association are
premises. The logical finite list of copies is derived by the key scan.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Bool
from pcc.proof.managed_pointer_remove_source import final_words,scan,scan_moves
from pcc.proof.allocator_probe_roster_source import physical_index,power_two
from pcc.proof.prelude import monus
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_hash_probe_source import Probe,Hit

def generic_values(bits:Nat,origin:Nat,keys:Fn[Nat,Nat],values:Fn[Nat,Nat],home:Fn[Nat,Nat],q:Nat)->Nat:
    return final_words(values,physical_index(bits,origin,0),
        scan_moves(scan(bits,origin,1,monus(power_two(bits),1),keys,home,0)),q)

def companion_rehash(rows:list[Nat],keys:Fn[Nat,Nat],values:Fn[Nat,Nat],destination:Fn[Nat,Nat],
        out:Fn[Nat,Nat],q:Nat)->Nat:
    match rows:
        case []: return out(q)
        case [i,*rest]:
            if keys(i)==0:
                return companion_rehash(rest,keys,values,destination,out,q)
            return companion_rehash(rest,keys,values,destination,
                lambda j:word(out,destination(i),values(i),j),q)

def removed_value(values:Fn[Nat,Nat],origin:Nat)->Nat:
    return values(origin)

def counts_after_remove(count:Nat)->Nat:
    return monus(count,1)

def head_needs_insert(probe:Probe)->Bool:
    match probe:
        case Hit(_): return False
        case _: return True

def head_update(probe:Probe,values:Fn[Nat,Nat],entry:Nat,q:Nat)->Nat:
    match probe:
        case Hit(slot): return word(values,slot,entry,q)
        case _: return values(q)

def reverse_allocated(malloc_ok:Bool,reverse_ok:Bool)->Nat:
    # Only a successful reverse insert publishes the allocation owner.
    return 1 if malloc_ok and reverse_ok else 0

def direct_free(malloc_ok:Bool,reverse_ok:Bool)->Nat:
    return 1 if malloc_ok and not reverse_ok else 0

def disabled_free(malloc_ok:Bool,reverse_ok:Bool,target_ok:Bool)->Nat:
    return reverse_allocated(malloc_ok,reverse_ok) if not target_ok else 0

def retained_entry(malloc_ok:Bool,reverse_ok:Bool,target_ok:Bool)->Nat:
    return reverse_allocated(malloc_ok,reverse_ok) if target_ok else 0
'''

if __name__=='__main__':
    sys.stdout.write(translate())
