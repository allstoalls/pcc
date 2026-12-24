"""Trace actual described constructor and raw-root transaction source.

Translate the restricted control flow into ordered effects. Pure geometry
queries and external call results are explicit premises/parameters, not
proofs of allocator, CAS, registry, index or locking implementations. The
raw-register call is an outer trace effect; its own source is independently
translated below. A valid registered exclusive output slot, allocator-owned
private base, valid immutable descriptor/geometry, and the real no-park and
graph-lock contracts are required to interpret these traces in production.
Unknown statements, bindings or guards fail extraction.
"""
from __future__ import annotations
import ast
import hashlib
from pathlib import Path
import sys
from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, validate_bindings

RUNTIME = Path(extract.RUNTIME)
OBJECTS = RUNTIME / 'py_obj.py'
BACKEND = RUNTIME / 'py_gc_backend.py'
ABI = RUNTIME / 'py_abi_constants.py'
CONSTANTS = ('PYOBJECTHEADER_REFCOUNT_OFFSET','PYOBJECTHEADER_TYPE_TAG_OFFSET','PYOBJECTHEADER_FLAGS_OFFSET','PY_TYPE_DESCRIBED_LAYOUT')


def key(text):
    return normalized(ast.parse(text).body[0])


def cond(text):
    return normalized(ast.parse(text, mode='eval').body)


# The source comparison is AST-exact, not a search for substrings. Nonmutating
# queries have supplied results; all effectful calls/stores are trace events.
CONDITIONS = {
    'ptr_is_null(output) != 0 or ptr_is_null(load_ptr(output,0)) == 0': 'is_null(output) or not empty',
    'size < 32': 'size < nonneg(32)', 'reference_count < 0': 'reference_count < nonneg(0)',
    'atomic_load_i32(global_addr("pcc_gc_backend_frozen"),0,"acquire") == 0': 'not frozen',
    'ptr_is_null(obj) != 0': 'is_null(obj)', 'small_class != 0': 'small_class != nonneg(0)',
    'pcc_gc_described_initialize_private(obj,size,descriptor,descriptor_bytes,repeat_count) == 0': 'initialized == nonneg(0)',
    'published != 1': 'published != nonneg(1)', 'published == 0': 'published == nonneg(0)',
    'published != 0': 'published != nonneg(0)', 'registered < 0': 'registered < nonneg(0)',
    'registered != 1': 'registered != nonneg(1)',
    'load_i32(global_addr("pcc_debug_runtime_enabled_cache"),0) != 0': 'debug',
    'reference_count > 0': 'nonneg(0) < reference_count',
    'ptr_is_null(o) != 0 or is_tagged_int(o) != 0 or ptr_is_null(output) != 0': 'is_null(o) or is_tagged(o) or is_null(output)',
    'ptr_is_null(load_ptr(output,0)) == 0': 'not empty', 'result == 1': 'result == nonneg(1)',
    'result == 0': 'result == nonneg(0)',
}
# The condition that calls the private binder contributes an event *before*
# either branch, including failure. Its result is not assumed to be success.
BIND_TEST = cond('pcc_gc_described_initialize_private(obj,size,descriptor,descriptor_bytes,repeat_count) == 0')
BIND_EVENT = 'BindPrivate(obj, size, descriptor, descriptor_bytes, repeat_count, initialized)'
CONDS = {cond(k): v for k, v in CONDITIONS.items()}
EFFECTS = {
    'size: int = pcc_gc_described_extent(descriptor, descriptor_bytes, repeat_count)': None,
    'small_class: int = pcc_allocator_size_class(size)': None,
    'reference_count: int = pcc_gc_described_slot_count(descriptor, descriptor_bytes, repeat_count)': None,
    'pcc_thread_safepoint()': 'Safepoint()', 'pcc_gc_note_alloc(size)': 'NoteAllocation(size)',
    'pcc_gc_fix_backend()': 'FixBackend()', 'obj = pcc_allocator_alloc_object(size)': 'AllocatePrivate(size, obj)',
    'pcc_thread_no_park_enter()': 'EnterNoPark()', 'pcc_thread_no_park_exit()': 'ExitNoPark()',
    'memset(obj,0,size)': 'ZeroPrivate(obj, size)', 'free(obj)': 'FreePrivate(obj)',
    'published: int = pcc_allocator_object_publish_fresh(obj)': 'CellPublication(obj, published)',
    'store_ptr(output,0,obj)': 'RootWrite(output, obj)',
    'registered: int = pcc_gc_pointer_register_raw_into_root(obj,output)': 'RawRegistration(obj, output, registered)',
    'pcc_debug_note_alloc_size(load_ptr(output,0),size)': 'DebugRoot(output, size)',
    'py_gc_track(load_ptr(output,0))': 'TrackRoot(output)',
    'pcc_py_gc_minor_graph_lock_for(2)': 'GraphLock(2)', '_object_graph_unlock()': 'GraphUnlock()',
    'result: int = pcc_gc_managed_pointer_index_insert(o)': 'InsertKey(o, result)',
    'store_ptr(output,0,o)': 'RootWrite(output, o)',
    'pcc_gc_reclaim_retired_index_tables_if_alone()': 'ReclaimRetired()',
}
EVENTS = {key(k): v for k, v in EFFECTS.items()}
ABORT = key('pcc_platform_abort()')


