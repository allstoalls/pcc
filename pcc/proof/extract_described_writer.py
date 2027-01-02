"""Bind the actual described writer and concurrent scan admission paths."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_gc_scan_boundary import translate as scan

ROOT=Path(extract.RUNTIME)
PINS={'py_obj.py': {'_fields_lock_themselves': '94ebe0060e0fcf3b3fad1938ea3420b165fc1d7ddaefb15de57935bb010da020',
               '_gc0_owner_fast_path': 'a6d1a17c05edb6a3e80a0ea7c6c7bb321186d006227363b17d356e1b1d6df48f',
               'pcc_gc_counts_alone': '687c1a2456ebe8dbd93ab4f07a46b6d9cb975cd432d846a22db4d7d34f5b85f2',
               'pcc_gc_store_alone': 'b08baad3450215b0e6b995cc94368b7687e0996cf7b2b3a7e57749165203e985',
               'pcc_gc_store_field_ptr': '96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978',
               'pcc_gc_store_field_ptr_if_empty': 'b7cfb1b107207814ff71b9164305d5418535feb433c9bead6c803d79a027b676',
               'pcc_gc_store_ptr_plan_commit_locked': 'ad7964b88c187720bc4febfde20b2aefb2f8abf2be3a9a21a35f2384857dd086',
               'pcc_gc_store_ptr_plan_finish': 'ebb86c721bac22ff1931966db6a7117deebed6de76a8be05501e30e881ce6426'},
 'py_gc_backend.py': {'pcc_gc_fix_backend': '23ffec8446df8ad7f37174fc9b530348b9a217bed7e48c35a52c64ea8192a5c8'},
 'freestanding_gc_cycle_incremental.py': {'_scan': 'f38e0d9422473dab7977aadec49e255e2a1537d730cb70501d1e26386b9393a4',
                                          '_worker_start': '4471ecac0196676b235f295b76ce1546685a3ad97b0d1454b17909673c1ff6f0',
                                          '_concurrent_batch': 'b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2'},
 'freestanding_runtime_debug.py': {'publish_counts_alone': 'f274a91152ef1af38bb560ec4ecf2c92d09da9e39bca25a36cc8affb86bc1225'},
 'freestanding_process_threads.py': {'pcc_process_foreign': '1b44b06f7e836ddc87e3f3f7687eac9414403c878f8e8c379b9a3a6dc157eabb'},
 'freestanding_linux_threads.py': {'pthread_create': '80e44cf31c3f6cba28b8775e80c07279d09649031f30e686f0adbba77fbfd065',
                                   'pcc_os_thread_create': '5d79e3c772e03c699941b344ec52aa06a9c5b860c02440ee8fd903c22a762c4e'},
 'freestanding_thread_kernel_pthread.py': {'pcc_thread_start': '2e0d8a3bd2c53e8c25eeb4eee3ca0b0ad0016dc436448ac9325e334d034def80',
                                           'pcc_container_lock': 'fe1228c968f9aafb734b925dae150af92561be81b263f97e71b7037f2e7d80f3',
                                           'pcc_container_unlock': 'f8409ebb2cd0445c3da1689544d9716a4b7681e780a6afcfc09aeeabb3e92c86'}}

def translate(root=ROOT):
    root=Path(root)
    for f,pins in PINS.items():
        tree=ast.parse((root/f).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported described writer: "+n)
    scan(root)
    return '"""Projection of the two public retaining field transactions for v1 layouts.\n\nMode is the frozen container-mode word. The lone-success branch requires\nthe separately proved counts-alone word. The active worker admits only\natomic counts and container mode. The mode false path has the graph lease\nand cannot admit this concurrent worker; counted v2 objects permanently\nbar the worker before publication.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Bool,Nat\n\ndef store_route(container:Bool,alone:Bool,lone_success:Bool)->Nat:\n    if alone and lone_success:\n        return 0\n    return 3 if container else 2\n\ndef conditional_route(container:Bool)->Nat:\n    return 3 if container else 2\n\ndef worker_gate(atomic:Bool,container:Bool,threads:Bool)->Bool:\n    return atomic and container and threads\n'

if __name__=="__main__":
    sys.stdout.write(translate())
