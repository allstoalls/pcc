"""A class body's compound statements, run as functions when the class is created.

class_gen runs a class body as events in source order: attribute bindings,
annotations, method publications and expression statements. Python runs the
other statements of a class body too -- ``if``/``for``/``while``/``try``/
``with``, imports, augmented assignments, ``del`` -- with the class namespace
as their locals: a name they bind is stored in the namespace (STORE_NAME); a
name they read is looked up there, then in the enclosing scopes and the
builtins (LOAD_NAME); a name they delete must be there (DELETE_NAME).

lower_class_body_statements turns each such top-level statement S into a
class-body function that class_gen keeps hidden, and a statement that calls
it with the class object once the preceding events have run:

- a name S binds is stored with ``setattr(cls, name, value)`` (an ``except
  ... as`` name is deleted again when the handler finishes, and ``del name``
  is ``delattr``, or NameError when the namespace lacks it); a binding target
  that is not a plain name binds a local of the function first;
- a read of a name the class body binds is ``cls.__dict__[name]`` while the
  namespace holds it, and the module's or builtin name otherwise, whatever
  an enclosing function binds;
- a function S defines is hoisted to a hidden class-body function before S,
  compiled like a split method, and passed to the function, which binds it
  (through its decorators); S evaluates its parameter defaults when it runs
  the ``def``, which makes a function of its own with them each time;
- nested functions, lambda bodies and comprehension bodies do not see class
  names and are left alone; a lambda's defaults and a comprehension's
  outermost iterable are evaluated in the class scope and rewritten.

``__pcc_class_run__(function, names, hidden...)`` is the call class_gen runs;
``names`` lists what S may bind, which class_gen declares. A simple statement
with an assignment expression inside its value runs so too, for the name is
bound while the rest is still to be evaluated.

A nested class statement runs in such a function as well, as a local class of
it that keeps the written name and qualified name. Outside a function it
stays an event, made with the module's own classes, when nothing can tell
that it is made early (_made_early).

A metaclass with a ``__new__`` or ``__prepare__`` of its own receives the
namespace before there is a class. Only class_gen knows such a class, and it
compiles the function from namespace_run_body: the stores and deletions act
on the mapping the function is called with, and a name is read again as the
source wrote it, for class_gen to look up in that mapping first.

A name the class body declares ``global`` or ``nonlocal`` is not a class
name: the class scope binds and reads its owner (STORE_GLOBAL/STORE_DEREF),
while methods, lambda bodies and comprehension bodies keep their ordinary
lookup, which skips the class scope. A statement that binds such a name runs
as a function that repeats the declaration and binds the name plainly. A read
of a ``global`` name becomes a GLOBAL_READ, and so does one of a class name
that no earlier statement binds, when a function encloses the class and could
bind the name too. A statement there that reads a class name an earlier one
may have bound runs as a function, which asks the namespace. A statement in a
function that binds a ``global`` name and reads it in a lambda or
comprehension body raises NotImplementedError; so does an annotated
assignment or a decorated method's default that reads a name which may be
bound or has an assignment expression.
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
    Raise,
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
    FUNCTION_REDEFINE,
    GLOBAL_READ,
    NAME_UNDEFINED,
    _comprehension_parts,
    _is_walrus,
    _rebuild_comprehension,
    collect_scope_bindings,
    scope_declared_names,
)
from pcc.frontends.python.method_decorators import (
    decorator_name,
    has_no_receiver_parameter,
    hidden_definition_name,
    native_method_decorator,
    public_method_name,
)
from pcc.frontends.python.private_names import mangle_private_name, source_name


RUN_FUNCTION = "__pcc_class_run__"
# Every name the functions made here add to the source's starts so.
BLOCK_NAME_PREFIX = "__pcc_cb"

# Statements class_gen already runs as class-body events.
_EVENT_STATEMENTS = (FuncDef, ClassDef, Assign, ExprStmt, Pass)
# Values that a second evaluation cannot tell from the first.
_REPEATABLE_VALUES = (Name, IntLit, FloatLit, BoolLit, StrLit, NoneLit)
_BINDING_STATEMENTS = (Assign, AugAssign, FuncDef, ClassDef, Import, ImportFrom)
_CONSTANTS = (IntLit, FloatLit, BoolLit, StrLit, NoneLit)
_SKIP_FIELDS = ("span", "ty", "annotation", "return_ty")
# What _runs_code knows to have no effect besides its result.
_QUIET_CALLS = ("auto", "field", "TypeVar", "frozenset", "set", "dict", "list", "tuple", "object")
_QUIET_CLASS_DECORATORS = ("dataclass", "unique", "final", "total_ordering", "runtime_checkable")
_QUIET_BASES = (
    "object", "type", "int", "str", "float", "bytes", "tuple", "list", "dict", "set", "frozenset",
    "Exception", "BaseException", "ValueError", "TypeError", "KeyError", "RuntimeError", "LookupError",
    "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "EnumMeta", "EnumType",
    "ABC", "ABCMeta", "Protocol", "Generic", "NamedTuple", "TypedDict",
)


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


def _truth(span, value):
    return BoolLit(span, BoolType(name="bool"), value)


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

    def __init__(self, class_name, index, class_names, span, declared, global_names, unbound):
        self.class_name = class_name
        self.index = index
        self.prefix = BLOCK_NAME_PREFIX + str(index) + "_"
        self.function = hidden_definition_name(index * 1000, "run")
        self.cls = self.prefix + "cls"
        self.class_names = class_names
        self.span = span
        self.hoisted = []
        self.parameters = []
        self.temporaries = 0
        # How many loops of S enclose the statement being rewritten.
        self.loops = 0
        # Names the class declares global or nonlocal; the ones this block
        # binds, which its function declares in turn.
        self.declared = declared
        self.global_names = global_names
        # Class names the namespace may lack here, which an enclosing
        # function could bind as well.
        self.unbound = unbound
        self.bound_names = []

    def key(self, name):
        return mangle_private_name(self.class_name, name)

    def temporary(self):
        self.temporaries += 1
        return self.prefix + "t" + str(self.temporaries)

    def namespace(self, span):
        return Attr(span, _dyn(), _name(span, self.cls), "__dict__")

    def holds(self, span, key):
        return Compare(span, BoolType(name="bool"), "in", key, self.namespace(span))

    def read(self, expr):
        key = _text(expr.span, self.key(expr.ident))
        value = Subscript(expr.span, _dyn(), self.namespace(expr.span), key)
        other = _global_read(expr, False) if expr.ident in self.unbound else expr
        return IfExpr(expr.span, _dyn(), self.holds(expr.span, key), value, other)

    def store(self, span, name, value):
        if name in self.declared:
            _append_once(self.bound_names, name)
            return Assign(span, (_name(span, name),), value)
        return ExprStmt(span, _call(span, "setattr", _name(span, self.cls), _text(span, self.key(name)), value))

    def written(self, target):
        """What the assignment expression binding ``target`` stores into."""
        if not isinstance(target, Name):
            _unsupported(target, "assigns to an attribute or item inside an expression")
        if target.ident in self.declared:
            _append_once(self.bound_names, target.ident)
            return target
        return Attr(target.span, _dyn(), _name(target.span, self.cls), self.key(target.ident))

    def delete(self, span, name):
        if name in self.declared:
            _append_once(self.bound_names, name)
            return Delete(span, (_name(span, name),))
        key = _text(span, self.key(name))
        delete = ExprStmt(span, _call(span, "delattr", _name(span, self.cls), key))
        missing = Raise(span, _call(span, NAME_UNDEFINED, key), None)
        return If(span, self.holds(span, key), (delete,), (missing,))

    def declarations(self, span):
        """The function's own ``global``/``nonlocal`` for the names it binds.

        A nonlocal name it only reads resolves through the enclosing scopes
        to the same cell without a declaration.
        """
        globals_ = []
        nonlocals = []
        for name in self.bound_names:
            _append_once(globals_ if name in self.global_names else nonlocals, name)
        out = []
        if globals_:
            out.append(Global(span, tuple(globals_)))
        if nonlocals:
            out.append(Nonlocal(span, tuple(nonlocals)))
        return tuple(out)


class _GlobalReads:
    """The rewriting of an event whose class-scope reads of ``class_names``
    come before any statement that binds them."""

    def __init__(self, class_names, global_names):
        self.class_names = class_names
        self.global_names = global_names

    def read(self, expr):
        return _global_read(expr, False)

    def written(self, target):
        return target


def _global_read(expr, declared):
    span = expr.span
    return _call(span, GLOBAL_READ, _text(span, expr.ident), _truth(span, declared))


def _append_once(names, name):
    if name not in names:
        names.append(name)


def _declared_reads(node, names, nested, class_reads, nested_reads):
    """Collect the reads of ``names`` in ``node``.

    ``class_reads`` gets those evaluated in the class scope itself;
    ``nested_reads`` those in a function, lambda, class or comprehension body
    nested in it (an outermost comprehension iterable and a header belong to
    the class scope). ``names`` None stands for every name.
    """
    if node is None or isinstance(node, (str, int, float, bool, bytes)):
        return
    if isinstance(node, tuple):
        for item in node:
            _declared_reads(item, names, nested, class_reads, nested_reads)
        return
    if isinstance(node, Name):
        if names is None or node.ident in names:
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
    if _is_walrus(node):
        _declared_reads(node.args[1], names, nested, class_reads, nested_reads)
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


def _read(block, expr):
    """Rewrite the class-scope reads of ``expr``."""
    if expr is None:
        return None
    if isinstance(expr, Name):
        if expr.ident in block.global_names:
            return _global_read(expr, True)
        if expr.ident in block.class_names:
            return block.read(expr)
        return expr
    if isinstance(expr, Call) and expr.builtin_callee:
        # A synthetic builtin is not read from the class namespace.
        return replace(expr, args=_read_value(block, expr.args), kwargs=_read_value(block, expr.kwargs))
    if isinstance(expr, Lambda):
        params = []
        for param in expr.params:
            params.append(replace(param, default=_read(block, param.default)))
        return replace(expr, params=tuple(params))
    if _is_walrus(expr):
        return replace(expr, args=(block.written(expr.args[0]), _read(block, expr.args[1])))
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


def _loop_statements(block, statements):
    block.loops += 1
    out = _statements(block, statements)
    block.loops -= 1
    return out


def _optional_statements(block, statements):
    return _statements(block, statements) if statements else ()


def _statement(block, statement):
    span = statement.span
    if isinstance(statement, ClassDef):
        return _class_definition(block, statement)
    if isinstance(statement, (Global, Nonlocal)):
        # lower_class_body_statements collected the declaration; the
        # function declares the names it uses at its head.
        return ()
    if isinstance(statement, FuncDef):
        return _definition(block, statement)
    if isinstance(statement, Assign):
        if not statement.has_value and isinstance(statement.targets[0], Name):
            # ``x: int`` binds nothing.
            return ()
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
                out.append(block.delete(target.span, target.ident))
            else:
                others.append(_read(block, target))
        if others:
            out.insert(0, replace(statement, targets=tuple(others)))
        return tuple(out)
    if isinstance(statement, If):
        return (replace(
            statement, cond=_read(block, statement.cond),
            body=_statements(block, statement.body),
            else_body=_optional_statements(block, statement.else_body),
        ),)
    if isinstance(statement, While):
        return (replace(
            statement, cond=_read(block, statement.cond),
            body=_loop_statements(block, statement.body),
            else_body=_optional_statements(block, statement.else_body),
        ),)
    if isinstance(statement, For):
        stores = []
        target = _bind(block, statement.target, stores)
        return (replace(
            statement, target=target, iter=_read(block, statement.iter),
            body=tuple(stores) + _loop_statements(block, statement.body),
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
    hidden = hidden_definition_name(block.index * 1000 + len(block.hoisted) + 1, definition.name)
    span = definition.span
    none = NoneLit(span, NoneType(name="None"))
    parameters = []
    defaults = []
    redefine = block.loops > 0
    for arg in definition.args:
        default = arg.default
        if default is not None and not isinstance(default, _CONSTANTS):
            # Only the ``def`` evaluates it; until then None has its place.
            redefine = True
            arg = replace(arg, default=none)
        parameters.append(arg)
        if arg.name != "":
            defaults.append(none if default is None else default)
    # Published, in class_gen's source order, before S runs. As in
    # split_general_method_decorators, a function without a receiver
    # parameter is a static method there, and S takes its ``__func__``.
    unreceived = has_no_receiver_parameter(replace(definition, decorators=()))
    kind = (_name(span, "staticmethod"),) if unreceived else ()
    block.hoisted.append(replace(
        definition, name=hidden, args=tuple(parameters), decorators=kind, span=block.span))
    parameter = block.prefix + "f" + str(len(block.hoisted))
    block.parameters.append(parameter)
    value = _name(span, parameter)
    if unreceived:
        value = Attr(span, _dyn(), value, "__func__")
    if redefine:
        elements = []
        for default in defaults:
            elements.append(_read(block, default))
        value = _call(span, FUNCTION_REDEFINE, value, TupleExpr(span, _dyn(), tuple(elements)))
    index = len(definition.decorators) - 1
    while index >= 0:
        value = Call(definition.span, _dyn(), _read(block, definition.decorators[index]), (value,))
        index -= 1
    return (block.store(definition.span, definition.name, value),)


def _class_definition(block, definition):
    """A class S defines is a local class of the function under a name the
    source cannot spell: its methods do not see the names of this class."""
    span = definition.span
    if definition.name in block.global_names:
        # The function declares the name too, and binds it itself.
        _append_once(block.bound_names, definition.name)
        local = definition.name
    else:
        local = block.temporary()
    made = replace(
        definition, name=local, source_name=source_name(definition),
        body=_with_run_classes(definition),
        bases=_read_value(block, definition.bases),
        keywords=_read_value(block, definition.keywords),
        decorators=_read_value(block, definition.decorators),
    )
    if local == definition.name:
        return (made,)
    return (made, block.store(span, definition.name, _name(span, local)))


def _with_run_classes(definition):
    """The body of a class that becomes a local one, where nothing makes the
    classes _made_early left for the hoisting pass to declare."""
    classes = set()
    index = 0
    for statement in definition.body:
        if isinstance(statement, ClassDef):
            classes.add(statement.name)
        elif run_call_parts(statement) is not None:
            index += 1
    if not classes:
        return definition.body
    name = source_name(definition)
    out = []
    for statement in definition.body:
        if isinstance(statement, ClassDef):
            index += 1
            block = _Block(name, index, classes, statement.span, (), (), set())
            out.extend(_run_statement(block, statement, _statement(block, statement)))
        else:
            out.append(statement)
    return tuple(out)


def _calls_unknown(node) -> bool:
    """Whether evaluating ``node`` calls something not known to have no effect
    and to depend on nothing an earlier statement does."""
    if node is None or isinstance(node, (str, int, float, bool, bytes)):
        return False
    if isinstance(node, tuple):
        for item in node:
            if _calls_unknown(item):
                return True
        return False
    if isinstance(node, Lambda):
        for param in node.params:
            if _calls_unknown(param.default):
                return True
        return False
    if isinstance(node, Call) and decorator_name(node.func) not in _QUIET_CALLS:
        return True
    for field_name in _dataclass_field_names(node):
        if field_name not in _SKIP_FIELDS and _calls_unknown(_dataclass_field_value(node, field_name, None)):
            return True
    return False


def _runs_code(statement) -> bool:
    """Whether running a class_gen event may do more than bind its name."""
    if isinstance(statement, FuncDef):
        for decorator in statement.decorators:
            if not native_method_decorator(decorator):
                return True
        return _calls_unknown(_class_scope_part(statement)[1])
    if isinstance(statement, ClassDef):
        for base in statement.bases:
            if isinstance(base, Subscript):
                base = base.obj
            if decorator_name(base) not in _QUIET_BASES:
                return True
        for key, value in statement.keywords:
            if key != "metaclass" or decorator_name(value) not in _QUIET_BASES:
                return True
        for decorator in statement.decorators:
            if decorator_name(decorator) not in _QUIET_CLASS_DECORATORS:
                return True
        for inner in statement.body:
            if _runs_code(inner):
                return True
        return False
    if isinstance(statement, Assign):
        return _calls_unknown(statement.value)
    if isinstance(statement, ExprStmt):
        return _calls_unknown(statement.expr)
    return not isinstance(statement, (Pass, Global, Nonlocal))


def _made_early(statement, earlier, class_names, declared) -> bool:
    """Whether a class in the body of a module-level class can be made before
    the outer class statement starts, which lets the hoisting pass declare it
    with the module's own classes.

    That must not show: its header reads no name of the class except classes
    made early themselves, which nothing else binds, and either it or every
    statement before it only binds names.
    """
    if statement.name in declared:
        return False
    for name in _event_reads(statement, class_names.union(declared)):
        makers = []
        for other in earlier:
            if name in collect_scope_bindings((other,)):
                makers.append(other)
        if len(makers) != 1 or not isinstance(makers[0], ClassDef):
            return False
    if not _runs_code(statement):
        return True
    for other in earlier:
        if _runs_code(other):
            return False
    return True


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
    does too: both names must get the one result. It binds the names of an
    unpack one after the other, so ``a, b = b, a`` is another.
    """
    if isinstance(statement, Assign):
        if len(statement.targets) > 1 and not isinstance(statement.value, _REPEATABLE_VALUES):
            return False
        for target in statement.targets:
            if isinstance(target, Name):
                continue
            if not _static_unpack(target, statement.value):
                return False
            read = []
            _declared_reads(statement.value, set(collect_scope_bindings((statement,))), False, read, [])
            if read:
                return False
        return True
    return isinstance(statement, _EVENT_STATEMENTS)


