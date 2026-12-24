"""Compile-time integer constants for freestanding and runtime-port modules.

A freestanding module (``__pcc_freestanding__ = True``) has no module init, so
it cannot hold a runtime global: every module-scope statement is rejected, and
``define_global_i64`` builds a *mutable* global whose reads are memory loads.
That is why the runtime's lifecycle tags and header offsets were spelled as
bare literals at each of their use sites -- naming them was not expressible,
not undesirable. ``freestanding_allocator.py`` in particular carries the
allocator's hottest provenance predicate and cannot afford a load where a
literal stands today.

This pass admits ``NAME = <integer constant>`` at module scope in a freestanding
module and substitutes it into every use, before type inference runs. A
constant is an integer literal, an earlier constant, or integer arithmetic on
constants whose result fits in 64 signed bits. What the
rest of the pipeline sees is exactly the literal that would otherwise be typed
out -- the same ``IntLit`` type the parser gives one, and the same
``UnaryOp('-', IntLit)`` shape it gives a negative literal -- so naming a
constant cannot change the emitted IR. That is the property the change is
gated on: re-emitting a renamed module must produce a byte-identical ``.ll``.

Shadowing is respected conservatively: if a function binds the name at all
(parameter, assignment, ``for`` target, ``except ... as``, ``with ... as``,
``global``/``nonlocal``, a nested ``def``), no use inside that function is
substituted. A name with any other value, or that is assigned more than once,
is not a constant and is left for the ordinary module-scope rejection to
report.

A runtime port (``__pcc_runtime_port__ = True``) does have module state: a
module-scope ``_NAME = 5`` or ``_NAME: i64 = 5`` there is a module variable,
and every use of it was a load from memory (6,615 uses of 1,467 names in 60
ports, header offsets and limb masks in inner loops among them). Its private
integer constants are substituted into their uses in the same way, and each
variable keeps its definition for any other object that reads it. As a port
has no module init either, a constant that is computed is defined with the
literal of its value. A name
qualifies only when the whole module binds it once, to an integer literal,
at module scope: a public name, one a function rebinds through ``global``,
or one bound again by any other statement stays an ordinary variable. An
ordinary module is never folded; there a module global has assignable
semantics for every other module.

Reflection goes through the wire schema rather than ``dataclasses``: this
module is inside the self-host closure, which has no host dataclass
implementation to reflect over.
"""

from __future__ import annotations

from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value, _py_ast_node_replace
from pcc.frontends.python.py_ast import Assign, AugAssign, BinOp, ClassDef, Delete, DynType, ExceptHandler, For, FuncDef, Global, IntLit, IntType, ListExpr, Module, Name, Nonlocal, TupleExpr, UnaryOp, With

_FREESTANDING_MARKER = "__pcc_freestanding__"
_RUNTIME_PORT_MARKER = "__pcc_runtime_port__"
# Type and position fields hold ``Type``/``SourceSpan`` nodes, which are not
# code and must never be rewritten or descended into.
_NON_CODE_FIELDS = ("span", "ty", "annotation", "return_ty")
_INT = IntType(name="int")
_DYN = DynType(name="dyn")


def _is_ast_node(value) -> bool:
    # ``None`` must be rejected before the schema is consulted:
    # ``type(None).__name__`` is ``"NoneType"``, which collides with the AST's
    # own ``NoneType`` and would otherwise answer "node with a ``name`` field"
    # for every absent optional child -- and ``getattr(None, "name", None)`` is
    # ``None`` again, so a generic walk recurses forever.
    if value is None:
        return False
    return len(_py_ast_field_names(value)) > 0


def _literal_int_value(expr):
    """The integer a literal expression denotes, or None if it is not one."""
    if isinstance(expr, IntLit):
        return expr.value
    if isinstance(expr, UnaryOp) and isinstance(expr.operand, IntLit):
        if expr.op == "-":
            return -expr.operand.value
        if expr.op == "+":
            return expr.operand.value
        if expr.op == "~":
            return ~expr.operand.value
    return None


def constant_int_value(expr, constants):
    """The value of integer arithmetic on literals and CONSTANTS, or None.

    A computed value that needs more than 64 signed bits is not a constant:
    the machine integer it would become could not hold it.
    """
    value = _literal_int_value(expr)
    if value is not None:
        return value
    if isinstance(expr, Name):
        return constants.get(expr.ident)
    if isinstance(expr, UnaryOp):
        operand = constant_int_value(expr.operand, constants)
        if operand is None:
            return None
        if expr.op == "-":
            value = -operand
        elif expr.op == "+":
            value = operand
        elif expr.op == "~":
            value = ~operand
    elif isinstance(expr, BinOp):
        left = constant_int_value(expr.lhs, constants)
        if left is None:
            return None
        right = constant_int_value(expr.rhs, constants)
        if right is None:
            return None
        op = expr.op
        if op == "+":
            value = left + right
        elif op == "-":
            value = left - right
        elif op == "*":
            value = left * right
        elif op == "//" and right != 0:
            value = left // right
        elif op == "%" and right != 0:
            value = left % right
        elif op == "&":
            value = left & right
        elif op == "|":
            value = left | right
        elif op == "^":
            value = left ^ right
        elif op == "<<" and 0 <= right <= 63:
            value = left << right
        elif op == ">>" and right >= 0:
            value = left >> right
    if value is None or not -(1 << 63) <= value < 1 << 63:
        return None
    return value


