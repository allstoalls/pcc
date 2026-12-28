"""Read how a str is ordered against a literal of one ASCII character.

``python -m pcc.proof.extract_text_order`` reads ``_emit_text_order`` in
``pcc/frontends/python/codegen/text_test_lowering.py`` and prints
``pcc/proof/text_order_source.py``. A test repeats this.

This translator is trusted, and so is that an exit of the emitted test ends it
with its answer when it holds and goes on where it says when it does not.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.extract_text_pieces import SOURCE
from pcc.proof.ways import Unsupported

#: ``_emit_text_order`` after its docstring.
ORDER = """
first = load_field(self, value, ir.Constant(_I64, PYSTROBJECT_DATA_OFFSET), ir.IntType(8), "text.test.first")
limit = ir.Constant(ir.IntType(8), letter)
if kind in ("<", ">="):
    return self.builder.icmp_unsigned(kind, first, limit, name=self._fresh("text.test.order"))
same_bb = self.current_function.append_basic_block(name=self._fresh("text.test.same"))
more_bb = self.current_function.append_basic_block(name=self._fresh("text.test.more"))
exit_blocks.append(self.builder.block)
exit_values.append(self.builder.icmp_unsigned("<" if kind == "<=" else ">", first, limit, name=self._fresh("text.test.order")))
exit_true.append(None)
exit_false.append(same_bb)
self.builder.position_at_end(same_bb)
exit_blocks.append(same_bb)
exit_values.append(self.builder.icmp_unsigned("==", first, limit, name=self._fresh("text.test.letter")))
exit_true.append(more_bb)
exit_false.append(None)
self.builder.position_at_end(more_bb)
length = load_field(self, value, ir.Constant(_I64, PYSTROBJECT_BYTE_LEN_OFFSET), _I64, "text.test.length")
return self.builder.icmp_signed("==" if kind == "<=" else "!=", length, ir.Constant(_I64, 1), name=self._fresh("text.test.long"))
"""
#: Which literals and names come here, and what the other side of an order is.
WANTED = {
    "_is_text_test": ("if kind in _TURNED:\n    if len(data) != 1 or data[0] == 0:\n        return False\n"
                      "elif kind not in ('in', 'not in') and len(data) > TEXT_TEST_LIMIT:\n    return False",),
    "_text_test_parts": ("return (expr.lhs, expr.rhs, expr.op)", "return (expr.rhs, expr.lhs, _TURNED.get(expr.op, expr.op))"),
}
TURNED = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}


def _same(body, text):
    return [ast.unparse(node) for node in body] == [ast.unparse(node) for node in ast.parse(text).body]


def translate(source=SOURCE):
    with open(source, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), "text_test_lowering.py")
    functions = {item.name: item for item in ast.walk(tree) if isinstance(item, ast.FunctionDef)}
    if not _same(functions["_emit_text_order"].body[1:], ORDER):
        raise Unsupported("_emit_text_order")
    for name, statements in WANTED.items():
        there = [ast.unparse(node) for node in ast.walk(functions[name]) if isinstance(node, ast.stmt)]
        for statement in statements:
            if there.count(statement) != 1:
                raise Unsupported(name + ": " + statement)
    turned = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "_TURNED"]
    if turned != [TURNED]:
        raise Unsupported("_TURNED")
    return TEXT


TEXT = '''"""What a test of the order of a str and one ASCII character answers.

Written by ``python -m pcc.proof.extract_text_order``. Do not edit: change
the code generator and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def less(first: Nat, letter: Nat, length: Nat) -> Bool:
    return first < letter


def not_less(first: Nat, letter: Nat, length: Nat) -> Bool:
    return letter <= first


def not_more(first: Nat, letter: Nat, length: Nat) -> Bool:
    return True if first < letter else (length == 1 if first == letter else False)


def more(first: Nat, letter: Nat, length: Nat) -> Bool:
    return True if letter < first else ((False if length == 1 else True) if first == letter else False)
'''


def main(argv=None):
    sys.stdout.write(translate())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