def _class_scope_part(statement):
    """What a class_gen event evaluates in the class scope itself."""
    if isinstance(statement, FuncDef):
        defaults = []
        for arg in statement.args:
            defaults.append(arg.default)
        return (statement.decorators, tuple(defaults))
    if isinstance(statement, ClassDef):
        return (statement.bases, statement.keywords, statement.decorators)
    if isinstance(statement, Assign):
        return statement.value
    return statement


def _event_reads(statement, names) -> list:
    """The ``names`` a class_gen event reads in the class scope."""
    class_reads = []
    if names:
        _declared_reads(_class_scope_part(statement), names, False, class_reads, [])
    return class_reads


def _written_inside(statement) -> tuple:
    """The names that assignment expressions in ``statement`` bind while the
    rest of it is still to run. In ``x = (y := value)`` they bind like further
    targets, which class_gen handles itself."""
    if isinstance(statement, Assign):
        value = statement.value
        while _is_walrus(value):
            value = value.args[1]
        statement = ExprStmt(statement.span, value)
    written = []
    collect_scope_bindings((statement,), None, written)
    names = []
    for name, _ty in written:
        names.append(name)
    return tuple(names)


def _keeps_class_gen(statement) -> bool:
    """Whether only class_gen can run ``statement``: it needs an annotation,
    or the hidden name of a decorated function, which the class must not hold."""
    return (isinstance(statement, Assign) and statement.annotation is not None
            or isinstance(statement, FuncDef) and statement.name != public_method_name(statement.name))


