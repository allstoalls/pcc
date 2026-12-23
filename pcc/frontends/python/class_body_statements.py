"""A class body's compound statements, run as functions when the class is created.

class_gen runs a class body as events in source order: attribute bindings,
annotations, method publications and expression statements. Python runs the
other statements of a class body too -- ``if``/``for``/``while``/``try``/
``with``, imports, augmented assignments, ``del`` -- with the class namespace
as their locals: a name they bind is stored in the namespace (STORE_NAME); a
name they read is looked up there, then in the enclosing scopes and the
builtins (LOAD_NAME).

lower_class_body_statements turns each such top-level statement S into a
class-body function that class_gen keeps hidden, and a statement that calls
it with the class object once the preceding events have run:

- a name S binds is stored with ``setattr(cls, name, value)`` (an ``except
  ... as`` name is deleted again when the handler finishes, and ``del name``
  is ``delattr``); a binding target that is not a plain name binds a local of
  the function first;
- a read of a name the class body binds is ``cls.__dict__[name]`` while the
  namespace holds it, and the name's ordinary lookup otherwise;
- a function S defines is hoisted to a hidden class-body function before S,
  compiled like a split method, and passed to the function, which binds it
  (through its decorators);
- nested functions, lambda bodies and comprehension bodies do not see class
  names and are left alone; a lambda's defaults and a comprehension's
  outermost iterable are evaluated in the class scope and rewritten.

``__pcc_class_run__(function, names, hidden...)`` is the call class_gen runs;
``names`` lists what S may bind, which class_gen declares. A class or a walrus
inside S raise NotImplementedError rather than run wrongly.

A name the class body declares ``global`` or ``nonlocal`` is not a class
name: the class scope binds and reads its owner (STORE_GLOBAL/STORE_DEREF),
while methods, lambda bodies and comprehension bodies keep their ordinary
lookup, which skips the class scope. A statement that binds such a name runs
as a function that repeats the declaration and binds the name plainly; so
does one that reads a ``global`` name when a function encloses the class,
where class_gen's lookup would find the enclosing binding first. Shapes whose
class-scope evaluation stays outside that function -- a parameter default or
nested class header reading such a ``global`` name in a function, a class
statement binding a declared name, or one statement reading a ``global`` name
both in the class scope and in a lambda or comprehension body -- raise
NotImplementedError.
"""

from __future__ import annotations

from dataclasses import replace

from pcc.frontends.python.py_ast import (
    Arg,
    Assign,
    Attr,
    AugAssign,
    BoolLit,
    BoolType,
    Call,
    ClassDef,
    Compare,
    Delete,
    DynType,
    ExceptHandler,
    ExprStmt,
    FloatLit,
    For,
    FuncDef,
    Global,
    If,
    IfExpr,
    Import,
    ImportFrom,
    IntLit,
    Lambda,
    ListExpr,
    Name,
    NoneLit,
    NoneType,
    Nonlocal,
    Pass,
    StrLit,
    StrType,
    Subscript,
    Try,
    TupleExpr,
    TupleType,
    While,
    With,
)
from pcc.frontends.python.codegen.hoist_analysis import (
    _dataclass_field_names,
    _dataclass_field_value,
)
from pcc.frontends.python.codegen.hoist_boxing import (
    _comprehension_parts,
    _is_walrus,
    _rebuild_comprehension,
    collect_scope_bindings,
    scope_declared_names,
)
from pcc.frontends.python.method_decorators import hidden_definition_name
from pcc.frontends.python.private_names import mangle_private_name


RUN_FUNCTION = "__pcc_class_run__"

# Statements class_gen already runs as class-body events.
_EVENT_STATEMENTS = (FuncDef, ClassDef, Assign, ExprStmt, Delete, Pass)
# Values that a second evaluation cannot tell from the first.
_REPEATABLE_VALUES = (Name, IntLit, FloatLit, BoolLit, StrLit, NoneLit)
_SKIP_FIELDS = ("span", "ty", "annotation", "return_ty")


