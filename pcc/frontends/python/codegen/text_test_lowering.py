"""Truth tests that ask an exact str about a literal.

``name == "("``, ``"a" <= name``, ``name.startswith("br ")``,
``name.endswith(":")`` and ``" = " in name`` are most of what a scanner does.
The object is in a slot of this activation and nothing runs between reading
the slot and the answer, so no reference is taken and no bool is made. The
type tag, the length and the bytes are compared in place; only a search calls
the runtime. An object that is not exactly a str goes the general way, which
holds it.
"""
from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.codegen.call_object_lowering import frame_operand_sources
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.param_contract_lowering import continue_if_exact_type, load_field
from pcc.frontends.python.py_ast import Attr, Call, Compare, DynType, Name, StrLit, StrType
from pcc.runtime.py.py_abi_constants import PYSTROBJECT_BYTE_LEN_OFFSET, PYSTROBJECT_DATA_OFFSET, PY_TYPE_STR

_I1 = ir.IntType(1)
_I64 = ir.IntType(64)

#: Longest literal compared here. Two loads of eight bytes read all of it.
TEXT_TEST_LIMIT = 16


def text_pieces(count: int) -> list[tuple[int, int]]:
    """Place and size of the loads that together read ``count`` bytes, 1 to 16.

    Each is inside them, and two may overlap. pcc/proof/text_pieces.py.
    """
    size = 8 if count >= 8 else 4 if count >= 4 else 2 if count >= 2 else 1
    if count == size:
        return [(0, size)]
    return [(0, size), (count - size, size)]


#: What an order of the literal and the name says of the name and the literal.
_TURNED = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}


def _text_test_parts(expr):
    """The name, the literal and the kind of the test that ``expr`` is, or None."""
    if isinstance(expr, Compare) and (expr.op in ("==", "!=", "in", "not in") or expr.op in _TURNED):
        if isinstance(expr.lhs, Name) and isinstance(expr.rhs, StrLit):
            return expr.lhs, expr.rhs, expr.op
        if isinstance(expr.lhs, StrLit) and isinstance(expr.rhs, Name):
            return expr.rhs, expr.lhs, _TURNED.get(expr.op, expr.op)
    elif (isinstance(expr, Call) and isinstance(expr.func, Attr) and expr.func.name in ("startswith", "endswith")
          and isinstance(expr.func.obj, Name) and len(expr.args) == 1 and not expr.kwargs
          and isinstance(expr.args[0], StrLit) and expr.args[0].value):
        return expr.func.obj, expr.args[0], expr.func.name
    return None


