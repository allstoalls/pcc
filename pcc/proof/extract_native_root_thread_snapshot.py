"""Check the physical source cut used by the native root roster bridge."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract,extract_local_frame_cursor
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
    ('freestanding_thread_kernel_pthread.py','_thread_record_link'):"b9f1be2a0999bc6a41fc603f4b50c38bf9cefa3523aac24b61e7fa058efb8a05",
    ('freestanding_thread_kernel_pthread.py','_thread_record_unlink'):"4eff280a9d6eec9e5d247036b98b80b44432cb5c558a9a43e9f237d17f99a159",
    ('freestanding_thread_kernel_pthread.py','pcc_gc_native_frame_enter'):"344239cb00e42132944ce52a4a5bfa28467c159a84375b0909006c744024bcd3",
    ('freestanding_thread_kernel_pthread.py','pcc_gc_native_frame_leave'):"1b1fbf2e497bda3f44b64f672492f2ed9e97cbe02e4570d396d087bf296250b5",
    ('freestanding_thread_kernel_pthread.py','pcc_gc_native_root_bind_range'):"55d6f6ebf1b1508e5846cb80fbea4de76b331f789dab6aae80e2bdab51d06b1c",
    ('freestanding_thread_kernel_pthread.py','pcc_gc_native_root_unbind_slots'):"aa8e52bafc08314df9cd283aa7cf710465580f6e4cf1035b44b06f2e994ce350",
    ('freestanding_thread_kernel_pthread.py','pcc_thread_visit_native_root_frames'):"bfe67c5ae0f1f93f5f7c4605d088e9e311e395c5e52912d02f6e3086b8205dde",
    ('freestanding_gc_mapped_roots.py','pcc_gc_visit_mapped_root_slots'):"5239af653c8e6bdf5ba74499beea51f5358cc965016e39efed6db5a2c1efa670",
    ('freestanding_gc_mapped_roots.py','pcc_gc_visit_one_native_root_frame'):"ab26d230c4dbb22898f833b88523ffbf0aa671c4e4575177a9a69ced79d35083",
    ('freestanding_gc_mapped_roots.py','pcc_gc_visit_native_root_frames'):"ebfbd60c4ef0dafc9f65bf928f77eb25c0f27f54a6941707cd247ac0079ed8fd",
}

def validate(root=ROOT):
    root=Path(root)
    expected=Path(extract_local_frame_cursor.__file__).with_name("local_frame_cursor_source.py").read_text()
    if extract_local_frame_cursor.translate(root)!=expected:
        raise ValueError("changed local frame lifetime projection")
    trees={}
    for (file,name),digest in PINS.items():
        if file not in trees:
            trees[file]=ast.parse((root/file).read_text())
        tree=trees[file]
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("changed native root roster source: "+name)
    constants={}
    for tree in trees.values():
        for node in tree.body:
            if isinstance(node,ast.AnnAssign) and isinstance(node.target,ast.Name) and isinstance(node.value,ast.Constant):
                constants[node.target.id]=node.value.value
    for name,value in (("_THREAD_LOCAL_ROOT_ARENA",72),("_THREAD_NATIVE_FRAME_HEAD",208),
                       ("_NATIVE_FRAME_PREVIOUS",0),("_NATIVE_FRAME_RANGES",8),
                       ("_NATIVE_FRAME_USED",16),("_NATIVE_FRAME_OWNER",32),("_NATIVE_RANGE_BYTES",16)):
        if constants.get(name)!=value:
            raise ValueError("changed native frame layout: "+name)
