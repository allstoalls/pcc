"""Translate the actual counted caller-to-empty-root handoff.

Only initialized, nonlogging ordinary execution is proved. Calls to the
uninitialized backend selector, diagnostics or a previous owner's release
are Fault in this projection (not a claim that the runtime rejects them).
The scope is a valid private already-registered empty owning root.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import re
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, expression, validate_bindings

SOURCE = Path(extract.RUNTIME) / 'py_obj.py'
ALLOCATION = Path(__file__).with_name('fixed_func_alloc_source.py')
OUTSIDE = {'pcc_gc_backend': 'Int', 'pcc_diagnostics_runtime_log_event_code': 'Unit',
           'py_decref': 'Unit'}
CONTROL_WORDS = ('pcc_gc_config_initialized','pcc_gc_backend_selected',
                 'pcc_diagnostics_runtime_log_fast_state')
PRIMITIVES = ('global_addr','load_i32','load_ptr','store_ptr','ptr_is_null','is_tagged_int','null')


def required(ok, name):
    if not ok:
        raise ValueError('unsupported ordinary root handoff: '+name)


def statement(s):
    return normalized(ast.parse(s).body[0])


class Handoff(extract.Function):
    def kind(self, node, env):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name in OUTSIDE:
                return OUTSIDE[name]
            # The three specific global control words are numeric, not
            # flags. The ordinary source model's value() loads load_number.
            if name == 'load_i32':
                return 'Int'
        return super().kind(node, env)

    def call(self, node, env, then):
        name = node.func.id
        if name in OUTSIDE:
            return 'Fault()'
        return super().call(node, env, then)


def translate(source=SOURCE, allocation=ALLOCATION):
    tree = ast.parse(Path(source).read_text(encoding='utf-8'))
    expected = {n:('pcc.unsafe',n) for n in PRIMITIVES}
    expected.update({n:('pcc.extern',n) for n in ('extern','c_ptr','c_int32','c_int64','c_void','c_abi_export')})
    expected.update({'_gc_backend_fast':('function','_gc_backend_fast'),
                     'pcc_gc_store_root_take':('function','pcc_gc_store_root_take'),
                     'py_decref':('function','py_decref'),
                     'pcc_gc_backend':('other','pcc_gc_backend'),
                     'pcc_diagnostics_runtime_log_event_code':('other','pcc_diagnostics_runtime_log_event_code')})
    validate_bindings(tree,expected)
    for declaration in (
        'pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)',
        'pcc_diagnostics_runtime_log_event_code = extern("pcc_diagnostics_runtime_log_event_code", (c_int32,c_int32,c_int64,c_int64,c_ptr), c_void)'
    ):
        required(sum(normalized(n)==statement(declaration) for n in tree.body)==1,declaration)
    functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    backend=functions['_gc_backend_fast']
    transfer=functions['pcc_gc_store_root_take']
    for node,args,returns,decorators in (
        (backend,[],'int',[]),
        (transfer,['slot','value'],'None',[expression('c_abi_export("pcc_gc_store_root_take")')]),
    ):
        required([a.arg for a in node.args.args]==args and all(a.annotation is None for a in node.args.args)
                 and not any((node.args.posonlyargs,node.args.kwonlyargs,node.args.vararg,node.args.kwarg,node.args.defaults))
                 and normalized(node.returns)==expression(returns)
                 and [normalized(d) for d in node.decorator_list]==decorators,'actual source signature '+node.name)
        calls=[n for n in ast.walk(node) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)]
        required(all(n.func.id in (*PRIMITIVES,*OUTSIDE,'_gc_backend_fast','c_abi_export') for n in calls),
                 'unmodeled source call '+node.name)
        for n in calls:
            if n.func.id=='load_i32':
                required(len(n.args)==2 and not n.keywords
                         and any(normalized(n)==expression(f'load_i32(global_addr({word!r}),0)')
                                 for word in CONTROL_WORDS),'numeric control load')
            if n.func.id=='global_addr':
                required(len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Constant)
                         and n.args[0].value in CONTROL_WORDS,'control word')
        required(all(not isinstance(n,ast.Call) or isinstance(n.func,ast.Name) for n in ast.walk(node)),
                 'indirect source call')
    fingerprints=[f'{n.name}: {hashlib.sha256(normalized(n).encode()).hexdigest()}' for n in (backend,transfer)]
    # Only the ordinary selected backend reads and the completed single root
    # store are covered. Reject any additional allocation/store instructions
    # rather than infer equivalence from a final memory snapshot.
    writes=[n for n in ast.walk(transfer) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
            and n.func.id=='store_ptr']
    required(len(writes)==1,'one root store')
    required(not any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='store_ptr'
                     for n in ast.walk(backend)),'backend does not store')
    # Preserve the memory identity shared by the already-proved FUNC
    # allocation and scheduler roster (not a separate isolated global map).
    module=extract.Module()
    doc=ast.get_docstring(ast.parse(Path(allocation).read_text())) or ''
    mapped=re.findall(r'Global\((\d+)\) is ([^.\s]+)\.',doc)
    required([int(x) for x,_ in mapped]==list(range(20)) and
             len({name for _,name in mapped})==20 and
             all(control not in {name for _,name in mapped} for control in CONTROL_WORDS[:2]) and
             mapped[3][1]=='pcc_gc_scheduler_root_head' and
             mapped[16][1]=='pcc_diagnostics_runtime_log_fast_state','existing allocation/roster memory identity')
    for _,name in mapped:module.symbol(name)
    for name in CONTROL_WORDS[:2]:module.symbol(name)
    for node in (backend,transfer):
        Handoff(module,node).write()
    header='''"""Actual ordinary counted caller-to-private-root handoff.

Generated by python -m pcc.proof.extract_root_handoff. The initialized
backend read is numeric, the selected ordinary no-log path is the source's
completed store; uninitialized backend, diagnostics and release of a
previous owner are unmodeled Fault. No concurrency or registry creation proof.
Full actual source AST fingerprints:
'''+ '\n'.join(fingerprints)+'\n'+'\n'.join(f'Global({i}) is {name}.' for name,i in module.globals.items())+'''
"""
from __future__ import annotations

from pcc.proof.memory import Done, Fault, Global, Link, Memory, Null, Out, Ptr, World, bind, is_null, is_tagged, load_number, load_ptr, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, nonneg


'''
    return header+'\n\n'.join(module.lines).rstrip()+'\n'


if __name__=='__main__':
    sys.stdout.write(translate())