def run_call_parts(statement):
    """(function name, bound names, hidden function names) of a run statement."""
    if not isinstance(statement, ExprStmt):
        return None
    call = statement.expr
    if (not isinstance(call, Call) or not isinstance(call.func, Name)
            or call.func.ident != RUN_FUNCTION or len(call.args) < 2):
        return None
    function, names = call.args[0], call.args[1]
    if not isinstance(function, Name) or not isinstance(names, TupleExpr):
        return None
    bound = []
    for item in names.elems:
        if not isinstance(item, StrLit):
            return None
        bound.append(item.value)
    hidden = []
    for item in call.args[2:]:
        if not isinstance(item, Name):
            return None
        hidden.append(item.ident)
    return function.ident, tuple(bound), tuple(hidden)


def _dyn():
    return DynType(name="dyn")


def _name(span, ident):
    return Name(span, _dyn(), ident)


def _text(span, value):
    return StrLit(span, StrType(name="str"), value)


def _call(span, function, *args):
    return Call(span, _dyn(), _name(span, function), tuple(args))


def _unsupported(node, what):
    line = getattr(getattr(node, "span", None), "line", 0)
    raise NotImplementedError(
        "class-body statement at line " + str(line) + " " + what
        + " (class-body compound statements run as functions at class creation)"
    )


class _Block:
    """The rewriting of one statement S into its function's body."""

    def __init__(self, class_name, index, class_names, span, declared, global_names, in_function):
        self.class_name = class_name
        self.index = index
        self.prefix = "__pcc_cb" + str(index) + "_"
        self.function = hidden_definition_name(index * 1000, "run")
        self.cls = self.prefix + "cls"
        self.class_names = class_names
        self.span = span
        self.hoisted = []
        self.parameters = []
        self.temporaries = 0
        # Names the class declares global or nonlocal; the ones this block
        # reads or binds, which its function declares in turn.
        self.declared = declared
        self.global_names = global_names
        self.in_function = in_function
        self.read_names = []
        self.bound_names = []

    def key(self, name):
        return mangle_private_name(self.class_name, name)

    def temporary(self):
        self.temporaries += 1
        return self.prefix + "t" + str(self.temporaries)

    def namespace(self, span):
        return Attr(span, _dyn(), _name(span, self.cls), "__dict__")

    def store(self, span, name, value):
        if name in self.declared:
            _append_once(self.bound_names, name)
            return Assign(span, (_name(span, name),), value)
        return ExprStmt(span, _call(span, "setattr", _name(span, self.cls), _text(span, self.key(name)), value))

    def delete(self, span, name):
        if name in self.declared:
            _append_once(self.bound_names, name)
            return Delete(span, (_name(span, name),))
        return ExprStmt(span, _call(span, "delattr", _name(span, self.cls), _text(span, self.key(name))))

    def declarations(self, span):
        """The function's own ``global``/``nonlocal`` for the names it uses.

        A nonlocal name it only reads resolves through the enclosing scopes
        to the same cell without a declaration.
        """
        globals_ = []
        nonlocals = []
        for name in self.read_names + self.bound_names:
            if name in self.global_names:
                _append_once(globals_, name)
            elif name in self.bound_names:
                _append_once(nonlocals, name)
        out = []
        if globals_:
            out.append(Global(span, tuple(globals_)))
        if nonlocals:
            out.append(Nonlocal(span, tuple(nonlocals)))
        return tuple(out)


def _append_once(names, name):
    if name not in names:
        names.append(name)


