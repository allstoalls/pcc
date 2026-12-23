"""Enum declarations whose members exist only once their class body has run.

intenum_classes expands a module's enum of literal values and leaves every
other one: a computed value, ``__init__``, ``_missing_``, a decorator, an enum
base with methods or a class statement in a function. Such a declaration::

    class Planet(Enum):
        EARTH = (mass, radius)
        def __init__(self, mass, radius): ...

becomes a class over the owned ``_pcc_enum`` module, whose body reports each
value it binds::

    class Planet(Enum, metaclass=EnumType):
        _pcc_members_ = Members(Enum)
        EARTH = _pcc_members_.bind("EARTH", (mass, radius))
        def __init__(self, mass, radius): ...

``bind`` chooses the value of an ``auto()`` and returns what later statements
of the body read; ``Enum.__init_subclass__`` creates the members. The module's
names stay out of the source's: ``$`` is in no source name.

A base counts as an enum only through a name bound by nothing but imports of
one name of ``enum``, or by nothing but the statement of an enum class
rewritten here.
"""

from dataclasses import replace

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.class_body_statements import run_call_parts
from pcc.frontends.python.pipeline_ast_wire import _py_ast_node_replace
from pcc.frontends.python.vthread_scope_lowering import _after_preamble, _map_children

ENUM_MODULE = "_pcc_enum"
_RECORD = "_pcc_members_"
_HIDDEN = "__pcc_enum$"
_BASES = ("Enum", "IntEnum")
_USED = ("Enum", "IntEnum", "EnumType", "Members", "auto")

# What a name of a scope denotes, when that is known.
_MODULE = "module"
_CLASS = "class"


def _imports_enum(node) -> bool:
    if isinstance(node, tuple):
        for item in node:
            if _imports_enum(item):
                return True
        return False
    if isinstance(node, pa.ImportFrom):
        return node.level == 0 and node.module == "enum"
    if isinstance(node, pa.Import):
        for name, _alias in node.names:
            if name == "enum":
                return True
        return False
    if isinstance(node, (pa.FuncDef, pa.ClassDef, pa.With)):
        return _imports_enum(node.body)
    if isinstance(node, (pa.If, pa.While, pa.For)):
        return _imports_enum(node.body) or _imports_enum(node.else_body)
    if isinstance(node, pa.Try):
        for handler in node.handlers:
            if _imports_enum(handler.body):
                return True
        return (_imports_enum(node.body) or _imports_enum(node.else_body)
                or _imports_enum(node.finally_body))
    return False


def _scope_statements(node, out) -> None:
    """Every statement of one scope, whose functions and classes are scopes
    of their own."""
    if isinstance(node, tuple):
        for item in node:
            _scope_statements(item, out)
        return
    out.append(node)
    if isinstance(node, pa.With):
        _scope_statements(node.body, out)
    elif isinstance(node, (pa.If, pa.While, pa.For)):
        _scope_statements(node.body, out)
        _scope_statements(node.else_body, out)
    elif isinstance(node, pa.Try):
        _scope_statements(node.body, out)
        for handler in node.handlers:
            _scope_statements(handler.body, out)
        _scope_statements(node.else_body, out)
        _scope_statements(node.finally_body, out)


def _enum_imports(statements):
    """(name, meaning) for each binding an import of ``enum`` makes."""
    found = []
    for stmt in statements:
        if isinstance(stmt, pa.ImportFrom):
            if stmt.level == 0 and stmt.module == "enum":
                for name, alias in stmt.names:
                    if name in _BASES or name == "auto":
                        found.append((alias or name, name))
        elif isinstance(stmt, pa.Import):
            for name, alias in stmt.names:
                if name == "enum":
                    found.append((alias or name, _MODULE))
    return found


def _enum_base(stmt, names):
    """The enum class the last base of ``stmt`` denotes, or None."""
    if not stmt.bases or stmt.keywords:
        return None
    base = stmt.bases[-1]
    if isinstance(base, pa.Name):
        meaning = names.get(base.ident)
        if meaning in _BASES:
            return _hidden(base.span, meaning)
        if meaning == _CLASS:
            return base
    elif (isinstance(base, pa.Attr) and base.name in _BASES
          and isinstance(base.obj, pa.Name) and names.get(base.obj.ident) == _MODULE):
        return _hidden(base.span, base.name)
    return None


