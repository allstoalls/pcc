"""Source-bound private construction and graph-locked class cache commit.

The winner's class-list registration and permanent flag are under the
same graph lock as the empty-cache decision and cache store. All public
class-list readers take that lock. Before that commit the private
constructor does not enter the class list or tracked object roster.
"""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
    "py_class_create.py":{
        "py_class_new":"8c4fca6285a8316546070f35d3f25a11b63edc4fb536d064a87b6d41a6a9d337",
        "_class_new_body":"392568ca0d22914e6b9498c78498a11680e2fc9762143c1ae90df48e5e6e3e6d",
        "pcc_class_new_cache_candidate":"7685e76710cf808bbacdb6a443138cfda9875f9adca8a8c48c21cbf9f16b21b8",
        "pcc_class_publish_cache_candidate":"5a4994cb9426982d632b90588e07390df1d2885cdb1ca693e16693ca9506c3d6",
        "_class_list_add":"6b27832a352d22b2f747e5f59417287007f86499a17efae25ecb9041b45a6394",
        "_class_list_remove":"b8c9dc1910dc98f77b5f38a391e7a2c43bb6d6856a83dfd3ba3dbe9f6242dc56",
        "py_class_dealloc":"38f9fef92354b32bee9fff66a6b3f06c86e9ff033a797bb668049c333090c0ec",
    },
    "py_compiled_module_runtime.py":{
        "_module_class_publish":"7e381e706d814f0928c17b1edf2ad3791f4802f84b7797d0f38b33ddc1daf5a5",
        "pcc_runtime_module_class":"ca54cbb2c7ff902f014119af7d5d4c101a5fcadc48a29ac1d6ffb3c415da24cd",
    },
    "py_exc_table.py":{
        "_exc_cache_publish":"0017f47b30fb3d0257a783e29ef3ccd000ce35d8efcf6da4239909773418d7af",
        "py_exc_builtin_class":"64a22b6f81f607f8fbddbad8d522ce87e415cc7c75ba5d668c744a199ac1dd3e",
    },
    "py_exc_traceback.py":{
        "_tb_cache_class":"eed97925515295c3d0e7eb7ce62a30186837d64c6823df1555c220fe7a386ffd",
        "_frame_class_add_clear":"861eac6ebbede8263eda5b71d57932072c9b5d884f93cbfb104903c3051ab426",
        "py_frame_is":"da09c0dbf915c93d710e46b1fdc120962111ae9e05b6848aa987ccd647cda089",
    },
    "py_class_members.py":{
        "_class_subclasses":"3d466c95199f6c2aab3b0fcbe248463364be262ed65d857b0cb904264c6d8024",
        "_class_retain_live":"82d2a5e07a215680998b3aa7e6e16998d4406ace44009c7d4eb2bf1337a5ef82",
    },
    "py_obj_gc.py":{
        "py_gc_get_objects":"d42695c5d6f41d2e0e8f27343e1940040597850e56aaa53e707897eb17e7f18f",
        "py_gc_get_referrers":"ec6077df339ac7b2892d4aa51f575cff463bcc9aef8cc751275450fd2e75abbc",
    },
}

CACHES={"py_compiled_module_runtime.py","py_exc_table.py","py_exc_traceback.py"}


def translate(root=ROOT):
    root=Path(root)
    for filename,pins in PINS.items():
        tree=ast.parse((root/filename).read_text())
        expected={n:("function",n) for n in pins}
        for name in ("pcc_py_gc_minor_graph_lock","pcc_py_gc_minor_graph_unlock"):
            if filename in CACHES or filename in ("py_class_create.py","py_class_members.py"):
                want=normalized(ast.parse(f'{name} = extern("{name}", (), c_void)').body[0])
                if sum(normalized(s)==want for s in tree.body)!=1:
                    raise ValueError("unexpected graph lock binding: "+filename)
                expected[name]=("other",name)
        if filename in CACHES:
            for name,args,ret in (
                ("pcc_class_new_cache_candidate","(c_ptr,c_ptr,c_int32,c_ptr,c_int32)","c_ptr"),
                ("pcc_class_publish_cache_candidate","(c_ptr,)","c_int64"),
            ):
                want=normalized(ast.parse(f'{name} = extern("{name}", {args}, {ret})').body[0])
                if sum(normalized(s)==want for s in tree.body)!=1:
                    raise ValueError("unexpected cache candidate binding: "+filename)
                expected[name]=("other",name)
        validate_bindings(tree,expected)
        for name,wanted in pins.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported private class cache source: "+name)
    expected_callers={
        "py_compiled_module_runtime.py":1,
        "py_exc_table.py":1,
        "py_exc_traceback.py":1,
    }
    for callee in ("pcc_class_new_cache_candidate","pcc_class_publish_cache_candidate"):
        callers={}
        for path in root.glob("*.py"):
            tree=ast.parse(path.read_text())
            n=sum(isinstance(c,ast.Call) and isinstance(c.func,ast.Name) and c.func.id==callee for c in ast.walk(tree))
            if n:callers[path.name]=n
        if callers!=expected_callers:
            raise ValueError("unaccounted private-cache caller: "+callee)
    return '''"""Graph-locked class-cache publication outcomes.

The private constructor leaves a mortal, unlisted, untracked candidate.
The winner's successful list allocation is followed by immortality and
release publication while the graph lock excludes list readers. A loser
or allocation failure releases its still-counted frame owner.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Data
from dataclasses import dataclass

class Outcome(Data):pass

@dataclass(frozen=True)
class End(Outcome):
    listed:Bool
    tracked:Bool
    immortal:Bool
    winner_owner:Nat
    released_owner:Nat

def private_listed()->Bool:return False

def private_tracked()->Bool:return False

def private_immortal()->Bool:return False

def commit(bound:Bool,allocated:Bool)->Outcome:
    return End(True,False,True,1,0) if not bound and allocated else End(False,False,False,0,1)

def visible(listed:Bool,tracked:Bool)->Bool:
    return listed or tracked
'''

if __name__=="__main__":sys.stdout.write(translate())
