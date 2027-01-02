"""An operand outlives its call, and a rebound slot owns what its flag says."""
import ast
from pathlib import Path

import pytest

from pcc.proof import extract_operand_owner as extract
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import statements
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

RULE = 'operand_owner.py'
RELEASE = 'ownership_lowering.py'
WALRUS = 'stmt_misc_lowering.py'
ARGUMENT = 'unary_call_lowering.py'
RECEIVER = 'call_object_lowering.py'
SPECIAL = extract.SPECIAL
FILES = {name for name, _ in extract.FUNCTIONS}


def altered(file, old, new):
    sources = {name: (extract.CODEGEN / name).read_text(encoding='utf-8') for name in FILES}
    assert sources[file].count(old) == 1, (old, sources[file].count(old))
    sources[file] = sources[file].replace(old, new)
    return sources


def test_the_projection_is_current():
    assert (PROOF / 'operand_owner_source.py').read_text() == extract.translate()


def test_the_theorems_check():
    proof = str(PROOF / 'operand_owner.py')
    Session().check_file(proof)
    confirm_natively(proof)


@pytest.mark.parametrize('old,new', [
    ('def owns(shared: Bool, callee: Bool, active: Bool, stores: Bool) -> Bool:\n    if shared:\n        return bor(callee, active)',
     'def owns(shared: Bool, callee: Bool, active: Bool, stores: Bool) -> Bool:\n    if shared:\n        return callee'),
    ('return bor(callee, active)', 'return active'),
    ('    return stores', '    return False'),
    ('            return True\n        return False\n    return False', '            return False\n        return False\n    return False'),
    ('            return True\n        return False\n    return False', '            return True\n        return True\n    return False'),
    ('            return True\n        return False\n    return False', '            return True\n        return False\n    return True'),
    ('    if stores:\n        return False\n    return True', '    if stores:\n        return True\n    return True'),
])
def test_a_wrong_rule_has_no_proof(old, new):
    source = extract.translate()
    assert source.count(old) == 1, old
    session = Session()
    session._check_source('<altered rule>', 'pcc.proof.operand_owner_source', source.replace(old, new))
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.operand_owner')
    assert Path(error.value.path).name == 'operand_owner.py'


@pytest.mark.parametrize('file,old,new,term,value', [
    (RULE, '(callee or bool(active)) and not', 'callee and not', 'shared', 'callee'),
    (RULE, '(callee or bool(active)) and not', 'bool(active) and not', 'shared', 'active'),
    (RECEIVER, 'expr.ident):\n            return False\n    return True\n', 'expr.ident):\n            return True\n    return True\n', 'rebound', 'True'),
    (RELEASE, 'kept.add_incoming(ir.Constant(_I1, 1), keep_bb)', 'kept.add_incoming(ir.Constant(_I1, 0), keep_bb)', 'keep_bb', 'False'),
    (RELEASE, 'kept.add_incoming(ir.Constant(_I1, 0), release_bb)', 'kept.add_incoming(ir.Constant(_I1, 1), release_bb)', 'release_bb', 'True'),
])
def test_the_projection_reads_the_decisions(file, old, new, term, value):
    assert extract.project()[0][term] != value
    assert extract.project(altered(file, old, new))[0][term] == value


@pytest.mark.parametrize('file,old,new', [
    (RULE, '            or host._value_is_never_gc_object(value)):\n        return False', '            or active):\n        return False'),
    (RULE, "        if _name_is_stored_in(operand, expr.ident):\n            return True\n",
     "        if _name_is_stored_in(operand, expr.ident):\n            return False\n"),
    (RULE, '    host._note_owned_object_value(owned)\n', ''),
    (RULE, 'if not isinstance(operand, PLAIN_OPERANDS)]', 'if isinstance(operand, BoolExpr)]'),
    (RECEIVER, "if not isinstance(operand, PLAIN_OPERANDS) and _name_is_stored_in(operand, expr.ident):", "if _name_is_stored_in(operand, expr.ident):"),
    (RECEIVER, '        if (sources is None or sources[0][1]\n', '        if (sources is None\n'),
    (RECEIVER, '        self._slot_call_read_operands[id(sources[0][0])] = sources[0][0]\n', ''),
    (RECEIVER, '                cells.give_back(taken, output)\n', '                cells.give_back(taken)\n'),
    (RECEIVER, '            self._note_operand_end(slot)\n            emptied = operand_just_emptied(self, slot)\n', '            emptied = operand_just_emptied(self, slot)\n'),
    (RECEIVER, '            if self._value_is_never_gc_object(slot) or self._slot_call_only_reads(slot):\n                continue\n            _slot,',
     '            if self._value_is_never_gc_object(slot):\n                continue\n            _slot,'),
    (ARGUMENT, "        self._last_call_arg_owned_temp = True\n        return self._gc_retain(", "        return self._gc_retain("),
    (WALRUS, '                note_owned_cell(self, flag, kept)\n            return\n', '                pass\n            return\n'),
    (WALRUS, 'self.env[target.ident][0], incoming=value,', 'self.env[target.ident][0],'),
    (SPECIAL, '    py_incref(arg0)\n', ''),
    (SPECIAL, '    py_decref(arg1)\n    py_decref(arg0)\n    py_decref(receiver)\n    return result\n', '    py_decref(arg1)\n    py_decref(arg0)\n    return result\n'),
    (SPECIAL, '    result = _binary_function_calls(first, second, a, b, handled)\n    py_decref(b)\n', '    py_decref(b)\n    result = _binary_function_calls(first, second, a, b, handled)\n'),
    (extract.CLASSES, '            py_incref(load_ptr(words, index * C_POINTER_SIZE))\n            index = index + 1\n        out = ', '            index = index + 1\n        out = '),
])
def test_other_changes_are_refused(file, old, new):
    with pytest.raises(extract.Unsupported, match='unsupported operand owner source'):
        extract.translate(altered(file, old, new))


def test_a_display_holds_its_items_by_the_rule():
    tree = ast.parse((extract.CODEGEN / 'literal_lowering.py').read_text(encoding='utf-8'))
    rule, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == '_hold_display_item']
    body = [ast.unparse(node) for node in statements(rule)]
    assert body == [
        'if self._owned_release_needed(value, expr) or self._pcc_pointer_source_is_owned(expr):\n    return (value, True)',
        'if all((isinstance(item, PLAIN_OPERANDS) for item in later)) or name_keeps_operand(self, expr, later):\n'
        '    return (value, False)',
        "held = self._gc_retain(value, name=self._fresh('display.held'))",
        'self._note_owned_object_value(held)',
        'return (held, True)',
    ]
