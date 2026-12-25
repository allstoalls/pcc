"""Extract the actual cached scheduler-root publication/withdrawal branches.

The thread-local words refer to one normally entered runtime thread, not a
shared process word. Acquire/read and release/store of the cycle-request
word are modeled only as completed stable-word operations. List-lock,
free-pool/allocation, concurrent observation, and teardown are unmodeled;
reaching any of those branches is Fault rather than a proof of failure.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import re
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import expression, normalized, find_gate, fault, validate_bindings
from pcc.proof.extract_described_copy import KERNEL, functions

RUNTIME = Path(extract.RUNTIME)
REGISTRY = RUNTIME / 'freestanding_gc_root_registry.py'
STATE = RUNTIME / 'freestanding_gc_state.py'
COLLECTOR_SOURCE = Path(__file__).with_name('collector_source.py')
TLS_FLAG = 'pcc_tls_exit_unregisters_py'
REQUEST = 'pcc_gc_cycle_requested'
CACHE = 'pcc_gc_scheduler_root_tls_cache'
COUNT = 'pcc_gc_scheduler_root_tls_cache_count'
SENTINEL = 'pcc_py_gc_scheduler_root_stack_handle'
HEAD = 'pcc_gc_scheduler_root_head'
REGISTER = 'pcc_gc_scheduler_root_register_handle'
UNREGISTER = 'pcc_gc_scheduler_root_unregister_handle'
CYCLE = 'pcc_gc_cycle_requested_store_release'
EXIT = 'pcc_thread_exit_unregisters'


class RosterFunction(extract.Function):
    def kind(self, node, env):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ('load_i32', 'atomic_load_i32'):
                # The selected source loads signed counts/boolean integers,
                # never a collector flag mask.
                return 'Int'
        return super().kind(node, env)

    def call(self, node, env, then):
        name, args = node.func.id, node.args
        if name == 'global_store_ptr':
            if len(args) != 2 or ast.literal_eval(args[0]) != CACHE:
                raise extract.Unsupported(node, 'unsupported cached roster global pointer store')
            p = self.module.symbol(CACHE)
            return self.value(args[1], env, 'Ptr', lambda v:
                f'bind(store(m, {p}, 0, Link({v})), lambda m: lambda _: {then("")})')
        if name == 'store_i32':
            if len(args) != 3 or self.literal(args[1]) != 0 or not isinstance(args[0], ast.Call) or args[0].func.id != 'global_addr' or ast.literal_eval(args[0].args[0]) not in (TLS_FLAG, COUNT):
                raise extract.Unsupported(node, 'unsupported cached roster signed count store')
            return self.value(args[0], env, 'Ptr', lambda p: self.value(args[2], env, 'Int', lambda v:
                f'bind(store(m, {p}, 0, Count({v})), lambda m: lambda _: {then("")})'))
        if name == 'atomic_load_i32':
            if len(args) != 3 or self.literal(args[1]) != 0 or ast.literal_eval(args[2]) != 'acquire':
                raise extract.Unsupported(node, 'unsupported cycle request acquire load')
            t = self.temporary()
            return self.value(args[0], env, 'Ptr', lambda p:
                f'bind(load_number(m, {p}, 0), lambda m: lambda {t}: {then(t)})')
        if name == 'atomic_store_i32':
            if len(args) != 4 or self.literal(args[1]) != 0 or ast.literal_eval(args[3]) != 'release':
                raise extract.Unsupported(node, 'unsupported cycle request release store')
            return self.value(args[0], env, 'Ptr', lambda p: self.value(args[2], env, 'Int', lambda v:
                f'bind(store(m, {p}, 0, Count({v})), lambda m: lambda _: {then("")})'))
        return super().call(node, env, then)


def declaration(tree, text):
    expected = normalized(ast.parse(text).body[0])
    if sum(normalized(n) == expected for n in tree.body) != 1:
        raise ValueError('unsupported roster declaration: ' + text)


def project(node, args, result, gate=None):
    if ([a.arg for a in node.args.args] != args or node.args.posonlyargs or node.args.kwonlyargs
            or node.args.vararg or node.args.kwarg or node.args.defaults or node.returns is None
            or normalized(node.returns) != expression(result)
            or [normalized(d) for d in node.decorator_list] != [expression(f'c_abi_export({node.name!r})')]):
        raise ValueError('unsupported cached roster signature: ' + node.name)
    for a in node.args.args:
        if a.arg == 'value':
            if normalized(a.annotation) != expression('i64'):
                raise ValueError('unsupported cycle request value type')
        elif a.annotation is not None:
            raise ValueError('unsupported cached roster pointer annotation')
    if ast.get_docstring(node) is not None:
        node.body = node.body[1:]
    if gate is not None:
        boundary = find_gate(node.body, gate)
        node.body = node.body[:boundary+1] + [fault()]
    return node


def trampoline_mark(source, start):
    """Extract only the real direct TLS store; callback entry/teardown ordering
    is a separate source-position fact, not a proof of the intervening calls.
    """
    if ([normalized(d) for d in source.decorator_list] != [expression('c_abi_export("pcc_thread_trampoline_py")')]
        or [normalized(d) for d in start.decorator_list] != [expression('c_abi_export("pcc_thread_start")')]
        or sum(normalized(n)==expression('pcc_os_thread_create(handle, function_addr("pcc_thread_trampoline_py"), start)') for n in ast.walk(start))!=1):
        raise ValueError('unsupported native thread entry binding')
    decl = normalized(ast.parse(f'store_i32(global_addr("{TLS_FLAG}"), 0, 1)').body[0])
    mark = [i for i, s in enumerate(source.body) if normalized(s) == decl]
    callback = [i for i,s in enumerate(source.body) if normalized(s) == normalized(ast.parse('result = call_ptr1(entry, arg)').body[0])]
    cleanup = [i for i,s in enumerate(source.body) if isinstance(s, ast.Expr)
               and isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Name)
               and s.value.func.id == 'pcc_thread_unregister_current']
    if len(mark) != 1 or len(callback) != 1 or len(cleanup) != 1:
        raise ValueError('unsupported thread callback/exit mark structure')
    # A single real setter, bound to the actual TLS declaration. Mutants
    # moving that direct store retain their changed source positions.
    statements = ast.parse('def trampoline_marks_exit() -> None:\n    pass').body[0]
    statements.body = [source.body[mark[0]]]
    return statements, (mark[0], callback[0], cleanup[0])


def translate(registry=REGISTRY, kernel=KERNEL, state=STATE, collector=COLLECTOR_SOURCE):
    rt = ast.parse(Path(registry).read_text())
    kt = ast.parse(Path(kernel).read_text())
    st = ast.parse(Path(state).read_text())
    names = ('global_addr','global_load_ptr','global_store_ptr','load_ptr','store_ptr','load_i32', 'store_i32',
             'ptr_is_null','ptr_eq','null','atomic_load_i32','atomic_store_i32','define_thread_local_ptr_null',
             'define_thread_local_i32','define_global_ptr_null')
    bindings = {n:('pcc.unsafe',n) for n in names}
    bindings.update({n:('pcc.extern',n) for n in ('extern','c_ptr','c_int64','c_abi_export')})
    bindings.update({n:('function',n) for n in (REGISTER,UNREGISTER,CYCLE)})
    bindings[EXIT]=('other',EXIT)
    validate_bindings(rt, bindings)
    declaration(rt, f'{EXIT} = extern("{EXIT}", (), c_int64)')
    declaration(rt, f'define_thread_local_ptr_null("{CACHE}")')
    declaration(rt, f'define_thread_local_i32("{COUNT}", 0)')
    declaration(rt, f'define_global_ptr_null("{SENTINEL}")')
    validate_bindings(kt, {**{n:('pcc.unsafe',n) for n in ('global_addr','load_i32','store_i32','define_thread_local_i32','function_addr','call_ptr1')},
                           **{n:('pcc.extern',n) for n in ('c_abi_export','extern','c_ptr','c_int64')}, EXIT:('function',EXIT),
                           'pcc_os_thread_create':('other','pcc_os_thread_create'),
                           'pcc_thread_unregister_current':('function','pcc_thread_unregister_current'),
                           '_thread_trampoline':('function','_thread_trampoline'), 'pcc_thread_start':('function','pcc_thread_start')})
    declaration(kt,f'define_thread_local_i32("{TLS_FLAG}", 0)')
    declaration(kt,'pcc_os_thread_create = extern("pcc_os_thread_create", (c_ptr, c_ptr, c_ptr), c_int64)')
    validate_bindings(st,{n:('pcc.unsafe',n) for n in ('define_global_i32','define_global_ptr_null')})
    declaration(st,f'define_global_i32("{REQUEST}", 0)')
    declaration(st,f'define_global_ptr_null("{HEAD}")')
    r,k=functions(rt),functions(kt)
    original = [k[EXIT],k['_thread_trampoline'],k['pcc_thread_start'],r[CYCLE],r[REGISTER],r[UNREGISTER]]
    fingerprints=[f'{n.name}: {hashlib.sha256(normalized(n).encode()).hexdigest()}' for n in original]
    mark, positions = trampoline_mark(k['_thread_trampoline'],k['pcc_thread_start'])
    nodes=[project(k[EXIT],[],'int'),mark,project(r[CYCLE],['value'],'None'),
           project(r[REGISTER],['slot'],'c_ptr','ptr_is_null(cached) == 0'),
           project(r[UNREGISTER],['handle'],'None','cache_count < 64 and pcc_thread_exit_unregisters() != 0')]
    module=extract.Module()
    # Reuse exact existing collector symbol identities, since the resulting
    # root roster is a premise of its Handles/marks_handles proof.
    doc = ast.get_docstring(ast.parse(Path(collector).read_text())) or ''
    pairs=re.findall(r'``Global\((\d+)\)`` is ``([^`]+)``\.',doc)
    if len(pairs)!=11 or [int(i) for i,_ in pairs]!=list(range(11)) or pairs[3][1]!=HEAD:
        raise ValueError('scheduler roster collector symbol mapping changed')
    for _,n in pairs: module.symbol(n)
    for n in (TLS_FLAG,REQUEST,CACHE,COUNT,SENTINEL): module.symbol(n)
    for node in nodes: RosterFunction(module,node).write()
    header='''"""Actual cached scheduler-root registry; generated by extract_scheduler_roster.

One current thread's TLS globals are modeled as distinct words. Signed 32-bit
count arithmetic is used only under proved small count premises. Completed
cycle-request acquire/release values, not concurrent memory ordering. Cold,
free-pool, teardown and lock paths are Fault; no compiler coverage claim.
Full selected source AST fingerprints:
'''+ '\n'.join(fingerprints)+'\n'+'\n'.join(f'Global({i}) is {n}.' for n,i in module.globals.items())+'''
"""
from __future__ import annotations

from pcc.proof.memory import Count, Done, Fault, Global, Link, Memory, Null, Out, Ptr, World, bind, is_null, load_number, load_ptr, same_ptr, store
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


'''
    header += '\n\n'.join(f'def {name}() -> Nat:\n    return {i}' for name,i in zip(('trampoline_mark_position','trampoline_callback_position','trampoline_cleanup_position'),positions))+'\n\n'
    return (header+'\n\n'.join(module.lines)).rstrip()+'\n'


if __name__ == '__main__':
    sys.stdout.write(translate())