def _dyn():
    return pa.DynType("dyn")


def _hidden(span, name):
    return pa.Name(span, _dyn(), _HIDDEN + name)


def _record_call(span, method, *args):
    record = pa.Name(span, _dyn(), _RECORD)
    return pa.Call(span, _dyn(), pa.Attr(span, _dyn(), record, method), args)


def _text(span, value):
    return pa.StrLit(span, pa.StrType("str"), value)


def _target_names(target):
    if isinstance(target, pa.Name):
        return [target.ident]
    names = []
    for item in target.elems:
        names.extend(_target_names(item))
    return names


def _is_dunder(name):
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def _scope_names(body, params, outer, module_scope):
    """What the enum names a scope can read denote: name -> meaning."""
    from pcc.frontends.python.pipeline_exports import scope_binding_counts
    counts = scope_binding_counts(body, params, module_scope)
    names = {}
    for name in outer:
        if name not in counts:
            names[name] = outer[name]
    statements = []
    _scope_statements(body, statements)
    imports = _enum_imports(statements)
    for binding in imports:
        if counts.get(binding[0]) == imports.count(binding):
            names[binding[0]] = binding[1]
    for stmt in statements:
        if (isinstance(stmt, pa.ClassDef) and counts.get(stmt.name) == 1
                and _enum_base(stmt, names) is not None):
            names[stmt.name] = _CLASS
    return names


