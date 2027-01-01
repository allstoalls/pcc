"""Check the actual world-lock record publication and departure cut."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract,extract_world
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

SOURCE=Path(extract.RUNTIME)/"freestanding_thread_kernel_pthread.py"
PINS={
    'pcc_current_thread_id':"2136dd63f2d27dbc19594ccc4c93c0b9fb5c9707c54ff6f82f5879fca0c39078",
    'pcc_thread_unregister_current':"d41854097e1f9ba1d19ca0bc40d1115f74b20d3715583125f89838230f52bcd3",
    '_thread_record_link':"b9f1be2a0999bc6a41fc603f4b50c38bf9cefa3523aac24b61e7fa058efb8a05",
    '_thread_record_unlink':"4eff280a9d6eec9e5d247036b98b80b44432cb5c558a9a43e9f237d17f99a159",
    '_thread_records_keep_own':"ee5019fae5d351b79bc5553f0ccb6805f6cfb417e963480e6716e0b8562ef4b5",
    '_world_become_sole':"91c6c33d5c42f9e866c83c97bb62527ef29376ea6326a6ebc4062a3f268570a0",
    'pcc_thread_visit_native_root_frames':"bfe67c5ae0f1f93f5f7c4605d088e9e311e395c5e52912d02f6e3086b8205dde",
}

def validate(source=SOURCE):
    if extract_world.translate()!=Path(extract_world.__file__).with_name("world_source.py").read_text():
        raise ValueError("changed actual world protocol")
    tree=ast.parse(Path(source).read_text())
    for name,digest in PINS.items():
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("changed thread record world cut: "+name)
    def calls(name):
        return [n for n in ast.walk(function(tree,name)) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)]
    for name,change in (("pcc_current_thread_id","_thread_record_link"),
                        ("pcc_thread_unregister_current","_thread_record_unlink"),
                        ("_world_become_sole","_thread_records_keep_own")):
        nodes=calls(name)
        at=min(n.lineno for n in nodes if n.func.id==change)
        if not (min(n.lineno for n in nodes if n.func.id=="pthread_mutex_lock")<at<
                max(n.lineno for n in nodes if n.func.id=="pthread_mutex_unlock")):
            raise ValueError("changed thread-record mutation lock order")
    return True
