"""Project the fixed FUNC/FILE visitor and disposal maps from the real source.

Unlike described layouts, these two builtins have fixed offsets. This is an
address/role and cursor trace, not a proof of allocation, callback effects,
tracking admission, thread safety, or reclamation. Assume a live non-tagged
owner with a readable header and its full extent, a valid visitor/state, and
that the callback preserves the selected layout. Normalize the signed cursor
and positive limit to naturals only after the actual entry guards. Every
successful iteration increments both cursor and examined, and the fixed
nonnegative total bounds those increments. A zero fuel corresponds to no
remaining budget inside the loop, not entry with an invalid zero limit.
The whole wrapper supplies the literal original limit; its projected trace
uses min(limit, total) because it starts at cursor/ examined zero, increments
each exactly once, and has no callback or other slot action after cursor
reaches the finite total. Extract and expose the actual wrapper limit too.
The counts must remain bounded by physical fixed extents, so this reduction
does not ask the proof kernel to unfold an enormous signed-limit numeral.

The small translator reads the actual selected branches, their slot roles,
offset expressions, totals, wrapper budget, and independent release accesses.
A normalized AST lock covers control flow and data provenance not translated
into terms. Changing these statements requires reviewing the projection, not
changing a theorem's expected answer. Deliberately supported numeric data
changes are re-extracted and checked against independent claims instead.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SLOTS = 'runtime/py/freestanding_gc_object_slots.py'
FUNC = 'runtime/py/py_func.py'
FILE = 'runtime/py/py_file.py'
LAYERS = 'runtime/py/py_file_layers.py'
DEALLOC = 'runtime/py/py_obj_dealloc.py'
ATTRS = 'runtime/py/py_obj_ops_dispatch.py'
CODE = 'runtime/py/py_code_object.py'
DESCRIPTOR = 'frontends/python/codegen/code_descriptors.py'
LOWERING = 'frontends/python/codegen/user_function_lowering.py'
CEXT = 'runtime/py/py_capi_type_runtime.py'
ABI = 'frontends/python/codegen/freestanding_abi_constants.py'
RUNTIME_ABI = 'runtime/py/py_abi_constants.py'
# Exact source owners for raw definition provenance and initialized owning
# words. That a file is registered and closed once is file_retirement.py.
OWNERS = {
    FUNC: ('_func_new', 'py_func_init_metadata_slots', '_func_init_metadata',
           'py_dealloc_func', 'py_func_redefine', 'py_func_new_static_def'),
    FILE: ('_file_open_body', 'py_file_finalize_pending', 'py_file_finalize', '_file_close'),
    LAYERS: ('_new_lower', 'pcc_file_layer', 'pcc_file_dict'),
    DEALLOC: ('py_dealloc_file',),
    ATTRS: ('_func_member_dict', '_func_attribute_dict'),
    CODE: ('py_func_definition', 'py_code_of', 'py_func_set_code', 'py_func_from_code'),
    DESCRIPTOR: ('code_descriptor', 'code_descriptor_pointer'),
    CEXT: ('pcc_capi_is_cext_type_tag',),
}


class Unsupported(ValueError):
    pass


def require(ok, what):
    if not ok:
        raise Unsupported('unsupported fixed-owner source: ' + what)


def normalized(node):
    if isinstance(node, (ast.Module, ast.FunctionDef)) and ast.get_docstring(node) is not None:
        node.body = node.body[1:]
    return node


def digest(node):
    return hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()


def module(root, name, overrides):
    source = overrides[name] if name in overrides else (root / name).read_text(encoding='utf-8')
    return normalized(ast.parse(source))


def function(tree, name):
    matches = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    require(len(matches) == 1, name)
    return normalized(matches[0])


def if_case(node, text):
    matches = [part for part in ast.walk(node) if isinstance(part, ast.If) and ast.unparse(part.test) == text]
    require(len(matches) == 1, text)
    return matches[0]


def integer(node):
    require(isinstance(node, ast.Constant) and type(node.value) is int and 0 <= node.value <= 9223372036854775807, 'integer')
    return node.value


def mask(parent, index):
    value = integer(parent[index])
    parent[index] = ast.Constant(0)
    return value


def nat_expression(node):
    if isinstance(node, ast.Constant):
        return str(integer(node))
    if isinstance(node, ast.Name) and node.id == 'cursor':
        return 'cursor'
    if isinstance(node, ast.BinOp) and type(node.op) in (ast.Add, ast.Mult):
        op = '+' if isinstance(node.op, ast.Add) else '*'
        return '(' + nat_expression(node.left) + ' ' + op + ' ' + nat_expression(node.right) + ')'
    raise Unsupported('unsupported fixed-owner source: slot offset expression')


def direct_rows(case):
    rows = []
    for statement in case.body[:-1]:
        require(isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call), 'fixed row')
        call = statement.value
        require(ast.unparse(call.func) == '_visit_slot' and len(call.args) == 5, 'fixed callback')
        require([ast.unparse(call.args[i]) for i in (0, 3, 4)] == ['o', 'visitor', 'context'], 'fixed callback arguments')
        rows.append((mask(call.args, 1), mask(call.args, 2)))
    require(ast.unparse(case.body[-1]) == 'return 1', 'handled return')
    return rows


def total(case):
    assignments = [stmt for stmt in case.body if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == 'total']
    require(len(assignments) == 1, 'selected total')
    stmt = assignments[0]
    count = integer(stmt.value)
    stmt.value = ast.Constant(0)
    return count


def offset_expression(body):
    require(len(body) == 1, 'slot offset case')
    stmt = body[0]
    if isinstance(stmt, ast.Assign):
        require(len(stmt.targets) == 1 and ast.unparse(stmt.targets[0]) == 'slot_offset', 'slot offset assignment')
        answer = nat_expression(stmt.value)
        stmt.value = ast.Constant(0)
        return answer
    if isinstance(stmt, ast.If):
        test = stmt.test
        require(isinstance(test, ast.Compare) and isinstance(test.left, ast.Name) and test.left.id == 'cursor'
                and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq), 'slot ordinal selection')
        ordinal = integer(test.comparators[0])
        return f'({offset_expression(stmt.body)} if cursor == {ordinal} else {offset_expression(stmt.orelse)})'
    raise Unsupported('unsupported fixed-owner source: slot offset control flow')


def load_offset(node):
    require(isinstance(node, ast.Call) and ast.unparse(node.func) == 'pcc_gc_load_ptr' and len(node.args) == 2
            and ast.unparse(node.args[0]) == 'o', 'release load')
    place = node.args[1]
    require(isinstance(place, ast.Call) and ast.unparse(place.func) == 'ptr_add'
            and len(place.args) == 2 and ast.unparse(place.args[0]) == 'o', 'release place')
    return mask(place.args, 1)


def release_rows(node, loaded):
    # The source lock preserves all guards and the final storage release.
    # Extract each actual decref and the actual slot that supplied it.
    locations = {}
    if loaded:
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call) and ast.unparse(stmt.value.func) == 'pcc_gc_load_ptr':
                require(len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name), 'release variable')
                locations[stmt.targets[0].id] = load_offset(stmt.value)
    rows = []
    # ast.walk is breadth-first, not release order; walk each statement's
    # subtree in textual order, with the one guarded decref as a statement.
    decrefs = sorted((n for n in ast.walk(node) if isinstance(n, ast.Call) and ast.unparse(n.func) == 'py_decref'), key=lambda n: (n.lineno, n.col_offset))
    for call in decrefs:
        require(len(call.args) == 1, 'release decref')
        if loaded:
            require(isinstance(call.args[0], ast.Name) and call.args[0].id in locations, 'release binding')
            rows.append(locations[call.args[0].id])
        else:
            rows.append(load_offset(call.args[0]))
    return rows


def list_term(rows, form):
    result = 'Nil()'
    for row in reversed(rows):
        result = f'Cons({form(row)}, {result})'
    return result


def project(root=ROOT, overrides=None):
    overrides = {} if overrides is None else overrides
    tree = module(root, SLOTS, overrides)
    whole = function(tree, 'pcc_gc_visit_object_slots')
    direct = function(tree, '_visit_fixed_owner_slots')
    sliced = function(tree, 'pcc_gc_visit_object_slots_slice')
    wrapper = [n for n in ast.walk(whole) if isinstance(n, ast.Call) and ast.unparse(n.func) == 'pcc_gc_visit_object_slots_slice']
    require(len(wrapper) == 1, 'whole wrapper')
    bound = mask(wrapper[0].args, 2)
    roles = [n for n in ast.walk(sliced) if isinstance(n, ast.AnnAssign) and ast.unparse(n.target) == 'role']
    require(len(roles) == 1, 'slice default role')
    role = integer(roles[0].value)
    roles[0].value = ast.Constant(0)
    data = {}
    for kind, family, release_file, release_fn in (('func', 7, FUNC, 'py_dealloc_func'), ('file', 23, DEALLOC, 'py_dealloc_file')):
        tag = f"tag == abi_constant('object.type.{kind}')"
        rows = direct_rows(if_case(direct, tag))
        count = total(if_case(sliced, tag))
        require(count <= 16, "fixed total exceeds the reviewed object extent")
        offset = offset_expression(if_case(sliced, f'family == {family}').body)
        release_tree = module(root, release_file, overrides)
        release = function(release_tree, release_fn)
        dealloc = release_rows(release, kind == 'func')
        data[kind] = (rows, count, offset, role, dealloc, digest(release))
    # The raw tag dispatch includes pointer-free/C-extension checks ahead of
    # these families: lock the ABI type constants and actual CEXT predicate.
    # Registered extension count is now read with acquire semantics. The
    # builtin tag offset is still negative independently of that snapshot.
    abi_tree = module(root, ABI, overrides)
    values = [n for n in abi_tree.body if isinstance(n, ast.AnnAssign) and ast.unparse(n.target) == 'ABI_CONSTANTS']
    require(len(values) == 1, 'ABI table')
    abi = ast.literal_eval(values[0].value)
    tag_map = {k: v for k, v in abi.items() if k.startswith('object.type.') or k == 'object.header.type_tag_offset'}
    require(0 <= tag_map['object.type.func'] < tag_map['object.type.user_class_start'] <= tag_map['object.type.cext_tag_base'] and
            0 <= tag_map['object.type.file'] < tag_map['object.type.user_class_start'], 'builtin tag range')
    constants_tree = module(root, RUNTIME_ABI, overrides)
    constants = {ast.unparse(n.targets[0]): n.value for n in constants_tree.body if isinstance(n, ast.Assign) and len(n.targets) == 1}
    for key, name in (('object.type.func','PY_TYPE_FUNC'), ('object.type.file','PY_TYPE_FILE'),
                      ('object.type.cext_tag_base','PY_TYPE_CEXT_TAG_BASE')):
        require(integer(constants[name]) == tag_map[key], 'ABI tag agreement')
    locks = {'slots declarations': digest(ast.Module(body=[n for n in tree.body if not isinstance(n, ast.FunctionDef)], type_ignores=[])),
             'tag table': hashlib.sha256(repr(sorted(tag_map.items())).encode()).hexdigest()}
    for name in ('_visit_slot','_has_no_pointer_slots','_visit_fixed_owner_slots','pcc_gc_visit_object_slots_slice','pcc_gc_visit_object_slots'):
        locks[name] = digest(function(tree, name))
    for path, names in OWNERS.items():
        owner = module(root, path, overrides)
        for name in names:
            locks[path + ':' + name] = (
                data['func'][5] if name == 'py_dealloc_func' else data['file'][5] if name == 'py_dealloc_file' else digest(function(owner, name)))
    for path, names in ((FUNC, ('_FUNC_DEFINITION_OFFSET',)),
                        (CODE, ('_FUNC_DEFINITION','CODE_OBJECT')),
                        (FILE, ('_FILE_SIZE','_FILE_OPENED','_FILE_LOWER','_FILE_DICT')),
                        (LAYERS, ('_FILE_SIZE','_OPENED','_LOWER','_DICT')),
                        (DESCRIPTOR, ('_PREFIX','_RUNTIME_WORDS','_CSTR'))):
        declarations = module(root, path, overrides)
        for name in names:
            match = [n for n in declarations.body if isinstance(n, ast.Assign) and len(n.targets) == 1 and ast.unparse(n.targets[0]) == name]
            require(len(match) == 1, name)
            locks[path + ':' + name] = digest(match[0])
    lowering = module(root, LOWERING, overrides)
    mixins = [n for n in lowering.body if isinstance(n, ast.ClassDef) and n.name == 'UserFunctionLoweringMixin']
    require(len(mixins) == 1, 'callable codegen owner')
    for name in ('_finish_native_callable_metadata', '_emit_rooted_native_callable'):
        locks[LOWERING + ':' + name] = digest(function(mixins[0], name))
    return data, bound, locks


LOCKS = {'_has_no_pointer_slots': '3d3f8b4f7190daf3e0aa656de04aabe21a4f7a18bcaed649e7f1898776cea7ca',
 '_visit_fixed_owner_slots': 'fbc77840d337aebc15030287df087844c499e323abddc3d2535d4b13d5b1dd68',
 '_visit_slot': 'ecd6ae9f3e1ca9c43538230dbed142514662fb84a9a01e11cc1467e45aee87bc',
 'frontends/python/codegen/code_descriptors.py:_CSTR': '1960f31af9475fc97d60ac8a0994d34bf66f8c416a877b50cd0ad34524cde9f3',
 'frontends/python/codegen/code_descriptors.py:_PREFIX': 'b15ec96ab8665ae42f3788d7b206018801c9246df11e7b8a97f1f51b62b0d4ec',
 'frontends/python/codegen/code_descriptors.py:_RUNTIME_WORDS': '923a07f13ae1e967da5bb8f7c12ad4e8d18602d43e62ed42cbc75c81178d6da9',
 'frontends/python/codegen/code_descriptors.py:code_descriptor': '4a80b63fdeabcf80eb85b540ee7dc1ecac2946952d9936a493e48e9cd8754ffa',
 'frontends/python/codegen/code_descriptors.py:code_descriptor_pointer': 'f417d13c2aa3033cf318bb0dbf48e1f6cdec073b5d60d2862b604bcbc8b0b594',
 'frontends/python/codegen/user_function_lowering.py:_emit_rooted_native_callable': '08891b920911d576356d97262bd988367bed836aedaac037ded92ca184bce8fa',
 'frontends/python/codegen/user_function_lowering.py:_finish_native_callable_metadata': '3c18defccad4915cd32a4ef379e5a9f17348a81e35fb466eef19d556c6db71c0',
 'pcc_gc_visit_object_slots': '345ba2ac7a9a1778723d4c80cc7190d6e74f294a62897df4b997beecad3f0add',
 'pcc_gc_visit_object_slots_slice': 'db9329acecddfb43c1236e55e12ac0b90d382637423e7cb9e48687682189ab1e',
 'runtime/py/py_capi_type_runtime.py:pcc_capi_is_cext_type_tag': '72729bbc8a38a38e34081b8b45a5c1f59b09228ed257a13e81d157fd2d7dfe7b',
 'runtime/py/py_code_object.py:CODE_OBJECT': '270f20035ff2a2dc283136cd7794773410ad9544df2dde097b7fba7a75d06497',
 'runtime/py/py_code_object.py:_FUNC_DEFINITION': 'f158980b0a24503f8d96a301057a43b8ea9023f8cd2c4cb923f741f1388c17eb',
 'runtime/py/py_code_object.py:py_code_of': 'a2ca9aaea2bcfafe20d67f297ff67074407ec48226b6d057ed31694f0a19283d',
 'runtime/py/py_code_object.py:py_func_definition': 'c21ea2024838912c38251bc6a88f7776f262c848add0fce3cf1f1ef71f3e7c6b',
 'runtime/py/py_code_object.py:py_func_from_code': '1ff4702642910d78b0621389f26c43e60dd65bd713056b4d69a169066be7c353',
 'runtime/py/py_code_object.py:py_func_set_code': 'cfae4763a0903fec55f4304a968c6b334b5b558d812eea469f30e6dc8b4f0f17',
 'runtime/py/py_file.py:_FILE_DICT': '5af720c8144bb39bff5571bed2b6c7a93a3410acd68ecd51490ffaa8a269e349',
 'runtime/py/py_file.py:_FILE_LOWER': '15b365a5ea93b451d5006ea42b55cc852a12c61b886b012ea28a5157c223fef0',
 'runtime/py/py_file.py:_FILE_OPENED': '963929385eb93ff182ee52adef9f958aded2d876f4aa8809de105d65f21c2a76',
 'runtime/py/py_file.py:_FILE_SIZE': '027653fde22d41752dd1c198a7744300d03e0d42001e46d55167033eddac352f',
 'runtime/py/py_file.py:_file_open_body': '6d4c46ea0c182f21701598f89c858d1d6f0264f333957b0da5ae72faf8776651',
 'runtime/py/py_file.py:_file_close': 'e919de93721aa3f32a4d0f0c3bb184e8b3c80b9bee84a5935358470599dbec59',
 'runtime/py/py_file.py:py_file_finalize': '230ef629e59ef3a645f6192ee16992352e3ccfc95a9161979defe1ea94bb1b64',
 'runtime/py/py_file.py:py_file_finalize_pending': '2e1047155456d504e9702e82729bb1be8eb3b97b46afe09576e724482e74b430',
 'runtime/py/py_file_layers.py:_DICT': '5e18fb2d4da9e9c6410db0fb427bcdaa899254835d0e2c39ffdbf692692797a9',
 'runtime/py/py_file_layers.py:_FILE_SIZE': '027653fde22d41752dd1c198a7744300d03e0d42001e46d55167033eddac352f',
 'runtime/py/py_file_layers.py:_LOWER': 'cdc31d1bc37979b0b67d0152d8e599b57db763868ef35dc4bc943bdf974ce4e1',
 'runtime/py/py_file_layers.py:_OPENED': 'f7ddd09e11fdf1a845b20a25993abde8e9b5c0a376de8762d67056a0c92a4a10',
 'runtime/py/py_file_layers.py:_new_lower': '7a6ab996aad9e968401f3280c83470a9a9ee39a922068644513daf9b736aa981',
 'runtime/py/py_file_layers.py:pcc_file_dict': '7347c0dfab0d70994ab1dd911bde25114dd076d0ffe2322feb985a13a137b2a4',
 'runtime/py/py_file_layers.py:pcc_file_layer': '58a4df3b04174eb87458c53cfe6d5a004b7482b5aac9dfb580d3eb52e623041d',
 'runtime/py/py_func.py:_FUNC_DEFINITION_OFFSET': '2eee6da3e3f75a6c7c276aa1676c0810626c73233c864141027f7711011705ac',
 'runtime/py/py_func.py:_func_init_metadata': 'ec44df5254a128279300232adf869e50ed61b11702709011cf154f17fb9a8f5e',
 'runtime/py/py_func.py:_func_new': '08052225466118a28d18b7c63405580913101d7c6f9cafe525f15b8d2762314e',
 'runtime/py/py_func.py:py_dealloc_func': 'f1ac7fda09bcd4a6ac684705b4f8661fd695fd5b53c7926775141088dbe45ff3',
 'runtime/py/py_func.py:py_func_init_metadata_slots': '6e07e10640476de5460b2878a980677369431b97fd02a446cd270d3fdb6aa378',
 'runtime/py/py_func.py:py_func_new_static_def': '394f31567a0552228f4a7517d8e314e355146a671c7be2e871ea00b4bbc3c3b8',
 'runtime/py/py_func.py:py_func_redefine': '7c9bae1f0c8a996a464d976b96a5aee59eed510dd07b3f9ebe722a0324151845',
 'runtime/py/py_obj_dealloc.py:py_dealloc_file': '88a7d4fc4f10364396ce18db9f2e3f4efab60ff603e591cc18bb8c5405fc62c8',
 'runtime/py/py_obj_ops_dispatch.py:_func_attribute_dict': 'ada6f677b59db56eceb9f44b382c4a31b220fe226652ccf7e6ba1262f1369f57',
 'runtime/py/py_obj_ops_dispatch.py:_func_member_dict': '2eaa557589142b43f25be3d6aa99f2d169febfa22a6940c0b3f1d6edf790feb6',
 # With the extern of the read-only edge walk, which goes through the same slice.
 'slots declarations': '25f269a175d292667a3ec8166f5f4cda168abd763373e240981f20f17cd5b582',
 'tag table': '764482aeb6cf5bb2419d96f12c547644b1608ef7bb814f1f3418c3339efeba79'}


def translate(root=ROOT, overrides=None):
    data, bound, locks = project(root, overrides)
    require(locks == LOCKS, 'changed control, ABI or owner: ' + ', '.join(k for k in locks if locks[k] != LOCKS.get(k)))
    out = [HEADER, f'def whole_limit() -> Nat:\n    return {bound}\n']
    for kind, (rows, count, offset, role, releases, _) in data.items():
        out += [f'def {kind}_total() -> Nat:\n    return {count}\n',
                f'def {kind}_offset(cursor: Nat) -> Nat:\n    return {offset}\n',
                f'def {kind}_role() -> Nat:\n    return {role}\n',
                f'def {kind}_fixed(owner: Nat) -> List[Slot]:\n    return ' + list_term(rows, lambda r: f'Field(At(owner, {r[0]}), nonneg({r[1]}))') + '\n',
                f'def {kind}_released() -> List[Nat]:\n    return ' + list_term(releases, str) + '\n',
                f'def {kind}_whole(owner: Nat) -> List[Slot]:\n    return visits({kind}_offset, {kind}_role(), owner, {kind}_total(), 0, {min(bound, count)})\n']
    return '\n\n'.join(out)


HEADER = '''"""Fixed builtin slot walks and release maps projected from the runtime.

Generated by python -m pcc.proof.extract_fixed_owner_slots. Do not edit.
See the translator's precise domain and non-claims.
"""
from __future__ import annotations
from pcc.proof.memory import At, Field, Slot
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Fn, Int, Nat, nonneg, negsuc


def visits(offset: Fn[Nat, Nat], role: Nat, owner: Nat, total: Nat, cursor: Nat, budget: Nat) -> List[Slot]:
    match budget:
        case 0:
            return Nil()
        case _:
            return Cons(Field(At(owner, offset(cursor)), nonneg(role)), visits(offset, role, owner, total, cursor + 1, budget - 1)) if cursor < total else Nil()


def examined(total: Nat, cursor: Nat, budget: Nat) -> Nat:
    match budget:
        case 0:
            return 0
        case _:
            return examined(total, cursor + 1, budget - 1) + 1 if cursor < total else 0


def next_cursor(total: Nat, cursor: Nat, budget: Nat) -> Int:
    after = cursor + examined(total, cursor, budget)
    return nonneg(after) if after < total else negsuc(0)
'''.rstrip() + '\n'


if __name__ == '__main__':
    sys.stdout.write(translate())
