"""Translate the actual private-root copy and reference-increment call chain.

The generic collector extractor's abstract retain is NOT used for py_incref.
Its real body, checked tail, probe getter and pthread refcount increment are
translated, including guards and the destination store. Only the relaxed
64-bit add/load semantics under a stable nonnegative bounded count are
modeled here; this is not a proof of concurrent atomicity or memory order.
Other called helpers are Fault if reached. Constants come from the actual
runtime ABI owner and the external call is tied to the pthread export.
"""
from __future__ import annotations
import ast
import hashlib
from pathlib import Path
import sys
from pcc.proof import extract, extract_lone_store
from pcc.proof.extract_root_transfer import normalized, expression, project, validate_bindings
from pcc.proof.ways import without

RUNTIME = Path(extract.RUNTIME)
OBJECTS = RUNTIME / 'py_obj.py'
KERNEL = RUNTIME / 'freestanding_thread_kernel_pthread.py'
ABI = RUNTIME / 'py_abi_constants.py'
CONSTANTS = ('PYOBJECTHEADER_FLAGS_OFFSET', 'PYOBJECTHEADER_REFCOUNT_OFFSET', 'PYOBJECTHEADER_TYPE_TAG_OFFSET',
             'PY_TYPE_NONE', 'PY_TYPE_CONTINUATION', 'PY_TYPE_VIRTUAL_THREAD', 'PY_TYPE_VTHREAD_CHANNEL',
             'PY_TYPE_CPY_HANDLE', 'PY_TYPE_DESCRIBED_LAYOUT', 'PY_TYPE_MANAGED_BUFFER', 'PY_TYPE_USER', 'PY_TYPE_CEXT_TAG_BASE',
             'PY_FLAG_IMMORTAL', 'PY_FLAG_GC_TRACKED')
OUTSIDE = {'_ptr_can_have_header': 'Bool', '_note_unmanaged_refcount_op': 'Unit',
           '_untracked_task_object_is_known': 'Int', 'pcc_capi_is_cext_type_tag': 'Int',
           'pcc_diagnostics_runtime_log_event_code': 'Unit'}


class CopyFunction(extract.Function):
    def kind(self, node, env):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name in ('atomic_rmw_i64', 'atomic_load_i64'):
                return 'Int'
            if name in OUTSIDE:
                return OUTSIDE[name]
        return super().kind(node, env)

    def compare(self, node, env, then):
        # Integer >= is exactly the negation of <, with the same operand loads.
        if len(node.ops) == 1 and isinstance(node.ops[0], ast.GtE):
            less = ast.Compare(left=node.left, ops=[ast.Lt()], comparators=node.comparators)
            return super().compare(less, env, lambda result: then(f'(not {result})'))
        return super().compare(node, env, then)

    def call(self, node, env, then):
        name, args = node.func.id, node.args
        if name in OUTSIDE:
            return 'Fault()'
        if name == 'py_incref':
            # The default extractor maps this name to an abstract retain;
            # deliberately bypass that rule and invoke the translated body.
            target, (kinds, result, needs_fuel) = self.callee(name)
            return self.arguments(args, kinds, env, [], lambda texts: self.called(target, needs_fuel, result, texts, then))
        if name == 'atomic_load_i64':
            if len(args) != 3 or ast.literal_eval(args[2]) != 'relaxed':
                raise extract.Unsupported(node, 'unsupported refcount atomic load')
            t = self.temporary()
            return self.place(args[0], args[1], env, lambda p, o: f'bind(load_i64(m, {p}, {o}), lambda m: lambda {t}: {then(t)})')
        if name == 'atomic_rmw_i64':
            if len(args) != 5 or ast.literal_eval(args[0]) != 'add' or self.literal(args[2]) != 0 or ast.literal_eval(args[4]) != 'relaxed':
                raise extract.Unsupported(node, 'unsupported refcount atomic RMW')
            delta = self.literal(args[3])
            if delta is None or not 0 <= delta <= 9223372036854775807:
                raise extract.Unsupported(node, 'unsupported refcount add amount')
            t = self.temporary()
            return self.value(args[1], env, 'Ptr', lambda p: f'bind(relaxed_add_old(m, {p}, {delta}), lambda m: lambda {t}: {then(t)})')
        return super().call(node, env, then)


def functions(tree):
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def typed(node, exported, result):
    if len(node.args.args) != (0 if node.name == '_refcount_provenance_probe_enabled' else 1) or any((node.args.posonlyargs, node.args.kwonlyargs, node.args.vararg, node.args.kwarg, node.args.defaults)):
        raise ValueError('unsupported described copy helper signature: ' + node.name)
    if [normalized(d) for d in node.decorator_list] != ([expression(f'c_abi_export({node.name!r})')] if exported else []):
        raise ValueError('unsupported described copy helper export: ' + node.name)
    if node.returns is None or normalized(node.returns) != expression(result):
        raise ValueError('unsupported described copy helper result: ' + node.name)
    if any(a.annotation is not None for a in node.args.args):
        raise ValueError('unsupported described copy parameter annotations: ' + node.name)
    if result == 'int':
        node.returns = ast.Name(id='i64', ctx=ast.Load())
    for statement in ast.walk(node):
        if isinstance(statement, ast.AnnAssign) and isinstance(statement.annotation, ast.Name) and statement.annotation.id == 'int':
            statement.annotation = ast.Name(id='i64', ctx=ast.Load())
    return node