def _event_needs_function(statement, declared, uncertain):
    """Whether a class_gen event binds a declared name, or reads one of the
    names that are ``uncertain`` to be in the namespace yet."""
    for name in collect_scope_bindings((statement,)):
        if name in declared:
            return True
    if not _event_reads(statement, uncertain):
        return False
    if _keeps_class_gen(statement):
        _unsupported(statement, "reads a name that only the running program knows "
                     "whether the class or an enclosing function binds")
    return True


def _with_global_reads(statement, class_names, global_names):
    """The event with its class-scope reads of these names made global ones."""
    reader = _GlobalReads(class_names, global_names)
    if isinstance(statement, FuncDef):
        args = []
        for arg in statement.args:
            args.append(replace(arg, default=_read(reader, arg.default)))
        return replace(statement, args=tuple(args))
    if isinstance(statement, Assign):
        return replace(statement, value=_read(reader, statement.value))
    return _rewrite_fields(reader, statement)


def _unbound_names(statement, names) -> None:
    """Collect the names ``statement`` can delete, an ``except`` name too."""
    if isinstance(statement, Delete):
        for target in statement.targets:
            if isinstance(target, Name):
                names.add(target.ident)
        return
    if not isinstance(statement, (If, While, For, With, Try)):
        return
    for field_name in ("body", "else_body", "finally_body"):
        for inner in _dataclass_field_value(statement, field_name, ()):
            _unbound_names(inner, names)
    for handler in _dataclass_field_value(statement, "handlers", ()):
        if handler.name:
            names.add(handler.name)
        for inner in handler.body:
            _unbound_names(inner, names)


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


