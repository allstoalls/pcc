"""Extract the successful ordinary allocation used by the actual FUNC ctor.

The existing collector memory model is reused. The source's adjacent
safepoint/note pair is one external pre-allocation gate, not assumed silent.
The ordinary allocator's fresh private origin, successful publication and
payload preservation are premises, not proofs of allocator metadata/CAS.
Other configuration/diagnostic/raw-registration paths are Fault if reached.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import re
import sys

from pcc.proof import extract
from pcc.proof.extract_counted import Counted, HEADER_FLAGS
from pcc.proof.extract_root_transfer import normalized, expression, validate_bindings
from pcc.proof.extract_described_copy import functions

RUNTIME = Path(extract.RUNTIME)
OBJECTS = RUNTIME / 'py_obj.py'
FUNC = RUNTIME / 'py_func.py'
ALLOCATOR = RUNTIME / 'freestanding_allocator.py'
ABI = RUNTIME / 'py_abi_constants.py'
CODEGEN_ABI = Path(__file__).resolve().parents[1] / 'frontends/python/codegen/freestanding_abi_constants.py'
ROSTER_SOURCE = Path(__file__).with_name('scheduler_roster_source.py')
CONSTANTS = ('PYOBJECTHEADER_REFCOUNT_OFFSET','PYOBJECTHEADER_TYPE_TAG_OFFSET',
             'PYOBJECTHEADER_FLAGS_OFFSET','PYOBJECTHEADER_SIZE','PY_TYPE_FUNC','PY_TYPE_DESCRIBED_LAYOUT',*HEADER_FLAGS)
OUTSIDE = ('pcc_gc_fix_backend','pcc_diagnostics_runtime_log_event_code','pcc_debug_note_alloc_size',
           'pcc_gc_pointer_register','pcc_gc_reclaim_retired_index_tables_if_alone')
EXTERNS = {
    'pcc_thread_safepoint':('()','c_void'), 'pcc_gc_note_alloc':('(c_int64,)','c_void'),
    'pcc_gc_fix_backend':('()','c_void'), 'pcc_diagnostics_runtime_log_event_code':('(c_int32,c_int32,c_int64,c_int64,c_ptr)','c_void'),
    'pcc_debug_note_alloc_size':('(c_ptr,c_int64)','c_void'), 'pcc_allocator_alloc_object':('(c_int64,)','c_ptr'),
    'pcc_allocator_object_publish_fresh':('(c_ptr,)','c_int64'), 'pcc_gc_pointer_register':('(c_ptr,)','c_int64'),
    'pcc_gc_reclaim_retired_index_tables_if_alone':('()','c_void'),
}


def statement(text):
    return normalized(ast.parse(text).body[0])


def require(ok, what):
    if not ok:
        raise ValueError('unsupported ordinary FUNC allocation: '+what)


def declaration(tree,text):
    require(sum(normalized(n)==statement(text) for n in tree.body)==1,text)


class Ordinary(Counted):
    def parameter(self,arg):
        # The runtime's flags parameter is the header bit word; the scoped
        # caller supplies exactly zero, not a general unbounded integer mask.
        if arg.arg=='flags':
            return 'Flags'
        return super().parameter(arg)

    def call(self,node,env,then):
        name=node.func.id
        if name=='ordinary_preallocation_gate':
            # The exact actual safepoint + allocation note are composed in
            # the source projector. All pre-allocation effects are modeled
            # by Host.gate; neither operation is treated as a no-op.
            return "bind(gate(h, m), lambda m: lambda _: "+then('')+")"
        if name in OUTSIDE:
            return 'Fault()'
        return super().call(node,env,then)


def constants(tree):
    values={}
    for name in CONSTANTS:
        rows=[n.value for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1
              and isinstance(n.targets[0],ast.Name) and n.targets[0].id==name]
        require(len(rows)==1 and isinstance(rows[0],ast.Constant) and type(rows[0].value) is int,'ABI '+name)
        values[name]=rows[0].value
    return values


def fixed_call(node,values):
    calls=[n for n in node.body if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call)
           and isinstance(n.value.func,ast.Name) and n.value.func.id=='pcc_gc_alloc']
    require(len(calls)==1,'FUNC constructor allocation')
    call=calls[0];require([normalized(t) for t in call.targets]==[normalized(ast.Name('fn',ast.Store()))],'FUNC allocated variable')
    require(len(call.value.args)==3 and not call.value.keywords,'FUNC allocation arguments')
    a,b,c=call.value.args
    require(isinstance(a,ast.Constant) and type(a.value) is int and isinstance(c,ast.Constant) and type(c.value) is int
            and isinstance(b,ast.Name) and b.id=='PY_TYPE_FUNC','FUNC size/type/flags')
    i=node.body.index(call)
    require(i>0 and normalized(node.body[i-1])==statement('if ptr_is_null(entry): return null()')
            and normalized(node.body[i+1])==statement('if ptr_is_null(fn): return null()'),'FUNC ordinary nonnull guards')
    require(a.value>=0 and c.value==0,'FUNC selected ordinary flags')
    return a.value,values[b.id],c.value


def source_order(node):
    """Actual statement positions, independent of final memory equivalence."""
    body=node.body
    require(len(body)>=5 and normalized(body[0])==statement('if size < 16 or type_tag == PY_TYPE_DESCRIBED_LAYOUT: return null()')
            and normalized(body[1])==statement('pcc_thread_safepoint()')
            and normalized(body[2])==statement('pcc_gc_note_alloc(size)'),'pre-allocation gate')
    alloc=[(i,s) for i,s in enumerate(body) if isinstance(s,ast.If) and normalized(s.test)==expression('ptr_is_null(obj) != 0')]
    require(len(alloc)==1,'one allocation branch')
    ai,branch=alloc[0]
    require(not branch.orelse and len(branch.body)==3 and normalized(branch.body[0])==statement('from_allocator = 1')
            and normalized(branch.body[1])==statement('obj = pcc_allocator_alloc_object(size)')
            and isinstance(branch.body[2],ast.If) and normalized(branch.body[2].test)==expression('ptr_is_null(obj) == 0')
            and not branch.body[2].orelse and len(branch.body[2].body)==1,'selected allocation/zero structure')
    zero=branch.body[2].body[0]
    require(isinstance(zero,ast.Expr) and isinstance(zero.value,ast.Call) and isinstance(zero.value.func,ast.Name)
            and zero.value.func.id=='memset' and len(zero.value.args)==3 and normalized(zero.value.args[0])==expression('obj'),'ordinary zero call')
    headers=[]
    for name in ('PYOBJECTHEADER_REFCOUNT_OFFSET','PYOBJECTHEADER_TYPE_TAG_OFFSET','PYOBJECTHEADER_FLAGS_OFFSET'):
        positions=[i for i,s in enumerate(body) if isinstance(s,ast.Expr) and isinstance(s.value,ast.Call)
                   and isinstance(s.value.func,ast.Name) and s.value.func.id == ('store_i64' if name=='PYOBJECTHEADER_REFCOUNT_OFFSET' else 'store_i32')
                   and len(s.value.args)==3 and normalized(s.value.args[0])==expression('obj')
                   and normalized(s.value.args[1])==expression(name)]
        require(len(positions)==1,'ordinary header '+name)
        headers.append(positions[0])
    pub=[(i,s) for i,s in enumerate(body) if isinstance(s,ast.If) and normalized(s.test)==expression('from_allocator != 0')]
    require(len(pub)==1 and not pub[0][1].orelse and len(pub[0][1].body)==2
            and normalized(pub[0][1].body[0])==statement('published = pcc_allocator_object_publish_fresh(obj)')
            and normalized(pub[0][1].body[1])==statement('if published < 0: return null()'),'selected cell publication')
    # The selected actual payload effects are precisely one clear and
    # three header writes. In particular no later payload write can make
    # a post-publication state look like an initialized pre-publication one.
    writes = [n for n in ast.walk(node) if isinstance(n,ast.Call)
        and isinstance(n.func,ast.Name) and (n.func.id.startswith('store_')
        or n.func.id.startswith('atomic_store_') or n.func.id == 'memset')]
    require(len(writes)==4 and {id(n) for n in writes}=={id(zero.value),*(id(body[i].value) for i in headers)},'exact selected payload writes')
    require(normalized(body[-1])==statement('return obj'),'ordinary return')
    # A mutation moving a header before zero or after publication changes these
    # positions, even if another proof's final memory could be equivalent.
    return (ai,1,2,*headers,pub[0][0],len(body)-1)


def translate(objects=OBJECTS,func=FUNC,allocator=ALLOCATOR,abi=ABI,codegen=CODEGEN_ABI,roster=ROSTER_SOURCE):
    ot,ft,at,bt,ct=(ast.parse(Path(p).read_text()) for p in (objects,func,allocator,abi,codegen))
    primitives=('global_addr','global_load_ptr','load_i32','atomic_load_i32','null','ptr_is_null','memset','store_i64','store_i32')
    expected={n:('pcc.unsafe',n) for n in primitives}
    expected.update({n:('pcc.runtime.py.py_abi_constants',n) for n in CONSTANTS if n not in ('PYOBJECTHEADER_SIZE','PY_FLAG_GC_DEALLOCATING')})
    # Header extent is not directly referenced by pcc_gc_alloc; its explicit
    # minimum is independently compared to the ABI in the proof.
    expected.update({n:('pcc.extern',n) for n in ('extern','c_ptr','c_int32','c_int64','c_void','c_abi_export')})
    expected.update({n:('other',n) for n in EXTERNS});expected['pcc_gc_alloc']=('function','pcc_gc_alloc')
    validate_bindings(ot,expected)
    for n,(args,result) in EXTERNS.items():declaration(ot,f'{n} = extern({n!r}, {args}, {result})')
    validate_bindings(ft,{'_func_new':('function','_func_new'),'pcc_gc_alloc':('other','pcc_gc_alloc'),
        'PY_TYPE_FUNC':('pcc.runtime.py.py_abi_constants','PY_TYPE_FUNC'),'extern':('pcc.extern','extern'),
        'c_ptr':('pcc.extern','c_ptr'),'c_int64':('pcc.extern','c_int64'),'c_int32':('pcc.extern','c_int32')})
    declaration(ft,'pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64,c_int32,c_int32), c_ptr)')
    validate_bindings(at,{'pcc_allocator_alloc_object':('function','pcc_allocator_alloc_object'),
        'pcc_allocator_object_publish_fresh':('function','pcc_allocator_object_publish_fresh'),
        'pcc_allocator_object_size_class':('function','pcc_allocator_object_size_class'),
        'c_abi_export':('pcc.extern','c_abi_export')})
    validate_bindings(bt,{n:('other',n) for n in CONSTANTS});values=constants(bt)
    maps=[n.value for n in ct.body if isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name) and n.target.id=='ABI_CONSTANTS']
    require(len(maps)==1,'generated codegen ABI table');cabi=ast.literal_eval(maps[0])
    for key,n in [('object.type.func','PY_TYPE_FUNC'),('object.header.size','PYOBJECTHEADER_SIZE'),
                  ('object.header.refcount_offset','PYOBJECTHEADER_REFCOUNT_OFFSET'),('object.header.type_tag_offset','PYOBJECTHEADER_TYPE_TAG_OFFSET'),('object.header.flags_offset','PYOBJECTHEADER_FLAGS_OFFSET')]:
        require(cabi[key]==values[n],'runtime/codegen ABI '+key)
    of,ff,af=functions(ot),functions(ft),functions(at)
    actual=of['pcc_gc_alloc'];ctor=ff['_func_new'];selector=af['pcc_allocator_object_size_class']
    require([a.arg for a in actual.args.args]==['size','type_tag','flags'] and all(normalized(a.annotation)==expression('int') for a in actual.args.args)
            and actual.returns is None and not any((actual.args.posonlyargs,actual.args.kwonlyargs,actual.args.vararg,actual.args.kwarg,actual.args.defaults))
            and [normalized(d) for d in actual.decorator_list]==[expression('c_abi_export("pcc_gc_alloc")')],'ordinary allocator signature')
    require([normalized(d) for d in selector.decorator_list]==[expression('c_abi_export("pcc_allocator_object_size_class")')]
            and [a.arg for a in selector.args.args]==['size'] and normalized(selector.args.args[0].annotation)==expression('i64')
            and normalized(selector.returns)==expression('i64'),'object class selector ABI')
    # Bind all relevant source owners, including (unproved) allocator
    # boundaries. The successful physical-cell origin/publication stays a premise.
    fingerprints=[f'{n.name}: {hashlib.sha256(normalized(n).encode()).hexdigest()}' for n in (actual,ctor,selector,af['pcc_allocator_alloc_object'],af['pcc_allocator_object_publish_fresh'])]
    for name in ('pcc_allocator_alloc_object','pcc_allocator_object_publish_fresh'):
        require([normalized(d) for d in af[name].decorator_list]==[expression(f'c_abi_export({name!r})')],'allocator boundary export '+name)
    require(sum(normalized(n)==expression('pcc_allocator_object_size_class(size)') for n in ast.walk(af['pcc_allocator_alloc_object']))==1,'actual selector call')
    require(sum(normalized(n)==expression('store_i64(user, GRANULE_REQUESTED_SIZE_OFFSET, size)') for n in ast.walk(af['pcc_allocator_alloc_object']))==1,'actual requested size write')
    size,tag,flags=fixed_call(ctor,values);positions=source_order(actual)
    atomics=[n for n in ast.walk(actual) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='atomic_load_i32']
    require(len(atomics)==1 and normalized(atomics[0])==expression('atomic_load_i32(global_addr("pcc_gc_backend_frozen"),0,"acquire")'),'actual frozen acquire')
    actual.body=actual.body[:1]+ast.parse('ordinary_preallocation_gate(size)').body+actual.body[3:]
    module=extract.Module();module.constants=values;module.header={n:values[n] for n in HEADER_FLAGS}
    doc=ast.get_docstring(ast.parse(Path(roster).read_text())) or ''
    mapped=re.findall(r'Global\((\d+)\) is ([^.\s]+)\.',doc)
    require([int(x) for x,_ in mapped]==list(range(16)) and mapped[3][1]=='pcc_gc_scheduler_root_head','existing scheduler memory identity')
    for _,n in mapped:module.symbol(n)
    for n in ('pcc_diagnostics_runtime_log_fast_state','pcc_gc_backend_frozen','pcc_debug_runtime_enabled_cache','pcc_py_gc_index_retired_tables'):module.symbol(n)
    for node in (selector,actual):Ordinary(module,node).write()
    header='''"""Actual ordinary successful FUNC allocation, generated by extract_fixed_func_alloc.