class _EnumClasses:
    def __init__(self):
        self.changed = False

    def block(self, node, names):
        """``node`` with every enum class statement of the scope rewritten."""
        if isinstance(node, tuple):
            return _map_children(node, lambda item: self.block(item, names))
        if isinstance(node, pa.FuncDef):
            body = self.function_body(node, names)
            return node if body is node.body else _py_ast_node_replace(node, {"body": body})
        if isinstance(node, pa.ClassDef):
            return self.class_statement(node, names)
        if isinstance(node, (pa.Stmt, pa.ExceptHandler)):
            return _map_children(node, lambda item: self.block(item, names))
        return node

    def function_body(self, function, names):
        params = [arg.name for arg in function.args if arg.name]
        return self.block(function.body, _scope_names(function.body, params, names, False))

    def class_statement(self, stmt, names):
        base = _enum_base(stmt, names)
        # Functions of the body skip the class scope; a class statement of
        # the body reads it.
        inner = _scope_names(stmt.body, (), names, False)
        body = []
        for item in stmt.body:
            if isinstance(item, pa.FuncDef):
                changed = self.function_body(item, names)
                if changed is not item.body:
                    item = _py_ast_node_replace(item, {"body": changed})
            else:
                item = self.block(item, inner)
            body.append(item)
        body = tuple(body)
        if base is None:
            for index in range(len(body)):
                if body[index] is not stmt.body[index]:
                    return _py_ast_node_replace(stmt, {"body": body})
            return stmt
        self.changed = True
        return _py_ast_node_replace(stmt, {
            "bases": stmt.bases[:-1] + (base,),
            "keywords": (("metaclass", _hidden(stmt.span, "EnumType")),),
            "body": self.enum_body(stmt, base, body, inner),
        })

    def enum_body(self, stmt, base, body, names):
        span = stmt.span
        out = []
        start = 0
        if body and isinstance(body[0], pa.ExprStmt) and isinstance(body[0].expr, pa.StrLit):
            out.append(body[0])
            start = 1
        out.append(pa.Assign(span, (pa.Name(span, _dyn(), _RECORD),),
                             pa.Call(span, _dyn(), _hidden(span, "Members"), (base,))))
        private = "_" + stmt.name.lstrip("_") + "__"
        runs = []
        for item in body:
            parts = run_call_parts(item)
            if parts is not None:
                runs.append(parts[0])
        functions = []
        values = []
        for item in body[start:]:
            if isinstance(item, pa.FuncDef) and item.name in runs:
                out.append(self.run_function(item, private, names))
            elif isinstance(item, pa.FuncDef):
                if item.name in values:
                    out.append(pa.ExprStmt(item.span, _record_call(
                        item.span, "define", _text(item.span, item.name))))
                functions.append(item.name)
                if item.name == "_generate_next_value_":
                    out.append(self.static(item))
                    out.append(pa.ExprStmt(item.span, _record_call(
                        item.span, "generate_with", pa.Name(item.span, _dyn(), item.name))))
                else:
                    out.append(item)
            elif isinstance(item, pa.Assign) and item.has_value:
                self.assignment(item, private, names, functions, out)
                for target in item.targets:
                    values.extend(_target_names(target))
            else:
                out.append(item)
        return tuple(out)

    def static(self, function):
        """Python makes a plain ``_generate_next_value_`` a static method."""
        if function.decorators:
            return function
        return _py_ast_node_replace(function, {
            "decorators": (pa.Name(function.span, _dyn(), "staticmethod"),)})

    def assignment(self, stmt, private, names, functions, out):
        """One assignment of the body, with every value it binds recorded.

        class_body_statements leaves several targets here only for a name or
        a literal, and a tuple target only for a tuple of its own shape.
        """
        value = self.automatic(stmt.value, names)
        target = stmt.targets[0]
        if isinstance(target, pa.Name) and target.ident in ("_ignore_", "_order_"):
            out.append(pa.ExprStmt(stmt.span, _record_call(
                stmt.span, target.ident[1:-1], value)))
            return
        for target in stmt.targets:
            # The annotation describes the value, not the member that replaces it.
            out.append(_py_ast_node_replace(stmt, {
                "targets": (target,), "value": self.recorded(target, value, private, functions),
                "annotation": None}))

    def recorded(self, target, value, private, functions):
        """What to assign to ``target`` for ``value``."""
        if isinstance(target, pa.Name):
            name = target.ident
            if not self.is_member(name, private):
                return value
            args = (_text(value.span, name), value)
            if name in functions:
                args = args + (pa.Name(value.span, _dyn(), name),)
            return _record_call(value.span, "bind", *args)
        elems = []
        for index in range(len(target.elems)):
            elems.append(self.recorded(target.elems[index], value.elems[index], private, functions))
        return _py_ast_node_replace(value, {"elems": tuple(elems)})

    def is_member(self, name, private):
        return not _is_dunder(name) and not name.startswith(private)

    def automatic(self, node, names):
        """``node`` with each ``enum.auto()`` made by the owned module."""
        if isinstance(node, pa.Call) and not node.args and not node.kwargs:
            func = node.func
            if (isinstance(func, pa.Name) and names.get(func.ident) == "auto"
                    or isinstance(func, pa.Attr) and func.name == "auto"
                    and isinstance(func.obj, pa.Name)
                    and names.get(func.obj.ident) == _MODULE):
                return _py_ast_node_replace(node, {"func": _hidden(node.span, "auto")})
        return _map_children(node, lambda item: self.automatic(item, names))

    def run_function(self, function, private, names):
        """A compound statement of the body, which binds names with
        ``setattr(cls, name, value)`` (class_body_statements)."""
        owner = function.args[0].name

        def visit(node):
            if (isinstance(node, pa.Call) and isinstance(node.func, pa.Name)
                    and node.func.ident == "setattr" and len(node.args) == 3
                    and isinstance(node.args[0], pa.Name) and node.args[0].ident == owner
                    and isinstance(node.args[1], pa.StrLit)):
                if not self.is_member(node.args[1].value, private):
                    return node
                record = pa.Attr(node.span, _dyn(), node.args[0], _RECORD)
                value = pa.Call(node.span, _dyn(), pa.Attr(node.span, _dyn(), record, "bind"),
                                node.args[1:])
                return _py_ast_node_replace(node, {"args": node.args[:2] + (value,)})
            return _map_children(node, visit)

        return _py_ast_node_replace(function, {
            "body": visit(self.automatic(function.body, names))})


def lower_computed_enum_classes(module):
    if not _imports_enum(module.body):
        return module
    classes = _EnumClasses()
    body = classes.block(module.body, _scope_names(module.body, (), {}, True))
    if not classes.changed:
        return module
    index = _after_preamble(body)
    names = tuple([(name, _HIDDEN + name) for name in _USED])
    hidden = pa.ImportFrom(body[index].span, ENUM_MODULE, names, 0)
    return replace(module, body=body[:index] + (hidden,) + body[index:])