def _run_statement(block, statement, rewritten):
    """What class_gen gets for S: its hidden functions, the function that runs
    ``rewritten`` and the call of it."""
    span = statement.span
    dyn = _dyn()
    args = [Arg(block.cls, dyn, None, "pos")]
    for parameter in block.parameters:
        args.append(Arg(parameter, dyn, None, "pos"))
    function = FuncDef(
        span=span, name=block.function, args=tuple(args), return_ty=dyn,
        body=rewritten, decorators=(_name(span, "staticmethod"),),
        source_name=block.class_name,  # it runs as the class body
    )
    bound = []
    for name in collect_scope_bindings((statement,)):
        if name not in block.declared:
            bound.append(_text(span, block.key(name)))
    call_args = [_name(span, block.function), TupleExpr(span, dyn, tuple(bound))]
    for hidden in block.hoisted:
        call_args.append(_name(span, hidden.name))
    run = ExprStmt(span, Call(span, dyn, _name(span, RUN_FUNCTION), tuple(call_args)))
    return tuple(block.hoisted) + (function, run)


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
    # The class names each statement finds bound, and those it may find.
    bound_names = set()
    possible_names = set()
    seen = ()
    for statement in statements:
        if declared and isinstance(statement, (Global, Nonlocal)):
            continue
        unbound = class_names - bound_names if in_function else set()
        before = set(possible_names)
        deleted = set()
        _unbound_names(statement, deleted)
        bound_names -= deleted
        stored = collect_scope_bindings((statement,))
        written = _written_inside(statement)
        possible_names.update(stored)
        if isinstance(statement, _BINDING_STATEMENTS) and not (
                isinstance(statement, Assign) and not statement.has_value):
            for name in stored:
                if name not in written:
                    bound_names.add(name)
        if written and _keeps_class_gen(statement):
            _unsupported(statement, "binds a name with an assignment expression in an "
                         "annotated assignment or a decorated method's default")
        earlier = seen
        seen = seen + (statement,)
        if isinstance(statement, ClassDef):
            if not in_function and not written and _made_early(statement, earlier, class_names, declared):
                out.append(statement)
                continue
        elif not written and _class_gen_event(statement):
            unseen = unbound - before
            if _event_reads(statement, unseen.union(global_names)):
                statement = _with_global_reads(statement, unseen, global_names)
            if not _event_needs_function(statement, declared, unbound & before):
                out.append(statement)
                continue
        index += 1
        block = _Block(class_name, index, class_names, statement.span, declared, global_names, unbound)
        rewritten = _statement(block, statement)
        span = statement.span
        head = block.declarations(span)
        if head:
            if in_function and global_names:
                class_reads = []
                nested_reads = []
                _declared_reads(rewritten, global_names, False, class_reads, nested_reads)
                for name in nested_reads:
                    if name in block.bound_names:
                        _unsupported(statement, "binds a name the class declares global "
                                     "and reads it in a nested scope")
            rewritten = head + rewritten
        out.extend(_run_statement(block, statement, rewritten))
    return tuple(out)


