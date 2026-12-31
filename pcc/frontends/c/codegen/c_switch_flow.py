"""Switch/case lowering for the C frontend."""

from __future__ import annotations

from pcc.ir.compat import ir_c as ir

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.codegen.c_layout import is_complex_ir_type
from pcc.frontends.c.codegen.c_types import int32_t


class CSwitchFlowMixin:
    def codegen_Switch(self, node):
        from pcc.frontends.c.codegen.c_codegen import SemanticError

        cond_val, _ = self.codegen(node.cond)
        # C17 6.8.4.2p1.
        if is_complex_ir_type(cond_val.type) or not isinstance(cond_val.type, ir.IntType):
            raise CodegenError("switch requires an integer condition")
        if cond_val.type.width < int32_t.width:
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
                if default_bb is not after_bb:  # 6.8.4.2p3
                    raise SemanticError("multiple default labels in one switch")
                default_bb = bb

        with self.new_scope():
            self.define("break", after_bb)
            switch_inst = self.builder.switch(cond_val, default_bb)

            used = set()
            for item in labels:
                if not isinstance(item, c_ast.Case):
                    continue
                value = self._case_value(item.expr) & ((1 << cond_val.type.width) - 1)
                if value in used:  # 6.8.4.2p3
                    raise SemanticError("duplicate case value")
                used.add(value)
                switch_inst.add_case(ir.Constant(cond_val.type, value), label_blocks[id(item)])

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

    def _case_value(self, expr):
        """The value of an integer constant expression (6.8.4.2p3), or of an
        expression that lowers to one, such as a call of a builtin function."""
        from pcc.frontends.c.codegen.c_codegen import SemanticError
        try:
            value = self._eval_const_numeric(expr)
        except Exception:
            lowered, _ = self.codegen(expr)
            value = self._constant_raw_value(lowered) if isinstance(lowered, ir.Constant) else None
        if not isinstance(value, int):
            raise SemanticError("case label does not reduce to an integer constant")
        return int(value)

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
        if not self._switch_contexts:  # 6.8.1p2
            from pcc.frontends.c.codegen.c_codegen import SemanticError
            raise SemanticError("case or default label outside a switch")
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