def _literal_expr(value: int, at: Name):
    """Spell ``value`` exactly as the parser would at ``at``'s position.

    The types matter as much as the shape: the parser gives every ``IntLit`` an
    ``int`` type and leaves the ``UnaryOp`` wrapping a negative literal ``dyn``.
    Reusing the Name's own type would hand inference a ``dyn`` literal and
    change what gets emitted, which is the one thing this pass must not do.
    """

    if value < 0:
        return UnaryOp(
            span=at.span,
            ty=_DYN,
            op="-",
            operand=IntLit(span=at.span, ty=_INT, value=-value),
        )
    return IntLit(span=at.span, ty=_INT, value=value)


def _collect_target_names(target, out) -> None:
    if isinstance(target, Name):
        out.add(target.ident)
        return
    if isinstance(target, TupleExpr) or isinstance(target, ListExpr):
        for element in target.elems:
            _collect_target_names(element, out)
    # ``x.f = v`` and ``x[i] = v`` read ``x``; neither binds it.


def _collect_bound_names(node, out) -> None:
    """Every name the subtree binds, so a shadowed constant is left alone."""
    if isinstance(node, FuncDef):
        out.add(node.name)
        for arg in node.args:
            if arg.name:
                out.add(arg.name)
    elif isinstance(node, Assign):
        for target in node.targets:
            _collect_target_names(target, out)
    elif isinstance(node, AugAssign):
        _collect_target_names(node.target, out)
    elif isinstance(node, For):
        _collect_target_names(node.target, out)
    elif isinstance(node, With):
        for item in node.items:
            if item[1] is not None:
                _collect_target_names(item[1], out)
    elif isinstance(node, ExceptHandler):
        if node.name:
            out.add(node.name)
    elif isinstance(node, Global) or isinstance(node, Nonlocal):
        for bound in node.names:
            out.add(bound)
    elif isinstance(node, Delete):
        for target in node.targets:
            _collect_target_names(target, out)
    for field_name in _py_ast_field_names(node):
        if field_name in _NON_CODE_FIELDS:
            continue
        _collect_bound_names_in(_py_ast_field_value(node, field_name, None), out)


def _collect_bound_names_in(value, out) -> None:
    if isinstance(value, tuple):
        for item in value:
            _collect_bound_names_in(item, out)
        return
    if _is_ast_node(value):
        _collect_bound_names(value, out)


def _substitute_in(value, constants):
    if isinstance(value, tuple):
        items = []
        changed = False
        for item in value:
            new_item = _substitute_in(item, constants)
            if new_item is not item:
                changed = True
            items.append(new_item)
        if not changed:
            return value
        return tuple(items)
    if _is_ast_node(value):
        return _substitute(value, constants)
    return value


def _substitute(node, constants):
    if isinstance(node, Name):
        if node.ident in constants:
            return _literal_expr(constants[node.ident], node)
        return node
    if isinstance(node, FuncDef) or isinstance(node, ClassDef):
        bound = set()
        _collect_bound_names(node, bound)
        live = {}
        for name in constants:
            if name not in bound:
                live[name] = constants[name]
        if not live:
            return node
        constants = live
    changes = {}
    for field_name in _py_ast_field_names(node):
        if field_name in _NON_CODE_FIELDS:
            continue
        old = _py_ast_field_value(node, field_name, None)
        new = _substitute_in(old, constants)
        if new is not old:
            changes[field_name] = new
    if not changes:
        return node
    return _py_ast_node_replace(node, changes)


def _declares_marker(module: Module, marker: str) -> bool:
    for stmt in module.body:
        if (
            isinstance(stmt, Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], Name)
            and stmt.targets[0].ident == marker
        ):
            return True
    return False


def _declares_freestanding(module: Module) -> bool:
    return _declares_marker(module, _FREESTANDING_MARKER)


def _collect_global_names(node, out) -> None:
    """Every name a ``global`` statement under ``node`` declares."""
    if isinstance(node, Global):
        for bound in node.names:
            out.add(bound)
    for field_name in _py_ast_field_names(node):
        if field_name in _NON_CODE_FIELDS:
            continue
        _collect_global_names_in(_py_ast_field_value(node, field_name, None), out)


