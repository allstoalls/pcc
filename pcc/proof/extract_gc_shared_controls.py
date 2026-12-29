"""Census actual phase publication, mutable GC controls, and atomic counters."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
GLOBALS={
    "pcc_gc_full_phase":("define_global_i32",0),
    "pcc_gc_full_slice_us":("define_global_i64",200),
    "pcc_gc_full_cycles":("define_global_i64",0),
    "pcc_gc_full_slices":("define_global_i64",0),
    "pcc_gc_full_candidates_found":("define_global_i64",0),
    "pcc_gc_full_worker_batches":("define_global_i64",0),
    "py_gc_enabled":("define_global_i32",1),
    "py_gc_threshold0":("define_global_i32",2000),
    "py_gc_threshold1":("define_global_i32",10),
    "py_gc_threshold2":("define_global_i32",10),
}
FILES={
    'freestanding_gc_backend0_incremental.py': {
        '_enter': '38c1a8b2721ac9330c9be1a8277f349f2415cd248198d85ed1014ed368daea58',
        '_count_candidates': '61127015c754cf1581a0ae227937db2781470886f3e090a78a206919b8a2c795',
        '_finish': '5bb97a840d88c1ec6ccfe19aa320dd6269cea088321e51d241a576c54b5da63a',
        'pcc_gc_backend0_full_abort': 'f6fafbf1e294b6e70e73c4e25be10c5f312552198e75157e95d6be2fe5132145',
        '_start': '7415803c251fc35833b0c2373493a36d9567c6e67fcb0c1cc8d7360657e4c4b4',
        '_advance': '32fec243db7498d6f38438d435ab5c462c50c386ad7e53c34b3f209a245cbbc0',
        '_stop': '2135d1c306989bbb7d8465cf4ce121bd3aa93679045f3c02f9e1a9680bd06018',
        '_concurrent_batch': '4616d414073d6e7104d5951b6d8b7da494aa384f5b5172a90bdb0e3f5d7b92b6',
        'pcc_gc_backend0_full_worker_main': '1a0db43908f6e8ccaa4bcfb3e30fa15ff376af657d28ebef98d239b7b497f3dc',
        'pcc_gc_backend0_full_begin': '78e49ab9350f83fb4bbc6d3b6a40e31ab88d23334f0a88a5cb77e059381d1159',
        'pcc_gc_backend0_full_step': '59ea013b8f89124773e890fba52f7cbb6a9a49bfd948d9e32df8af6ae2ea40f3',
        'pcc_gc_backend0_full_set_slice_us': '6aecc9ea300137e0012b906fad1df106d1090c02b60c94799ef42b4691a3d084',
        'pcc_gc_backend0_full_counter': '843f80fcd5029ba7cfcf93bedd72a39ed5711c2c7566718035de9c3ae81635e5',
    },
    'freestanding_gc_control.py': {
        'py_gc_init': '80af6f08c43973c425e8fa3ee22de6a1913382a927f22a950502bf9b105eaa20',
        'py_gc_enable': 'c6876935dd60cc78c371ed134fc74eb8e3e58b0d6d7ad88664fccbbe1c179747',
        'py_gc_disable': '9074d69a41a544ea4a232a0bc061cf70741a3fbc051cfa0d8d5d3898790fdd0d',
        'py_gc_is_enabled': '3e736d5fdf6f6b2a27d8ae78efdfcf6d11c7c9ece84cc3bb03f948e2ffddd695',
        'py_gc_get_threshold': 'b5f65d9e688afbbc190fb4b80c51465d61ae95c2a9502f9d05f83d0c42b23c23',
        'py_gc_set_threshold': '053a043dc9570f844ff3abdf0030ba60e53f0b71d3ce3ed9f4e3cd9bcfc3eca8',
    },
    'freestanding_gc_permanent.py': {
        '_change': '3abe6d7ccb4ac7eb1c3ce83cf84d1974ecf8a30af6beab354d775e7f9e1a3413',
    },
    'freestanding_gc_pressure.py': {
        '_pressure_allowed': 'ad09b474cfda2e5f6ead5afbfb77c57621317b35f1c441b2a437272f7e439d12',
    },
    'freestanding_gc_tracking.py': {
        '_young_log_pace_full': 'ca5a709fd72b69d26be2693bb8a5204e7b1afbf29759095be815e39c5fc042ed',
        '_tracked_growth': '6715e8e604922f5ab1457883e7ed7b8970c52e2f3054127a4452f4ea62fbe773',
        '_young_kept_in_middle': '9bbe90b63e3e6d6a9b56fd274aee247ea1f0462eee24532d75cbeb778dd4c379',
        'pcc_gc_tracked_materialize': '60419f9fa4bf210f4087de6b03eff4a2d5fbea14b250009565b37d0397ba3457',
    },
    'py_obj.py': {
        '_gc_automatic_collection_enabled': '8e5630212888ec81911845f543c4888dd81c6a71342ffc69461c6f17c7eab9ac',
        '_gc_verdict_generation': '0bdc10392ee22e8a351de7b56286818d63590afb2ca61a63e3a6949534175c3c',
        '_gc_generation_due': '84c1792803075f486bdd3e7209d99a06e7248f7da64f6a3bed4eeea4188b3fcb',
        '_gc_maybe_auto_collect': '682632cc1e6e6b57aab5dc26bf9f91f468b95292a679a923b83ddd95d7eac1d1',
    },
}


def translate(root=ROOT):
    root=Path(root)
    for file,hashes in FILES.items():
        t=ast.parse((root/file).read_text())
        validate_bindings(t,{name:("function",name) for name in hashes})
        for name,wanted in hashes.items():
            if hashlib.sha256(normalized(function(t,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported shared GC state source: "+name)
    actual={}
    allowed_atomic={"atomic_load_i32","atomic_store_i32","atomic_load_i64","atomic_rmw_i64"}
    for path in root.glob("*.py"):
        for fn in ast.parse(path.read_text()).body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            words={n.value for n in ast.walk(fn) if isinstance(n,ast.Constant) and n.value in GLOBALS}
            if words:
                actual.setdefault(path.name,set()).add(fn.name)
                # The budget setter takes the single approved slot alias.
                for n in ast.walk(fn):
                    if (isinstance(n,ast.Name) and n.id in allowed_atomic
                            and not isinstance(n.ctx,ast.Load)):
                        raise ValueError("rebound atomic control operation")
                    if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in {
                            "load_i32","load_i64","store_i32","store_i64"} and any(
                            isinstance(k,ast.Constant) and k.value in GLOBALS for k in ast.walk(n)):
                        raise ValueError("non-atomic shared GC control")
    if actual!={file:set(hashes) for file,hashes in FILES.items()}:
        raise ValueError("unaccounted GC control observer or writer")
    state=ast.parse((root/"freestanding_gc_state.py").read_text())
    for name,(decl,value) in GLOBALS.items():
        expected=normalized(ast.parse(f"{decl}({name!r}, {value})").body[0])
        if sum(normalized(s)==expected for s in state.body)!=1:
            raise ValueError("changed state declaration "+name)
    return '''"""Actual full-phase and control word publication.