def block(body, values):
    if not body:
        return 'Continue()'
    first, rest = body[0], body[1:]
    if isinstance(first, ast.Return):
        result = first.value
        if normalized(result) == cond('result'):
            return 'Returned(result)'
        number = ast.literal_eval(result)
        if type(number) is not int:
            raise ValueError('unsupported publication return')
        value = f'nonneg({number})' if number>=0 else f'(nonneg(0) - nonneg({-number}))'
        return f'Returned({value})'
    if isinstance(first, ast.If):
        test = normalized(first.test)
        if test not in CONDS:
            raise ValueError('unsupported publication guard: '+ast.unparse(first.test))
        branch = f'({block(first.body, values)} if {CONDS[test]} else {block(first.orelse, values)})'
        if test == BIND_TEST:
            branch = f'Step({BIND_EVENT}, {branch})'
        return f'then({branch}, {block(rest, values)})'
    text = normalized(first)
    if text == ABORT:
        return 'Halt()'
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Call) and isinstance(first.value.func, ast.Name) and first.value.func.id in ('store_i64','store_i32'):
        call = first.value
        if len(call.args)!=3 or normalized(call.args[0]) != cond('obj') or not isinstance(call.args[1], ast.Name) or call.args[1].id not in CONSTANTS[:3] or call.keywords:
            raise ValueError('unsupported publication header store')
        offset = values[call.args[1].id]
        value = values[call.args[2].id] if isinstance(call.args[2], ast.Name) and call.args[2].id in values else ast.literal_eval(call.args[2])
        if type(value) is not int or value<0:
            raise ValueError('unsupported publication header value')
        # A change in actual store width is visible in the trace and proof.
        width = 8 if call.func.id=='store_i64' else 4
        return f'Step(HeaderWord(obj, {offset}, {width}, nonneg({value})), {block(rest,values)})'
    if text not in EVENTS:
        raise ValueError('unsupported publication statement: '+ast.unparse(first))
    event = EVENTS[text]
    tail = block(rest, values)
    return tail if event is None else f'Step({event}, {tail})'


def function(tree, name, args, result):
    nodes = [n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name]
    if len(nodes)!=1:
        raise ValueError('unsupported publication function: '+name)
    node=nodes[0]
    if ([a.arg for a in node.args.args]!=args or node.args.posonlyargs or node.args.kwonlyargs or node.args.vararg or node.args.kwarg or node.args.defaults or
        normalized(node.returns)!=cond(result) or [normalized(d) for d in node.decorator_list]!=[cond(f'c_abi_export({name!r})')]):
        raise ValueError('unsupported publication signature: '+name)
    annotations = ['None','None','i64','i64'] if name == 'pcc_gc_described_alloc_into_root' else ['None','None']
    if [ast.unparse(a.annotation) if a.annotation is not None else 'None' for a in node.args.args] != annotations:
        raise ValueError('unsupported publication parameter annotations: '+name)
    return node