def translate(objects=OBJECTS, kernel=KERNEL, abi=ABI):
    obj = ast.parse(Path(objects).read_text())
    ker = ast.parse(Path(kernel).read_text())
    constants = ast.parse(Path(abi).read_text())
    validate_bindings(obj)
    expected = {name: ('pcc.unsafe', name) for name in ('atomic_rmw_i64', 'atomic_load_i64', 'load_i64', 'is_tagged_int', 'store_i64')}
    expected.update({name: ('pcc.runtime.py.py_abi_constants', name) for name in CONSTANTS})
    expected.update({name: ('function', name) for name in ('py_incref', '_py_incref_checked_tail', '_refcount_provenance_probe_enabled')})
    expected['pcc_refcount_incref'] = ('other', 'pcc_refcount_incref')
    expected.update({name: ('pcc.extern', name) for name in ('extern', 'c_ptr', 'c_int64')})
    validate_bindings(obj, expected)
    extern_binding = ast.parse('pcc_refcount_incref = extern("pcc_refcount_incref", (c_ptr,), c_int64)').body[0]
    if sum(normalized(node) == normalized(extern_binding) for node in obj.body) != 1:
        raise ValueError('unsupported described copy refcount extern')
    validate_bindings(ker, {'ptr_is_null': ('pcc.unsafe', 'ptr_is_null'), 'atomic_rmw_i64': ('pcc.unsafe', 'atomic_rmw_i64'),
                           'c_abi_export': ('pcc.extern', 'c_abi_export'), 'pcc_refcount_incref': ('function', 'pcc_refcount_incref')})
    validate_bindings(constants, {name: ('other', name) for name in CONSTANTS})
    values = {}
    for name in CONSTANTS:
        matches = [node.value for node in constants.body if isinstance(node, ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id==name]
        if len(matches)!=1 or not isinstance(matches[0], ast.Constant) or type(matches[0].value) is not int:
            raise ValueError('unsupported described copy ABI constant: ' + name)
        values[name] = matches[0].value
    module = extract.Module(); module.constants = values
    objs, kernels = functions(obj), functions(ker)
    # The short way of the only thread counts the same: lone_store.py.
    objs['py_incref'] = without(objs['py_incref'], extract_lone_store.SHORT_COUNT)
    nodes = [typed(kernels['pcc_refcount_incref'], True, 'int'),
             typed(objs['_refcount_provenance_probe_enabled'], False, 'int'),
             typed(objs['_py_incref_checked_tail'], False, 'None'),
             typed(objs['py_incref'], True, 'None'),
             project(objs['pcc_gc_root_copy_local'], 'root_copy_described', False, copy_success=True)]
    fingerprints = []
    for node in nodes:
        if ast.get_docstring(node) is not None:
            node.body = node.body[1:]
        fingerprints.append(f'{node.name}: {hashlib.sha256(normalized(node).encode()).hexdigest()}')
        CopyFunction(module, node).write()
    globals_text = ''.join(f'\nGlobal({number}) is {name}.' for name, number in module.globals.items())
    header = '''"""Actual private-root copy/refcount chain, generated by extract_described_copy.

Unknown helper paths are Fault. The relaxed add is one modeled read/modify/
write under stable, nonnegative, signed-64-bit-bounded count premises. It
returns the OLD value (the real kernel adds one to obtain its result).
Projected AST fingerprints and actual ABI constants:
''' + '\n'.join(fingerprints) + '\n' + '\n'.join(f'{name} = {value}' for name, value in values.items()) + globals_text + '''
"""
from __future__ import annotations

from pcc.proof.memory import (Bits, Count, Done, Fault, Global, Link, Memory, Null, Out, Ptr, World, bind, flags_and, flags_zero, is_null, is_tagged, load_i32, load_i64, load_number, load_ptr, same_ptr, store)
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Int, Nat, nonneg


def relaxed_add_old(m: Memory, p: Ptr, delta: Nat) -> Out[Int]:
    return bind(load_i64(m, p, 0), lambda m: lambda old: (
        bind(store(m, p, 0, Count(old + nonneg(delta))), lambda m: lambda _: Done(m, old))
        if nonneg(0) <= old and old + nonneg(delta) <= nonneg(9223372036854775807) else Fault()))


'''
    return header + '\n\n'.join(module.lines)


if __name__ == '__main__':
    sys.stdout.write(translate())
