"""Class statements whose metaclass sees or supplies the class namespace.

A class statement runs its body in a namespace and then calls the metaclass
with it (Language Reference 3.3.3). class_gen makes most classes the other
way round: it creates the class first and stores what the body binds straight
into it, which nothing can observe while the metaclass is ``type``, ABCMeta
or a class with no more than an ``__init__``. A body that asks for its own
namespace (``locals()``, ``__qualname__``) observes it, and type.__new__ reads
``__slots__`` there when no literal says what it holds. A metaclass with a ``__new__``
or ``__prepare__`` of its own does observe it, and so does one that only the
running program knows. ``*bases`` in the header stands for any number of
classes, so such a statement takes the same steps. This module emits those
statements in CPython's order:

1. evaluate the bases, resolving their ``__mro_entries__``, and the header's
   keywords;
2. choose the metaclass and get the namespace from its ``__prepare__``;
3. run the body once, every binding a store into that mapping (STORE_NAME)
   and every read asking it first (LOAD_NAME);
4. call the metaclass with the name, the bases and the mapping.

The object that call returns is what the decorators get and the name binds.
``type.__new__`` in the runtime calls ``__set_name__`` and
``__init_subclass__`` and fills the ``__class__`` cell, so nothing here
touches the class again.
"""

from __future__ import annotations

from pcc.frontends.python.class_annotations import ANNOTATE_FUNCTION, lacks_annotate_function
from pcc.frontends.python.function_annotations import has_future_annotations
from pcc.frontends.python.class_body_statements import (
    class_scope_reads,
    is_run_function,
    run_call_parts,
    run_function_declared_names,
)
from pcc.frontends.python.codegen.class_body_scope import (
    class_nested_scope_env, delegate_class_frame, enter_class_body_frame,
)
from pcc.frontends.python.codegen.code_descriptors import public_module_name
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.hoist_boxing import collect_scope_bindings
from pcc.frontends.python.codegen.hoist_free_names import SENTINEL_NAMES
from pcc.frontends.python.codegen.hoist_lowering import _hoist_uses_class_cell
from pcc.frontends.python.codegen.operand_cells import operand_cells
from pcc.frontends.python.dataclass_slots import without_slotted_fields
from pcc.frontends.python.method_decorators import implicit_classmethod, public_method_name
from pcc.frontends.python.pipeline_exports import is_unpacked_base
from pcc.frontends.python.py_ast import (
    Assign,
    Attr,
    ClassDef,
    DictExpr,
    DynType,
    ExprStmt,
    For,
    FuncDef,
    If,
    IntLit,
    IntType,
    ListExpr,
    ListType,
    Name,
    NoneLit,
    NoneType,
    Pass,
    StrLit,
    StrType,
    Try,
    TupleExpr,
    TupleType,
    While,
    With,
)
from pcc.frontends.python.type_parameter_names import CLASS_CELL
from pcc.ir.compat import ir

_I64 = ir.IntType(64)
_PTR = ir.IntType(8).as_pointer()

# Metaclasses whose own steps the ordinary class statement already performs.
_ORDINARY_METACLASSES = ("type", "object", "ABCMeta")


def _dyn():
    return DynType(name="dyn")


def _name(span, ident):
    return Name(span, _dyn(), ident)


def _text(span, value):
    return StrLit(span, StrType(name="str"), value)


# ------------------------------------------------------ which statements

def _metaclass_has_hook(lowering, metaclass_name, hooks) -> bool:
    """Whether the metaclass or a class it derives from has one of ``hooks``,
    or bases that only the running program knows."""
    pending = [metaclass_name]
    seen = set()
    while pending:
        name = pending.pop()
        info = lowering.classes.get(name)
        if info is None or name in seen:
            continue
        seen.add(name)
        if info.runtime_bases:
            return True
        for hook in hooks:
            if (hook in info.methods or info.binds_attribute(hook)
                    or lowering._find_method_def(name, hook) is not None):
                return True
        pending.extend(lowering._class_declared_base_names(info))
    return False


# Builtins that answer from the namespace of the block that calls them, and the
# names a class block's namespace starts with.
NAMESPACE_CALLS = ("locals", "vars", "dir", "exec", "eval")
_NAMESPACE_START = ("__qualname__", "__module__")


