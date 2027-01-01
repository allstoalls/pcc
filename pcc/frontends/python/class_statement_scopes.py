"""The walk over the class statements of all scopes of a module.

A pass that rewrites some class statements derives from ScopedClassLowering
and gives ``class_statement(cls, hidden, top_level)``, which returns the
statement in its place or ``cls`` itself. ``hidden`` holds the names that the
enclosing functions and classes bind, so a name among them is not the
module's.
"""
from __future__ import annotations

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_value, _py_ast_node_replace


class ScopedClassLowering:
    def statement(self, stmt, hidden, top_level):
        """``stmt`` with the class statements in it lowered."""
        if isinstance(stmt, pa.ClassDef):
            lowered = self.class_statement(stmt, hidden, top_level)
            if lowered is not stmt:
                return lowered
            from pcc.frontends.python.codegen.hoist_boxing import collect_scope_bindings
            inner = hidden | set(collect_scope_bindings(stmt.body))
            return self.replaced(stmt, "body", inner)
        if isinstance(stmt, pa.FuncDef):
            from pcc.frontends.python.codegen.hoist_boxing import function_local_bindings
            inner = hidden | set(function_local_bindings(stmt))
            return self.replaced(stmt, "body", inner)
        if isinstance(stmt, pa.Try):
            handlers = []
            changed = False
            for handler in stmt.handlers:
                new_handler = self.replaced(handler, "body", hidden)
                changed = changed or new_handler is not handler
                handlers.append(new_handler)
            if changed:
                stmt = _py_ast_node_replace(stmt, {"handlers": tuple(handlers)})
            stmt = self.replaced(stmt, "finally_body", hidden)
        if isinstance(stmt, (pa.If, pa.While, pa.For, pa.Try)):
            stmt = self.replaced(stmt, "else_body", hidden)
        if isinstance(stmt, (pa.If, pa.While, pa.For, pa.Try, pa.With)):
            stmt = self.replaced(stmt, "body", hidden)
        return stmt

    def replaced(self, node, field, hidden):
        """``node`` with the statements of ``field`` lowered."""
        body = _py_ast_field_value(node, field, ())
        lowered = self.statements(body, hidden)
        return node if lowered is body else _py_ast_node_replace(node, {field: lowered})

    def statements(self, body, hidden):
        """``body`` lowered; the same tuple when nothing in it changes."""
        out = []
        changed = False
        for stmt in body:
            lowered = self.statement(stmt, hidden, False)
            changed = changed or lowered is not stmt
            out.append(lowered)
        return tuple(out) if changed else body
