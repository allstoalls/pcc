"""Bind once-only tracking representation and young-bit publication."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
WORDS={"pcc_gc_tracking_flag_mode","pcc_gc_tracking_young_bit"}
PINS={'freestanding_gc_cycle_collector.py': {'_collect': '8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8'},
 'freestanding_gc_cycle_incremental.py': {'_build': '0c9247cbf1e2fd34a55528b36342f81f109d8c24d72b700acb5d946939219d3d',
                                             '_demote': '10ec559c5b6d411df06f241d0a2144f8ec537dab2e0fc5ddfcbb228996c5d794',
                                             '_start': '5d4709590cba679718aa7fec667a3d084596e08e6c23bdd1f33ccd3410b69e1f'},
 'freestanding_gc_permanent.py': {'_change': '4930505c812037ea3a70524a2043709c96dc047379a52e3e8ea2383942f6faad',
                                  'py_gc_get_freeze_count': '6393ad968e9e3ca43358fc1544ded00f277b531c4e82d5b5f9e301f1ac548c47'},
 'freestanding_gc_tracking.py': {'_flag_only_tracking': '6d108f801532840bc793c9228aee02b185e4496a45741795c386cfaa71c1bad5',
                                 'py_gc_track': 'b1910cf03239fef210f28dafa25e00e7f394cb6e7a748d41aabdc596253ad159',
                                 '_young_log_sweep': 'ec45c67cd32f49288324fd6e6c34f9f2cf21b6e3eb5ff93c70435f56bd53e4f6',
                                 '_tracked_growth': 'b70cde78e56dffd74ab9d3ecd713ac1a4175038ee31047d1b29953b497ad2f87',
                                 'py_gc_untrack': '7760cdb822d89c92ad1073737410585cfaf172cf43974e522f4b3f185e580fae',
                                 'pcc_gc_tracked_materialize': 'e9db69dc2f7e353e3b450f52dd4f9d9401e1b0755d28ae4e88c5d95b37813d64',
                                 'pcc_gc_tracked_dematerialize': '89ebb9f2abeec605b1f402c9b787e1c39f7110eab41a4bba617fee4b9fbf7d0d',
                                 '_release_tracked_view': '5507b596046203f058eaa4c2a4dccfcc5a9b37ef19bef4622e4013f97da76605',
                                 'pcc_gc_tracking_enter_flag_mode': 'a8ba2868fe71d37cc938aaf268c2677f06a5042c855e48c806fb26d5a300b5fa'},
 'freestanding_gc_young_sieve.py': {'pcc_gc_young_sieve': '6ac87490610414aca73bb51f50709dec4c415e589a74051e6c7634d7e8d04fc5'},
 'py_gc_backend.py': {'pcc_gc_fix_backend': '23ffec8446df8ad7f37174fc9b530348b9a217bed7e48c35a52c64ea8192a5c8'},
 'py_obj.py': {'_gc_maybe_auto_collect': '5312f59d9303b360a384314a33f169b10a1668ee7f572d8c342e738bf1b1a031'},
 'py_obj_gc.py': {'_tracked_snapshot_enter': '6d0d739211f22f15806dbac397b9639622533bb9bc9e871da2436de33187d83f'}}
CENSUS={'freestanding_gc_cycle_collector.py': ['_collect'],
 'freestanding_gc_cycle_incremental.py': ['_build', '_demote', '_start'],
 'freestanding_gc_permanent.py': ['_change', 'py_gc_get_freeze_count'],
 'freestanding_gc_tracking.py': ['_flag_only_tracking',
                                 '_track_shared',
                                 '_young_log_sweep',
                                 '_tracked_growth',
                                 '_untrack_shared',
                                 'pcc_gc_tracked_materialize',
                                 '_release_tracked_view',
                                 'pcc_gc_tracking_enter_flag_mode'],
 'freestanding_gc_young_sieve.py': ['pcc_gc_young_sieve'],
 'py_obj.py': ['_gc_maybe_auto_collect'],
 'py_obj_gc.py': ['_tracked_snapshot_enter']}

def translate(root=ROOT):
    root=Path(root)
    for file,hashes in PINS.items():
        tree=ast.parse((root/file).read_text())
        primitives={"atomic_load_i32","atomic_store_i32","global_addr"}
        used={n.id for name in hashes for n in ast.walk(function(tree,name))
              if isinstance(n,ast.Name) and n.id in primitives}
        validate_bindings(tree,{**{name:("function",name) for name in hashes},
                                **{name:("pcc.unsafe",name) for name in used}})
        for name,digest in hashes.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported tracking init synchronization: "+name)
    actual={}
    writer=[]
    for path in root.glob("*.py"):
        for fn in ast.parse(path.read_text()).body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            literals={n.value for n in ast.walk(fn) if isinstance(n,ast.Constant) and n.value in WORDS}
            if literals:
                actual.setdefault(path.name,set()).add(fn.name)
                count=0
                for call in ast.walk(fn):
                    if not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name) or not call.args:
                        continue
                    addr=call.args[0]
                    if not isinstance(addr,ast.Call) or not isinstance(addr.func,ast.Name) or addr.func.id!="global_addr":
                        continue
                    if not addr.args or not isinstance(addr.args[0],ast.Constant) or addr.args[0].value not in WORDS:
                        continue
                    count+=1
                    if call.func.id=="atomic_store_i32":
                        if ast.literal_eval(call.args[-1])!="release":
                            raise ValueError("unordered mode write")
                        writer.append((path.name,fn.name,addr.args[0].value))
                    elif call.func.id!="atomic_load_i32" or ast.literal_eval(call.args[-1])!="acquire":
                        raise ValueError("non-acquire mode observer")
                if count!=sum(isinstance(n,ast.Constant) and n.value in WORDS for n in ast.walk(fn)):
                    raise ValueError("unaccounted mode alias")
    if actual!={name:set(fns) for name,fns in CENSUS.items()}:
        raise ValueError("unaccounted tracking mode reference")
    if sorted(writer)!=sorted(("freestanding_gc_tracking.py","pcc_gc_tracking_enter_flag_mode",n) for n in WORDS):
        raise ValueError("multiple tracking mode publishers")
    backend=ast.parse((root/"py_gc_backend.py").read_text())
    binding=normalized(ast.parse('pcc_gc_tracking_enter_flag_mode = extern("pcc_gc_tracking_enter_flag_mode", (), c_void)').body[0])
    if sum(normalized(s)==binding for s in backend.body)!=1:
        raise ValueError("changed tracking mode transition ABI")
    state=ast.parse((root/"freestanding_gc_state.py").read_text())
    for name in WORDS:
        expected=normalized(ast.parse(f"define_global_i32({name!r},0)").body[0])
        if sum(normalized(s)==expected for s in state.body)!=1:
            raise ValueError("changed tracking mode initialization")
    return '''"""Actual once-only mode transition at its locked admission point.

pcc_gc_fix_backend holds the graph lease and rechecks frozen before
calling enter_flag_mode. The mode helper independently rechecks after
taking every tracked shard, so a contender that initially observed zero
cannot retire/reset a later already published young representation.
Completed transition: materialized old nodes are released; then the
young bit is set; the release mode publication is last. Readers acquire
both words. This is an initialization cut, not an invariant that prevents
later legitimate materialization, nor a hardware memory-model proof.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat

class Mode(Data):
    pass

@dataclass(frozen=True)
class M(Mode):
    published: Bool
    young: Nat
    materialized: Bool
    retirements: Nat

def admit(observed: Bool,locked: Mode) -> Mode:
    if observed or locked.published:
        return locked
    return M(True,131072,False,locked.retirements+1)

def flag_only(mode: Mode) -> Bool:
    return mode.published and not mode.materialized
'''

if __name__=="__main__":
    sys.stdout.write(translate())