EXTERN_SIGNATURES = {
    'pcc_gc_described_extent': ('(c_ptr,c_int64,c_int64)', 'c_int64'),
    'pcc_allocator_size_class': ('(c_int64,)', 'c_int64'),
    'pcc_gc_described_slot_count': ('(c_ptr,c_int64,c_int64)', 'c_int64'),
    'pcc_thread_safepoint': ('()', 'c_void'),
    'pcc_gc_note_alloc': ('(c_int64,)', 'c_void'),
    'pcc_gc_fix_backend': ('()', 'c_void'),
    'pcc_allocator_alloc_object': ('(c_int64,)', 'c_ptr'),
    'pcc_thread_no_park_enter': ('()', 'c_void'),
    'pcc_thread_no_park_exit': ('()', 'c_void'),
    'pcc_gc_described_initialize_private': ('(c_ptr,c_int64,c_ptr,c_int64,c_int64)', 'c_int64'),
    'pcc_allocator_object_publish_fresh': ('(c_ptr,)', 'c_int64'),
    'pcc_platform_abort': ('()', 'c_void'),
    'pcc_gc_pointer_register_raw_into_root': ('(c_ptr,c_ptr)', 'c_int64'),
    'pcc_debug_note_alloc_size': ('(c_ptr,c_int64)', 'c_void'),
    'py_gc_track': ('(c_ptr,)', 'c_void'),
    'pcc_py_gc_minor_graph_lock_for': ('(c_int64,)', 'c_void'),
    'pcc_py_gc_minor_graph_unlock': ('()', 'c_void'),
    'pcc_gc_managed_pointer_index_insert': ('(c_ptr,)', 'c_int64'),
}


def validate_externs(tree,names):
    for name in names:
        parameters, result = EXTERN_SIGNATURES[name]
        expected = key(f'{name} = extern({name!r}, {parameters}, {result})')
        if sum(normalized(node)==expected for node in tree.body)!=1:
            raise ValueError('unsupported publication extern: '+name)



# Queries are omitted from the *mutating-effect* trace only after recognizing
# their exact order and uses. Deleting or moving one is not a valid projection.
PURE_PREFIX = """if ptr_is_null(output) != 0 or ptr_is_null(load_ptr(output,0)) == 0:
    return 0
size: int = pcc_gc_described_extent(descriptor, descriptor_bytes, repeat_count)
if size < 32:
    return 0
small_class: int = pcc_allocator_size_class(size)
reference_count: int = pcc_gc_described_slot_count(descriptor, descriptor_bytes, repeat_count)
if reference_count < 0:
    return 0
"""


class RawMemoryFunction(extract.Function):
    """Project only the actual raw helper's reads/writes of root memory.

    Index status is a supplied result; locking/index/reclaim are not erased
    from the ordered trace. This separate memory slice assumes those calls
    cannot write the private output slot or the initialized owner header.
    """
    def kind(self, node, env):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'pcc_gc_managed_pointer_index_insert':
            return 'Int'
        return super().kind(node, env)

    def call(self, node, env, then):
        name = node.func.id
        if name in ('pcc_py_gc_minor_graph_lock_for','_object_graph_unlock','pcc_gc_reclaim_retired_index_tables_if_alone'):
            return then('')
        if name=='pcc_gc_managed_pointer_index_insert':
            return then('index_status')
        return super().call(node,env,then)


def raw_memory(raw):
    # The same validated real AST supplies both projections. The helper
    # result is the only extra parameter; no synthetic runtime stores.
    import copy
    node=copy.deepcopy(raw)
    node.name='raw_registration_memory';node.decorator_list=[]
    node.returns=ast.Name(id='i64',ctx=ast.Load())
    node.args.args.append(ast.arg(arg='index_status',annotation=ast.Name(id='i64',ctx=ast.Load())))
    for stmt in ast.walk(node):
        if isinstance(stmt,ast.AnnAssign) and isinstance(stmt.annotation,ast.Name) and stmt.annotation.id=='int':
            stmt.annotation=ast.Name(id='i64',ctx=ast.Load())
    module=extract.Module();RawMemoryFunction(module,node).write()
    return '\n\n'.join(module.lines)


