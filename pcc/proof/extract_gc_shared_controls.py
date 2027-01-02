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
    'freestanding_gc_cycle_incremental.py': {
        '_enter': '52cd63124da890897f4a76232272708883c8a66bef44ae7cbec2e7d5ac5be628',
        '_count_candidates': 'f4881371eed33b203d0b4b19748623b41149fef6eca5259c6a8fd6bee864a33e',
        '_finish': '35cdef0a70d9e838ef097d270f8ce777c571bb82cc49bd808a341646cf919f18',
        'pcc_gc_cycle_full_abort': 'ba929f2c0e1bc6640549bb6bc6d7e1a86f85eb8588b0f89a070d389eed046ec1',
        '_start': '5d4709590cba679718aa7fec667a3d084596e08e6c23bdd1f33ccd3410b69e1f',
        '_advance': '350d4fc3c6efddf2d9553b2a20ac883fecce40764be27bf98235ec69b025c52f',
        '_stop': 'c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991',
        '_concurrent_batch': 'b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2',
        'pcc_gc_cycle_full_worker_main': '82cc9a707accce10c91388219d4c1945acdda56043b0c4f266e8b88aa8cd38db',
        'pcc_gc_cycle_full_begin': 'c68f983d6e42620cc03922dc0a5512fcaec036050fce3e1bda0c1d96ca805be4',
        'pcc_gc_cycle_full_step': '71540ca6709ef4a36b2ef1ab56e67e3ebf639ac567e778e6958e35474171da79',
        'pcc_gc_cycle_full_set_slice_us': 'cc8bdf1e8df4052f999c53bfec8644c120f5426d9998b26b306f23f51518eef4',
        'pcc_gc_cycle_full_counter': 'a42e0ec42e4420adccdde8e8fa4c72fade106697613c9ca68542e7043b9b78d8',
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
        '_change': '4930505c812037ea3a70524a2043709c96dc047379a52e3e8ea2383942f6faad',
    },
    'freestanding_gc_pressure.py': {
        '_pressure_allowed': '6d60fa65eef2d8aff86ffa85d05e9efa62a53514a1a54d68ed078beeaccecd6d',
    },
    'freestanding_gc_public_collection.py': {
        'pcc_gc_config_ensure': '556da2051c6413792dd6f6123dece4d50bd7d3667276f59b6d936874a0c39bf3',
    },
    'freestanding_gc_tracking.py': {
        '_young_log_pace_full': '4c3c00142a1a22a69bebccecd781c9e1fc1c528e67f869c75defe437f54574b4',
        '_tracked_growth': 'b70cde78e56dffd74ab9d3ecd713ac1a4175038ee31047d1b29953b497ad2f87',
        '_young_kept_in_middle': '08396a3a980148f60e184014594c782b02003e2d69ba415f85c9644303c46328',
        'pcc_gc_tracked_materialize': 'e9db69dc2f7e353e3b450f52dd4f9d9401e1b0755d28ae4e88c5d95b37813d64',
    },
    'py_obj.py': {
        '_gc_automatic_collection_enabled': '8e5630212888ec81911845f543c4888dd81c6a71342ffc69461c6f17c7eab9ac',
        '_gc_verdict_generation': '0bdc10392ee22e8a351de7b56286818d63590afb2ca61a63e3a6949534175c3c',
        '_gc_generation_due': '84c1792803075f486bdd3e7209d99a06e7248f7da64f6a3bed4eeea4188b3fcb',
        '_gc_maybe_auto_collect': '5312f59d9303b360a384314a33f169b10a1668ee7f572d8c342e738bf1b1a031',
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
PCC_GC_THRESHOLD writes the first one the same way, before the
configuration is published (gc_setting.py).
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
