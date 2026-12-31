"""Switch/case lowering for the C frontend."""

from __future__ import annotations

from pcc.ir.compat import ir_c as ir

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.codegen.c_layout import is_complex_ir_type
from pcc.frontends.c.codegen.c_types import int32_t, int64_t


class CSwitchFlowMixin:
    def codegen_Switch(self, node):

        cond_val, _ = self.codegen(node.cond)
        # Switch requires integer condition
        if is_complex_ir_type(cond_val.type):
            raise CodegenError("switch requires an integer condition")
        if isinstance(cond_val.type, ir.PointerType):
            cond_val = self.builder.ptrtoint(cond_val, int64_t)
        elif self._is_floating_ir_type(cond_val.type):
            cond_val = self.builder.fptosi(cond_val, int64_t)
        elif isinstance(cond_val.type, ir.IntType) and cond_val.type.width < int32_t.width:
            cond_val = self._integer_promotion(cond_val)

        after_bb = self.builder.function.append_basic_block("switch_end")

        labels = self._switch_labels(node.stmt)
        label_blocks = {}
        default_bb = after_bb
        for item in labels:
            bb_name = (
                "switch_default" if isinstance(item, c_ast.Default) else "switch_case"
            )
            bb = self.builder.function.append_basic_block(bb_name)
            label_blocks[id(item)] = bb
            if isinstance(item, c_ast.Default):
                default_bb = bb

        with self.new_scope():
            self.define("break", after_bb)
            switch_inst = self.builder.switch(cond_val, default_bb)

            for item in labels:
                if not isinstance(item, c_ast.Case):
                    continue
                # Case values must be compile-time constants
                try:
                    const_int = self._eval_const_numeric(item.expr)
                    case_val = ir.Constant(cond_val.type, const_int)
                except Exception:
                    case_val, _ = self.codegen(item.expr)
                    if case_val is None:
                        continue
                    if not isinstance(case_val, ir.Constant):
                        # Non-constant case: skip (LLVM requires constants)
                        continue
                    if case_val.type != cond_val.type:
                        case_val = ir.Constant(
                            cond_val.type, self._constant_raw_value(case_val)
                        )
                switch_inst.add_case(case_val, label_blocks[id(item)])

            # C11 6.8.4.2p7: the labels do not alter the flow of control. The
            # body is a statement that only jumps enter, here or at a label.
            self._switch_contexts.append({"blocks": label_blocks, "labels": labels})
            try:
                if node.stmt is not None:
                    self._codegen_after_jump(node.stmt, [])
            finally:
                self._switch_contexts.pop()
            if not self.builder.block.is_terminated:
                self.builder.branch(after_bb)

        self.builder.position_at_end(after_bb)
        return None, None

    def _switch_labels(self, node):
        """The case and default labels of the switch with this body, in the order of the source."""
        if node is None or isinstance(node, c_ast.Switch):
            return []
        found = [node] if isinstance(node, (c_ast.Case, c_ast.Default)) else []
        for _name, child in node.children():
            for item in child if isinstance(child, list) else [child]:
                found += self._switch_labels(item)
        return found

    def codegen_Case(self, node):
        if not self._switch_contexts:
            return None, None
        context = self._switch_contexts[-1]
        label_bb = context["blocks"].get(id(node))
        if label_bb is None:
            return None, None
        if not self.builder.block.is_terminated:
            self.builder.branch(label_bb)
        self.builder.position_at_end(label_bb)
        # A declaration here is in scope at the labels that follow too.
        labels, statements = context["labels"], node.stmts or []
        later = labels[[item is node for item in labels].index(True) + 1:]
        for index, stmt in enumerate(statements):
            if self.builder.block.is_terminated:
                self._codegen_after_jump(stmt, [*statements[index + 1:], *later])
            else:
                self.codegen(stmt)
        return None, None

    def codegen_Default(self, node):
        return self.codegen_Case(node)
