"""Project who owns an operand and a rebound slot from the code generator.

``operand_can_lose_its_owner`` first leaves out what holds no reference, then
decides for a module global and for a local. ``_emit_release_owned_local_if_
flagged`` empties a slot before a borrowed value is stored there and answers
whether the slot still owns its object. ``name_keeps_operand`` decides which
name's own slot an operation reads its operand from. This translator reads the
decisions and the three answers from the source. Digests cover the rest of these
functions, the places that act on them and the runtime's calls of a getter and
of special methods, which always hold their operands. After a change there, review the
projection and run this module with ``--locks``.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys

CODEGEN = Path(__file__).resolve().parents[1] / 'frontends/python/codegen'
SPECIAL = '../../../runtime/py/py_class_special.py'
FUNCTIONS = (
    ('operand_owner.py', 'operand_can_lose_its_owner'),
    ('operand_owner.py', 'own_operand'),
    ('call_object_lowering.py', 'name_keeps_operand'),
    ('call_object_lowering.py', '_slot_call_name_operand'),
    ('call_object_lowering.py', '_slot_call_only_reads'),
    ('call_object_lowering.py', '_emit_slot_call_operand'),
    ('call_object_lowering.py', '_release_slot_call_roots'),
    ('unary_call_lowering.py', '_own_abi_argument'),
    ('ownership_lowering.py', '_emit_release_owned_local_if_flagged'),
    ('stmt_misc_lowering.py', '_walrus_replaced_owner_flag'),
    ('stmt_misc_lowering.py', '_store_walrus_single_target'),
    (SPECIAL, '_protocol_vector_call'),
    (SPECIAL, 'py_instances_binary_function'),
    (SPECIAL, 'py_instance_call_borrowed_roots'),
)
HOLDERS = {
    '_protocol_vector_call': ('py_func_try_vector_call_method_roots', {'receiver', 'arg0', 'arg1'}),
    'py_instances_binary_function': ('_binary_function_calls', {'a', 'b'}),
}
GETTER = '../../../runtime/py/py_class.py'
TERMS = {'callee': 'callee', 'bool(active)': 'active'}


class Unsupported(ValueError):
    pass


def require(ok, what):
    if not ok:
        raise Unsupported('unsupported operand owner source: ' + what)


def term(node):
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and len(node.values) == 2:
        return f'bor({term(node.values[0])}, {term(node.values[1])})'
    text = ast.unparse(node)
    require(text in TERMS, 'term ' + text)
    return TERMS[text]


def read(sources=None):
    functions = {}
    for file, name in FUNCTIONS:
        text = sources[file] if sources else (CODEGEN / file).read_text(encoding='utf-8')
        found = [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.FunctionDef) and node.name == name]
        require(len(found) == 1, name)
        functions[name] = found[0]
    text = sources[GETTER] if sources else (CODEGEN / GETTER).read_text(encoding='utf-8')
    found = [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.If) and any(
        ast.unparse(item) == 'vector_result = py_func_try_vector_call_method(fget, obj, null(), handled)'
        for item in node.body)]
    require(len(found) == 1, 'call of a getter')
    functions['call of a getter'] = found[0]
    return functions


def held(function, callee, operands):
    """One reference to each operand is taken before the only call of
    ``callee`` and given back after it, whatever the call answers."""
    steps = []
    for node in function.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            name = ast.unparse(node.value.func)
            if name in ('py_incref', 'py_decref'):
                steps.append((name, ast.unparse(node.value.args[0])))
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            if ast.unparse(node.value.func) == callee:
                steps.append((callee, ''))
    calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and ast.unparse(node.func) == callee]
    middle = len(operands)
    require(len(calls) == 1 and len(steps) == 2 * middle + 1 and steps[middle] == (callee, '')
            and {step for step in steps[:middle]} == {('py_incref', operand) for operand in operands}
            and {step for step in steps[middle + 1:]} == {('py_decref', operand) for operand in operands},
            'operands held by ' + function.name)


def project(sources=None):
    functions = read(sources)
    for name, (callee, operands) in HOLDERS.items():
        held(functions[name], callee, operands)
    body = functions['operand_can_lose_its_owner'].body
    shared = [node for node in body if isinstance(node, ast.If) and ast.unparse(node.test) == '_reads_module_global(host, expr)']
    require(len(shared) == 1 and isinstance(shared[0].body[-1], ast.Return), 'module global branch')
    answer = shared[0].body[-1].value
    require(isinstance(answer, ast.BoolOp) and isinstance(answer.op, ast.And), 'module global answer')
    require(all(isinstance(part, ast.UnaryOp) and isinstance(part.op, ast.Not) for part in answer.values[1:]),
            'exclusions of raw addresses')
    loop = body[-2]
    require(isinstance(loop, ast.For) and ast.unparse(loop.iter) == 'active' and len(loop.body) == 1
            and isinstance(loop.body[0], ast.If) and ast.unparse(loop.body[0].body[0]) == 'return True'
            and ast.unparse(loop.body[0].test) == '_name_is_stored_in(operand, expr.ident)'
            and ast.unparse(body[-1]) == 'return False', 'local branch')
    decided = term(answer.values[0])
    loop, end = functions['name_keeps_operand'].body[-2:]
    require(isinstance(loop, ast.For) and ast.unparse(loop.iter) == 'later' and len(loop.body) == 1
            and isinstance(loop.body[0], ast.If) and isinstance(loop.body[0].body[0], ast.Return)
            and ast.unparse(loop.body[0].test) == ('not isinstance(operand, PLAIN_OPERANDS) and '
                                                   '_name_is_stored_in(operand, expr.ident)')
            and isinstance(end, ast.Return), 'operand of a name')
    stays = [str(bool(ast.literal_eval(node.value))) for node in (loop.body[0].body[0], end)]
    answers = {}
    for node in ast.walk(functions['_emit_release_owned_local_if_flagged']):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == 'kept.add_incoming':
            value, block = node.args
            require(isinstance(value, ast.Call) and ast.unparse(value.func) == 'ir.Constant'
                    and ast.unparse(value.args[0]) == '_I1', 'answer of the release')
            answers[ast.unparse(block)] = str(bool(ast.literal_eval(value.args[1])))
    require(set(answers) == {'entry_bb', 'keep_bb', 'release_bb'}, 'paths of the release')
    locks = {name: hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()
             for name, node in functions.items()}
    return dict(answers, shared=decided, rebound=stays[0], unbound=stays[1]), locks


LOCKS = {
    'operand_can_lose_its_owner': 'e4efb68648ce585ef30c3a5065d173bf4ce94b4b9d34509fa725d4f32240fe98',
    'own_operand': 'fea2d984915a05f5c20282b94490b7621829767038a80d4d115b28fb682bcfd3',
    'name_keeps_operand': '77781a4477339dd3e2371111aea6b6de26162e5e35bdf6c4d22163eafdcc0d81',
    '_slot_call_name_operand': '83d653db0fb664d59899e02ed60524c55887a2959751dc3d35ae6077058dc239',
    '_slot_call_only_reads': 'a50ffa598afc4fd84c937930b7b17f6d80a8c7e45bfcd7b353147a0854916336',
    '_emit_slot_call_operand': 'e5774d8fbd44756ea2622fda5e1f052174e813910d6b9298f3487bc7f789170e',
    '_release_slot_call_roots': '2a58086ca4fe49ca45aeefc5b16b702d3b7f0ecb9aebb2e8a519f4d27f234fc7',
    '_own_abi_argument': '47329bc2458b768cef640c3f74a2aee52aedb0f804d7580279770f1e61683da5',
    '_emit_release_owned_local_if_flagged': '103490d6a1dfb309505f01091a26a2d0516ddec953f574d10857e1a422cecc58',
    '_walrus_replaced_owner_flag': '7830545a9da6ddedcd673517f08b3b43fa6299fe715ef1c7900ed550de7f8bad',
    '_store_walrus_single_target': '3c27e527070c03f1a47cf809da5469b5e4f8d8e9492b75a9862dac245d94da92',
    '_protocol_vector_call': 'e9f3223cbd1b85d46c1b2675364d5ad20eb8567feb9bcffd4415bacf82c69d04',
    'py_instances_binary_function': '73972cef2ab414a75a78359dcdadae77d3a7dd9b52a5eb322c391c5c6e127a88',
    'py_instance_call_borrowed_roots': 'c71dba887dbaa1549414feb9ea6837f700446996d09122acb317263021dd7d5f',
    'call of a getter': 'c31568a3e865675038e99283fab81af55bfdf2911d88f97a45443da930418af4',
}

SOURCE = '''"""Who owns an operand and a rebound slot, projected from the code generator.

Generated by python -m pcc.proof.extract_operand_owner. Do not edit.
"""
from __future__ import annotations
from pcc.proof.prelude import bor
from pcc.proof.runtime import Bool


def owns(shared: Bool, callee: Bool, active: Bool, stores: Bool) -> Bool:
    if shared:
        return {shared}
    return stores


def stays(stores: Bool) -> Bool:
    if stores:
        return {rebound}
    return {unbound}


def kept(owned: Bool, same: Bool) -> Bool:
    if owned:
        if same:
            return {keep_bb}
        return {release_bb}
    return {entry_bb}
'''


def translate(sources=None):
    terms, locks = project(sources)
    changed = [name for name in locks if locks[name] != LOCKS.get(name)]
    require(not changed, 'changed rule or use: ' + ', '.join(changed))
    return SOURCE.format(**terms)


if __name__ == '__main__':
    if sys.argv[1:] == ['--locks']:
        for name, value in project()[1].items():
            print(f"    '{name}': '{value}',")
    else:
        sys.stdout.write(translate())
