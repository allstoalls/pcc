"""Project the native image retention cut and Linux handle reference semantics."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
ROOT=Path(extract.RUNTIME)
PINS={
    ('py_capi_type_runtime.py','PyType_Ready'):"ec6094683bee740aa34d041144974cc4a8e9337f2e21c01b0db2b5fae2b0bd17",
    ('py_capi_type_runtime.py','_cext_tag_for_type'):"945310fb9e12413b67dfcb0c216d360129049fe4087ba28aaf5065c0b1302ce1",
    ('py_capi_core_runtime.py','pcc_capi_publish_static_header'):"4ca2efdee05308f40b1084ee8acce15cf9af0865e226f014abe05f34739db476",
    ('py_extension_loader_runtime.py','_find_retained_extension_image'):"f4e3a45425a6c0040a5405f441d517363bfce48d04b2c935d7f7afc5355b457e",
    ('py_extension_loader_runtime.py','_open_retained_extension_image'):"81ebdcb4826a4995fd6b118d972027a111d5c767133089870aaa4f2873d348ab",
    ('py_extension_loader_runtime.py','_find_code_owner'):"0cea1347215ebfc0a6ded19e85fb9a8ca5cdf1a1af48ccb85e834ae1784209fa",
    ('py_extension_loader_runtime.py','_retain_extension_code'):"a72bd043e0e104eb893a430fce340f875fc498de94466ed18859461388484661",
    ('py_extension_loader_runtime.py','_native_extension_import_into'):"f673eeb5bcee8a6c6d68e43fb667469a875f9008d449342302f77662d5621d6c",
    ('py_extension_loader_runtime.py','_path_beside_extensions'):"a4905f9259228f6580b481bac006315dd01d28f701e8aaa3ee6f8caa6ad94072",
    ('freestanding_linux_static_loader.py','_open_file'):"2d32c565aa56b4a2fc1702914d87a1140e69d2c28cb592630bdc5f11e8b32fa7",
    ('freestanding_linux_static_loader.py','dlclose'):"1eb5333a51b8acdd33df16c989a9f809c25d415c86c51b91545dac60e66316ad",
    ('freestanding_linux_static_loader.py','dlopen'):"98865af36ff0ef28ea922a1ac3587dfaa1a31177ed1721858050ba4288a67bac",
    ('freestanding_linux_static_loader.py','_finish'):"f4339f89003d151da6b8ff07d5e9ff26ad69076defaecb5b1afef53ea4d3170e",
    ('freestanding_linux_static_loader.py','_discard'):"703317ec60663a5f55343fc1db0a20d642e9351ac8df09b0aca20f03526676b9",
}

def translate(root=ROOT):
    root=Path(root)
    trees={}
    for (name,symbol),digest in PINS.items():
        if name not in trees:
            trees[name]=ast.parse((root/name).read_text())
        tree=trees[name]
        validate_bindings(tree,{symbol:("function",symbol)})
        if hashlib.sha256(normalized(function(tree,symbol)).encode()).hexdigest()!=digest:
            raise ValueError("changed native image source: "+symbol)
    tree=trees["py_extension_loader_runtime.py"]
    def calls(name):
        return [n for n in ast.walk(function(tree,name)) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)]
    opener=calls("_open_retained_extension_image")
    importer=calls("_native_extension_import_into")
    def ordered(nodes,names):
        positions=[min(n.lineno for n in nodes if n.func.id==name) for name in names]
        return positions==sorted(positions) and len(set(positions))==len(positions)
    if not ordered(opener,("malloc","_duplicate_cstr","dynamic_library_open_global","store_ptr","atomic_cas_i64")):
        raise ValueError("changed preallocate/open/publish ordering")
    if not ordered(importer,("_open_retained_extension_image","_init_symbol","dynamic_library_symbol","_retain_extension_code")):
        raise ValueError("changed open/importable owner order")
    if any(n.func.id=="dynamic_library_close" for n in opener+importer):
        raise ValueError("post-open image release")
    linux=trees["freestanding_linux_static_loader.py"]
    opened=function(linux,"_open_file")
    fresh=normalized(ast.parse("store_i64(library, _REFERENCES, 1)").body[0])
    calls_init=[n.lineno for n in ast.walk(opened) if isinstance(n,ast.Call)
                and isinstance(n.func,ast.Name) and n.func.id=="call_void_ptr0"]
    fresh_at=[n.lineno for n in opened.body if normalized(n)==fresh]
    if len(fresh_at)!=1 or not calls_init or fresh_at[0]>=min(calls_init):
        raise ValueError("fresh loader reference not installed before constructors")
    close=function(linux,"dlclose")
    guards=[n for n in ast.walk(close) if isinstance(n,ast.If)
            and normalized(n.test)==normalized(ast.parse("references == 0",mode="eval").body)]
    if len(guards)!=1 or not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
                                 and n.func.id=="_discard" for n in ast.walk(guards[0])):
        raise ValueError("loader retirement no longer guarded by zero references")
    return SOURCE_TEXT

SOURCE_TEXT='"""Native extension image owner lifetime cut.\n\nAfter an actual successful open, constructors may already have published\nmanaged references. The preallocated owner is published with the handle\nbefore symbol lookup; there is no close on post-open failure. A retry\nreuses the retained image matching its exact path. It does not make an\nunsuccessful image a module-search site. Failed open\ndiscards only private metadata. CAS publication changes only the private\nnode link and list head; the old immutable owner list is retained.\nThe model assumes platform open failure does not expose a successful\nimage, and successful CAS and process-lifetime record/handle semantics.\nIt does not authorize arbitrary external unloading of managed images.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Nat,Bool,Data\nfrom dataclasses import dataclass\n\nclass ImportOwner(Data):pass\n@dataclass(frozen=True)\nclass NoOpen(ImportOwner):pass\n@dataclass(frozen=True)\nclass FailedOpen(ImportOwner):pass\n@dataclass(frozen=True)\nclass Owner(ImportOwner):\n    handle: Nat\n\ndef acquire_owner(reused: Bool,prepared: Bool,opened: Bool,handle: Nat)->ImportOwner:\n    if reused: return Owner(handle)\n    if not prepared: return NoOpen()\n    if not opened: return FailedOpen()\n    return Owner(handle)\n\ndef after_lookup(owner: ImportOwner,found: Bool)->ImportOwner:\n    return owner\n\ndef retained(owner: ImportOwner)->Bool:\n    match owner:\n        case Owner(_): return True\n        case _: return False\n\ndef publish_list(handle: Nat,old: list[Nat])->list[Nat]:\n    return [handle,*old]\n\n\ndef module_search_visible(symbol_admitted:Bool,code_owner_prepared:Bool)->Bool:\n    return symbol_admitted and code_owner_prepared\n\ndef live_image_references(other:Nat)->Nat:\n    # One unspent reference is owned by the independent image record.\n    return other+1\n'

if __name__=="__main__":
    Path(__file__).with_name("extension_image_lifetime_source.py").write_text(translate())