Logical fresh private allocation and successful physical cell publication
are explicit Host/World premises. Actual adjacent safepoint and allocation
note are one external pre-allocation gate; diagnostic/raw/fix/reclaim paths
are unmodeled Fault. No concurrent publication, allocator or terminal proof.
Full actual source AST fingerprints:
'''+ '\n'.join(fingerprints)+'\n'+'\n'.join(f'{k} = {v}' for k,v in values.items())+'\n'+'\n'.join(f'Global({i}) is {n}.' for n,i in module.globals.items())+'''
"""
from __future__ import annotations
from pcc.proof.collector_counted_memory import Host, gate, zero
from pcc.proof.memory import Bits, Count, Done, Fault, Flags, Global, Link, Memory, Null, Out, Ptr, State, World, bind, is_null, load_number, load_ptr, malloc, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg

'''
    numbers=[('func_requested_size',size),('func_type_tag',tag),('func_initial_flags',flags),('header_extent',values['PYOBJECTHEADER_SIZE'])]
    numbers.extend(zip(('allocator_branch_position','allocate_inner_position','zero_inner_position','refcount_position','tag_position','flags_position','publish_position','return_position'),positions))
    header+='\n\n'.join(f'def {name}() -> Nat:\n    return {value}' for name,value in numbers)+'\n\n'
    header+='\n\n'.join(module.lines)
    header+='''\n\ndef ordinary_func_alloc(w: World, h: Host, m: Memory) -> Out[Ptr]:
    return pcc_gc_alloc(w,h,m,nonneg(func_requested_size()),nonneg(func_type_tag()),Bits(False,False,False,False,False,False,False))
'''
    return header.rstrip()+'\n'


if __name__=='__main__':
    sys.stdout.write(translate())
