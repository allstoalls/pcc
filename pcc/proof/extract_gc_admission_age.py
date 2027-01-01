"""Bind the age filters used by incremental full-view admission."""
from pathlib import Path
import ast,hashlib,sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
ROOT=Path(extract.RUNTIME)
PINS={
"freestanding_gc_tracking.py":{
"py_gc_track":"b1910cf03239fef210f28dafa25e00e7f394cb6e7a748d41aabdc596253ad159",
"_track_flags_if_mortal":"3e53b04bfb03b276c3632aae762476b649ded09bb56424a7fdcbdd36737d00d5",
"_tracked_count_note":"824f18c11b90fffb9998d088c7836b1f3d0ba659694268af3130ad1199ba797f",
"py_gc_untrack":"7760cdb822d89c92ad1073737410585cfaf172cf43974e522f4b3f185e580fae",
"_young_kept_in_middle":"08396a3a980148f60e184014594c782b02003e2d69ba415f85c9644303c46328",
"_release_tracked_view":"5507b596046203f058eaa4c2a4dccfcc5a9b37ef19bef4622e4013f97da76605",
"pcc_gc_tracked_materialize":"e9db69dc2f7e353e3b450f52dd4f9d9401e1b0755d28ae4e88c5d95b37813d64"},
"freestanding_gc_young_sieve.py":{
"_keep":"f620ad1a155bab010216f3478db763266b8856bc3645c46d7415d26b8b7832b5",
"pcc_gc_young_sieve":"6ac87490610414aca73bb51f50709dec4c415e589a74051e6c7634d7e8d04fc5"},
"freestanding_gc_cycle_incremental.py":{
"_build":"0c9247cbf1e2fd34a55528b36342f81f109d8c24d72b700acb5d946939219d3d",
"_add":"63072bb08c4a50e7e7746654c09d0bb4f022446e5dd7a5f7f1cbb932b8ebb764",
"_start":"5d4709590cba679718aa7fec667a3d084596e08e6c23bdd1f33ccd3410b69e1f"},
"freestanding_allocator.py":{
"pcc_allocator_object_cells_enumerate_slice":"e817bf94b6567457551fb9827dd2e71eb2f58fd5bd015431d616e4a1b918d037"},
"freestanding_gc_index_table.py":{
"pcc_gc_managed_pointer_index_enumerate_slice":"445b69bc8165fa58998cefb8c3daa93648a5107ecda0557bd3842f635ab6bfc7"},
"py_obj.py":{
"_gc_generation_due":"84c1792803075f486bdd3e7209d99a06e7248f7da64f6a3bed4eeea4188b3fcb",
"_gc_full_pending":"1be55111caaa723e124410db6086bd534e94b2dffe5f3563291e43b70f425242"},
}

def translate(root=ROOT):
    root=Path(root)
    for file,entries in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in entries})
        for n,h in entries.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=h:
                raise ValueError("unsupported full admission age source: "+n)
    return '''"""Age filters of the real flag-only incremental GC build.

A newly tracked object is young. An examined survivor loses its young
bit even while the full cycle is active (the middle flag only chooses
where to remember it). The old-tracked build filter can now admit it,
subject to its actual validated cell and index insertion. Track epochs
rather than reused numeric addresses when charging an admission.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool

def new_young()->Bool:
    return True

def after_examined_survivor(active:Bool)->Bool:
    return False

def can_admit(tracked:Bool,young:Bool,unique_insert:Bool)->Bool:
    return tracked and (not young and unique_insert)
'''
if __name__=="__main__":
    sys.stdout.write(translate())