def translate(objects=OBJECTS,backend=BACKEND,abi=ABI):
    obj = ast.parse(Path(objects).read_text()); back = ast.parse(Path(backend).read_text()); constants = ast.parse(Path(abi).read_text())
    object_externs = ('pcc_gc_described_extent','pcc_allocator_size_class','pcc_gc_described_slot_count','pcc_thread_safepoint','pcc_gc_note_alloc','pcc_gc_fix_backend','pcc_allocator_alloc_object','pcc_thread_no_park_enter','pcc_thread_no_park_exit','pcc_gc_described_initialize_private','pcc_allocator_object_publish_fresh','pcc_platform_abort','pcc_gc_pointer_register_raw_into_root','pcc_debug_note_alloc_size','py_gc_track')
    back_externs = ('pcc_py_gc_minor_graph_lock_for','pcc_py_gc_minor_graph_unlock','pcc_gc_managed_pointer_index_insert')
    for tree, primitives, externs, funcs in (
        (obj, ('ptr_is_null','load_ptr','atomic_load_i32','global_addr','memset','free','store_i64','store_i32','store_ptr','load_i32'),object_externs,('pcc_gc_described_alloc_into_root',)),
        (back, ('ptr_is_null','load_ptr','store_ptr','is_tagged_int'),back_externs,('pcc_gc_pointer_register_raw_into_root','_object_graph_unlock','pcc_gc_reclaim_retired_index_tables_if_alone'))):
        expected={name:('pcc.unsafe',name) for name in primitives};expected.update({name:('pcc.extern',name) for name in ('extern','c_abi_export','c_int64','c_ptr','c_void')});expected.update({name:('other',name) for name in externs});expected.update({name:('function',name) for name in funcs})
        if tree is obj:expected.update({name:('pcc.runtime.py.py_abi_constants',name) for name in CONSTANTS})
        validate_bindings(tree,expected);validate_externs(tree,externs)
    unlock = next(node for node in back.body if isinstance(node,ast.FunctionDef) and node.name=='_object_graph_unlock')
    if normalized(unlock)!=key('def _object_graph_unlock() -> None:\n    pcc_py_gc_minor_graph_unlock()'):
        raise ValueError('unsupported publication graph unlock')
    validate_bindings(constants,{name:('other',name) for name in CONSTANTS})
    values={}
    for name in CONSTANTS:
        matches=[node.value for node in constants.body if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name) and node.targets[0].id==name]
        if len(matches)!=1 or not isinstance(matches[0],ast.Constant) or type(matches[0].value) is not int:
            raise ValueError('unsupported publication ABI: '+name)
        values[name]=matches[0].value
    ctor=function(obj,'pcc_gc_described_alloc_into_root',['output','descriptor','descriptor_bytes','repeat_count'],'i64')
    raw=function(back,'pcc_gc_pointer_register_raw_into_root',['o','output'],'int')
    body=lambda node:node.body[1:] if ast.get_docstring(node) is not None else node.body
    prefix=ast.parse(PURE_PREFIX).body
    if [normalized(n) for n in body(ctor)[:len(prefix)]] != [normalized(n) for n in prefix]:
        raise ValueError('unsupported publication geometry prefix')
    hashes='\n'.join(f'{node.name}: {hashlib.sha256(normalized(node).encode()).hexdigest()}' for node in (ctor,raw,unlock))
    header='''"""Actual constructor/publication effects, generated by extract_described_publication.

External results and configured/empty observations are premises; unknown
runtime behavior is not proved. See extractor for the trace boundary.
AST SHA256:
'''+hashes+'\n'+ '\n'.join(f'{k} = {v}' for k,v in values.items())+'''
"""
from __future__ import annotations
from pcc.proof.memory import Ptr, is_null, is_tagged, World, Memory, Out, Done, Link, bind, load_ptr, store
from pcc.proof.described_publication_events import (Trace, Continue, Returned, Halt, Step, then, Safepoint, NoteAllocation, FixBackend, AllocatePrivate, EnterNoPark, ExitNoPark, ZeroPrivate, BindPrivate, HeaderWord, CellPublication, RootWrite, FreePrivate, RawRegistration, DebugRoot, TrackRoot, GraphLock, GraphUnlock, InsertKey, ReclaimRetired)
from pcc.proof.prelude import Tt
from pcc.proof.runtime import Bool, Int, nonneg


def constructor_trace(output: Ptr, empty: Bool, descriptor: Ptr, descriptor_bytes: Int, repeat_count: Int, size: Int, small_class: Int, reference_count: Int, frozen: Bool, obj: Ptr, initialized: Int, published: Int, registered: Int, debug: Bool) -> Trace:
    return '''+block(body(ctor),values)+'''


def raw_registration_trace(o: Ptr, output: Ptr, empty: Bool, result: Int) -> Trace:
    return '''+block(body(raw),values)+'\n'
    return header + '\n\n' + raw_memory(raw)


if __name__=='__main__':
    sys.stdout.write(translate())