def refuse_conditional_fields(body):
    """Refuse an annotated name in a compound statement of a dataclass or a
    NamedTuple. It is a field only when the statement runs, and the compiler
    lists the fields before that."""
    for statement in body:
        blocks = []
        if isinstance(statement, If):
            # Proven typing guards were resolved by the lifter. A name
            # ending in TYPE_CHECKING can also belong to application code.
            blocks.append(statement.body)
            blocks.append(statement.else_body)
        elif isinstance(statement, (While, For)):
            blocks = [statement.body, statement.else_body]
        elif isinstance(statement, With):
            blocks.append(statement.body)
        elif isinstance(statement, Try):
            blocks = [statement.body, statement.else_body, statement.finally_body]
            for handler in statement.handlers:
                blocks.append(handler.body)
        for block in blocks:
            for inner in block:
                if isinstance(inner, Assign) and inner.annotation is not None:
                    _unsupported(inner, "annotates a field that the class has only when it runs")
            refuse_conditional_fields(block)


def class_scope_reads(statements) -> tuple:
    """Every name ``statements`` of a class body read in the class scope."""
    class_reads = []
    _declared_reads(statements, None, False, class_reads, [])
    return tuple(class_reads)


def nested_scope_reads(statement, names) -> tuple:
    """The ``names`` a scope nested in ``statement`` of a class body may read:
    a lambda, a comprehension or a function. They are not the class's there."""
    nested_reads = []
    if names:
        _declared_reads(statement, names, False, [], nested_reads)
    return tuple(nested_reads)


