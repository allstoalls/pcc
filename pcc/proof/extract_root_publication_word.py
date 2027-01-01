"""Bind the ordinary counted-root publication to its actual source cuts."""
import ast
import hashlib
import sys
from pathlib import Path

from pcc.proof import extract, extract_refcount_word_history
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT = Path(extract.RUNTIME)
HASHES = {
    "pcc_gc_store_root": "ce5d1fca4d51121bc65c304d8c96f1a16b2d8d8739c4ae449dc26c13cbc876df",
    "_pcc_gc_store_root_counted": "8652b47af7ddc188778be4b6cbd15523a9653526525d0ac1cdb90f9548ff6fec",
    "_gc0_owner_fast_path": "a6d1a17c05edb6a3e80a0ea7c6c7bb321186d006227363b17d356e1b1d6df48f",
    "pcc_gc_store_return_root": "8ddf4b66bce68a56a91362a022d94792b44a5e16cf7548a7891190c6f1815fe4",
}


def translate(root=ROOT):
    root = Path(root)
    extract_refcount_word_history.translate(root)
    tree = ast.parse((root/"py_obj.py").read_text())
    expected={name:("pcc.unsafe",name) for name in
              ("load_ptr","store_ptr","atomic_load_i64","atomic_rmw_i64","atomic_cas_i64")}
    expected.update({name:("function",name) for name in HASHES})
    validate_bindings(tree,expected)
    for name,wanted in HASHES.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported root publication source: "+name)
    return '''"""Ordinary non-identical counted-root publication.

The source separately retains the new ordinary value, writes the private
root word, then drops the displaced value. The middle write transfers the
new temporary counted credit into the slot and the old credit out. It
does not itself alter any header. The shared return-root write has a
borrowed protection interval instead of a counted credit. Valid root
slot registration and its protection remain caller witnesses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.memory import Memory,At,Link,put

def published_root(m:Memory,b:Nat,o:Nat,new:Nat)->Memory:
    return put(m,At(b,o),0,Link(At(new,0)))
'''


if __name__=="__main__":
    sys.stdout.write(translate())
