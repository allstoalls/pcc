"""#13 descriptor geometry only; no managed object/tag publication yet."""
from __future__ import annotations

import ast
import platform
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'pcc/runtime/py/freestanding_gc_described_layout.py'
HEADER = ROOT / 'pcc/runtime/include/pcc_described_layout.h'
TARGET = 'x86_64-unknown-linux-gnu'
MAX_I64 = (1 << 63) - 1


def descriptor(prefix, stride, fixed=(), repeated=(), version=1):
    return [version, prefix, stride, len(fixed), len(repeated), *fixed, *repeated]


@pytest.fixture
def geometry_namespace():
    """Run the actual raw bodies with checked memory; no simulated collector."""
    tree = ast.parse(SOURCE.read_text())
    def checked_load(words, offset):
        assert words is not None and offset >= 0 and offset % 8 == 0
        assert offset // 8 < len(words), 'descriptor table read outside supplied memory'
        return words[offset // 8]
    def extern(name, arguments, result):  # version 3 has tests of its own (test_deferred_counts_native)
        return lambda *values: pytest.fail(name + ' is not for these descriptors')
    ns = {'i64': int, 'extern': extern, 'c_ptr': None, 'c_int64': None, 'c_abi_export': lambda _: lambda f: f,
          'ptr_is_null': lambda p: int(p is None), 'load_i64': checked_load,
          'load_ptr': checked_load,
          'store_ptr': lambda p, off, val: p.__setitem__(off // 8, val),
          'store_i64': lambda p, off, val: p.__setitem__(off // 8, val),
          'ptr_add': lambda p, off: (p,off),
          'call_void_ptr_i64_ptr': lambda f, slot, role, ctx: f(slot,role,ctx)}
    nodes = [n for n in tree.body if isinstance(n, (ast.Assign, ast.FunctionDef))]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), ns)
    return ns


@pytest.fixture
def geometry(geometry_namespace):
    ns = geometry_namespace
    return tuple(ns[n] for n in ('pcc_gc_described_extent', 'pcc_gc_described_slot_count',
                                  'pcc_gc_described_slot_offset'))


@pytest.mark.parametrize('words,repeats,extent,offsets', [
    (descriptor(32, 0), 0, 32, ()),
    (descriptor(32, 1), 0, 32, ()),
    (descriptor(32, 1), 73, 105, ()),
    (descriptor(56, 0, (32, 48)), 0, 56, (32, 48)),
    (descriptor(48, 24, (40,), (0, 16)), 3, 120, (40, 48, 64, 72, 88, 96, 112)),
    (descriptor(32, 8, (), (0,)), 0, 32, ()),
    (descriptor(32, 8, (), (0,)), 1, 40, (32,)),
    (descriptor(32, 1), MAX_I64 - 32, MAX_I64, ()),
])
def test_extent_and_slot_map(geometry, words, repeats, extent, offsets):
    extent_of, count, offset = geometry
    n = len(words) * 8
    assert extent_of(words, n, repeats) == extent
    assert count(words, n, repeats) == len(offsets)
    assert tuple(offset(words, n, repeats, i) for i in range(len(offsets))) == offsets
    assert offset(words, n, repeats, -1) == offset(words, n, repeats, len(offsets)) == -1


@pytest.mark.parametrize('words,n,repeats', [
    (None, 40, 0),
    ([], 0, 0),
    ([1, 32, 0, 0, 0], 39, 0),
    (descriptor(32, 0), 48, 0),  # unexpected bytes cannot authorize another slot table
    (descriptor(32, 0, version=2), 40, 0),
    (descriptor(31, 0), 40, 0),
    (descriptor(32, -1), 40, 0),
    (descriptor(32, 0), 40, 1),
    (descriptor(32, 1), 40, -1),
    (descriptor(32, 1), 40, MAX_I64 - 31),
    (descriptor(32, MAX_I64), 40, 2),
    ([1, 32, 0, -1, 0], 40, 0),
    ([1, 32, 0, MAX_I64, MAX_I64], 40, 0),
    (descriptor(40, 0, (16,)), 48, 0),  # descriptor pointer is never an owned ref
    (descriptor(40, 0, (24,)), 48, 0),  # capacity is scalar metadata
    (descriptor(40, 0, (33,)), 48, 0),
    (descriptor(40, 0, (40,)), 48, 0),
    (descriptor(56, 0, (40, 32)), 56, 0),
    (descriptor(56, 0, (32, 32)), 56, 0),
    (descriptor(32, 0, (), (0,)), 48, 0),
    (descriptor(36, 8, (), (0,)), 48, 1),
    (descriptor(32, 9, (), (0,)), 48, 1),
    (descriptor(32, 8, (), (8,)), 48, 1),
    (descriptor(32, 8, (), (-8,)), 48, 1),
    (descriptor(32, 16, (), (8, 0)), 56, 1),
    (descriptor(32, 16, (), (8, 8)), 56, 1),
])
def test_rejects_bad_extent_before_unbounded_slot_access(geometry, words, n, repeats):
    for helper in geometry[:2]:
        assert helper(words, n, repeats) == -1
    assert geometry[2](words, n, repeats, 0) == -1


def test_maximal_reference_backing_has_bounded_count_and_last_offset(geometry):
    extent, count, offset = geometry
    words = descriptor(32, 8, (), (0,))
    n = len(words) * 8
    repeats = (MAX_I64 - 32) // 8
    expected = 32 + repeats * 8
    assert extent(words, n, repeats) == expected
    assert count(words, n, repeats) == repeats
    assert offset(words, n, repeats, repeats-1) == expected-8
    assert offset(words, n, repeats, repeats) == -1
    assert extent(words, n, repeats+1) == -1


def test_abi_layout_header_and_runtime_module_are_explicit():
    text = HEADER.read_text()
    assert 'PCC_DESCRIBED_DESCRIPTOR_VERSION 1' in text
    assert 'PCC_DESCRIBED_COUNTED_VERSION 2' in text
    assert 'PCC_DESCRIBED_DESCRIPTOR_HEADER_BYTES 40' in text
    assert 'PCC_DESCRIBED_OBJECT_DESCRIPTOR_OFFSET 16' in text
    assert 'PCC_DESCRIBED_OBJECT_REPEAT_COUNT_OFFSET 24' in text
    assert 'PCC_DESCRIBED_OBJECT_FIELDS_OFFSET 32' in text
    from pcc.runtime.py.py_abi_constants import PYOBJECTHEADER_SIZE, C_POINTER_SIZE
    assert PYOBJECTHEADER_SIZE == 16 and C_POINTER_SIZE == 8
    from pcc.frontends.python.owned_runtime_build import runtime_modules
    assert SOURCE.stem in runtime_modules(str(ROOT / 'pcc/runtime'), TARGET)


def test_validated_private_initialization_is_exact_and_one_time(geometry_namespace):
    bind = geometry_namespace['pcc_gc_described_initialize_private']
    data = descriptor(48,24,(40,),(0,16))
    owner = [7, 11, None, 0] + [0] * 11
    before = list(owner)
    for extent, desc, size, repeat in ((119,data,64,3),(121,data,64,3),
            (120,data,56,3),(120,descriptor(32,0),40,3),(24,data,64,3),
            (120,data,64,-1)):
        assert bind(owner,extent,desc,size,repeat) == 0
        assert owner == before
    assert bind(owner,120,data,64,3) == 1
    assert owner[0:2] == [7,11] and owner[2] is data and owner[3] == 3
    assert owner[4:] == before[4:]
    after = list(owner)
    assert bind(owner,120,data,64,3) == 0 and owner == after


@pytest.mark.parametrize('budget',(1,2,3,7,MAX_I64))
def test_bounded_visitor_preserves_owned_slot_order_and_ignores_scalar_bits(geometry_namespace,budget):
    bind = geometry_namespace['pcc_gc_described_initialize_private']
    visit = geometry_namespace['pcc_gc_described_visit_slots_slice']
    data = descriptor(48,24,(40,),(0,16))
    owner = [0,0,None,0] + [0] * 11
    assert bind(owner,120,data,64,3) == 1
    sentinel = object()
    for i in range(4,15): owner[i] = sentinel
    seen=[]
    def callback(slot,role,ctx):
        base,offset=slot
        assert base is owner and role==1 and ctx is sentinel
        assert base[offset//8] is sentinel
        seen.append(offset)
        base[offset//8]=None
    cursor=0
    while cursor>=0:
        state=[123,456]
        assert visit(owner,cursor,budget,callback,sentinel,state)==1
        assert 0 < state[1] <= budget
        cursor=state[0]
    assert seen == [40,48,64,72,88,96,112]
    assert [owner[i] for i in (4,7,10,13)] == [sentinel]*4
    assert owner[2] is data and owner[3]==3


def test_empty_backing_and_invalid_slices_never_call_visitor(geometry_namespace):
    bind = geometry_namespace['pcc_gc_described_initialize_private']
    visit = geometry_namespace['pcc_gc_described_visit_slots_slice']
    owner=[0,0,None,0]
    called=lambda *_: pytest.fail('must not visit scalar metadata or invalid input')
    state=[1,2]
    assert visit(owner,0,1,called,None,state)==0 and state==[-1,0]
    assert bind(owner,32,descriptor(32,8,(),(0,)),48,0)==1
    for cursor,limit,callback in ((-1,1,called),(0,0,called),(0,-1,called),(0,1,None)):
        state=[1,2]
        assert visit(owner,cursor,limit,callback,None,state)==0 and state==[-1,0]
    assert visit(owner,0,1,called,None,state)==1 and state==[-1,0]
    assert visit(owner,MAX_I64,1,called,None,state)==1 and state==[-1,0]
    assert visit(owner,0,1,called,None,None)==0


def test_slice_work_reads_only_selected_offsets_not_full_descriptor(geometry_namespace):
    bind = geometry_namespace['pcc_gc_described_initialize_private']
    visit = geometry_namespace['pcc_gc_described_visit_slots_slice']
    class Observed(list):
        def __init__(self,values): super().__init__(values); self.reads=[]
        def __getitem__(self,index): self.reads.append(index); return super().__getitem__(index)
    data=Observed(descriptor(32+8000,0,tuple(range(32,8032,8))))
    owner=[0,0,None,0]+[0]*1000
    assert bind(owner,len(owner)*8,data,len(data)*8,0)==1
    data.reads.clear()
    seen=[]
    state=[-1,0]
    assert visit(owner,998,1,lambda slot,role,ctx: seen.append(slot[1]),None,state)==1
    assert state==[999,1] and seen==[32+998*8]
    assert len(data.reads)<=7
    assert [i for i in data.reads if i>=5]==[5+998]


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == 'linux' and platform.machine().lower() in (
    'x86_64', 'amd64') else 'requires native Linux x86-64 ELF')
def test_descriptor_geometry_executes_owned_native_code(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.x86_64_asm_driver import assemble_file
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from tests.owned_runtime_c_fixture import runtime_ir
    ir = tmp_path / 'descriptor.ll'
    with monkeypatch.context() as guard:
        guard.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('external target tool invoked'))
        runtime_ir(SOURCE, ir, TARGET)
        obj = emit_owned_object(ir.read_text(), TARGET)
        symbols = parse_relocatable(obj).symbols
        assert {s.name for s in symbols if s.name and s.section_index == 0} == set()
        assert {s.name for s in symbols if s.binding == 1 and s.section_index != 0} == {
            'pcc_gc_described_extent', 'pcc_gc_described_slot_count', 'pcc_gc_described_slot_offset',
            'pcc_gc_described_initialize_private','pcc_gc_described_visit_slots_slice',
            'pcc_gc_counted_visit_slots_slice'}
        code = r'''#include "pcc_described_layout.h"
typedef struct Trace { int64_t *base; int64_t *offsets; int64_t count; int64_t bad; int64_t value; } Trace;
static void record(void *slot,int64_t role,void *context) {
    Trace *t=(Trace *)context;
    int64_t *p=(int64_t *)slot;
    if(role!=1 || t->count>=7 || *p!=t->value) {t->bad=1;return;}
    t->offsets[t->count]=(p-t->base)*8;
    t->count++;
    *p=0;
}

typedef struct RepeatedTrace {
    int64_t *base; const int64_t *all; int64_t cursor; int64_t want;
    int64_t count; int64_t bad; int64_t value;
} RepeatedTrace;
static void record_repeated(void *slot,int64_t role,void *context) {
    RepeatedTrace *t=(RepeatedTrace *)context;
    int64_t *p=(int64_t *)slot;
    if(role!=1 || t->count>=t->want ||
       (p-t->base)*8!=t->all[t->cursor+t->count] || *p!=t->value) {
        t->bad=1;return;
    }
    t->count++; *p=0;
}
static int repeated_slices(const int64_t *desc,int64_t size,int64_t repeats,
                           const int64_t *all,int64_t extent,int64_t total) {
    if(pcc_gc_described_extent(desc,size,repeats)!=extent ||
       pcc_gc_described_slot_count(desc,size,repeats)!=total)return 1;
    for(int64_t k=0;k<total;k++)
        if(pcc_gc_described_slot_offset(desc,size,repeats,k)!=all[k])return 2;
    if(pcc_gc_described_slot_offset(desc,size,repeats,-1)!=-1 ||
       pcc_gc_described_slot_offset(desc,size,repeats,total)!=-1)return 3;
    for(int64_t cursor=0;cursor<=total+1;cursor++){
        for(int64_t step=1;step<=5;step++){
            int64_t budget=step==5?9223372036854775807LL:step;
            int64_t want=cursor<total?total-cursor:0;
            if(want>budget)want=budget;
            int64_t owner[15]={7,11,0,0};
            if(!pcc_gc_described_initialize_private(owner,extent,desc,size,repeats))return 4;
            int64_t value=(int64_t)(void*)owner;
            for(int64_t k=4;k<extent/8;k++)owner[k]=value;
            RepeatedTrace t;t.base=owner;t.all=all;t.cursor=cursor;t.want=want;
            t.count=0;t.bad=0;t.value=value;
            int64_t state[2]={99,99};
            if(!pcc_gc_described_visit_slots_slice(owner,cursor,budget,record_repeated,&t,state))return 5;
            if(t.bad || t.count!=want || state[1]!=want ||
               state[0]!=(cursor+want<total?cursor+want:-1))return 6;
            for(int64_t k=4;k<extent/8;k++){
                int seen=0;
                for(int64_t j=0;j<want;j++)if(all[cursor+j]==k*8)seen=1;
                if(owner[k]!=(seen?0:value))return 7;
            }
            if(owner[0]!=7 || owner[1]!=11 || owner[2]!=(int64_t)(void*)desc || owner[3]!=repeats)return 8;
        }
    }
    return 0;
}
static int repeated_controls(void) {
    const int64_t both[]={1,48,24,2,2,32,40,0,16};
    const int64_t both_map[]={32,40,48,64,72,88,96,112};
    const int64_t just_elements[]={1,32,16,0,2,0,8};
    const int64_t element_map[]={32,40,48,56,64,72};
    const int64_t primitive[]={1,32,1,0,0};
    const int64_t reversed[]={1,48,24,1,2,40,16,0};
    const int64_t duplicate[]={1,48,24,1,2,40,0,0};
    const int64_t unaligned[]={1,48,24,1,2,40,1,16};
    const int64_t bad_prefix[]={1,49,24,1,2,40,0,16};
    const int64_t bad_stride[]={1,48,25,1,2,40,0,16};
    const int64_t outside[]={1,48,24,1,2,40,0,24};
    if(repeated_slices(both,sizeof(both),0,both_map,48,2))return 1;
    if(repeated_slices(both,sizeof(both),1,both_map,72,4))return 2;
    if(repeated_slices(both,sizeof(both),3,both_map,120,8))return 3;
    if(repeated_slices(just_elements,sizeof(just_elements),0,element_map,32,0))return 4;
    if(repeated_slices(just_elements,sizeof(just_elements),1,element_map,48,2))return 5;
    if(repeated_slices(just_elements,sizeof(just_elements),3,element_map,80,6))return 6;
    if(repeated_slices(primitive,sizeof(primitive),8,element_map,40,0))return 7;
    if(pcc_gc_described_extent(reversed,sizeof(reversed),1)!=-1 ||
       pcc_gc_described_extent(duplicate,sizeof(duplicate),1)!=-1 ||
       pcc_gc_described_extent(unaligned,sizeof(unaligned),1)!=-1 ||
       pcc_gc_described_extent(bad_prefix,sizeof(bad_prefix),0)!=-1 ||
       pcc_gc_described_extent(bad_stride,sizeof(bad_stride),0)!=-1 ||
       pcc_gc_described_extent(outside,sizeof(outside),1)!=-1)return 8;
    const int64_t n=576460752303423485LL;
    const int64_t max_extent=9223372036854775792LL;
    if(pcc_gc_described_extent(just_elements,sizeof(just_elements),n)!=max_extent ||
       pcc_gc_described_slot_count(just_elements,sizeof(just_elements),n)!=n*2 ||
       pcc_gc_described_slot_offset(just_elements,sizeof(just_elements),n,n*2-1)!=max_extent-8 ||
       pcc_gc_described_extent(just_elements,sizeof(just_elements),n+1)!=-1)return 9;
    return 0;
}
int main(void) {
    int controls=repeated_controls(); if(controls)return 70+controls;
    const int64_t bytes[] = {PCC_DESCRIBED_DESCRIPTOR_VERSION,32,1,0,0};
    const int64_t mixed[] = {1,48,24,1,2,40,0,16};
    const int64_t bad[] = {1,56,0,2,0,32,32};
    if (pcc_gc_described_extent(bytes,sizeof(bytes),73)!=105) return 1;
    if (pcc_gc_described_slot_count(bytes,sizeof(bytes),73)!=0) return 2;
    if (pcc_gc_described_extent(mixed,sizeof(mixed),3)!=120) return 3;
    if (pcc_gc_described_slot_count(mixed,sizeof(mixed),3)!=7) return 4;
    const int64_t expected[] = {40,48,64,72,88,96,112};
    for (int i=0;i<7;i++) {
        if (pcc_gc_described_slot_offset(mixed,sizeof(mixed),3,i)!=expected[i]) return 5;
    }
    if (pcc_gc_described_slot_offset(mixed,sizeof(mixed),3,7)!=-1) return 6;
    if (pcc_gc_described_extent(bad,sizeof(bad),0)!=-1) return 7;
    if (pcc_gc_described_extent(bytes,sizeof(bytes),9223372036854775776LL)!=-1) return 8;
    if (pcc_gc_described_extent(bytes,sizeof(bytes)-1,1)!=-1) return 9;
    int64_t owner[15]={0};
    owner[0]=7;owner[1]=11;
    if (pcc_gc_described_initialize_private(owner,119,mixed,sizeof(mixed),3)) return 10;
    if (owner[2]!=0 || owner[3]!=0) return 11;
    if (!pcc_gc_described_initialize_private(owner,sizeof(owner),mixed,sizeof(mixed),3)) return 12;
    if (pcc_gc_described_initialize_private(owner,sizeof(owner),mixed,sizeof(mixed),3)) return 13;
    int64_t value=(int64_t)(void*)owner;
    for (int i=4;i<15;i++) owner[i]=value;
    int64_t offsets[7]={0};
    Trace t;t.base=owner;t.offsets=offsets;t.count=0;t.bad=0;t.value=value;
    int64_t state[2]={0,0};int64_t cursor=0;
    while(cursor>=0){
        if (!pcc_gc_described_visit_slots_slice(owner,cursor,2,record,&t,state)) return 14;
        if(state[1]<=0 || state[1]>2) return 15;
        cursor=state[0];
    }
    if(t.bad || t.count!=7) return 16;
    for(int i=0;i<7;i++) if(offsets[i]!=expected[i] || owner[expected[i]/8]!=0) return 17;
    if(owner[4]!=value || owner[7]!=value || owner[10]!=value || owner[13]!=value) return 18;
    if(owner[0]!=7 || owner[1]!=11 || owner[2]!=(int64_t)(void*)mixed || owner[3]!=3) return 19;
    if(pcc_gc_described_visit_slots_slice(owner,-1,2,record,&t,state) || state[0]!=-1 || state[1]!=0) return 20;
    int64_t empty[4]={0};
    if(!pcc_gc_described_initialize_private(empty,sizeof(empty),bytes,sizeof(bytes),0)) return 21;
    if(!pcc_gc_described_visit_slots_slice(empty,0,2,record,&t,state) || state[0]!=-1 || state[1]!=0 || t.bad || t.count!=7) return 22;
    return 42;
}'''
        caller = CEvaluator(backend='self', target_triple=TARGET).compile_translation_units(
            [TranslationUnit('descriptor.c', None, code)], use_system_cpp=False,
            include_dirs=[str(HEADER.parent)], frontend_opt_level=0, use_compile_cache=False)
        startup = assemble_file('.intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n')
        image = link_static_executable([startup,parse_relocatable(obj),
            parse_relocatable(emit_owned_object(caller[0][1], TARGET))], entry='_start')
    exe = tmp_path / 'descriptor'; exe.write_bytes(image); exe.chmod(0o700)
    result = subprocess.run([str(exe)], capture_output=True, timeout=10)
    assert (result.returncode, result.stdout, result.stderr) == (42,b'',b'')


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == 'linux' and platform.machine().lower() in (
    'x86_64', 'amd64') else 'requires native Linux x86-64 ELF')
def test_regargs_fixed_proof_maps_execute_owned_private_visitor(tmp_path, monkeypatch):
    """Exact callback trace on private bytes; not managed Go pointer lifetime."""
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.x86_64_asm_driver import assemble_file
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from tests.owned_runtime_c_fixture import runtime_ir
    from tests.proof.test_described_fixed_slots import pinned_regargs_layouts

    layouts = list(pinned_regargs_layouts())
    # The proof's concrete callback traces were independently checked against
    # official Go bitmaps before being turned into this descriptor payload.
    # A real descriptor callback must clear only those words, not scalar bits
    # that happen to equal an address (Ints, Floats, ReturnIsPtr, padding).
    code = r"""#include "pcc_described_layout.h"
typedef struct Trace { int64_t *base; int64_t *expected; int64_t count; int64_t total; int64_t bad; int64_t value; } Trace;
static void record(void *slot, int64_t role, void *context) {
    Trace *t=(Trace *)context; int64_t *p=(int64_t *)slot;
    if (role!=1 || t->count>=t->total || (p-t->base)*8!=t->expected[t->count] || *p!=t->value) {t->bad=1;return;}
    t->count++; *p=0;
}
static int reject(const int64_t *desc,int64_t size,int64_t repeats) {
    int64_t owner[8]={11,12,0,0,13,14,15,16};
    if(pcc_gc_described_extent(desc,size,repeats)!=-1 ||
       pcc_gc_described_slot_count(desc,size,repeats)!=-1 ||
       pcc_gc_described_slot_offset(desc,size,repeats,0)!=-1) return 1;
    if(pcc_gc_described_initialize_private(owner,sizeof(owner),desc,size,repeats)) return 2;
    return owner[0]!=11 || owner[1]!=12 || owner[2] || owner[3] ||
           owner[4]!=13 || owner[5]!=14 || owner[6]!=15 || owner[7]!=16;
}
static int invalid_fixed(void) {
    const int64_t good[]={1,64,0,2,0,32,56};
    const int64_t bad_version[]={2,64,0,0,0};
    const int64_t short_prefix[]={1,31,0,0,0};
    const int64_t negative_count[]={1,64,0,-1,0};
    const int64_t large_count[]={1,64,0,9223372036854775807LL,0};
    const int64_t negative_offset[]={1,64,0,1,0,-1};
    const int64_t unaligned[]={1,64,0,1,0,33};
    const int64_t outside[]={1,64,0,1,0,64};
    const int64_t duplicate[]={1,64,0,2,0,32,32};
    const int64_t reversed[]={1,64,0,2,0,56,32};
    const int64_t metadata[]={1,64,0,1,0,24};
    const int64_t surplus[]={1,64,0,0,0,32};
    const int64_t max_prefix[]={1,9223372036854775807LL,0,0,0};
    if(reject(0,40,0) || reject(good,39,0) || reject(good,41,0) || reject(good,sizeof(good),-1) ||
       reject(good,sizeof(good),1) || reject(bad_version,sizeof(bad_version),0) ||
       reject(short_prefix,sizeof(short_prefix),0) || reject(negative_count,sizeof(negative_count),0) ||
       reject(large_count,sizeof(large_count),0) || reject(negative_offset,sizeof(negative_offset),0) ||
       reject(unaligned,sizeof(unaligned),0) || reject(outside,sizeof(outside),0) ||
       reject(duplicate,sizeof(duplicate),0) || reject(reversed,sizeof(reversed),0) ||
       reject(metadata,sizeof(metadata),0) || reject(surplus,sizeof(surplus),0)) return 1;
    if(pcc_gc_described_extent(max_prefix,sizeof(max_prefix),0)!=9223372036854775807LL) return 2;
    int64_t owner[8]={11,12,0,0,13,14,15,16};
    if(pcc_gc_described_initialize_private(0,sizeof(owner),good,sizeof(good),0)) return 3;
    owner[3]=1;
    if(pcc_gc_described_initialize_private(owner,sizeof(owner),good,sizeof(good),0) || owner[2] || owner[3]!=1) return 4;
    owner[3]=0;
    if(!pcc_gc_described_initialize_private(owner,sizeof(owner),good,sizeof(good),0))return 5;
    if(owner[0]!=11 || owner[1]!=12 || owner[2]!=(int64_t)(void*)good || owner[3] ||
       owner[4]!=13 || owner[5]!=14 || owner[6]!=15 || owner[7]!=16)return 6;
    if(pcc_gc_described_initialize_private(owner,sizeof(owner),good,sizeof(good),0) || owner[2]!=(int64_t)(void*)good)return 7;
    return 0;
}
static int check(const int64_t *desc,int64_t desc_bytes,int64_t n,int64_t extent) {
    int64_t owner[53]={0}; int64_t offsets[16]={0}; int64_t cursor=0; int64_t state[2]={0};
    if (pcc_gc_described_extent(desc,desc_bytes,0)!=extent) return 1;
    if (pcc_gc_described_slot_count(desc,desc_bytes,0)!=n) return 2;
    if (pcc_gc_described_slot_offset(desc,desc_bytes,0,n)!=-1) return 3;
    for(int64_t i=0;i<n;i++){offsets[i]=desc[5+i]; if(pcc_gc_described_slot_offset(desc,desc_bytes,0,i)!=offsets[i])return 4;}
    if (pcc_gc_described_initialize_private(owner,extent-1,desc,desc_bytes,0) || owner[2] || owner[3]) return 5;
    if (!pcc_gc_described_initialize_private(owner,extent,desc,desc_bytes,0)) return 6;
    if (pcc_gc_described_initialize_private(owner,extent,desc,desc_bytes,0)) return 7;
    int64_t value=(int64_t)(void*)owner;
    for(int64_t i=4;i<extent/8;i++)owner[i]=value;
    Trace t;t.base=owner;t.expected=offsets;t.count=0;t.total=n;t.bad=0;t.value=value;
    int64_t calls=0;
    while(cursor>=0) {
      if (!pcc_gc_described_visit_slots_slice(owner,cursor,3,record,&t,state) || state[1]<=0 || state[1]>3) return 8;
      cursor=state[0];calls++;if(calls>16)return 9;
    }
    if(t.bad || t.count!=n || calls!=(n+2)/3) return 10;
    for(int64_t i=4;i<extent/8;i++) {
      int traced=0;for(int64_t j=0;j<n;j++)if(offsets[j]==i*8)traced=1;
      if(owner[i]!=(traced?0:value))return 11;
    }
    if(owner[0] || owner[1] || owner[2]!=(int64_t)(void*)desc || owner[3]) return 12;
    return 0;
}
int main(void) {
    int invalid=invalid_fixed(); if(invalid)return 60+invalid;
"""
    for index, (_arch, extent, offsets) in enumerate(layouts):
        words = ",".join(map(str, descriptor(extent, 0, offsets)))
        code += f"    const int64_t desc{index}[]={{{words}}};\n"
        code += f"    int r{index}=check(desc{index},sizeof(desc{index}),{len(offsets)},{extent}); if(r{index})return r{index}+{index*20};\n"
    code += "    return 42;\n}\n"
    ir = tmp_path / 'descriptor.ll'
    with monkeypatch.context() as guard:
        guard.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('external target tool invoked'))
        runtime_ir(SOURCE, ir, TARGET)
        obj = emit_owned_object(ir.read_text(), TARGET)
        assert not {sym.name for sym in parse_relocatable(obj).symbols if sym.name and sym.section_index == 0}
        caller = CEvaluator(backend='self', target_triple=TARGET).compile_translation_units(
            [TranslationUnit('regargs.c', None, code)], use_system_cpp=False,
            include_dirs=[str(HEADER.parent)], frontend_opt_level=0, use_compile_cache=False)
        startup = assemble_file('.intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n')
        image = link_static_executable([startup, parse_relocatable(obj),
            parse_relocatable(emit_owned_object(caller[0][1], TARGET))], entry='_start')
    exe = tmp_path / 'regargs'; exe.write_bytes(image); exe.chmod(0o700)
    result = subprocess.run([str(exe)], capture_output=True, timeout=10)
    assert (result.returncode, result.stdout, result.stderr) == (42, b'', b'')