class TextTestMixin:
    def _is_text_test(self, expr) -> bool:
        """Whether ``_emit_text_test_exits`` takes this truth test."""
        parts = _text_test_parts(expr)
        if parts is None:
            return False
        name, literal, kind = parts
        if not isinstance(name.ty, (DynType, StrType)):
            return False
        data = self._utf8_byte_values(literal.value)
        if kind in _TURNED:
            if len(data) != 1 or data[0] == 0:
                return False
        elif kind not in ("in", "not in") and len(data) > TEXT_TEST_LIMIT:
            return False
        return frame_operand_sources(self, (name,)) is not None

    def _emit_text_test_exits(self, expr, exit_blocks: list, exit_values: list, exit_true: list, exit_false: list) -> None:
        """The test as jumps, as ``_emit_condition_exits`` has them: each block
        that decides ends with a bit, and a target that is None is where the
        whole condition is true or false."""
        name, literal, kind = _text_test_parts(expr)
        value = self._emit_expr_as_pcc_object(name)
        if self._owned_release_needed(value, name):
            raise L1CodegenError("a local name gave a new reference")
        generic_bb = self._append_unlikely_block("text.test.generic")
        continue_if_exact_type(self, value, (PY_TYPE_STR,), generic_bb, "text.test")
        if kind in ("in", "not in"):
            text = self._emit_expr_as_pcc_object(literal)
            found = self.builder.call(
                self.runtime["py_str_contains"], [value, text] if name is expr.rhs else [text, value], name=self._fresh("text.test.found"),
            )
            answer = self.builder.icmp_signed("!=" if kind == "in" else "==", found, ir.Constant(found.type, 0), name=self._fresh("text.test.in"))
        elif kind in _TURNED:
            answer = self._emit_text_order(value, self._utf8_byte_values(literal.value)[0], kind, exit_blocks, exit_values, exit_true, exit_false)
        else:
            data = self._utf8_byte_values(literal.value)
            count = ir.Constant(_I64, len(data))
            length = load_field(self, value, ir.Constant(_I64, PYSTROBJECT_BYTE_LEN_OFFSET), _I64, "text.test.length")
            same = "!=" if kind == "!=" else "=="
            answer = self.builder.icmp_signed(">=" if kind in ("startswith", "endswith") else same, length, count, name=self._fresh("text.test.long"))
            for at, size in text_pieces(len(data)) if data else ():
                next_bb = self.current_function.append_basic_block(name=self._fresh("text.test.next"))
                exit_blocks.append(self.builder.block)
                exit_values.append(answer)
                exit_true.append(None if kind == "!=" else next_bb)
                exit_false.append(next_bb if kind == "!=" else None)
                self.builder.position_at_end(next_bb)
                place = ir.Constant(_I64, PYSTROBJECT_DATA_OFFSET + at)
                if kind == "endswith":
                    back = ir.Constant(_I64, PYSTROBJECT_DATA_OFFSET + at - len(data))
                    place = self.builder.add(length, back, name=self._fresh("text.test.end"))
                piece = ir.IntType(8 * size)
                word = 0
                for byte in reversed(data[at:at + size]):
                    word = word * 256 + byte
                if data[at + size - 1] >= 128:
                    word -= 1 << 8 * size
                answer = self.builder.icmp_signed(
                    same, load_field(self, value, place, piece, "text.test.piece"), ir.Constant(piece, word), name=self._fresh("text.test.agrees"),
                )
        exit_blocks.append(self.builder.block)
        exit_values.append(answer)
        exit_true.append(None)
        exit_false.append(None)

        self.builder.position_at_end(generic_bb)
        if kind in ("in", "not in"):
            answer = self._emit_compare(expr)
        elif isinstance(expr, Compare):
            self._gc_retain(value, name=self._fresh("text.test.held"))
            text = self._emit_expr_as_pcc_object(literal)
            lhs, rhs = (value, text) if name is expr.lhs else (text, value)
            compared = self._emit_object_compare_call(expr, lhs, rhs, "text.test", ((value, True),))
            answer = self.builder.icmp_signed("!=", compared, ir.Constant(_I64, 0), name=self._fresh("text.test.answer"))
            self._gc_release(value)
        else:
            result = self._emit_generic_method_call_holding_receiver(value, expr, "text.test")
            answer = self._guarded_method_result_as(result, _I1, expr, "text.test")
        exit_blocks.append(self.builder.block)
        exit_values.append(answer)
        exit_true.append(None)
        exit_false.append(None)

    def _emit_text_order(self, value, letter: int, kind: str, exit_blocks: list, exit_values: list, exit_true: list, exit_false: list) -> ir.Value:
        """Where an exact str stands to a literal of one ASCII character.

        The order of two str is that of their bytes. The first byte decides
        unless it is that character, and of an empty str it is the NUL after
        the text; then the str with more characters is the greater one
        (pcc/proof/text_order.py).
        """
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

    def _emit_text_test(self, expr) -> ir.Value:
        """The test as a bit."""
        blocks: list = []
        values: list = []
        on_true: list = []
        on_false: list = []
        self._emit_text_test_exits(expr, blocks, values, on_true, on_false)
        done_bb = self.current_function.append_basic_block(name=self._fresh("text.test.done"))
        incoming = []
        for block, value, true_bb, false_bb in zip(blocks, values, on_true, on_false):
            self.builder.position_at_end(block)
            if true_bb is None and false_bb is None:
                self.builder.branch(done_bb)
                incoming.append((value, block))
            else:
                self.builder.cbranch(value, done_bb if true_bb is None else true_bb, done_bb if false_bb is None else false_bb)
                incoming.append((ir.Constant(_I1, 1 if true_bb is None else 0), block))
        self.builder.position_at_end(done_bb)
        result = self.builder.phi(_I1, name=self._fresh("text.test.result"))
        for value, block in incoming:
            result.add_incoming(value, block)
        return result
