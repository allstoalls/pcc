"""Use the collector extractor on the real private-root move fast path.

The source guards and configured/no-log branch are translated from py_obj.py.
Outside paths are Fault (not an assertion that the runtime aborts). For copy
only the failure exits are translated; successful copy requires a separate
bridge to the real py_incref path. Registered, valid private slots, stable
configuration, nonmoving collection observing roots at stops, and absence
of concurrent mutation of these two slots are premises, not proved here.
"""
from __future__ import annotations
import ast
import hashlib
from pathlib import Path
import sys
from pcc.proof import extract

SOURCE = Path(extract.RUNTIME) / 'py_obj.py'
GATE = "load_i32(global_addr('pcc_gc_config_initialized'), 0) != 0 and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0"
OCCUPIED = 'ptr_is_null(load_ptr(destination, 0)) == 0'


def normalized(node):
    return ast.dump(node, include_attributes=False)


def expression(text):
    return normalized(ast.parse(text, mode='eval').body)


def find_gate(body, text):
    matches = [i for i, node in enumerate(body) if isinstance(node, ast.If) and normalized(node.test) == expression(text)]
    if len(matches) != 1 or body[matches[0]].orelse:
        raise ValueError('unsupported root transfer guard: ' + text)
    return matches[0]


def fault():
    # Existing extractor's OUTSIDE operation becomes Fault; unmodeled.
    return ast.parse('pcc_platform_abort()').body[0]


def project(node, name, copy_failure, *, copy_success=False):
    is_copy = copy_failure or copy_success
    expected = ['destination', 'source'] + (['source_borrowed'] if is_copy else [])
    if ([arg.arg for arg in node.args.args] != expected or node.args.posonlyargs
            or node.args.kwonlyargs or node.args.vararg or node.args.kwarg or node.args.defaults
            or node.returns is None or normalized(node.returns) != expression('int')
            or [normalized(d) for d in node.decorator_list] != [expression(f'c_abi_export({node.name!r})')]):
        raise ValueError('unsupported root transfer signature: ' + node.name)
    if any(arg.annotation is not None for arg in node.args.args[:2]):
        raise ValueError('unsupported root transfer pointer annotations')
    if is_copy:
        arg = node.args.args[2]
        if arg.annotation is None or normalized(arg.annotation) != expression('int'):
            raise ValueError('unsupported root transfer copy annotation')
        arg.annotation = ast.Name(id='i64', ctx=ast.Load())
    body = node.body[1:] if ast.get_docstring(node) is not None else node.body
    gate = find_gate(body, GATE)
    node.body = body[:gate+1] + [fault()]
    if copy_failure:
        branch = node.body[gate]
        occupied = find_gate(branch.body, OCCUPIED)
        branch.body = branch.body[:occupied+1] + [fault()]
    node.name = name
    node.returns = ast.Name(id='i64', ctx=ast.Load())
    node.decorator_list = []
    return node


def validate_bindings(tree, expected=None):
    # The shared extractor assigns meaning to these primitive names. Refuse
    # aliases/rebindings instead of interpreting a different implementation.
    if expected is None:
        expected = {name: ('pcc.unsafe', name) for name in (
            'global_addr', 'load_i32', 'load_ptr', 'null', 'ptr_eq', 'ptr_is_null', 'store_ptr',
        )}
        expected['c_abi_export'] = ('pcc.extern', 'c_abi_export')
        expected['pcc_gc_root_move'] = ('function', 'pcc_gc_root_move')
        expected['pcc_gc_root_copy_local'] = ('function', 'pcc_gc_root_copy_local')
    seen = {name: [] for name in expected}
    for statement in tree.body:
        if isinstance(statement, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            if statement.name in seen:
                seen[statement.name].append(('function' if isinstance(statement, ast.FunctionDef) else 'other', statement.name))
            continue
        for node in ast.walk(statement):
            if isinstance(node, ast.ImportFrom):
                for name in node.names:
                    if name.name == '*':
                        raise ValueError('unsupported root transfer wildcard import')
                    key = name.asname or name.name
                    if key in seen:
                        seen[key].append((node.module if not node.level else None, name.name))
            elif isinstance(node, ast.Import):
                for name in node.names:
                    key = name.asname or name.name.split('.')[0]
                    if key in seen:
                        seen[key].append(('other', name.name))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)) and node.id in seen:
                seen[node.id].append(('other' if isinstance(node.ctx, ast.Store) else 'delete', node.id))
            elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name in seen:
                seen[node.name].append(('capture', node.name))
            elif isinstance(node, ast.MatchMapping) and node.rest in seen:
                seen[node.rest].append(('capture', node.rest))
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and node.name in seen:
                seen[node.name].append(('other', node.name))
    if any(seen[name] != [binding] for name, binding in expected.items()):
        raise ValueError('unsupported root transfer primitive binding')


def translate(source=SOURCE):
    module = extract.Module()
    tree = ast.parse(Path(source).read_text(encoding='utf-8'))
    validate_bindings(tree)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    fingerprints = []
    for original, name, copy_failure in (
        ('pcc_gc_root_move', 'root_move_fast', False),
        ('pcc_gc_root_copy_local', 'root_copy_failure', True),
    ):
        node = project(functions[original], name, copy_failure)
        fingerprints.append(f'{original}: {hashlib.sha256(normalized(node).encode()).hexdigest()}')
        extract.Function(module, node).write()
    globals_text = ''.join(f'\nGlobal({number}) is {name}.' for name, number in module.globals.items())
    header = '''"""Private-root move and copy failure, translated from real py_obj.py.

Generated by python -m pcc.proof.extract_root_transfer; edit source or translator.
Fault marks the intentionally unmodeled slow path and successful copy.
SHA256 of projected ASTs (inert comments/docstrings excluded):
''' + '\n'.join(fingerprints) + globals_text + '''
"""
from __future__ import annotations

from pcc.proof.memory import Done, Fault, Global, Link, Memory, Null, Out, Ptr, World, bind, flags_zero, is_null, load_i32, load_ptr, same_ptr, store
from pcc.proof.runtime import Int, nonneg


'''
    return header + '\n\n'.join(module.lines)


if __name__ == '__main__':
    sys.stdout.write(translate())