def _declared_reads(node, names, nested, class_reads, nested_reads):
    """Collect the reads of ``names`` in ``node``.

    ``class_reads`` gets those evaluated in the class scope itself;
    ``nested_reads`` those in a function, lambda, class or comprehension body
    nested in it (an outermost comprehension iterable and a header belong to
    the class scope).
    """
    if node is None or isinstance(node, (str, int, float, bool, bytes)):
        return
    if isinstance(node, tuple):
        for item in node:
            _declared_reads(item, names, nested, class_reads, nested_reads)
        return
    if isinstance(node, Name):
        if node.ident in names:
            _append_once(nested_reads if nested else class_reads, node.ident)
        return
    if isinstance(node, Lambda):
        for param in node.params:
            _declared_reads(param.default, names, nested, class_reads, nested_reads)
        _declared_reads(node.body, names, True, class_reads, nested_reads)
        return
    if isinstance(node, FuncDef):
        _declared_reads(node.decorators, names, nested, class_reads, nested_reads)
        for arg in node.args:
            _declared_reads(arg.default, names, nested, class_reads, nested_reads)
        _declared_reads(node.body, names, True, class_reads, nested_reads)
        return
    if isinstance(node, ClassDef):
        _declared_reads((node.bases, node.keywords, node.decorators), names, nested, class_reads, nested_reads)
        _declared_reads(node.body, names, True, class_reads, nested_reads)
        return
    parts = _comprehension_parts(node)
    if parts is not None:
        heads, clauses = parts
        _declared_reads(heads, names, True, class_reads, nested_reads)
        outermost = True
        for clause in clauses:
            _declared_reads(clause[1], names, nested if outermost else True, class_reads, nested_reads)
            _declared_reads(clause[2], names, True, class_reads, nested_reads)
            outermost = False
        return
    for field_name in _dataclass_field_names(node):
        if field_name not in _SKIP_FIELDS:
            _declared_reads(_dataclass_field_value(node, field_name, None), names, nested, class_reads, nested_reads)


def _check_global_defaults(definition, global_names, in_function):
    """Parameter defaults run outside the run function, in class_gen's lookup."""
    if not in_function or not global_names:
        return
    class_reads = []
    nested_reads = []
    for arg in definition.args:
        _declared_reads(arg.default, global_names, False, class_reads, nested_reads)
    if class_reads:
        _unsupported(definition, "reads a name the class declares global in a parameter default")


def _read(block, expr):
    """Rewrite the class-scope reads of ``expr``."""
    if expr is None:
        return None
    if isinstance(expr, Name):
        if expr.ident in block.declared:
            _append_once(block.read_names, expr.ident)
        if expr.ident in block.class_names:
            key = _text(expr.span, block.key(expr.ident))
            present = Compare(expr.span, BoolType(name="bool"), "in", key, block.namespace(expr.span))
            value = Subscript(expr.span, _dyn(), block.namespace(expr.span), key)
            return IfExpr(expr.span, _dyn(), present, value, expr)
        return expr
    if isinstance(expr, Lambda):
        params = []
        for param in expr.params:
            params.append(replace(param, default=_read(block, param.default)))
        return replace(expr, params=tuple(params))
    if _is_walrus(expr):
        _unsupported(expr, "binds a name with an assignment expression")
    parts = _comprehension_parts(expr)
    if parts is not None:
        heads, clauses = parts
        if clauses:
            target, iter_expr, ifs, source = clauses[0]
            clauses = ((target, _read(block, iter_expr), ifs, source),) + tuple(clauses[1:])
        return _rebuild_comprehension(expr, heads, clauses)
    return _rewrite_fields(block, expr)


def _rewrite_fields(block, node):
    # The field walk the hoisting passes use, which self-hosted pcc runs too.
    changes = {}
    for field_name in _dataclass_field_names(node):
        if field_name in _SKIP_FIELDS:
            continue
        value = _dataclass_field_value(node, field_name, None)
        rewritten = _read_value(block, value)
        if rewritten is not value:
            changes[field_name] = rewritten
    if not changes:
        return node
    return replace(node, **changes)


def _read_value(block, value):
    if isinstance(value, tuple):
        items = []
        changed = False
        for item in value:
            rewritten = _read_value(block, item)
            changed = changed or rewritten is not item
            items.append(rewritten)
        return tuple(items) if changed else value
    if value is None or isinstance(value, (Arg, ExceptHandler)) or not _dataclass_field_names(value):
        return value
    return _read(block, value)