def is_run_function(definition) -> bool:
    """Whether lower_class_body_statements made this function."""
    return (len(definition.args) > 0 and definition.args[0].name.startswith(BLOCK_NAME_PREFIX)
            and definition.args[0].name.endswith("_cls"))


def run_function_declared_names(definition) -> tuple:
    """The names a run function declares global or nonlocal, which are not
    names of the class."""
    names = []
    for statement in definition.body:
        if isinstance(statement, (Global, Nonlocal)):
            names.extend(statement.names)
    return tuple(names)


def namespace_run_body(definition):
    """The run function for a mapping that takes the place of its class.

    Undoes what _Block writes for a class: ``setattr(cls, key, value)`` is
    ``cls[key] = value``, a guarded ``delattr(cls, key)`` is ``del cls[key]``,
    a NameError taking the place of whatever that raises, ``cls.__dict__`` is ``cls``,
    another ``cls.name`` is ``cls["name"]``, and a guarded read is the name
    itself.
    """
    owner = definition.args[0].name
    body = _on_namespace_value(owner, definition.body)
    return replace(definition, body=body)


def _is_owner(node, owner) -> bool:
    return isinstance(node, Name) and node.ident == owner


def _asks_owner(condition, owner) -> bool:
    """Whether it is the ``key in cls.__dict__`` of _Block.holds."""
    return (isinstance(condition, Compare) and condition.op == "in"
            and _is_owner_attribute(condition.rhs, owner) and condition.rhs.name == "__dict__")