def slot_names_from_expr(expr):
    """The names a literal ``__slots__`` value lists, or None."""
    if isinstance(expr, StrLit):
        return [expr.value]
    if isinstance(expr, (TupleExpr, ListExpr)):
        out = []
        for elem in expr.elems:
            if not isinstance(elem, StrLit):
                return None
            out.append(elem.value)
        return out
    return None


def _slots_need_namespace(cd, value) -> bool:
    """Whether only type.__new__ can say what ``__slots__ = value`` does: the
    value is no literal, keeps a ``__dict__``, or is one that it refuses."""
    names = slot_names_from_expr(value)
    if names is None:
        return True
    # ``length: int`` alone annotates the name and binds nothing.
    bound = bound_namespace_names([statement for statement in without_slotted_fields(cd)
                                   if not (isinstance(statement, Assign) and not statement.has_value)])
    for name in names:
        if name == "__dict__" or not name.isidentifier() or name in bound:
            return True
    if names:
        for base in cd.bases:
            if isinstance(base, Name) and base.ident in ("int", "bool", "bytes", "type"):
                return True
    return False


def _namespace_cell(statement):
    """The cell shared by the lazy evaluators of this class statement."""
    if (isinstance(statement, Assign) and len(statement.targets) == 1
            and isinstance(statement.targets[0], Name) and statement.targets[0].ident == "__classdictcell__"
            and isinstance(statement.value, Name) and statement.value.ident.startswith(CLASS_CELL)):
        return statement.value
    return None


def body_observes_namespace(cd) -> bool:
    """Whether the class body asks for its namespace, or its ``__slots__``
    has to be read there."""
    for statement in cd.body:
        run = run_call_parts(statement)
        if run is not None and "__slots__" in run[1]:
            return True
        reads = (statement,)
        if isinstance(statement, FuncDef):
            if is_run_function(statement):
                reads = statement.body
            else:
                # The body is another scope; only these run in the class.
                reads = (statement.decorators, tuple(arg.default for arg in statement.args))
        elif isinstance(statement, ClassDef):
            reads = (statement.bases, statement.keywords, statement.decorators)
        elif isinstance(statement, Assign) and statement.has_value:
            if _namespace_cell(statement) is not None:
                return True
            for target in statement.targets:
                if (isinstance(target, Name) and target.ident == "__slots__"
                        and _slots_need_namespace(cd, statement.value)):
                    return True
        for name in class_scope_reads(reads):
            if name in NAMESPACE_CALLS or name in _NAMESPACE_START:
                return True
    return False


def active_namespace_root(host):
    """The mapping the class block being emitted runs in, or None."""
    context = getattr(host, "_class_namespace_context", None)
    if context is None or len(context) <= 4 or not context[4] or context[0] is not host.current_function:
        return None
    return context[1]


def namespace_reader_names(host) -> frozenset:
    """The names whose meaning is the class block's while one is emitted."""
    if active_namespace_root(host) is None:
        return frozenset()
    return frozenset(NAMESPACE_CALLS + _NAMESPACE_START)


def metaclass_is_ordinary(lowering, cd, metaclass_name, runtime_bases) -> bool:
    """Whether the metaclass is known to be ``type`` or ABCMeta, which prepare
    an empty dict."""
    if metaclass_name is not None or runtime_bases:
        return False
    for key, _value in cd.keywords:
        if key == "**":
            return False
    for base in cd.bases:
        if is_unpacked_base(base):
            return False
    value = lowering._class_metaclass_expr(cd)
    return value is None or lowering._abc_marker(value) or _names_ordinary_metaclass(lowering, value)


def _names_ordinary_metaclass(lowering, value) -> bool:
    return (isinstance(value, Name) and value.ident in _ORDINARY_METACLASSES
            and value.ident not in lowering.classes
            and value.ident not in lowering.module_value_names())


def _bases_are_refused(lowering, cd) -> bool:
    """Whether type.__new__ refuses the bases as they are written: one name
    comes twice, or ``object`` before another base. Its error comes after the
    body has run."""
    earlier = []
    for base in cd.bases:
        if "object" in earlier and not lowering.parent._iterator_builtin_is_shadowed("object"):
            return True
        if isinstance(base, Name):
            if base.ident in earlier:
                return True
            earlier.append(base.ident)
    return False