The initialized full state is published in the stopped entry before the
release store of BUILD; phase transition updates are release stores.
The phase-zero release is after cleanup. A reader outside exclusive
graph/table/world admission may see an earlier phase; its first read
is only a hint. Mutator _stop and concurrent _concurrent_batch acquire
their own protection and recheck phase and exact-collector exclusion
before _advance dereferences state. A new cycle is not admitted while
the preceding collector worker still lives. The proof state describes
only the completed exclusive transitions, not transient cleanup writes.

The shared pause budget is sampled with acquire load once per slice;
an accepted nonnegative setter atomically exchanges it, returning the
prior word at the exchange. A negative setter reads without writing.
GC enable and threshold words are individually acquire/read and
release/write, not an atomic three-threshold tuple transaction.
Counters increment atomically and relaxed loads are individual
observations, not a coherent sampling of multiple counters. No claim
of wall-clock progress or a hard pause deadline is made by this cut.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Int,Nat,nonneg,negsuc


class Cycle(Data):
    pass


@dataclass(frozen=True)
class C(Cycle):
    phase: Nat
    live: Bool
    worker: Bool


def can_begin(c: Cycle) -> Bool:
    return c.phase==0 and not c.worker


def begin(c: Cycle) -> Cycle:
    return C(1,True,False) if can_begin(c) else c


def enter_phase(c: Cycle,next: Nat) -> Cycle:
    return C(next,True,c.worker)


def finish(c: Cycle) -> Cycle:
    return C(0,False,c.worker)


def reader_may_advance(observed: Nat,current: Cycle,lease: Bool,
        collecting: Bool,materialized: Bool) -> Bool:
    # observed is a hint; the actual exclusive admission uses current.
    return lease and current.phase!=0 and not collecting and not materialized


class Exchange(Data):
    pass


@dataclass(frozen=True)
class Exchanged(Exchange):
    previous: Nat
    current: Nat


def budget_set(old: Nat,requested: Int) -> Exchange:
    match requested:
        case nonneg(n):
            return Exchanged(old,n)
        case negsuc(_):
            return Exchanged(old,old)


def threshold_set(old: Nat,requested: Int) -> Nat:
    match requested:
        case nonneg(n):
            return n
        case negsuc(_):
            return old
'''


if __name__=="__main__":
    sys.stdout.write(translate())