@pytest.mark.parametrize('target', (
    'aarch64-unknown-linux-gnu', 'arm64-apple-darwin', 'x86_64-pc-windows-msvc',
))
def test_descriptor_geometry_emits_owned_64_bit_cross_target_objects(tmp_path, monkeypatch, target):
    from pcc.backend.owned_object_emit import emit_owned_object
    from tests.owned_runtime_c_fixture import runtime_ir, object_symbols
    ir = tmp_path / 'descriptor.ll'
    with monkeypatch.context() as guard:
        guard.setattr(subprocess, 'Popen', lambda *a, **k: pytest.fail('external target tool invoked'))
        runtime_ir(SOURCE, ir, target)
        text = ir.read_text()
        for name in ('pcc_gc_described_extent', 'pcc_gc_described_slot_count', 'pcc_gc_described_slot_offset',
                     'pcc_gc_described_initialize_private','pcc_gc_described_visit_slots_slice'):
            assert f'define external i64 @{name}(ptr ' in text
        image = emit_owned_object(text, target)
    obj = tmp_path / 'descriptor.o'; obj.write_bytes(image)
    if 'windows' in target:
        from pcc.backend.coff_x86_64 import parse_object
        symbols = parse_object(image).symbols
        assert [s.name for s in symbols if s.name and s.section == 0] == ['pcc_gc_deferred_visit_slots_slice']
        defined = {s.name for s in symbols if s.section > 0}
    else:
        # The collector's visitor for objects that count references from memory only.
        assert object_symbols(obj, undefined=True).stdout.split()[-1].lstrip('_') == 'pcc_gc_deferred_visit_slots_slice'
        assert len(object_symbols(obj, undefined=True).stdout.splitlines()) == 1
        defined = {line.split()[-1].lstrip('_') for line in object_symbols(obj).stdout.splitlines()}
    assert {'pcc_gc_described_extent', 'pcc_gc_described_slot_count', 'pcc_gc_described_slot_offset',
            'pcc_gc_described_initialize_private','pcc_gc_described_visit_slots_slice'} <= defined
