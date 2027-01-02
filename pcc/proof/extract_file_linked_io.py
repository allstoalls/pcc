"""Bind the private linked FILE retirement reservation and actual owned slots."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(__file__).resolve().parents[1]
PINS={'runtime/py/py_file.py': {'_file_io_owner': '1f03d2b18a1344fb1b1c950db6b3e7310a74c4f1d71ca036fef7d2f5683e05ee',
                           '_file_io_enter': '1ffea7176395d0a717daf948f59aa64b085032f4415cc4efbc8a009e0177e08a',
                           '_file_io_leave': '11cab947083b8de4d9304ebea991ae110cb3239edaeeb431b5dfed2da29d7f44',
                           'pcc_file_gc_linked_close': '1a6220fac79da1956597556aa351c45257e023716aee1791e50af1c2eb3badfe',
                           '_file_close': '854e9cbf7d763c04b0b180f883e4e9c2ce4b3d9b1bd80c0455b41befbd59a5f5',
                           '_file_guarded': '4cc2e2cfbc938905ed75e01164fd44f06549e5f26568deca4cb4d01a26212096',
                           '_file_aux_guarded': '1862037e016f3249af2bf3c532d60c7f38ba9504df01562b52caeea4c807d746',
                           '_file_foreign_call': '646f97e23c903216d786d28121165bf4e51ca59be53cd2da8a7e66439dab3216',
                           'py_file_finalize': '2ae498678ae12958ed8177ef81d8151ac272c3d9ff7928d3d099c6feaff76081',
                           '_file_open_body': '6d4c46ea0c182f21701598f89c858d1d6f0264f333957b0da5ae72faf8776651',
                           '_file_open_linked': 'a4b5c336f9a3bcaf0f4945645b858a312610e341a53f7c05f890b2850504f977',
                           '_std_stream_new': '1afdff394d3758c03ccf5872fb8903491e0566dcf0be01fb028a86ccc1def1fc'},
 'runtime/py/py_file_layers.py': {'_new_lower': '549eb8618b99737c721e1a4bd0cac5cacbb5ce289544697cde9003b2b95131f8',
                                  'pcc_file_layer': '0fca2f97496cf41e795b92e1f90644b6f314de778a68cc40b10643e05bb0110b',
                                  '_native_layer_open_locked': '6f50dd902763eb97a9bc6e8bb75de99956d56c4770291bdae02ecc514d88e23b',
                                  '_use_library_text': '0ed0d62c440f05483e324edfe7a507701b29f2511e09c08ef942f92a54b41734',
                                  '_detach': '011aef31d5ee7a44ef34f60996a05daeeb392570dbedeb81500052bdc0147311'},
 'runtime/py/py_obj_dealloc.py': {'py_dealloc_file': '80af9b9de56d95c9a2d44094a3a5e7c95705418f9da5d7a40fc003644798fc0f'},
 'runtime/py/freestanding_gc_object_slots.py': {'_visit_fixed_owner_slots': 'a4fc3a1ef514ec9e58cb46ed49ea9342a1f164b70e73fd23737a6859e50d2dee',
                                                'pcc_gc_visit_object_slots_slice': 'deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5'},
 'runtime/py/py_obj.py': {'pcc_gc_store_root': 'ce5d1fca4d51121bc65c304d8c96f1a16b2d8d8739c4ae449dc26c13cbc876df',
                          'pcc_gc_store_ptr': '6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b',
                          'py_decref': '51f7a205d81ec3ebca91800cead175b4bb50f75bc4cde0456036b5372c0f9e91',
                          'py_incref': '2535c166a24d6df7ec18d36498a689a9aa0f26f2b647ef7b6bd2e130d30e2842',
                          'pcc_gc_frame_enter': '2dfe8f4f4caf1a34044d20609373eee7c454c71fe4137d8fbf6f1c342eca377d',
                          'pcc_gc_frame_leave': 'd6921bda7521951e7b21d37afc648f2954687fca67ee3db0e415c5ad77d7a629'},
 'runtime/py/freestanding_runtime_high_substrate.py': {'pcc_py_gc_minor_graph_lock': 'e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8',
                                                       'pcc_py_gc_minor_graph_unlock': '7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16'},
 'runtime/py/py_virtual_thread_runtime.py': {'py_virtual_thread_current_identity': 'e3fcbbce056f9fadf7ce56252afae48099ad49d6b21c64765a740f32d2b5860b'},
 'runtime/py/freestanding_thread_kernel_pthread.py': {'pcc_current_thread_id': '07b377318d93585a112fd32e5710cea322c9554ec70c1d93ac910590f5593a2c'},
 'stdlib/_io.py': {'_recode_text': '4ed2a384d026e08eff09d2a3dc7b4276adc75898eaac2b45c4b01b7872a2d9ae',
                   '_open_text': '8327814b01162ea6e7f440782875f3a60231bc96a1d2863dc69afdb139361c8a',
                   'TextIOWrapper.__init__': '6f517e5434f0557cf8c4f9586e720e212923900a879ce1a14322246c7a71f1fe',
                   'TextIOWrapper.closed': 'f1bc522fd74c63364104a117c68e6042c535326ef21b5e8ff706015b159d4fa2',
                   'TextIOWrapper._check': '0aeb3f0135c29551a381e64c18ea3fe3e0cd5c8aaf8c43159074123c80adf1f8',
                   '_IOBase.__del__': '9e8093e2421c156a00ba80156a05db0b30bebf0393320e90cc914700ba21b69b',
                   '_IOBase._finalize_close': 'dc836fc911eaa2c8720217117e2a83b6678ed3e1ef56a60a0aa3a48e70107ed2',
                   'TextIOWrapper._native_gc_close': 'fa9bbe830deb887353ff857d2b6c8eb6207220caf6403f2dbe9dc7fab9e3f839',
                   'TextIOWrapper.close': '242a585c9162a0fc5425116872874213a4b15124b381eaead53b778d1cc42a39',
                   'TextIOWrapper.flush': 'acc8be2fb8e7f540c52cc438f0edab0080da9452548160569633207f5ceadc9f',
                   'TextIOWrapper._write_out': '90307da2f55fd0db6245784c8a143f7516c34e2bbd8b696dad35b52d58aa14a5',
                   'TextIOWrapper.__del__': '171693e302d64cba998a1cc23d3cf6322ef76a947867c6b088cfebe76fe0519d'}}

def translate(root=ROOT):
    root=Path(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins if "." not in n})
        for n,digest in pins.items():
            scope=tree
            method=n
            if "." in n:
                cls,method=n.split(".")
                classes=[x for x in tree.body if isinstance(x,ast.ClassDef) and x.name==cls]
                if len(classes)!=1: raise ValueError("unaccounted linked close class")
                scope=classes[0]
            if hashlib.sha256(normalized(function(scope,method)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported linked FILE closure: "+n)
        if file == "stdlib/_io.py":
            text = next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=="TextIOWrapper")
            for marker in ("_native_close_owner","_native_gc_owner"):
                field=normalized(ast.parse(marker+" = False").body[0])
                if sum(normalized(x)==field for x in text.body)!=1:
                    raise ValueError("changed linked FILE ownership marker: "+marker)
    for file,constants in {
        "runtime/py/py_file.py":{"_FILE_SIZE":96,"_FILE_IO_LINKED":72,"_FILE_IO_ACTIVE":80,
                                 "_FILE_IO_CLOSE_PENDING":84,"_FILE_IO_CLOSE_OWNER":88,
                                 "_FILE_LINKED_PENDING":2,"_FILE_LINKED_CLOSING":3,"_FILE_IO_LAYERS":3},
        "runtime/py/py_file_layers.py":{"_FILE_SIZE":96,"_IO_CLOSE_PENDING":84},
    }.items():
        tree=ast.parse((root/file).read_text())
        for n,v in constants.items():
            declaration=normalized(ast.parse(f"{n} = {v}").body[0])
            if sum(normalized(x)==declaration for x in tree.body)!=1:
                raise ValueError("unsupported linked FILE layout: "+n)
    return '"""Projection of one private linked close action on its native layer group.\n\nActual active counts are summed by the admission test "any active". Each\nadmitted layer stores one counted wrapper owner; the action identity and\nmode are shared by the entire group under the graph lease. A successful\nclaim gives exclusive guarded I/O to the logical closing execution.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Bool,Nat,Data\nfrom pcc.proof.prelude import List,Cons,Nil\nfrom dataclasses import dataclass\n\nclass Phase(Data): pass\n@dataclass(frozen=True)\nclass Idle(Phase): pass\n@dataclass(frozen=True)\nclass Pending(Phase): pass\n@dataclass(frozen=True)\nclass Closing(Phase): pass\n@dataclass(frozen=True)\nclass Retired(Phase): pass\n\nclass Action(Data): pass\n@dataclass(frozen=True)\nclass A(Action):\n    phase:Phase\n    wrapper:Nat\n    owner:Nat\n    retained:Nat\n    claims:Nat\n\ndef initial()->Action:\n    return A(Idle(),0,0,0,0)\n\ndef any_busy(counts:List[Nat])->Bool:\n    match counts:\n        case Nil(): return False\n        case Cons(n,rest): return n!=0 or any_busy(rest)\n\ndef layers(counts:List[Nat])->Nat:\n    match counts:\n        case Nil(): return 0\n        case Cons(_,rest): return 1+layers(rest)\n\ndef schedule(s:Action,counts:List[Nat],wrapper:Nat,owner:Nat)->Action:\n    match s:\n        case A(Idle(),_,_,_,n):\n            if any_busy(counts): return A(Pending(),wrapper,0,layers(counts),n)\n            return A(Closing(),wrapper,owner,layers(counts),n+1)\n        case A(Pending(),old,_,r,n):\n            if old!=wrapper or any_busy(counts): return s\n            return A(Closing(),old,owner,r,n+1)\n        case _: return s\n\ndef can_admit(s:Action,identity:Nat)->Bool:\n    match s:\n        case A(Idle(),_,_,_,_): return True\n        # A closed object\'s guard may acquire a count; the ordinary open\n        # check refuses actual I/O. This projects the admission mode alone.\n        case A(Retired(),_,_,_,_): return True\n        case A(Closing(),_,owner,_,_): return identity==owner\n        case _: return False\n\ndef finish(s:Action)->Action:\n    match s:\n        case A(Closing(),_,_,_,n): return A(Retired(),0,0,0,n)\n        case _: return s\n\ndef owners(s:Action)->Nat:\n    match s:\n        case A(_,_,_,r,_): return r\n\ndef dropped_owners(s:Action)->Nat:\n    match s:\n        case A(Closing(),_,_,r,_): return r\n        case _: return 0\n\ndef claims(s:Action)->Nat:\n    match s:\n        case A(_,_,_,_,n): return n\n\ndef right(s:Action)->Nat:\n    match s:\n        case A(Idle(),_,_,_,n): return n+1\n        case A(Pending(),_,_,_,n): return n+1\n        case A(_,_,_,_,n): return n\n\nclass Move(Data): pass\n@dataclass(frozen=True)\nclass Request(Move):\n    counts:List[Nat]\n    wrapper:Nat\n    owner:Nat\n@dataclass(frozen=True)\nclass Finish(Move): pass\n\ndef advance(s:Action,m:Move)->Action:\n    match m:\n        case Request(counts,wrapper,owner): return schedule(s,counts,wrapper,owner)\n        case Finish(): return finish(s)\n\ndef run(s:Action,moves:List[Move])->Action:\n    match moves:\n        case Nil(): return s\n        case Cons(m,rest): return run(advance(s,m),rest)\n' + '\n# The direct private open maker owns GC close; the recode maker gives it\n# to the native parent. Ordinary independently-created wrappers retain\n# the ordinary finalizer. Failed/closed property checks do not dispatch.\nclass FinalizerRoute(Data): pass\n@dataclass(frozen=True)\nclass SkipClose(FinalizerRoute): pass\n@dataclass(frozen=True)\nclass OrdinaryClose(FinalizerRoute): pass\n@dataclass(frozen=True)\nclass ReserveNative(FinalizerRoute): pass\n\ndef finalizer_route(parent:Bool,direct:Bool,usable:Bool,closed:Bool)->FinalizerRoute:\n    if parent or not usable or closed: return SkipClose()\n    if direct: return ReserveNative()\n    return OrdinaryClose()\n\ndef finalizer_request(s:Action,counts:List[Nat],wrapper:Nat,owner:Nat,\n                      parent:Bool,direct:Bool,usable:Bool,closed:Bool)->Action:\n    match finalizer_route(parent,direct,usable,closed):\n        case ReserveNative(): return schedule(s,counts,wrapper,owner)\n        case _: return s\n' + '\ndef marker_after_rebind(previous:Bool,same:Bool)->Bool:\n    if same: return previous\n    return False\n'

if __name__=="__main__":
    sys.stdout.write(translate())