def _bind(block, target, stores):
    """A target binding locals; ``stores`` gets the namespace stores after it."""
    span = target.span
    if isinstance(target, Name):
        local = block.temporary()
        stores.append(block.store(span, target.ident, _name(span, local)))
        return _name(span, local)
    if isinstance(target, (TupleExpr, ListExpr)):
        return replace(target, elems=tuple(_bind(block, elem, stores) for elem in target.elems))
    if (isinstance(target, Call) and isinstance(target.func, Name)
            and target.func.ident in ("*", "__starred__") and len(target.args) == 1):
        return replace(target, args=(_bind(block, target.args[0], stores),))
    # An attribute or subscript target stores into an object it reads.
    return _read(block, target)


def _statements(block, statements):
    out = []
    for statement in statements:
        out.extend(_statement(block, statement))
    if not out:
        out.append(Pass(block.span))
    return tuple(out)


def _optional_statements(block, statements):
    return _statements(block, statements) if statements else ()


def _statement(block, statement):
    span = statement.span
    if isinstance(statement, ClassDef):
        _unsupported(statement, "defines a class inside a compound statement")
    if isinstance(statement, (Global, Nonlocal)):
        # lower_class_body_statements collected the declaration; the
        # function declares the names it uses at its head.
        return ()
    if isinstance(statement, FuncDef):
        return _definition(block, statement)
    if isinstance(statement, Assign):
        value = _read(block, statement.value)
        if len(statement.targets) == 1 and isinstance(statement.targets[0], Name):
            return (block.store(span, statement.targets[0].ident, value),)
        stores = []
        targets = tuple(_bind(block, target, stores) for target in statement.targets)
        return (replace(statement, targets=targets, value=value),) + tuple(stores)
    if isinstance(statement, AugAssign):
        target = statement.target
        if isinstance(target, Name):
            local = _name(span, block.temporary())
            # LOAD_NAME, the in-place operation on that value, STORE_NAME.
            return (
                Assign(span, (local,), _read(block, target)),
                replace(statement, target=local, value=_read(block, statement.value)),
                block.store(span, target.ident, local),
            )
        return (replace(statement, target=_read(block, target), value=_read(block, statement.value)),)
    if isinstance(statement, Delete):
        out = []
        others = []
        for target in statement.targets:
            if isinstance(target, Name):
                out.append(block.delete(span, target.ident))
            else:
                others.append(_read(block, target))
        if others:
            out.insert(0, replace(statement, targets=tuple(others)))
        return tuple(out)
    if isinstance(statement, (If, While)):
        return (replace(
            statement, cond=_read(block, statement.cond),
            body=_statements(block, statement.body),
            else_body=_optional_statements(block, statement.else_body),
        ),)
    if isinstance(statement, For):
        stores = []
        target = _bind(block, statement.target, stores)
        return (replace(
            statement, target=target, iter=_read(block, statement.iter),
            body=tuple(stores) + _statements(block, statement.body),
            else_body=_optional_statements(block, statement.else_body),
        ),)
    if isinstance(statement, With):
        stores = []
        items = []
        for context, target in statement.items:
            items.append((_read(block, context), None if target is None else _bind(block, target, stores)))
        return (replace(statement, items=tuple(items), body=tuple(stores) + _statements(block, statement.body)),)
    if isinstance(statement, Try):
        handlers = []
        for handler in statement.handlers:
            body = _statements(block, handler.body)
            name = handler.name
            if name:
                local = block.temporary()
                # ``except E as n`` binds n, and unbinds it however the
                # handler ends: ``n = e; try: body finally: n = None; del n``.
                cleanup = (
                    block.store(handler.span, name, NoneLit(handler.span, NoneType(name="None"))),
                    block.delete(handler.span, name),
                )
                body = (block.store(handler.span, name, _name(handler.span, local)),
                        Try(handler.span, body, (), (), cleanup))
                name = local
            handlers.append(replace(handler, exc_type=_read(block, handler.exc_type), name=name, body=body))
        return (replace(
            statement, body=_statements(block, statement.body), handlers=tuple(handlers),
            else_body=_optional_statements(block, statement.else_body),
            finally_body=_optional_statements(block, statement.finally_body),
        ),)
    if isinstance(statement, Import):
        out = []
        for module, alias in statement.names:
            local = block.temporary()
            if alias is None and "." in module:
                # ``import a.b`` imports a.b and binds the top package a.
                out.append(replace(statement, names=((module, block.temporary()),)))
                top = module.split(".", 1)[0]
                out.append(replace(statement, names=((top, local),)))
                out.append(block.store(span, top, _name(span, local)))
            else:
                out.append(replace(statement, names=((module, local),)))
                out.append(block.store(span, alias or module, _name(span, local)))
        return tuple(out)
    if isinstance(statement, ImportFrom):
        names = []
        stores = []
        for imported, alias in statement.names:
            if imported == "*":
                _unsupported(statement, "imports * into a class body")
            local = block.temporary()
            names.append((imported, local))
            stores.append(block.store(span, alias or imported, _name(span, local)))
        return (replace(statement, names=tuple(names)),) + tuple(stores)
    return (_rewrite_fields(block, statement),)


