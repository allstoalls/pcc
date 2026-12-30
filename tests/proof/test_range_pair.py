"""Check the immediate pair source binding, arithmetic and balanced exits."""
import ast
from pathlib import Path
import subprocess
import sys
import pytest

from pcc.proof import extract_range_pair as extract
from pcc.runtime.py import py_abi_constants as abi

PROOF=Path(extract.__file__).parent
MAX=4611686018427387903
MIN=-4611686018427387904

def test_source():
    assert extract.translate()==(PROOF/"range_pair_source.py").read_text()

def test_independent(tmp_path):
    certificate=tmp_path/"range-pair.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
                    str(PROOF/"range_pair.py")],check=True,timeout=240)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True,timeout=240)

@pytest.mark.parametrize("mode",["sole","stripe","graph"])
@pytest.mark.parametrize("at,step,left,expected",[
    (0,1,4,(1,3)),
    (10,-3,2,(7,1)),
    (MAX-1,1,1,(MAX,0)),
    (MIN+1,-1,1,(MIN,0)),
    (MAX,1,3,None),
    (MIN,-1,3,None),
    (MAX,MAX,3,None),
    (MIN,MIN,3,None),
    (0,1,0,None),
    (0,1,-1,None),
    (None,1,2,None),
    (0,None,2,None),
    (0,1,None,None),
])
def test_actual_pair(mode,at,step,left,expected):
    tree=ast.parse((extract.ROOT/"py_iter.py").read_text())
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_range_next")
    owner=object()
    heap=object()
    def tag(n):
        return 2*n+1
    def encode(n):
        return heap if n is None else tag(n)
    offset=lambda field:abi.PYINSTANCEOBJECT_FIELDS_OFFSET+field*abi.C_POINTER_SIZE
    state={offset(1):encode(at),offset(2):encode(step),offset(3):encode(left)}
    before=dict(state)
    held=[]
    events=[]
    def enter(which):
        assert not held and mode==which
        held.append(which);events.append("lock")
    def leave(which):
        assert held==[which]
        held.pop();events.append("unlock")
    def ensure(o):
        assert o is owner and (mode=="sole" or held==[mode])
    def read(o,off):
        ensure(o);events.append("read");return state[off]
    def write(o,off,value):
        ensure(o)
        assert type(state[off]) is int and state[off]&1
        assert type(value) is int and value&1
        state[off]=value;events.append("write")
    def fallback(o,field):
        assert o is owner and not held and field==3
        events.append("fallback")
        return None
    ns=dict(i64=int,C_POINTER_SIZE=abi.C_POINTER_SIZE,
            PYINSTANCEOBJECT_FIELDS_OFFSET=abi.PYINSTANCEOBJECT_FIELDS_OFFSET,
            _STATE_AT=1,_STATE_STEP=2,_STATE_LEFT=3,
            pcc_gc_counts_alone=lambda:int(mode=="sole"),
            load_i32=lambda *_:int(mode=="stripe"),global_addr=lambda n:n,
            pcc_container_lock=lambda o:enter("stripe"),
            pcc_container_unlock=lambda o:leave("stripe"),
            pcc_py_gc_minor_graph_lock_for=lambda site:enter("graph"),
            pcc_py_gc_minor_graph_unlock=lambda:leave("graph"),
            load_ptr=read,store_ptr=write,tag_int=tag,
            untag_int=lambda p:p>>1,
            is_tagged_int=lambda p:int(type(p) is int and bool(p&1)),
            null=lambda:None,ptr_is_null=lambda p:int(p is None),
            py_instance_get_field=fallback)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),"range.py","exec"),ns)
    result=ns["_range_next"](owner,1)
    lock=[] if mode=="sole" else ["lock"]
    unlock=[] if mode=="sole" else ["unlock"]
    assert not held
    if expected is None:
        assert result is None and state==before
        assert events==lock+["read"]*3+unlock+["fallback"]
    else:
        assert result==tag(at) and state=={offset(1):tag(expected[0]),offset(2):tag(step),offset(3):tag(expected[1])}
        assert events==lock+["read"]*3+["write"]*2+unlock

@pytest.mark.parametrize("file,before,after",[
    ("py_iter.py","if pcc_gc_counts_alone() == 0:\n        if load_i32(global_addr(\"pcc_gc_list_container_mode\"), 0) != 0:","if pcc_gc_counts_alone() != 0:\n        if load_i32(global_addr(\"pcc_gc_list_container_mode\"), 0) != 0:"),
    ("py_iter.py","            pcc_container_lock(o)","            pass"),
    ("py_iter.py","        pcc_container_unlock(o)","        pass"),
    ("py_iter.py","        pcc_py_gc_minor_graph_unlock()","        pass"),
    ("py_iter.py","if is_tagged_int(start) != 0 and is_tagged_int(stride) != 0 and is_tagged_int(count) != 0:","if is_tagged_int(start) != 0:"),
    ("py_iter.py","reached <= 4611686018427387903","reached <= 4611686018427387904"),
    ("py_iter.py","tag_int(remains - 1)","tag_int(remains)"),
])
def test_source_drift(tmp_path,file,before,after):
    for path in extract.ROOT.glob("*.py"):
        if path.name!=file:
            (tmp_path/path.name).symlink_to(path)
    source=(extract.ROOT/file).read_text()
    # Target the exact hot path, not a matching check in another function.
    begin=source.index("def _range_next("); head,tail=source[:begin],source[begin:]
    assert before in tail
    (tmp_path/file).write_text(head+tail.replace(before,after,1))
    with pytest.raises(ValueError,match="range pair"):
        extract.translate(tmp_path)
