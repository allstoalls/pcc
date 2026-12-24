"""Lower typing.NamedTuple class statements to the owned tuple factory.

The typing provider has no class object. A module-level statement that only
declares fields becomes the factory's call at the same place, which keeps
field order, the defining module and normal class identity. Any other body
runs as a class body does, and ``_namedtuple_class`` in the owned collections
module makes the class from its namespace, the step typing.NamedTupleMeta
takes in CPython. Statements this module cannot prove to be about
typing.NamedTuple are left to normal class diagnostics.
"""
from __future__ import annotations

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_value, _py_ast_node_replace

_DYN = pa.DynType("dyn")
_STR = pa.StrType("str")


def _fields(cls, declarations_only):
    """The tuple of the names ``cls`` annotates, in order; None when the class
    needs another lowering."""
    fields = []
    names = set()
    for statement in cls.body:
        annotated = isinstance(statement, pa.Assign) and statement.annotation is not None
        if not annotated:
            if declarations_only:
                return None
            continue
        if len(statement.targets) != 1 or (declarations_only and statement.has_value):
            return None
        target = statement.targets[0]
        if not isinstance(target, pa.Name) or target.ident in names:
            return None
        names.add(target.ident)
        fields.append(pa.StrLit(target.span, _STR, target.ident))
    if declarations_only and not fields:
        return None
    return pa.TupleExpr(cls.span, _DYN, tuple(fields))


def _declaration(cls, factory, fields):
    span = cls.span
    typename = pa.StrLit(span, _STR, cls.name)
    module = pa.Name(span, _DYN, "__name__")
    call = pa.Call(
        span, _DYN, pa.Name(span, _DYN, factory), (typename, fields),
        (("module", module),),
    )
    return pa.Assign(span, (pa.Name(span, _DYN, cls.name),), call)


class _Lowering:
    """The rewrite of one module."""

    def __init__(self, module):
        self.module = module
        self.names = set()
        self.modules = set()
        self.counts = None
        # The names the import made for the factories gave them.
        self.factory = ""
        self.maker = ""

    def binding(self, base) -> str:
        """The module name through which ``base`` reads typing.NamedTuple, or
        "" when it may be something else."""
        name = ""
        if isinstance(base, pa.Name) and base.ident in self.names:
            name = base.ident
        elif (isinstance(base, pa.Attr) and base.name == "NamedTuple"
              and isinstance(base.obj, pa.Name) and base.obj.ident in self.modules):
            name = base.obj.ident
        if not name:
            return ""
        if self.counts is None:
            from pcc.frontends.python.pipeline_exports import scope_binding_counts
            self.counts = scope_binding_counts(self.module.body)
        return name if self.counts.get(name) == 1 else ""

    def fresh(self, name) -> str:
        while name in self.counts:
            name += "_"
        return name

    def statement(self, stmt, hidden, top_level):
        """``stmt`` with the NamedTuple classes in it lowered; ``hidden``
        holds the names that the enclosing functions and classes bind."""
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

    def class_statement(self, cls, hidden, top_level):
        if len(cls.bases) != 1 or cls.keywords:
            return cls
        binding = self.binding(cls.bases[0])
        if not binding or binding in hidden:
            return cls
        fields = _fields(cls, True)
        if top_level and fields is not None and not cls.decorators:
            if not self.factory:
                self.factory = self.fresh("_pcc_namedtuple")
            return _declaration(cls, self.factory, fields)
        fields = _fields(cls, False)
        if fields is None:
            return cls
        if not self.maker:
            self.maker = self.fresh("_pcc_namedtuple_class")
        maker = pa.Name(cls.span, _DYN, self.maker)
        return _py_ast_node_replace(
            cls, {"bases": (), "keywords": (("metaclass", maker), ("fields", fields))})


def lower_namedtuple_classes(module):
    """Only act on an unambiguous import of typing that comes before the
    module-level statement with the class."""
    lowering = _Lowering(module)
    result = []
    for stmt in module.body:
        if isinstance(stmt, pa.ImportFrom) and stmt.module == "typing" and not stmt.level:
            for name, alias in stmt.names:
                if name == "NamedTuple":
                    lowering.names.add(alias or name)
        elif isinstance(stmt, pa.Import):
            for name, alias in stmt.names:
                if name == "typing":
                    lowering.modules.add(alias or name)
        elif lowering.names or lowering.modules:
            imported = (lowering.factory, lowering.maker)
            stmt = lowering.statement(stmt, set(), True)
            if lowering.factory != imported[0]:
                result.append(pa.ImportFrom(
                    stmt.span, "collections", (("_namedtuple_declared", lowering.factory),)))
            if lowering.maker != imported[1]:
                result.append(pa.ImportFrom(
                    stmt.span, "collections", (("_namedtuple_class", lowering.maker),)))
        result.append(stmt)
    if not lowering.factory and not lowering.maker:
        return module
    return pa.Module(module.name, tuple(result), module.docstring)
