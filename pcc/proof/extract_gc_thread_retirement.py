"""Actual Thread membership and counted post-resume release projection."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract_gc_private_scan, extract_cext_terminal, extract_gc_exception_tracking
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT=extract_gc_private_scan.ROOT
PINS={'freestanding_thread_kernel_pthread.py': {'_thread_trampoline': 'f3473d02b6fdd51e5525eac17d00670929acec358103532c097e47c0be31091d',
                                           'pcc_cond_free': 'a41d5e856b7741f400c15b3edac0f5996b5a9835265d1375d1f8845a87ffd5ba',
                                           'pcc_mutex_free': 'f0de27bea2f87ea988b3c3a8aee0c22b9dff3da42aac914f1b067921092651bf',
                                           'pcc_thread_detach': 'da3d1da7c61760635fe0b4f6272db2931fa516135f2ecca1db9853083f9eaae3'},
 'py_threading.py': {'_thread_invoke': 'dbd4a70cd8b4d366582e72bf23e0ad83d03f7d9c781d046aab4aa9fbb5bc5436',
                     '_thread_mark_finished': '91856650b6b2a0c2ce9d5f55010f87b9f72c79679b1be64aad1e27ea17454b76',
                     'pcc_thread_gc_release_hold': 'f8a66025c8a1465986a7a37cbee4af0a23fbca1b8fb03a0bf2bf133bcc73ab2d',
                     'py_dealloc_thread_thread': '749d432e95b6039eb4da7aaff7a58831f5363ceb4d08723551dcb17553624bdf',
                     'py_threading_thread_main': '01158c66dfe772a181eba7146205fca65bc29a47110d07a94d9f0b8ee9202035',
                     'py_threading_thread_new': '02c103121d40bff44b5a7a722ac495f23775c0f77e32790cdac289760ed592fe',
                     'py_threading_thread_start': 'eac7989c085d21e258b640441af58f2150c071dffbea1251923bb3968402b98d'}}


def translate(root=ROOT):
    root=Path(root)
    # The exception projection also binds the same actual generic flag-mode tracking child.
    extract_gc_exception_tracking.translate(root)
    extract_cext_terminal.translate(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported Thread source: "+n)
    collector=ast.parse((root/"freestanding_gc_backend0_collector.py").read_text())
    expected=ast.parse('pcc_thread_gc_release_hold = extern("pcc_thread_gc_release_hold", (c_ptr,), c_int64)').body[0]
    if sum(normalized(n)==normalized(expected) for n in collector.body)!=1:
        raise ValueError("changed Thread counted release ABI")
    tree=ast.parse((root/"py_threading.py").read_text())
    watch="pcc_thread_gc_release_watch_py"
    if sum(ast.unparse(n)==f"define_thread_local_ptr_null('{watch}')" for n in tree.body)!=1:
        raise ValueError("changed Thread release watch storage")
    users=set()
    for file in root.glob("*.py"):
        for fn in ast.parse(file.read_text()).body:
            if isinstance(fn,ast.FunctionDef) and any(isinstance(n,ast.Constant) and n.value==watch for n in ast.walk(fn)):
                users.add((file.name,fn.name))
    if users!={("py_threading.py","pcc_thread_gc_release_hold"),("py_threading.py","py_dealloc_thread_thread")}:
        raise ValueError("unexpected Thread terminal watch user")
    return '''"""Thread-specific projection of counted survivor release.

The actual constructor tracks before returning, start retains a
handoff reference until its callback returns, and direct-disposal
classification defers Thread. The existing collector tail releases all
held world/table levels before the selected survivor drop.
The watch is local and initially zero; only its matching typed
deallocator notes completion after retiring the handle/cond/mutex,
then the owned storage retirement runs. This is resource retirement,
not evidence of allocator physical freeing or arbitrary OS failure.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.memory import Done,Memory,Out,Ptr,World
from pcc.proof.ordinary_func_tracking_source import ordinary_positive_func_track
from pcc.proof.prelude import Tt,Unit

def thread_registration(w:World,m:Memory,obj:Ptr,complete:Bool)->Out[Unit]:
    return ordinary_positive_func_track(w,m,obj) if complete else Done(m,Tt())

def thread_mark(unreachable:Bool,thread:Bool)->Bool:
    return unreachable and thread

def handoff_count(other:Nat,active:Bool)->Nat:
    return other+(1 if active else 0)

def thread_note(target:Nat,actual:Nat,old:Nat)->Nat:
    return 1 if target==actual else old

def thread_count(marked:Bool,terminal:Nat)->Nat:
    return 1 if marked and terminal==1 else 0
'''


if __name__=="__main__":
    sys.stdout.write(translate())
