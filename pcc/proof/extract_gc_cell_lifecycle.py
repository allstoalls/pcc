"""Source-bound lifecycle word admission/retirement of exact object cells."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ALLOC=Path(extract.RUNTIME)/"freestanding_allocator.py"
PINS={
    "pcc_gc_granule_object_publish":"48d51425db39fd42b358ff070699022f2fd00a810cac5b501ca82c9e2306dbeb",
    "pcc_gc_granule_object_retire":"32335ca510e4d1eb535088d9d6bb2302aeb564e288cf007a9e05a4597a4fde68",
    "pcc_allocator_object_publish_fresh":"5ee512a0550449c1e5455fa15ce482d63e095c4fd1259e22c0045ee32bf762a3",
    "pcc_allocator_object_retire_live":"a978e11a381916d56bd9d69266933516ec2bc8e276f607ea3dc5653e388d8afe",
    "pcc_gc_granule_is_object_start":"46e46dfb9939f634b43700fc4aa81ff7011985efef88d66c474258358a4fee50",
    "_granule_object_start_uncached":"9a7a483a7ea63658fe3309835ce86f7cbdbcfd77b9183b145e849216fb6cdf3d",
    "pcc_allocator_alloc_object":"7807d2a9d15f442e4b22fed311dfebe36e3ebfe6c8947d6f1237464846e50cfd",
    "pcc_free":"d99788c30c7ccbc52dde0390926d34f248fffd3f2c060219e608df7ab2977cff",
    "pcc_allocator_put_small_object":"602190607f4dfb8f0c5925fa62fca19c6d72fb33e4e62da8fd3d15a2bac6a063",
    "pcc_allocator_free_live_alone":"d78adbf19f6eab7f6c6f855cff2d522c23920d0f64a93d328d1e6f87270a2fef",
    "_object_magazine_put":"711f30f8c7e9b15d1d4c97a2ceed2edaddb8bd35e08ae0a7bd59c98dfd51dac5",
}
WORDS={"GC_STATE_FREE":5783538902897647427,
       "GC_STATE_LIVE":5783538902897647428,
       "GC_STATE_RESERVED":5783538902897647429}

def translate(path=ALLOC):
    tree=ast.parse(Path(path).read_text())
    for name,digest in PINS.items():
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("changed cell lifecycle source: "+name)
    for name,value in WORDS.items():
        rows=[n.value for n in tree.body if isinstance(n,ast.Assign)
            and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==name]
        if len(rows)!=1 or not isinstance(rows[0],ast.Constant) or rows[0].value!=value:
            raise ValueError("changed lifecycle word "+name)
    for name,args in (
        ("pcc_allocator_object_publish_fresh",'ptr,state_offset,GC_STATE_RESERVED,GC_STATE_LIVE,"release","relaxed"'),
        ("pcc_gc_granule_object_publish",'slot,state_offset,GC_STATE_RESERVED,GC_STATE_LIVE,"release","relaxed"'),
        ("pcc_gc_granule_object_retire",'slot,state_offset,state,GC_STATE_FREE,"release","relaxed"'),
        ("pcc_allocator_object_retire_live",'ptr,state_offset,GC_STATE_LIVE,GC_STATE_FREE,"release","relaxed"')):
        calls=[n for n in ast.walk(function(tree,name)) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="atomic_cas_i64"]
        if len(calls)!=1 or normalized(calls[0])!=normalized(ast.parse("atomic_cas_i64("+args+")",mode="eval").body):
            raise ValueError("changed lifecycle CAS "+name)
    return '''"""Exact object-cell lifecycle cut extracted from source.

The finite states correspond to actual ABI lifecycle words. CAS observes
the actual previous word and atomically changes it only if equal to the
expected word. A stable exact cell and ownership of the same allocation
across transitions are explicit premises; the model does not assert
arbitrary address reuse, concurrent reclamation, or any foreign pointer
is an object cell. The query is the actual LIVE state gate after valid
layout/cache/radix selection; a negative source answer stays unknown.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data

class Cell(Data):pass
@dataclass(frozen=True)
class Free(Cell):pass
@dataclass(frozen=True)
class Reserved(Cell):pass
@dataclass(frozen=True)
class Live(Cell):pass
@dataclass(frozen=True)
class Invalid(Cell):pass

class Outcome(Data):pass

@dataclass(frozen=True)
class Result(Outcome):
    accepted: Bool
    state: Cell

def query_live(exact: Bool,state: Cell)->Bool:
    match state:
        case Live(): return exact
        case _: return False

def publish_cell(observed: Cell)->Outcome:
    match observed:
        case Reserved(): return Result(True,Live())
        case Live(): return Result(True,Live())
        case _: return Result(False,observed)

def retire_cell(initial: Cell,observed: Cell)->Outcome:
    match initial,observed:
        case Free(),_: return Result(True,Free())
        case Reserved(),Reserved(): return Result(True,Free())
        case Reserved(),Free(): return Result(True,Free())
        case Live(),Live(): return Result(True,Free())
        case Live(),Free(): return Result(True,Free())
        case Invalid(),_: return Result(False,initial)
        case _,_: return Result(False,observed)

def retire_live(observed: Cell)->Outcome:
    match observed:
        case Live(): return Result(True,Free())
        case _: return Result(False,observed)
'''

if __name__=="__main__":
    Path(__file__).with_name("gc_cell_lifecycle_source.py").write_text(translate())