def statement_calls_metaclass(lowering, cd, metaclass_name) -> bool:
    """Whether the class statement ``cd`` must run as this module does.

    ``metaclass_name`` is the metaclass class_gen resolved, or None. Every
    metaclass, type too, takes the header's keywords with its call.
    """
    if body_observes_namespace(cd) or _bases_are_refused(lowering, cd):
        return True
    for key, _value in cd.keywords:
        if key == "**" or not lowering._class_keyword_is_noop(cd, key):
            return True
    for base in cd.bases:
        if is_unpacked_base(base):
            return True
    if metaclass_name is not None:
        metaclass = lowering.classes.get(metaclass_name)
        if metaclass is None:
            return False
        # An ordinary class can be supplied as the metaclass: unlike a
        # type subclass, calling it may return an instance instead of a
        # class. The real selector must also test conflicts with the bases.
        if not lowering.class_derives_builtin_type(metaclass):
            return True
        if _metaclass_has_hook(lowering, metaclass_name, ("__new__", "__prepare__")):
            return True
        return (metaclass.metaclass_name is not None
                and _metaclass_has_hook(lowering, metaclass.metaclass_name, ("__call__",)))
    value = lowering._class_metaclass_expr(cd)
    if value is None or lowering._abc_marker(value):
        return False
    return not _names_ordinary_metaclass(lowering, value)


# ------------------------------------------------------ the class scope

def _prepare_chooses_names(lowering, info) -> bool:
    """Whether ``__prepare__`` may give the body a mapping of its own, which
    can supply any name and sees each lookup and store."""
    return not info.ordinary_metaclass and (
        info.run_time_metaclass or info.metaclass_name is None
        or _metaclass_has_hook(lowering, info.metaclass_name, ("__prepare__",)))


def _has_annotation_scope(statements) -> bool:
    """Whether a statement of a class body can have annotations: a function,
    even one without any, or a variable with one."""
    for statement in statements:
        if isinstance(statement, FuncDef):
            if not is_run_function(statement) or _has_annotation_scope(statement.body):
                return True
        elif isinstance(statement, Assign):
            if statement.annotation is not None:
                return True
        elif isinstance(statement, (If, While, For)):
            if _has_annotation_scope(statement.body) or _has_annotation_scope(statement.else_body):
                return True
        elif isinstance(statement, With):
            if _has_annotation_scope(statement.body):
                return True
        elif isinstance(statement, Try):
            if (_has_annotation_scope(statement.body) or _has_annotation_scope(statement.else_body)
                    or _has_annotation_scope(statement.finally_body)):
                return True
            for handler in statement.handlers:
                if _has_annotation_scope(handler.body):
                    return True
    return False


def _namespace_names(lowering, info, statements) -> tuple:
    """The names ``statements`` must look up in the namespace even where the
    compiler knows another binding: a direct call to a module function or a
    builtin would not ask the mapping.

    Those are the names the class body binds and, when ``__prepare__`` can
    supply any name, every name it reads.
    """
    names = []
    for name in info.namespace_names:
        names.append(name)
    if _prepare_chooses_names(lowering, info):
        if "__name__" not in names:
            names.append("__name__")
        for name in class_scope_reads(statements):
            if (name not in names and name not in SENTINEL_NAMES and not name.startswith("__pcc_")
                    and name not in NAMESPACE_CALLS):
                names.append(name)
    return tuple(names)


def bound_namespace_names(body) -> tuple:
    """The names a class body binds, as its source spells them."""
    names = []
    for statement in body:
        run = run_call_parts(statement)
        bound = run[1] if run is not None else collect_scope_bindings((statement,))
        for name in bound:
            if name == public_method_name(name) and name not in names:
                names.append(name)
    return tuple(names)


def enter_namespace_scope(lowering, info, namespace_root, statements, declared, qualname):
    """Make ``namespace_root`` the mapping the emitted statements run in.

    ``declared`` lists names that are not the class's. Returns what
    leave_namespace_scope needs.
    """
    parent = lowering.parent
    saved = (getattr(parent, "_class_namespace_context", None), parent._class_body_scope, parent.env)
    # A class block around this one is no scope of its names (4.2.2).
    outer_env = class_nested_scope_env(parent)
    if outer_env is None:
        outer_env = dict(parent.env)
    missing = object()
    hidden = {}
    env = dict(outer_env)
    binding = parent._alloca_in_entry(_PTR, name=parent._fresh("class.namespace.name"), init_null=True)
    only_read = []
    for name in _namespace_names(lowering, info, statements):
        if name not in declared:
            hidden[name] = outer_env.get(name, missing)
            env[name] = (binding, _PTR, _dyn())
            if name not in info.namespace_names:
                only_read.append(name)
    parent.env = env
    parent._class_namespace_context = (
        parent.current_function, namespace_root, {}, outer_env, True, tuple(declared), tuple(only_read),
    )
    parent._class_body_scope = (parent.current_function, hidden, missing, qualname)
    return saved


