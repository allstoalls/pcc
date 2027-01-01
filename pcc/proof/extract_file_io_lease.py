"""Source boundary for native FILE active-operation close deferral."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={'py_file.py': {'_file_seek_body': '4be91654f7428b485cd1a6c84f1e085107767a847e62ab4f1be458eae2c4ac3b',
                    '_file_tell_body': '9c46cafd74eeed8c8126e8d5efd2d4c6f030842a17ffee198a4ea110da066b53',
                    '_file_truncate_body': '0b2986bfa505aa2a73768bec7167edeb93682d5d4246e080fa32971611486c03', '_file_interrupted': '50fe312f7eda03e47e5544e3b4b280dc7798c7ad9fac08c23983dd06a97ea6e0',
                    '_file_flush_body': '561fe6ce8280f0f4fae59382a267f167a182ad199f9a7b23e81cc63a006f1930',
                    '_file_fileno_body': 'a9695802d593f0d0e9fdf94658a2ce969e08a527ef9c0a87d577bf8be0555db8',
                    'pcc_file_read_all': 'acf564bd50ded4b09047996ea4401ea38003a538430773c94f769efa766fb0ba',
                    '_file_write_body': '127fffa9f6e95b27ebe00c0874991ddbfacf96e08aafc02759240139fd9ea281',
                    '_file_readlines_body': 'ba77c01f0f5a3645bda277caa83e1d68c519e430f1cbe9830e831edb173bfb4f',
                    '_file_writelines_body': 'f46c4814bd75df294fb0f9c86bb118e54b736feeee54b9b65624a03d6760b027',
                    '_file_attribute': '08e363afdd72fbbe81902c49cae44be62d5fab2ea942f9639aa3b7b05533f099',
                    '_file_io_enter': '1ffea7176395d0a717daf948f59aa64b085032f4415cc4efbc8a009e0177e08a',
                '_file_io_leave': '11cab947083b8de4d9304ebea991ae110cb3239edaeeb431b5dfed2da29d7f44',
                '_file_aux_guarded': '1862037e016f3249af2bf3c532d60c7f38ba9504df01562b52caeea4c807d746',
                '_file_guarded': '4cc2e2cfbc938905ed75e01164fd44f06549e5f26568deca4cb4d01a26212096',
                '_file_close': '854e9cbf7d763c04b0b180f883e4e9c2ce4b3d9b1bd80c0455b41befbd59a5f5',
                'py_file_finalize': '2ae498678ae12958ed8177ef81d8151ac272c3d9ff7928d3d099c6feaff76081',
                'py_file_finalize_pending': 'dc9b0fbe76e8d7880adc9680f5a7a016f29a76fda384d9298976ea48e13258c5',
                '_file_open_body': '6d4c46ea0c182f21701598f89c858d1d6f0264f333957b0da5ae72faf8776651',
                '_std_stream_new': '1afdff394d3758c03ccf5872fb8903491e0566dcf0be01fb028a86ccc1def1fc',
                '_file_lower': 'a003180b16c81d7c1585ff67f81ae6c9363f212765d35cb183792dc219442037',
                '_file_clear_decoder': '7e28148153471a650fdd76ab1c2bc63aa90a927fa3fd6f95ceb926429ee2a5d3',
                '_file_read_body': '6a0dcb15087388e958652e9237b5f87e2d3796d713cdbe88f42ca27575ecda0a',
                '_file_binary_read': 'e781ba080ca7aa180610b677e653e82ca07ab61e26e261b6d2b5d83b9cbf5809',
                '_file_fill': '0cfeed7e62a0e76ca693c8522c8be87f9024835504a94b77747c0e9ed256e131',
                '_file_receive': '352b2c8a26a471be9355404c7d751bc83366665a7e79e37e5948d8d23755420e',
                '_stream_read': '014dfb231f1fca8761229d75aceee5e4da18065d3adddb3db2d1c1a46b400dae',
                'py_file_read_all': '24b546f0241445822b922a34117c4a30b4f3262648058f395df5ab629f0b08c9',
                'py_file_read': '1983b60f4ba51a01d430d8af226915f3486085bbdd118a513a0155207351a282',
                'py_file_readline': '04ae439ab3f5dd9e6fd58e3d16d5611b44bf9f0669fbd3285472b51a2d934779',
                'py_file_write': '5ad0158953a9dccbe3d60dc39f0f7cace2abe1075360a2d16985bd2264a3ebe2',
                'py_file_readlines': '77d4e68f257c04791e3f28a15494fc152973c63f004ea5864a5580aa0a779f21',
                'py_file_writelines': '019f3574bd78377176042cee5197d9b6e8a3e305b4ce343bad67b84d1b6cd481',
                'py_file_seek': 'edbe672fc06b089b9a5168c114b513852b5f0a19fca5801755ea530b09f1d4d0',
                'py_file_tell': 'fd1821610a530c8afaa7b7cb69acb50549d8c1151c52b055c923fda87c0b7682',
                'py_file_flush': '1a51ca753af887b2669cad7469657d859d5075f36ecdc789deb015b5f309c906',
                'py_file_fileno': 'ab048b3130282307fce67fdd84d33130f9f3dd1f24d1cd50ded4627e7ad8692c',
                '_file_truncate': '405692f34e791ee38962593d3911574bea4538f8183316fef1f4e7bd6fb72963',
                '_file_method_body': '676a8e69fd43cd709e5240db0eccfc70478f51d73509ee1e478c10d670e9e658'},
 'py_file_layers.py': {'_new_lower': '549eb8618b99737c721e1a4bd0cac5cacbb5ce289544697cde9003b2b95131f8',
                       'pcc_file_layer': '0fca2f97496cf41e795b92e1f90644b6f314de778a68cc40b10643e05bb0110b',
                       'pcc_file_lower_operation': '08a56be03d5644a4f8b2d8e2484ffa59e7f6907251dcba36f7490218e2d6bf55',
                       '_detach': '011aef31d5ee7a44ef34f60996a05daeeb392570dbedeb81500052bdc0147311',
                       '_native_layer_open_locked': '6f50dd902763eb97a9bc6e8bb75de99956d56c4770291bdae02ecc514d88e23b'},
 'py_obj.py': {'pcc_gc_store_root': 'ce5d1fca4d51121bc65c304d8c96f1a16b2d8d8739c4ae449dc26c13cbc876df',
               'pcc_gc_frame_enter': '2dfe8f4f4caf1a34044d20609373eee7c454c71fe4137d8fbf6f1c342eca377d',
               'pcc_gc_frame_leave': 'd6921bda7521951e7b21d37afc648f2954687fca67ee3db0e415c5ad77d7a629'},
 'py_obj_dealloc.py': {'py_dealloc_file': '80af9b9de56d95c9a2d44094a3a5e7c95705418f9da5d7a40fc003644798fc0f'},
 'freestanding_runtime_high_substrate.py': {'pcc_py_gc_minor_graph_lock': 'e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8',
                                            'pcc_py_gc_minor_graph_unlock': '7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16'}}

def translate(root=ROOT):
    root=Path(root)
    trees={}
    for file,pins in PINS.items():
        tree=trees[file]=ast.parse((root/file).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,digest in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported FILE I/O lease: "+n)
    for f,constants in {
        "py_file.py":{"_FILE_SIZE":96,"_FILE_IO_ACTIVE":80,"_FILE_IO_CLOSE_PENDING":84,
                     "_FILE_IO_LAYERS":3,"_FILE_GC_CLOSE":2,"_FILE_BYTES":8,
                     "_FILE_LOWER":56,"_FILE_DICT":64},
        "py_file_layers.py":{"_FILE_SIZE":96,"_LOWER":56,"_DICT":64},
    }.items():
        for n,v in constants.items():
            want=normalized(ast.parse(f"{n} = {v}").body[0])
            if sum(normalized(x)==want for x in trees[f].body)!=1:
                raise ValueError("unsupported FILE I/O layout: "+n)
    for declaration in ('define_global_i32("pcc_file_io_map", _FILE_IO_LAYERS)',
                        'define_global_i32("pcc_file_io_one_map", 1)',
                        'pcc_gc_store_root = extern("pcc_gc_store_root", (c_ptr, c_ptr), c_void)'):
        want=normalized(ast.parse(declaration).body[0])
        if sum(normalized(x)==want for x in trees["py_file.py"].body)!=1:
            raise ValueError("unsupported FILE I/O frame ABI")
    allocations=[]
    callers=[]
    for path in root.glob("*.py"):
        text=path.read_text()
        if not any(symbol in text for symbol in ("PY_TYPE_FILE","pcc_file_lower_operation","pcc_file_read_all")):
            continue
        tree=ast.parse(text)
        for fn in tree.body:
            if not isinstance(fn,ast.FunctionDef):
                continue
            for n in ast.walk(fn):
                if not isinstance(n,ast.Call) or not isinstance(n.func,ast.Name):
                    continue
                name=n.func.id
                if name in ("pcc_file_lower_operation","pcc_file_read_all"):
                    callers.append((path.name,fn.name,name))
                index={"pcc_gc_alloc":1,"store_i32":2}.get(name)
                if index is not None and len(n.args)>index and ast.unparse(n.args[index])=="PY_TYPE_FILE":
                    allocations.append((path.name,fn.name,name))
    if sorted(allocations)!=sorted([
        ("py_file.py","_file_open_body","pcc_gc_alloc"),
        ("py_file.py","_file_open_body","pcc_gc_alloc"),
        ("py_file.py","_std_stream_new","store_i32"),
        ("py_file_layers.py","_new_lower","pcc_gc_alloc"),
        ("py_file_layers.py","_new_lower","store_i32"),
    ]):
        raise ValueError("unaccounted FILE allocation")
    if sorted(callers)!=sorted([
        ("py_file.py","_file_aux_guarded","pcc_file_lower_operation"),
        ("py_file.py","_file_method_body","pcc_file_lower_operation"),
        ("py_file.py","_file_read_body","pcc_file_read_all"),
        ("py_file_layers.py","pcc_file_lower_operation","pcc_file_read_all"),
    ]):
        raise ValueError("unaccounted direct FILE I/O helper caller")
    return '"""One native FILE\'s active, retiring and close-claim accounting.\n\nThe active count denotes admitted operation slots; the retiring count\ndenotes slots whose active count was dropped but whose root remains live\nuntil retirement callbacks have completed. All counter/claim transitions\nare serialized by the graph lease. Only a successful logical close claim\ncan proceed to the existing stream-custody retirement.\n"""\nfrom __future__ import annotations\nfrom dataclasses import dataclass\nfrom pcc.proof.runtime import Bool,Nat,Data\nfrom pcc.proof.prelude import List,Cons,Nil\n\nclass FileLease(Data): pass\n@dataclass(frozen=True)\nclass F(FileLease):\n    active:Nat\n    retiring:Nat\n    pending:Bool\n    closed:Bool\n    claims:Nat\n\ndef initial()->FileLease:\n    return F(0,0,False,False,0)\n\ndef roots(s:FileLease)->Nat:\n    match s:\n        case F(a,r,_,_,_): return a+r\n\ndef admitted(s:FileLease)->FileLease:\n    match s:\n        case F(a,r,p,c,n):\n            return s if p else F(a+1,r,p,c,n)\n\ndef begin_leave(s:FileLease)->FileLease:\n    match s:\n        case F(a,r,p,c,n):\n            if a==0: return s\n            return F(a-1,r+1,p,c,n)\n\ndef finish_leave(s:FileLease)->FileLease:\n    match s:\n        case F(a,r,p,c,n):\n            if r==0: return s\n            return F(a,r-1,p,c,n)\n\ndef ready(s:FileLease)->Bool:\n    match s:\n        case F(a,_,p,_,_): return a==0 and p\n\ndef gc_close(s:FileLease)->FileLease:\n    match s:\n        case F(a,r,p,c,n):\n            if c: return s\n            if a==0: return F(a,r,False,True,n+1)\n            return F(a,r,True,False,n)\n\ndef claims(s:FileLease)->Nat:\n    match s:\n        case F(_,_,_,_,n): return n\n\ndef total(s:FileLease)->Nat:\n    match s:\n        case F(_,_,_,c,n): return n+(0 if c else 1)\n\nclass Move(Data): pass\n@dataclass(frozen=True)\nclass Admit(Move): pass\n@dataclass(frozen=True)\nclass BeginLeave(Move): pass\n@dataclass(frozen=True)\nclass FinishLeave(Move): pass\n@dataclass(frozen=True)\nclass Close(Move): pass\n\ndef advance(s:FileLease,m:Move)->FileLease:\n    match m:\n        case Admit(): return admitted(s)\n        case BeginLeave(): return begin_leave(s)\n        case FinishLeave(): return finish_leave(s)\n        case Close(): return gc_close(s)\n\ndef run(s:FileLease,moves:List[Move])->FileLease:\n    match moves:\n        case Nil(): return s\n        case Cons(m,rest): return run(advance(s,m),rest)\n'

if __name__=="__main__":
    sys.stdout.write(translate())