def _collect_global_names_in(value, out) -> None:
    if isinstance(value, tuple):
        for item in value:
            _collect_global_names_in(item, out)
        return
    if _is_ast_node(value):
        _collect_global_names(value, out)


def _is_integer_storage(annotation) -> bool:
    """An unannotated name, ``int``, or a fixed-width machine integer."""
    if annotation is None:
        return True
    return isinstance(annotation, IntType)


def collect_runtime_port_int_constants(module: Module):
    """A runtime port's private integer constants, by name.

    A name qualifies when the module binds it exactly once: at module scope,
    as the single target of an assignment whose value is an integer literal
    and whose annotation, if any, is an integer type. Any other binding of
    the name disqualifies it: a second module-scope statement that assigns,
    augments, deletes or loops over it, or a ``global`` declaration in any
    function. A function or class that only binds a local of the same name
    shadows it there and nowhere else. Public names are left alone.
    """
    constants = {}
    if not _declares_marker(module, _RUNTIME_PORT_MARKER):
        return constants
    disqualified = set()
    for stmt in module.body:
        if isinstance(stmt, FuncDef) or isinstance(stmt, ClassDef):
            _collect_global_names(stmt, disqualified)
            continue
        if (
            isinstance(stmt, Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], Name)
        ):
            ident = stmt.targets[0].ident
            value = _literal_int_value(stmt.value)
            if (
                value is not None
                and stmt.has_value
                and ident.startswith("_")
                and ident != _RUNTIME_PORT_MARKER
                and ident not in constants
                and _is_integer_storage(stmt.annotation)
            ):
                constants[ident] = value
                continue
            disqualified.add(ident)
            continue
        _collect_bound_names(stmt, disqualified)
    for name in disqualified:
        if name in constants:
            del constants[name]
    return constants


def collect_module_int_constants(module: Module):
    """Module-scope ``NAME = <integer constant>`` bindings, by name."""
    constants = {}
    disqualified = set()
    for stmt in module.body:
        if not isinstance(stmt, Assign) or len(stmt.targets) != 1:
            continue
        target = stmt.targets[0]
        if not isinstance(target, Name) or target.ident == _FREESTANDING_MARKER:
            continue
        value = constant_int_value(stmt.value, constants)
        if value is None or target.ident in constants:
            # Not constant, or rebound: not a compile-time constant. Leave it
            # to the module-scope rejection rather than folding a guess.
            disqualified.add(target.ident)
            continue
        constants[target.ident] = value
    for name in disqualified:
        if name in constants:
            del constants[name]
    return constants


def fold_module_int_constants(module: Module) -> Module:
    """Replace a module's compile-time integer constants with their values.

    A freestanding module has no module state: its constants fold and their
    statements go. A runtime port folds the uses of its private integer
    constants and keeps the variables
    (collect_runtime_port_int_constants).
    Every other module is returned untouched: there a module-scope
    ``NAME = 5`` is a real global with assignable semantics, and folding it
    would silently change what the program means.
    """
    if not _declares_freestanding(module):
        return _fold_runtime_port_int_constants(module)
    constants = collect_module_int_constants(module)
    if not constants:
        return module
    body = []
    for stmt in module.body:
        if (
            isinstance(stmt, Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], Name)
            and stmt.targets[0].ident in constants
        ):
            continue
        body.append(_substitute(stmt, constants))
    return _py_ast_node_replace(module, {"body": tuple(body)})


def _spell_port_constants(module: Module) -> Module:
    """``NAME = 1 << 56`` of a runtime port as the literal of its value.

    A port has no module init, so its variables have to be defined with their
    values: a computed one would stay zero.
    """
    if not _declares_marker(module, _RUNTIME_PORT_MARKER):
        return module
    known = {}
    body = []
    changed = False
    for stmt in module.body:
        if (
            isinstance(stmt, Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], Name)
            and stmt.has_value
        ):
            value = constant_int_value(stmt.value, known)
            if value is not None:
                known[stmt.targets[0].ident] = value
                if _literal_int_value(stmt.value) is None:
                    stmt = _py_ast_node_replace(stmt, {"value": _literal_expr(value, stmt.targets[0])})
                    changed = True
        body.append(stmt)
    if not changed:
        return module
    return _py_ast_node_replace(module, {"body": tuple(body)})


def _fold_runtime_port_int_constants(module: Module) -> Module:
    module = _spell_port_constants(module)
    constants = collect_runtime_port_int_constants(module)
    if not constants:
        return module
    body = []
    for stmt in module.body:
        if (
            isinstance(stmt, Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], Name)
            and stmt.targets[0].ident in constants
        ):
            # The variable keeps its definition: only its uses fold.
            body.append(stmt)
            continue
        body.append(_substitute(stmt, constants))
    return _py_ast_node_replace(module, {"body": tuple(body)})