def leave_namespace_scope(lowering, saved) -> None:
    parent = lowering.parent
    parent._class_namespace_context = saved[0]
    parent._class_body_scope = saved[1]
    parent.env = saved[2]


def enter_run_function_scope(lowering, cd, info, definition):
    """The class scope of a function that runs one statement of the body on
    the namespace its first argument is."""
    slot = lowering.parent.env[definition.args[0].name][0]
    return enter_namespace_scope(
        lowering, info, slot, definition.body, run_function_declared_names(definition),
        lowering._class_source_qualname(cd),
    )


# ------------------------------------------------------ the statement

class _Roots:
    """The operand roots of one class statement, released in reverse order.

    Every later failure must release the roots taken so far, so each new one
    gets its own cleanup block in front of the previous error target.
    """

    def __init__(self, parent):
        self.parent = parent
        self.held = []
        self.targets = []

    def hold(self, root):
        parent = self.parent
        target = parent._current_try_err_block()
        if target is None:
            target = parent._ensure_fn_err_exit()
        self.targets.append((parent._try_err_block, parent._cpy_operand_cleanup_block))
        parent._try_err_block = parent._slot_call_cleanup_block((root,), target)
        parent._cpy_operand_cleanup_block = parent._try_err_block
        self.held.append((root, False, False))
        return root

    def hold_capture(self, statement_capture, lowering):
        """A dataclass field's factory, kept in a container root."""
        parent = self.parent
        self.targets.append((parent._try_err_block, parent._cpy_operand_cleanup_block))
        root, owned = lowering._emit_dataclass_factory_capture(statement_capture)
        self.held.append((root, True, owned))

    def release_last(self):
        parent = self.parent
        root, captured, owned = self.held.pop()
        if captured:
            value = parent.builder.call(
                parent.runtime["pcc_gc_load_ptr"], [ir.Constant(_PTR, None), root],
                name=parent._fresh("class.factory.current"),
            )
            parent._leave_container_temp_root(root)
            if owned:
                parent._gc_release(value)
        else:
            parent._release_slot_call_roots((root,))
        previous = self.targets.pop()
        parent._try_err_block = previous[0]
        parent._cpy_operand_cleanup_block = previous[1]

    def release_to(self, count):
        while len(self.held) > count:
            self.release_last()

    def take_only(self):
        """The value of the one root left, a NEW owner."""
        parent = self.parent
        root = self.held.pop()[0]
        previous = self.targets.pop()
        value = parent._take_slot_call_root(root)
        parent._try_err_block = previous[0]
        parent._cpy_operand_cleanup_block = previous[1]
        return value


def _runtime_call(parent, name, roots, output, span, suffix=()):
    parent._slot_call_runtime_call(name, tuple(roots), result_slot=output, suffix_args=suffix, span=span)
    parent._guard_cpy_value_not_null(parent.builder.load(output))


def _header_keywords(cd):
    """The header's keywords, ``metaclass`` among them, as one dict display
    in source order, or None."""
    if not cd.keywords:
        return NoneLit(cd.span, NoneType(name="None"))
    pairs = []
    for key, value in cd.keywords:
        pairs.append((_name(cd.span, "**") if key == "**" else _text(cd.span, key), value))
    return DictExpr(cd.span, _dyn(), tuple(pairs))


def _uses_class_cell(cd) -> bool:
    for statement in cd.body:
        if not isinstance(statement, ClassDef) and _hoist_uses_class_cell(statement):
            return True
    return False