def _is_owner_attribute(node, owner) -> bool:
    return isinstance(node, Attr) and _is_owner(node.obj, owner)


def _on_namespace(owner, node):
    if isinstance(node, ExprStmt) and isinstance(node.expr, Call) and node.expr.args:
        call = node.expr
        if isinstance(call.func, Name) and _is_owner(call.args[0], owner):
            item = Subscript(node.span, _dyn(), call.args[0], call.args[1])
            return Assign(node.span, (item,), _on_namespace_value(owner, call.args[2]))
    if isinstance(node, (If, IfExpr)) and _asks_owner(node.cond, owner):
        if isinstance(node, IfExpr):
            return node.else_e
        # The NameError is raised after the handler, so the mapping's own
        # exception does not become its context.
        span = node.span
        flag = _name(span, owner + "_gone")
        item = Subscript(span, _dyn(), _name(span, owner), node.cond.lhs)
        handler = ExceptHandler(None, None, (Assign(span, (flag,), _truth(span, True)),), span)
        return If(span, _truth(span, True), (
            Assign(span, (flag,), _truth(span, False)),
            Try(span, (Delete(span, (item,)),), (handler,), (), ()),
            If(span, flag, node.else_body, ()),
        ), ())
    if _is_owner_attribute(node, owner):
        if node.name == "__dict__":
            return node.obj
        return Subscript(node.span, node.ty, node.obj, _text(node.span, node.name))
    changes = {}
    for field_name in _dataclass_field_names(node):
        if field_name in _SKIP_FIELDS:
            continue
        value = _dataclass_field_value(node, field_name, None)
        rewritten = _on_namespace_value(owner, value)
        if rewritten is not value:
            changes[field_name] = rewritten
    if not changes:
        return node
    return replace(node, **changes)


def _on_namespace_value(owner, value):
    if isinstance(value, tuple):
        items = []
        changed = False
        for item in value:
            rewritten = _on_namespace_value(owner, item)
            changed = changed or rewritten is not item
            items.append(rewritten)
        return tuple(items) if changed else value
    if value is None or not _dataclass_field_names(value):
        return value
    return _on_namespace(owner, value)