def _definition(block, definition):
    """Hoist a function S defines; S binds it to the name."""
    _check_global_defaults(definition, block.global_names, block.in_function)
    hidden = hidden_definition_name(block.index * 1000 + len(block.hoisted) + 1, definition.name)
    # Published, in class_gen's source order, before S runs.
    block.hoisted.append(replace(definition, name=hidden, decorators=(), span=block.span))
    parameter = block.prefix + "f" + str(len(block.hoisted))
    block.parameters.append(parameter)
    value = _name(definition.span, parameter)
    index = len(definition.decorators) - 1
    while index >= 0:
        value = Call(definition.span, _dyn(), _read(block, definition.decorators[index]), (value,))
        index -= 1
    return (block.store(definition.span, definition.name, value),)


def _static_unpack(target, value) -> bool:
    """class_gen's ``_class_attr_unpack_pairs``: names unpacked from a literal."""
    if not isinstance(target, TupleExpr) or not isinstance(value, TupleExpr):
        return False
    if len(target.elems) != len(value.elems):
        return False
    for target_elem, value_elem in zip(target.elems, value.elems):
        if not isinstance(target_elem, Name) and not _static_unpack(target_elem, value_elem):
            return False
    return True


def _class_gen_event(statement) -> bool:
    """Whether class_gen runs ``statement`` as one of its own events.

    An assignment is one when each target is a name or a literal tuple
    unpack; a subscript or attribute target (``table[key] = value``) or a
    dynamic unpack runs through a function like a compound statement.
    class_gen evaluates the value once for each target, so ``a = b = f()``
    does too: both names must get the one result.
    """
    if isinstance(statement, Assign):
        if len(statement.targets) > 1 and not isinstance(statement.value, _REPEATABLE_VALUES):
            return False
        for target in statement.targets:
            if not isinstance(target, Name) and not _static_unpack(target, statement.value):
                return False
        return True
    return isinstance(statement, _EVENT_STATEMENTS)


def _event_needs_function(statement, declared, global_names, in_function):
    """Whether a class_gen event binds a declared name or reads a global one."""
    for name in collect_scope_bindings((statement,)):
        if name in declared:
            if isinstance(statement, ClassDef):
                _unsupported(statement, "binds a name the class declares global or nonlocal")
            return True
    if isinstance(statement, FuncDef):
        _check_global_defaults(statement, global_names, in_function)
    if not in_function or not global_names:
        return False
    class_reads = []
    nested_reads = []
    if isinstance(statement, FuncDef):
        _declared_reads(statement.decorators, global_names, False, class_reads, nested_reads)
    elif isinstance(statement, ClassDef):
        heads = (statement.bases, statement.keywords, statement.decorators)
        _declared_reads(heads, global_names, False, class_reads, nested_reads)
        if class_reads:
            _unsupported(statement, "reads a name the class declares global in a class header")
        return False
    else:
        _declared_reads(statement, global_names, False, class_reads, nested_reads)
    return len(class_reads) > 0


def _record_self_target(target, names):
    if isinstance(target, Attr):
        if isinstance(target.obj, Name) and target.obj.ident == "self":
            names.add(target.name)
    elif isinstance(target, (TupleExpr, ListExpr)):
        for item in target.elems:
            _record_self_target(item, names)