def _class_cell(lowering, cd, info, roots):
    """The empty ``__class__`` cell the methods of this class read, or None.

    A function-local class has one per execution, made where the function
    creates it. A module-scope class makes its own and publishes it for its
    methods.
    """
    parent = lowering.parent
    if not _uses_class_cell(cd):
        return None
    local = parent._local_class_cells.get(cd.name)
    if local is not None:
        return roots.hold(parent._emit_slot_call_operand(_name(cd.span, local), "class.cell"))
    if info.class_cell_var is None:
        return None
    cell = roots.hold(parent._new_slot_call_root("class.cell"))
    _runtime_call(parent, "py_list_new", (), cell, cd.span, (ir.Constant(_I64, 1),))
    parent._slot_call_runtime_call(
        "py_list_append", (cell,), suffix_args=(ir.Constant(_PTR, None),), span=cd.span)
    parent.builder.call(
        parent.runtime["pcc_gc_store_root"],
        [parent._as_gc_ptr(info.class_cell_var), parent.builder.load(cell)],
    )
    return cell


def emit_namespace_class(lowering, cd, info):
    """Run the class statement; the class it makes is a NEW owner."""
    parent = lowering.parent
    span = cd.span
    if info.valueclass:
        raise L1CodegenError(
            "value class " + cd.name + " has a metaclass that makes its class at run time"
        )
    roots = _Roots(parent)
    result = roots.hold(parent._new_slot_call_root("class.statement.result"))
    bases = roots.hold(parent._emit_slot_call_operand(
        lowering._class_bases_tuple_expr(cd), "class.statement.bases"))
    written = None
    if info.runtime_bases:
        # Only the running program knows whether these values are classes.
        written = bases
        bases = roots.hold(parent._new_slot_call_root("class.statement.bases.resolved"))
        _runtime_call(parent, "py_class_resolve_bases", (written,), bases, span)
    keywords = roots.hold(parent._emit_slot_call_operand(_header_keywords(cd), "class.statement.keywords"))
    metaclass = roots.hold(parent._new_slot_call_root("class.statement.metaclass"))
    _runtime_call(parent, "py_metaclass_for_bases", (bases, keywords), metaclass, span)
    name = roots.hold(parent._emit_slot_call_operand(lowering._class_name_expr(cd), "class.statement.name"))
    namespace = roots.hold(parent._new_slot_call_root("class.statement.namespace"))
    _runtime_call(parent, "py_metaclass_prepare", (metaclass, name, bases, keywords), namespace, span)
    cell = _class_cell(lowering, cd, info, roots)
    # Before type.__new__ installs the finished class dict an evaluator
    # called from the body sees the live mapping returned by __prepare__.
    names = None
    for statement in cd.body:
        value = _namespace_cell(statement)
        if value is not None:
            names = roots.hold(parent._emit_slot_call_operand(value, "class.namespace.cell"))
            status = parent._slot_call_runtime_call(
                "py_list_setitem", (names, namespace), suffix_args=(ir.Constant(_I64, 0),),
                argument_order=(0, 2, 1), span=span,
            )
            parent._slot_call_check_status(status, "class namespace cell", span)
            break
    if cell is not None and not lacks_annotate_function(cd.body):
        # The metaclass can ask for the annotations before there is a class.
        parent._slot_call_runtime_call("py_list_append", (cell, namespace), span=span)
    chooses_names = _prepare_chooses_names(lowering, info)
    if (names is None and chooses_names and not has_future_annotations(parent.ast_module.body)
            and _has_annotation_scope(cd.body)):
        # No evaluator needs the cell, but the mapping sees that it is stored.
        names = roots.hold(parent._emit_slot_call_operand(
            ListExpr(span, ListType(name="list", elem=_dyn()), (NoneLit(span, NoneType(name="None")),)),
            "class.namespace.cell"))
    body = _Body(lowering, cd, info, roots, namespace, chooses_names)
    saved_abort = getattr(parent, "_class_definition_abort_context", None)
    parent._class_definition_abort_context = None
    saved_scope = enter_namespace_scope(
        lowering, info, namespace, cd.body, (), lowering._class_source_qualname(cd),
    )
    saved_frame = enter_class_body_frame(parent, lowering._class_source_name(cd), span)[0]
    try:
        body.run()
        # The roots of the body stay held, so an error of the class statement
        # itself leaves through the block that makes its entry.
        delegate_class_frame(parent)
        if names is not None:
            body.store("__classdictcell__", names, span)
        if cell is not None:
            body.store("__classcell__", cell, span)
        if written is not None and "__orig_bases__" not in info.namespace_names:
            status = parent._slot_call_runtime_call(
                "py_class_record_orig_bases", (namespace, bases, written), span=span)
            parent._slot_call_check_status(status, "class __orig_bases__", span)
        defaults = None
        if info.dataclass_init_args is not None:
            defaults = roots.hold(lowering._emit_dataclass_defaults_root(cd, info, body.initializer))
    finally:
        leave_namespace_scope(lowering, saved_scope)
        parent._class_definition_abort_context = saved_abort
    arguments = [metaclass, name, bases, namespace, keywords]
    suffix = (ir.Constant(_PTR, None),)
    if cell is not None:
        arguments.append(cell)
        suffix = ()
    _runtime_call(parent, "py_metaclass_call", arguments, result, span, suffix)
    if info.struct_sequence:
        lowering.emit_struct_sequence_seal(
            parent.builder.load(result, name=parent._fresh("structseq.class.current")))
    if defaults is not None:
        status = parent.builder.call(
            parent.runtime["py_class_write_namespace_slots"],
            [parent._as_gc_ptr(result), lowering._cname_ptr("__pcc_dataclass_defaults__"),
             parent._as_gc_ptr(defaults), ir.Constant(_I64, 0)],
        )
        parent._slot_call_check_status(status, "dataclass declaration defaults", span)
    roots.release_to(1)
    parent._class_body_frame = saved_frame
    return roots.take_only()


