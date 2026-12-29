"""The separate string planes are exact counts, not guessed high-level origins."""
import json
from pathlib import Path
import struct
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts/research'))
import alloc_census_decode as d


def fixture(tmp_path, version=2):
    # Three verified direct call destinations, and one wrong-target PC.
    image = bytearray(256)
    starts = (1000, 1032, 1064, 1096, 1128, 1160)
    names = ('tuple_caller', 'alloc_caller', 'str_caller', 'py_tuple_new', 'pcc_gc_alloc', 'py_str_new')
    rows = [dict(name=name,start=pc,end=pc+16,file_offset=i*32) for i,(name,pc) in enumerate(zip(names,starts,strict=True))]
    pcs=[]
    for i,dest in enumerate(starts[3:]):
        pc=starts[i]+5;pcs.append(pc);image[i*32:i*32+5]=b'\xe8'+struct.pack('<i',dest-pc)
    image_path=tmp_path/'image';image_path.write_bytes(image)
    mapping=tmp_path/'map';mapping.write_text(json.dumps(dict(schema='pcc.owned-elf-function-map.v1',image_sha256=d.sha(image),image_bytes=len(image),function_count=len(rows)))+'\n'+'\n'.join(map(json.dumps, rows))+'\n')
    header=(d.MAGIC,version,1,d.SNAP,d.DENSE*8,0,d.SITE*48,d.ARITY,4,156,1,40,0,0,d.STRING_BYTES if version==2 else 0,0)
    data=bytearray(struct.pack('<16Q',*header));data.extend(bytearray(d.SNAP+2*d.DENSE*8+d.SITE*48+2*d.ARITY*8+header[14]))
    # Three strings, 41 + 43 + 45, plus one 40-byte arity-two tuple.
    struct.pack_into('<2Q',data,8*8,4,169)
    struct.pack_into('<5Q',data,128+32+4*40,3,129,3,129,0)
    struct.pack_into('<5Q',data,128+32+7*40,1,40,1,40,0)
    sites=128+d.SNAP+2*d.DENSE*8
    struct.pack_into('<6Q',data,sites,pcs[0],1,0,2,40,1)
    struct.pack_into('<Q',data,sites+d.SITE*48+2*8,1)
    strings=sites+d.SITE*48+2*d.ARITY*8
    if version==2:
        struct.pack_into('<3Q',data,strings,pcs[1],3,129)
        struct.pack_into('<3Q',data,strings+d.SITE*24,pcs[2],2,84)
    data.extend(struct.pack('<Q',d.TERM))
    return data,strings, image_path,mapping


def decode(tmp_path,data,image,mapping):
    p=tmp_path/'raw';p.write_bytes(data);return d.parse(p,image,mapping)


def test_old_and_new_census_format_retain_exact_totals(tmp_path):
    old,_,im,m=fixture(tmp_path,1);r=decode(tmp_path,old,im,m)
    assert r['total_success']==4 and r['canonical_tuple_success']==1
    assert 'string_origins' not in r
    new,_,im,m=fixture(tmp_path);r=decode(tmp_path,new,im,m);s=r['string_origins']
    assert r['total_success']==4 and r['sites'][0]['caller']=='tuple_caller'
    assert s['allocated']==[dict(return_pc=1037,caller='alloc_caller',success=3,requested_bytes=129)]
    assert s['canonical_str_new']==[dict(return_pc=1069,caller='str_caller',success=2,requested_bytes=84)]
    assert (s['residual_success'],s['residual_bytes'])==(1,45)


@pytest.mark.parametrize('damage', ('total','duplicate','too_many','empty','terminal'))
def test_string_planes_fail_closed(tmp_path,damage):
    data,p,im,m=fixture(tmp_path)
    if damage=='total':struct.pack_into('<Q',data,p+16,130)
    elif damage=='duplicate':struct.pack_into('<3Q',data,p+24,1037,1,41)
    elif damage=='too_many':struct.pack_into('<3Q',data,p+d.SITE*24,1069,4,164)
    elif damage=='empty':struct.pack_into('<Q',data,p+24+8,1)
    else: data[-1]^=1
    with pytest.raises(ValueError):decode(tmp_path,data,im,m)


def test_nonmatching_direct_call_target_remains_unknown(tmp_path):
    data,p,im,m=fixture(tmp_path)
    # Point a canonical string statistic at the exact tuple call PC; it may
    # not be attributed to the caller of another target.
    struct.pack_into('<Q',data,p+d.SITE*24,1005)
    r=decode(tmp_path,data,im,m)
    assert r['string_origins']['canonical_str_new'][0]['caller']=='UNKNOWN'


def test_string_origin_overlay_observes_only_successful_returns():
    import ast
    import alloc_census_sources as sources
    for name, kind in (('py_obj.py',0),('py_str.py',1)):
        rel='pcc/runtime/py/'+name
        raw=(ROOT/rel).read_bytes()
        edited=ast.parse((sources.edit_obj if kind==0 else sources.edit_string)(raw.decode("utf8")))
        fn=next(node for node in edited.body if isinstance(node,ast.FunctionDef) and node.name==('pcc_gc_alloc' if kind==0 else 'py_str_new'))
        calls=sorted((node for node in ast.walk(fn) if isinstance(node,ast.Call) and ast.unparse(node.func)=='pcc_perf_string_note'), key=lambda node:node.lineno)
        # pcc_gc_alloc has a second way to succeed: the cell of the only thread.
        assert len(calls)==(2 if kind==0 else 1)
        assert all(ast.unparse(call.args[0])==str(kind) and 'frame_address()' in ast.unparse(call) for call in calls)
        assert isinstance(fn.body[-1],ast.Return)
        # The last note is on the final return, after all failure exits, and
        # the other one right before the return of a cell that was found.
        assert calls[-1] in list(ast.walk(fn.body[-2]))
        for call in calls[:-1]:
            found=next(node for node in ast.walk(fn) if isinstance(node,ast.If) and call in list(ast.walk(node))
                       and ast.unparse(node.test)=='ptr_is_null(fresh) == 0')
            assert call in list(ast.walk(found.body[-2])) and ast.unparse(found.body[-1])=='return fresh'
