"""Project the actual local arena cursor and deferred-reuse protocol."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
ROOT=Path(extract.RUNTIME)
PINS={
    ('freestanding_gc_frame_registry.py','pcc_gc_local_frame_take'):"e8849ac967d29da1833cbea85caaa45c73e825b2c668e99b2ec8caeaef5ebc3a",
    ('freestanding_gc_frame_registry.py','pcc_gc_local_frame_enter'):"64a539ff97ec33705e6fc850a9414400280abec19c6639d2cd9d1ac62fc23bf1",
    ('freestanding_gc_frame_registry.py','pcc_gc_local_frame_leave'):"ae89a3bfbec2e4e4cc8afe53f8b5ca2a0548bf9f0537f489eef9b35d96c07593",
    ('freestanding_gc_frame_registry.py','pcc_gc_local_frame_visit_stopped'):"2e3e53425c1f0f002e7de1773392b25342ce18229bc3131487f1ba2165104c26",
    ('freestanding_gc_frame_registry.py','pcc_gc_local_frame_destroy'):"640abf30958082fb2430235ef1ba9b66b0c616cdb8ebaeceebe567b443fefcf5",
    ('freestanding_thread_kernel_pthread.py','pcc_thread_visit_native_root_frames'):"bfe67c5ae0f1f93f5f7c4605d088e9e311e395c5e52912d02f6e3086b8205dde",
    ('freestanding_gc_mapped_roots.py','pcc_gc_visit_native_root_frames'):"ebfbd60c4ef0dafc9f65bf928f77eb25c0f27f54a6941707cd247ac0079ed8fd",
    ('freestanding_gc_mapped_roots.py','pcc_gc_visit_one_native_root_frame'):"ab26d230c4dbb22898f833b88523ffbf0aa671c4e4575177a9a69ced79d35083",
}

def translate(root=ROOT):
    root=Path(root)
    trees={}
    for (file,name),digest in PINS.items():
        if file not in trees:
            trees[file]=ast.parse((root/file).read_text())
        validate_bindings(trees[file],{name:("function",name)})
        if hashlib.sha256(normalized(function(trees[file],name)).encode()).hexdigest()!=digest:
            raise ValueError("changed local root cursor source: "+name)
    tree=trees["freestanding_gc_frame_registry.py"]
    constants={}
    for node in tree.body:
        if isinstance(node,ast.AnnAssign) and isinstance(node.target,ast.Name) and isinstance(node.value,ast.Constant):
            constants[node.target.id]=node.value.value
    if any(constants.get(name)!=value for name,value in (
        ("_LOCAL_ENTRY_BYTES",80),("_LOCAL_CHUNK_ENTRIES",256),("_LOCAL_CHUNK_BYTES",20512))):
        raise ValueError("changed frame chunk geometry")
    def contains_body(name,text):
        needle=normalized(ast.parse(text).body[0])
        return any(normalized(node)==needle for node in ast.walk(function(tree,name)) if isinstance(node,ast.stmt))
    for name,statement in (
        ("pcc_gc_local_frame_take","entry = load_ptr(arena, 8)"),
        ("pcc_gc_local_frame_leave","store_ptr(entry, 40, null())"),
        ("pcc_gc_local_frame_leave","store_i64(entry, 48, 0)"),
        ("pcc_gc_local_frame_leave","store_i64(entry, 16, 0)"),
        ("pcc_gc_local_frame_leave","if load_i64(arena, 32) != 0:\n    free_offset = 40"),
        ("pcc_gc_local_frame_leave","store_ptr(arena, free_offset, entry)"),
        ("pcc_gc_local_frame_visit_stopped","following = load_ptr(entry, 0)"),
        ("pcc_gc_local_frame_visit_stopped","entry = following"),
        ("pcc_gc_local_frame_visit_stopped","store_i64(arena, 32, depth)"),
        ("pcc_gc_local_frame_visit_stopped","store_ptr(arena, 40, null())"),
    ):
        if not contains_body(name,statement):
            raise ValueError("changed frame retirement operation: "+name)
    return SOURCE_TEXT

SOURCE_TEXT='"""Local arena free/retired queues and the stopped-walk depth cut.\n\nThe entry already belongs to a private arena\'s active chain. Under a\nstable allocation/partition invariant, unlink preserves its old next\nlink, invalidates its slot and count, and appends the entry to retired\nrather than free when any visitor remains. A take consumes only the\nfree head; a newly allocated chunk entry has distinct live storage.\nThe last visitor moves retired to free. Native owner identity and\nvalidly nested visits are required premises.\n"""\nfrom __future__ import annotations\nfrom dataclasses import dataclass\nfrom pcc.proof.runtime import Data,Nat,Bool,Int,nonneg\nfrom pcc.proof.prelude import List,Cons,Nil,monus\n\n\nclass Pool(Data):pass\n@dataclass(frozen=True)\nclass Queues(Pool):\n    depth:Nat\n    free:List[Nat]\n    retired:List[Nat]\n\n\ndef retire(p:Pool,node:Nat)->Pool:\n    return Queues(p.depth,Cons(node,p.free),p.retired) if p.depth==0 else Queues(p.depth,p.free,Cons(node,p.retired))\n\n\ndef enter_visit(p:Pool)->Pool:\n    return Queues(p.depth+1,p.free,p.retired)\n\n\ndef flush(free:List[Nat],retired:List[Nat])->List[Nat]:\n    match retired:\n        case Nil():return free\n        case Cons(node,rest):return flush(Cons(node,free),rest)\n\n\ndef exit_visit(p:Pool)->Pool:\n    depth=monus(p.depth,1)\n    return Queues(depth,flush(p.free,p.retired),Nil()) if depth==0 else Queues(depth,p.free,p.retired)\n\n\ndef remaining_free(free:List[Nat])->List[Nat]:\n    match free:\n        case Nil():return Nil()\n        case Cons(_,rest):return rest\n\n\ndef next_is(free:List[Nat],node:Nat)->Bool:\n    match free:\n        case Nil():return False\n        case Cons(first,_):return first==node\n\n\ndef contains(rows:List[Nat],node:Nat)->Bool:\n    match rows:\n        case Nil():return False\n        case Cons(first,rest):return first==node or contains(rest,node)\n\n\nclass Descriptor(Data):pass\n@dataclass(frozen=True)\nclass Frame(Descriptor):\n    following:Nat\n    active:Bool\n    count:Int\n\n\ndef withdrawn(old:Descriptor)->Descriptor:\n    return Frame(old.following,False,nonneg(0))\n\n\ndef visit_row(row:Descriptor,borrowed:Bool)->Bool:\n    return row.active and ((row.count<nonneg(0) and borrowed) or (nonneg(0)<row.count and not borrowed))\n'

if __name__=="__main__":
    Path(__file__).with_name("local_frame_cursor_source.py").write_text(translate())