class _Body:
    """The statements of one class body, stored into its namespace."""

    def __init__(self, lowering, cd, info, roots, namespace, chooses_names):
        self.lowering = lowering
        self.parent = lowering.parent
        self.cd = cd
        self.info = info
        self.roots = roots
        self.namespace = namespace
        self.chooses_names = chooses_names
        # The generated ``__init__`` of a dataclass, whose signature holds
        # the evaluated field defaults.
        self.initializer = None

    def store(self, name, value_root, span) -> None:
        """``namespace[name] = value``."""
        parent = self.parent
        key = self.roots.hold(parent._emit_slot_call_operand(
            _text(span, self.lowering.mangle_private_attr_name(self.info, name)), "class.namespace.key"))
        status = parent._slot_call_runtime_call(
            "py_obj_setitem", (self.namespace, key, value_root), span=span,
        )
        parent._slot_call_check_status(status, "class namespace store", span)
        self.roots.release_last()

    def bind(self, name, value, span) -> None:
        cells = operand_cells(self.parent)
        taken = cells.cursor if cells is not None else 0
        root = self.roots.hold(self.parent._emit_slot_call_operand(value, "class.namespace.value"))
        self.store(name, root, span)
        self.roots.release_last()
        if cells is not None:
            cells.give_back(taken)

    def run(self) -> None:
        parent = self.parent
        cd = self.cd
        span = cd.span
        module_name = public_module_name(parent, int(span.line) if span is not None else 0)
        if self.chooses_names:
            self.bind("__module__", Name(span, _dyn(), "__name__"), span)
        else:
            self.bind("__module__", _text(span, module_name), span)
        self.bind("__qualname__", _text(span, self.lowering._class_source_qualname(cd)), span)
        self.bind("__firstlineno__", IntLit(span, IntType(name="int"), self.info.firstlineno), span)
        if lacks_annotate_function(cd.body):
            self.bind(ANNOTATE_FUNCTION, self.lowering.no_annotate_function(cd), span)
        names_attributes = False
        cells = operand_cells(parent)
        taken = cells.cursor if cells is not None else 0
        for index, statement in enumerate(cd.body):
            if cells is not None:
                # What the statement before this one leaves held has its cells.
                cells.give_back(taken)
                taken = cells.cursor
            if isinstance(statement, Assign):
                if _namespace_cell(statement) is not None:
                    continue
                for target in statement.targets:
                    if isinstance(target, Name) and target.ident == "__static_attributes__":
                        names_attributes = True
                self.assign(statement)
            elif isinstance(statement, FuncDef):
                self.define(statement)
            elif isinstance(statement, ExprStmt):
                self.expression(statement, index)
            elif not isinstance(statement, Pass):
                raise L1CodegenError(
                    "class " + cd.name + " has a " + type(statement).__name__
                    + " statement that no function of its body runs"
                )
        if not names_attributes:
            self.bind("__static_attributes__", TupleExpr(span, TupleType(name="tuple", elems=()), ()), span)

    def expression(self, statement, index) -> None:
        run = run_call_parts(statement)
        if run is not None:
            self.lowering._emit_class_body_run(
                statement.span, run[0], run[2], self.parent._class_namespace_context[2], self.namespace,
            )
            return
        capture = self.lowering.factory_capture(statement)
        if capture is not None:
            self.roots.hold_capture(capture, self.lowering)
            return
        if isinstance(statement.expr, StrLit):
            if index == 0:
                self.bind("__doc__", statement.expr, statement.span)
            return
        self.parent._emit_stmts((statement,))

    def assign(self, statement) -> None:
        if not statement.has_value:
            self.parent._emit_assign(statement)
            return
        span = statement.span
        targets = list(statement.targets)
        value = statement.value
        # ``x = (y := value)`` binds y first.
        while self.lowering._is_walrus_sentinel(value):
            targets.insert(0, value.args[0])
            value = value.args[1]
        held = len(self.roots.held)
        if len(targets) == 1 and not isinstance(targets[0], Name):
            # Every element is evaluated before the first name is bound.
            pairs = self.lowering._class_attr_unpack_pairs(targets[0], value)
            if pairs is None:
                raise L1CodegenError("class " + self.cd.name + " unpacks a value its body cannot take apart")
            stores = []
            for name, element in pairs:
                stores.append((name, self.roots.hold(
                    self.parent._emit_slot_call_operand(element, "class.namespace.value"))))
        else:
            root = self.roots.hold(self.parent._emit_slot_call_operand(value, "class.namespace.value"))
            stores = [(target.ident, root) for target in targets]
        for name, root in stores:
            self.store(name, root, span)
        self.roots.release_to(held)

    def define(self, definition) -> None:
        """Bind what a ``def`` makes: a function, or the descriptor its
        staticmethod, classmethod or property decorator makes of it."""
        parent = self.parent
        name = definition.name
        span = definition.span
        held = len(self.roots.held)
        root = self.definition_root(definition)
        if self.lowering._func_is_abstract(definition):
            parent._slot_call_check_status(
                parent._slot_call_runtime_call("py_abc_mark_abstract", (root,), span=span),
                "abstractmethod", span,
            )
        if name != public_method_name(name):
            # The undecorated half of a split method, or a function that a
            # compound statement binds: only the statements that follow it
            # in this body read it.
            parent.env[name] = (root, _PTR, _dyn())
            parent._class_namespace_context[2][name] = (root, None)
            return
        self.store(name, root, span)
        if name == "__init__" and self.info.dataclass_generated_init:
            self.initializer = root
            return
        self.roots.release_to(held)

    def definition_root(self, definition):
        """That value in a held root, above the roots it was made from."""
        parent = self.parent
        lowering = self.lowering
        name = definition.name
        for decorator in definition.decorators:
            if isinstance(decorator, Attr) and decorator.name in ("setter", "deleter"):
                source = decorator.obj
                current = self.roots.hold(parent._emit_slot_call_operand(source, "class.property.source"))
                return self.roots.hold(lowering._emit_property_descriptor_class_attr(
                    self.cd, self.info, None, name, decorator.name, definition, {source.ident: current},
                ))
        kind = self.info.method_kinds.get(name, "instance")
        if kind == "property_getter":
            return self.roots.hold(lowering._emit_property_descriptor_class_attr(
                self.cd, self.info, None, name, "getter", definition, {},
            ))
        # type.__new__ turns a plain __init_subclass__ or __class_getitem__
        # into a class method; the namespace holds the function.
        wrapper = ""
        if kind == "static" and not is_run_function(definition):
            wrapper = "staticmethod"
        elif kind == "classmethod" and not self.implicit_classmethod(definition):
            wrapper = "classmethod"
        output = self.roots.hold(parent._new_slot_call_root("class.method"))
        value = lowering._emit_method_pyfunc_object(
            self.cd, name, self.info.methods[name], definition, lowering._cname_ptr(name), wrapper or "method",
        )
        parent._publish_slot_call_owned(output, value, label="class method")
        # CPython's namespace holds the annotate function itself.
        if wrapper and name != ANNOTATE_FUNCTION:
            wrapped = self.roots.hold(parent._new_slot_call_root("class.method.descriptor"))
            _runtime_call(parent, "py_" + wrapper + "_new", (output,), wrapped, definition.span)
            return wrapped
        return output

    def implicit_classmethod(self, definition) -> bool:
        if not implicit_classmethod(definition.name):
            return False
        for decorator in definition.decorators:
            if isinstance(decorator, Name) and decorator.ident == "classmethod":
                return False
        return True