def with_static_attributes(body):
    """Lower the implicit end-of-class store before private-name mangling.

    CPython records the spelling of Store targets on the name self, even
    inside a nested function. Augmented writes use a load context, and a
    nested class starts its own collection. Synthetic dataclass methods
    are generated later and must not contribute to this tuple.
    """
    names = set()
    explicit = False
    pending = list(body)
    while pending:
        stmt = pending.pop()
        if isinstance(stmt, Assign) and stmt.has_value:
            for target in stmt.targets:
                if isinstance(target, Name) and target.ident == "__static_attributes__":
                    explicit = True
                _record_self_target(target, names)
        elif isinstance(stmt, FuncDef):
            pending.extend(stmt.body)
        elif isinstance(stmt, (If, While, For)):
            if isinstance(stmt, For):
                _record_self_target(stmt.target, names)
            pending.extend(stmt.body)
            pending.extend(stmt.else_body)
        elif isinstance(stmt, With):
            for item in stmt.items:
                _record_self_target(item[1], names)
            pending.extend(stmt.body)
        elif isinstance(stmt, Try):
            pending.extend(stmt.body)
            for handler in stmt.handlers:
                pending.extend(handler.body)
            pending.extend(stmt.else_body)
            pending.extend(stmt.finally_body)
    if not names and not explicit:
        # The normal empty-tuple publication also handles empty bodies.
        return body
    span = body[-1].span
    string = StrType("str")
    values = tuple(StrLit(span, string, name) for name in sorted(names))
    ty = TupleType("tuple", tuple(string for _ in values))
    target = Name(span, ty, "__static_attributes__")
    return tuple(body) + (Assign(span, (target,), TupleExpr(span, ty, values)),)


def lower_class_body_statements(class_name, body, in_function):
    """A class body with each compound statement run by a hidden function.

    ``in_function`` says whether a function encloses the class.
    """
    statements = tuple(body)
    global_names = scope_declared_names(statements, True, False)
    declared = []
    for name in global_names:
        _append_once(declared, name)
    for name in scope_declared_names(statements, False, True):
        _append_once(declared, name)
    class_names = set()
    for name in collect_scope_bindings(statements):
        if name not in declared:
            class_names.add(name)
    out = []
    index = 0
    for statement in statements:
        if declared and isinstance(statement, (Global, Nonlocal)):
            continue
        if _class_gen_event(statement) and (
                not declared
                or not _event_needs_function(statement, declared, global_names, in_function)):
            out.append(statement)
            continue
        index += 1
        block = _Block(class_name, index, class_names, statement.span, declared, global_names, in_function)
        rewritten = _statement(block, statement)
        span = statement.span
        head = block.declarations(span)
        if head:
            if in_function and global_names:
                class_reads = []
                nested_reads = []
                _declared_reads(rewritten, global_names, False, class_reads, nested_reads)
                for name in nested_reads:
                    if name in block.read_names or name in block.bound_names:
                        _unsupported(statement, "reads a name the class declares global "
                                     "in both the class scope and a nested scope")
            rewritten = head + rewritten
        dyn = _dyn()
        args = [Arg(block.cls, dyn, None, "pos")]
        for parameter in block.parameters:
            args.append(Arg(parameter, dyn, None, "pos"))
        function = FuncDef(
            span=span, name=block.function, args=tuple(args), return_ty=dyn,
            body=rewritten, decorators=(_name(span, "staticmethod"),),
        )
        bound = []
        for name in collect_scope_bindings((statement,)):
            if name not in declared:
                bound.append(_text(span, mangle_private_name(class_name, name)))
        out.extend(block.hoisted)
        out.append(function)
        call_args = [_name(span, block.function), TupleExpr(span, dyn, tuple(bound))]
        for hidden in block.hoisted:
            call_args.append(_name(span, hidden.name))
        out.append(ExprStmt(span, Call(span, dyn, _name(span, RUN_FUNCTION), tuple(call_args))))
    return tuple(out)
