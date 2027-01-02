"""P6C.3 — lift the native parser's ``_*`` nodes into ``py_ast``.

The native parser (:mod:`pcc.frontends.python.py_parse`) yields a small set of
dataclasses (``_Module``, ``_FuncDef``, ``_Call`` etc.). The rest of
the Python frontend consumes :mod:`pcc.frontends.python.py_ast` nodes. This
module bridges the two.

All lifted :class:`py_ast.Expr` nodes default their ``ty`` field to
:class:`py_ast.DynType` — the type-inference pass fills in concrete
types later.

Coverage:
  - All statement nodes emitted by the parser.
  - Expression nodes: literals, names, binary / unary / compare /
    bool-op, call, attr, subscript (incl. slice), list / tuple / dict
    literals, ternary, lambda.
  - Best-effort for f-strings and comprehensions: f-strings lower to
    a string-concat call, comprehensions to a synthetic call to
    ``_list_comp`` / ``_dict_comp`` / ``_set_comp`` / ``_gen_comp`` —
    a shim the lowering stage rewrites to an explicit loop.
"""

from __future__ import annotations

import os
import sys
from typing import Optional

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.dataclass_bases import completed_at_run_time
from pcc.frontends.python.dataclass_slots import with_dataclass_slots
from pcc.frontends.python.dataclass_bodies import (
    TYPES_ATTRIBUTE,
    DataclassImports,
    annotation_marker,
    annotation_texts,
)
from pcc.frontends.python.freestanding_constants import fold_module_int_constants
from pcc.frontends.python.async_generators import lower_async_generators
from pcc.frontends.python.builtin_function_values import (
    inject_builtin_function_values,
    walrus_target_names,
)
from pcc.frontends.python.typeddict_classes import lower_typeddict_classes
from pcc.frontends.python.typing_namespace import bind_typing_names
from pcc.frontends.python.typing_values import lower_typing_values
from pcc.frontends.python.assignment_expressions import (
    bind_generator_walruses,
    spell_lambda_locals,
    walrus_declarations,
)
from pcc.frontends.python.lazy_import_lowering import (
    LazyImports,
    LazyModulesError,
    lower_lazy_imports,
    mark_lazy_modules,
    refused_lazy_import,
)
from pcc.frontends.python.namedtuple_classes import lower_namedtuple_classes
from pcc.frontends.python.pipeline_ast_wire import _py_ast_node_replace
from pcc.frontends.python.enum_class_bodies import report_enum_members
from pcc.frontends.python.intenum_classes import lower_intenum_classes
from pcc.frontends.python.assigned_bases import lower_assigned_bases
from pcc.frontends.python.rebound_definitions import lower_rebound_definitions
from pcc.frontends.python.vthread_loop_lowering import lower_vthread_loops
from pcc.frontends.python.vthread_scope_lowering import lower_vthread_scopes
from pcc.frontends.python.class_body_statements import (
    lower_class_body_statements,
    refuse_conditional_fields,
    with_static_attributes,
)
from pcc.frontends.python.class_annotations import (
    ANNOTATE_FUNCTION,
    annotate_function,
    annotated_statements,
    class_annotation_texts,
    declares_only,
    first_statement,
    module_annotate_function,
    name_reader,
    name_reader_of,
    note_conditional_annotations,
    store_module_annotations,
)
from pcc.frontends.python.function_annotations import (
    unparse_annotation,
    ACCESSOR_PREFIX,
    add_decorated_annotate_accessors,
    annotate_definition,
    annotation_entries,
    decorated_accessor_key,
    has_future_annotations,
    statements_after,
    statements_before,
)
from pcc.frontends.python.method_decorators import (
    drop_superseded_overloads,
    split_general_method_decorators,
)
from pcc.frontends.python.private_names import mangle_class_body
from pcc.frontends.python.program_annotations import (
    annotations_are_hints, is_application_module, keeps_program_annotations, program_lazy_modules,
)
from pcc.frontends.python.string_escapes import decode_escapes as _decode_escapes
from pcc.frontends.python.type_parameter_names import written_name
from pcc.frontends.python.type_parameter_names import ALIAS, INTERPOLATION, TEMPLATE, is_type_parameter
from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.pipeline_profile import profile_begin, profile_end, _stream_timing_enabled

_DYN = pa.DynType("dyn")


def _node_text(value: object) -> str:
    if isinstance(value, str):
        return value
    try:
        text = value.text
    except AttributeError:
        return ""
    return text if isinstance(text, str) else ""


def _node_ident(node: object) -> str:
    """Return identifier text from parser nodes with either ``ident`` or ``id``."""
    try:
        out = node.ident
    except AttributeError:
        try:
            out = node.id
        except AttributeError:
            out = ""
    return _node_text(out)


def _node_attr_name(node: object) -> str:
    """Return attribute text from parser nodes across snapshot variants."""
    try:
        out = node.name
    except AttributeError:
        try:
            out = node.attr
        except AttributeError:
            out = ""
    return _node_text(out)


def _node_op(value: object) -> str:
    """Return operator text from parser nodes across token/string variants."""
    return _node_text(value)


class LiftError(Exception):
    """Raised when a parser node has no py_ast equivalent yet."""


# The import would have to wait for the name's first use, and raise there.


def _parse_float_literal_lift(text: str) -> float:
    return float(text.replace("_", ""))


def lower_annotation_scopes(mod: pp._Module) -> None:
    """Rewrite type parameters and ``type`` statements (type_parameters.py)
    and import what makes a template string's object.

    Both lifts of a parsed module, this one and the shallow one of
    closed-world export discovery, start with it."""
    if mod.type_parameters:
        from pcc.frontends.python.type_parameters import lower_type_parameters

        lower_type_parameters(mod, scope_bindings)
    if mod.template_strings:
        mod.template_strings = False
        start = 0
        while start < len(mod.body) and (
                isinstance(mod.body[start], pp._Expr) and isinstance(mod.body[start].expr, pp._Str)
                or isinstance(mod.body[start], pp._ImportFrom) and mod.body[start].module == "__future__"):
            start += 1
        # The parser has already checked the field text and conversion. Use
        # the same literal constructors as eval, leaving public calls alone.
        mod.body.insert(start, pp._ImportFrom(
            module="_templatelib", names=[("_template", TEMPLATE), ("_interpolation", INTERPOLATION)],
            level=0, line=1))


def _is_raw(body) -> bool:
    """Whether a parsed module is a freestanding or a runtime-port one."""
    for s in body:
        if (isinstance(s, pp._Assign) and isinstance(s.target, pp._Name)
                and s.target.ident in ("__pcc_freestanding__", "__pcc_runtime_port__")):
            return True
    return False


def lift_module(mod: pp._Module, filename: str, module_name: str) -> pa.Module:
    lower_annotation_scopes(mod)
    program = program_lazy_modules() if is_application_module(module_name, filename) else ()
    if program or mod.lazy_modules:
        try:
            mod.body = mark_lazy_modules(
                mod.body, module_name, os.path.basename(filename) == "__init__.py", program)
        except LazyModulesError as error:
            raise LiftError(str(error) + " (" + filename + ", line " + str(error.line) + ")")
    refused = refused_lazy_import(mod.body)
    if refused is not None:
        raise LiftError(refused[1] + " (" + filename + ", line " + str(refused[0].line) + ")")
    L = _Lifter(filename)
    L.reads_annotations = mod.reads_annotations and not _is_raw(mod.body)
    L.keeps_overloads = mod.keeps_overloads
    L.enter_module(mod, module_name)
    if not _is_raw(mod.body):
        L.annotate_module(mod.body)
    for s in mod.body:
        if isinstance(s, pp._ClassDef):
            L.module_classes.add(s.name)
    # Use an explicit loop instead of a generator so we can attach
    # top-level stmt context to any LiftError raised from below.
    # See docs/investigations/pcc1-stage2-lift-expr-raw-value-leak.md.
    body_list: list = []
    entries_per_statement = 4 if L.reads_annotations else 3
    idx = 0
    for s in mod.body:
        before: list = []
        if L.reads_annotations:
            before = L.annotate_definitions(statements_before(s, L, False))
        L.generator_functions = []
        try:
            lifted = L.lift_stmt(s)
        except LiftError as ex:
            _line = -1
            try:
                _line = s.line
            except AttributeError:
                _line = -1
            raise LiftError(
                str(ex)
                + " | top-stmt #"
                + str(idx)
                + " line="
                + str(_line)
                + " in "
                + filename
            )
        except Exception as ex:
            _line = -1
            try:
                _line = s.line
            except AttributeError:
                _line = -1
            raise LiftError(
                type(ex).__name__
                + ": "
                + str(ex)
                + " | top-stmt #"
                + str(idx)
                + " type="
                + type(s).__name__
                + " line="
                + str(_line)
                + " in "
                + filename
            )
        body_list.append(before)
        body_list.append(L.generator_functions)
        body_list.append(lifted)
        if L.reads_annotations:
            body_list.append(L.annotate_definitions(statements_after(s, L)))
        idx += 1
    L.generator_functions = None
    if L.annotation_names:
        # Before every statement that can ask for annotations.
        at = first_statement(mod.body)
        line = mod.body[at].line
        readers = [name_reader(name, line) for name in L.annotation_names]
        body_list.insert(at * entries_per_statement, L.annotate_definitions(readers))
    body = tuple(body_list)
    # Flatten any lists (chained-assignment fanout etc.).
    flat: list[pa.Stmt] = []
    for s in body:
        if isinstance(s, list):
            flat.extend(s)
        else:
            flat.append(s)
    docstring: Optional[str] = None
    if (
        flat
        and isinstance(flat[0], pa.ExprStmt)
        and isinstance(flat[0].expr, pa.StrLit)
    ):
        docstring = flat[0].expr.value
    if L.names_package_path and os.path.basename(filename) == "__init__.py":
        flat = _with_package_path_binding(flat, filename, docstring is not None)
    if L.adds_to_docstring:
        flat = _with_docstring_binding(flat, filename, docstring)
    if L.lazy_imports.names:
        flat = list(lower_lazy_imports(flat, L.lazy_imports, _lift_function))
    module = pa.Module(
        module_name,
        drop_superseded_overloads(tuple(flat), L.overload_names, L.typing_aliases),
        docstring,
    )
    decorated = L.decorated_annotation_candidates(mod.body)
    if decorated:
        module = add_decorated_annotate_accessors(module, decorated, L.pcc_names)
    if (L.reads_annotations and is_application_module(module_name, filename)
            and (keeps_program_annotations(module_name, filename) or has_future_annotations(mod.body))):
        module = bind_typing_names(module)
    if L.uses_async:
        module = lower_async_generators(module, filename)
    return module


def _lift_function(source: str) -> pa.Stmt:
    """The definition of the one function that ``source`` holds."""
    return lift_module(pp.parse(source, filename="<lazy import>"), "<lazy import>", "").body[0]


def _defaults_move_freely(args) -> bool:
    """Whether evaluating the defaults of ``args`` earlier changes nothing."""
    for arg in args:
        if arg.default is not None and not isinstance(
            arg.default,
            (pa.Name, pa.NoneLit, pa.BoolLit, pa.IntLit, pa.FloatLit, pa.StrLit),
        ):
            return False
    return True


def _with_docstring_binding(flat: list, filename: str, docstring: Optional[str]) -> list:
    """Give ``__doc__`` its first value as a variable of a module that adds
    to it: ``__doc__ += text`` (pdb)."""
    span = pa.SourceSpan(filename, 1, 1, 1, 1)
    value = pa.NoneLit(span, pa.NoneType("None")) if docstring is None else flat[0].expr
    binding = pa.Assign(span, (pa.Name(span, _DYN, "__doc__"),), value, None, True)
    index = 0 if docstring is None else 1
    return flat[:index] + [binding] + flat[index:]


def _with_package_path_binding(
    flat: list, filename: str, has_docstring: bool,
) -> list:
    """Bind ``__path__`` ahead of the body of a package that names it.

    CPython's import system sets a package's ``__path__`` to its directory
    before the ``__init__`` body runs, and namespace boilerplate reads it
    (``__path__ = pkgutil.extend_path(__path__, __name__)``, protobuf's
    google/__init__.py).  pcc's compiled module has no import-system state
    to carry it, so the binding is an ordinary module assignment, placed
    after the docstring and ``from __future__`` imports.  A package that
    never names ``__path__`` is left as it is.
    """
    span = pa.SourceSpan(filename, 1, 1, 1, 1)
    directory = pa.StrLit(span, pa.StrType("str"), os.path.dirname(os.path.abspath(filename)))
    binding = pa.Assign(
        span,
        (pa.Name(span, _DYN, "__path__"),),
        pa.ListExpr(span, _DYN, (directory,)),
        None,
        True,
    )
    index = 1 if has_docstring else 0
    while (
        index < len(flat)
        and isinstance(flat[index], pa.ImportFrom)
        and flat[index].module == "__future__"
    ):
        index += 1
    return flat[:index] + [binding] + flat[index:]


class _Lifter:
    def __init__(self, filename: str) -> None:
        self.filename = filename
        self.lazy_imports = LazyImports()
        # Function bodies being lifted around the current statement; a class
        # body's global declarations depend on whether one encloses it.
        self.function_depth = 0
        # An async function, or an async clause of a comprehension.
        self.uses_async = False
        # Names read as ``NAME.__annotations__`` (function_annotations.py).
        # Whether classes keep a function for their annotations
        # (class_annotations.py).
        self.reads_annotations = False
        # The variables of the module that annotation functions read through a
        # function of the module's own (class_annotations.name_reader).
        self.annotation_names: dict = {}
        self.typed_dicts: set = set()  # the TypedDict classes lifted so far
        # Local names of typing.overload and of the typing module, from the
        # imports lifted so far (method_decorators.drop_superseded_overloads).
        # Empty in a module that keeps them.
        self.overload_names: set[str] = set()
        self.keeps_overloads = False
        # Local names bound by imports from the pcc package: c_abi_export
        # and the other compile-time markers of runtime modules.
        self.pcc_names: set[str] = set()
        # Whether the module names ``__path__`` (_with_package_path_binding).
        self.names_package_path = False
        # Whether module-level code runs ``__doc__ += ...``.
        self.adds_to_docstring = False
        self.typing_aliases: set[str] = set()
        # ``(is_class, bindings)`` of the scopes around the code being
        # lifted, innermost last. Annotations resolve machine-lane markers
        # through them (marker_binding).
        self.marker_scopes: list = []
        self.type_checking_guards: list = []
        self.runtime_classes: dict = {}
        self.raw_module = False
        # Whether a builtin type in an annotation says nothing about values
        # (program_annotations.annotations_are_hints).
        self.hints = False
        # What the imports bind of typing and dataclasses, the module's own
        # classes, and the scope depth of each dataclass body being lifted.
        self.dataclass_imports = DataclassImports()
        self.module_classes: set[str] = set()
        self.dataclass_scopes: list[int] = []
        # Functions made for the generator expressions and lambdas of the
        # statement being lifted, to be placed in front of it; in a class body
        # in front of the class statement, as such a function does not see the
        # names of the class. None in the body of a comprehension, which has
        # no place for a definition: ``blocked_definitions`` counts those it
        # wanted (_e_Comp).
        self.generator_functions = None
        self.blocked_definitions = 0
        self.generator_count = 0
        # Awaits and asynchronous comprehensions lifted so far
        # (_generator_call).
        self.await_count = 0
        # The names that ``:=`` binds in the generator expression being
        # lifted, and those that generator expressions bind in the function
        # being lifted (_generator_call).
        self.walrus_names: list[str] = []
        self.generator_walruses: list[str] = []
        # Yields lifted so far in the current lambda or function body.
        self.yields = 0

    def enter_marker_scope(self, owner):
        """Enter a raw scope and return the function's effective result type.

        Resolve the annotation in the enclosing scope. In the same walk as
        the local bindings, collect the results of this function alone.
        Signature-only export discovery must make the same ABI decision.
        """
        is_class = isinstance(owner, pp._ClassDef)
        bindings: dict = {}
        declared: list = []
        ret_ty = None
        results = None
        if isinstance(owner, pp._FuncDef):
            if owner.returns is not None:
                ret_ty = self._lift_annotation(owner.returns)
                if not self.raw_module and (
                    isinstance(ret_ty, (pa.NoneType, pa.ClassType, pa.StrType, pa.BytesType))
                    or _ordinary_scalar_result(ret_ty)
                ):
                    results = []
            for param in owner.params:
                if param[1]:
                    _bind_marker_name(bindings, param[1], "")
        scope_bindings(owner.body, bindings, declared, results)
        for name in owner.expression_bindings:
            _bind_marker_name(bindings, name, "")
        if isinstance(owner, pp._Module):
            self.type_checking_guards = _mark_static_typing_declarations(owner, bindings, self.runtime_classes)
            self.raw_module = "__pcc_freestanding__" in bindings or "__pcc_runtime_port__" in bindings
        # The names it declares global; None for the module, whose own are.
        global_names = None if isinstance(owner, pp._Module) else set()
        for name, is_global in declared:
            if global_names is not None and name in bindings:
                bindings.pop(name)
            if is_global and global_names is not None:
                global_names.add(name)
        if (results and _needs_boxed_result(ret_ty, results, bindings)
                and not (ret_ty.name in _CONTAINER_CLASSES and self.marker_binding(ret_ty.name) is None)):
            if not _has_native_result_marker(owner, ret_ty, self):
                ret_ty = _DYN
        self.marker_scopes.append((is_class, bindings, global_names))
        return ret_ty

    def enter_module(self, mod, module_name: str) -> None:
        """Enter the scope of a module, and decide what its annotations mean."""
        self.enter_marker_scope(mod)
        self.hints = (not self.raw_module and annotations_are_hints(module_name, self.filename)
                      and not _imports_pcc(mod.body))

    def exit_marker_scope(self) -> None:
        self.marker_scopes.pop()

    def marker_binding(self, name: str):
        """What ``name`` is bound to where an annotation is evaluated.

        Returns ``"pcc"`` for the pcc package, a machine-lane marker name for
        ``from pcc import i64``, ``""`` for any other binding and None when no
        scope binds the name. As in Python, a class scope is visible only to
        its own body and the signatures of the functions defined there.
        """
        top = len(self.marker_scopes) - 1
        index = top
        while index >= 0:
            scope = self.marker_scopes[index]
            if index == top or not scope[0]:
                bindings = scope[1]
                if name in bindings:
                    return bindings[name]
            index -= 1
        return None

    def abstract_decorators(self) -> tuple:
        """The spellings that name abc.abstractmethod in the scope being
        lifted, by its imports (method_decorators.ABSTRACT_DECORATORS)."""
        spellings = []
        if self.marker_binding("abstractmethod") == _ABSTRACTMETHOD_BINDING:
            spellings.append("abstractmethod")
        if self.marker_binding("abc") == _ABC_BINDING:
            spellings.append("abc.abstractmethod")
        return tuple(spellings)

    def _lift_annotation(self, node) -> pa.Type:
        annotation = _lift_type_in(node, self)
        return _DYN if self.hints and _is_builtin_type(annotation) else annotation

    def decorated_annotation_candidates(self, raw_body):
        """``(key, entries, definitions)`` of each decorated module-level def
        that has annotations, keyed by ``decorated_accessor_key``. In a module
        that reads annotations ``definitions`` holds its lifted accessor."""
        out = []
        for s in raw_body:
            if type(s) is not pp._FuncDef or not s.decorators:
                continue
            annotations = annotation_entries(s)
            entries = []
            for key, annotation in annotations:
                # A postponed annotation is source, not an executable
                # expression. Keep its syntax until retained decorators are known.
                value = annotation if self.dataclass_imports.future else self.lift_expr(annotation)
                entries.append((key, value))
            if entries:
                own = ()
                if self.reads_annotations:
                    own = self.annotate_definitions([annotate_definition(s.name, annotations, self, s.line)])
                out.append((decorated_accessor_key(s.name, s.line), entries, own))
        return tuple(out)

    def names_bound_by(self, statements) -> list:
        """The names that parsed statements of one scope bind."""
        bindings: dict = {}
        scope_bindings(statements, bindings, [])
        return list(bindings)

    def shared_name_reader(self, name):
        """The module's function that reads ``name`` for annotationlib, or
        None where the name may belong to a scope inside the module: to a
        function, a type parameter list, or a class by its private name."""
        if self.function_depth > 0 or name.startswith("__") or written_name(name) != name:
            return None
        self.annotation_names[name] = True
        return name_reader_of(name)

    def annotate_definitions(self, statements) -> list:
        """The lifted ``statements`` of function_annotations."""
        out = []
        if statements:
            for statement in self._lift_stmt_list(statements):
                if isinstance(statement, pa.FuncDef) and statement.name.startswith(ACCESSOR_PREFIX):
                    # CPython's name of the function.
                    statement = _py_ast_node_replace(statement, {"source_name": "__annotate__"})
                out.append(statement)
        return out

    def _lift_stmt_list(self, body) -> tuple[pa.Stmt, ...]:
        out: list[pa.Stmt] = []
        idx = 0
        enclosing_functions = self.generator_functions
        in_class_scope = self.marker_scopes[len(self.marker_scopes) - 1][0]
        annotates = self.reads_annotations and not in_class_scope
        for b in body:
            if annotates:
                out.extend(self.annotate_definitions(statements_before(b, self, True)))
            self.generator_functions = enclosing_functions if in_class_scope else []
            try:
                lifted = self.lift_stmt(b)
            except Exception as ex:
                _line = -1
                try:
                    _line = b.line
                except AttributeError:
                    _line = -1
                raise LiftError(
                    type(ex).__name__
                    + ": "
                    + str(ex)
                    + " | nested-stmt #"
                    + str(idx)
                    + " type="
                    + type(b).__name__
                    + " line="
                    + str(_line)
                    + " in "
                    + self.filename
                )
            if self.generator_functions and not in_class_scope:
                out.extend(self.generator_functions)
            if isinstance(lifted, list):
                out.extend(lifted)
            else:
                out.append(lifted)
            if annotates:
                out.extend(self.annotate_definitions(statements_after(b, self)))
            idx += 1
        self.generator_functions = enclosing_functions
        return tuple(out)

    # ------------------------------------------------------------------ spans

    def _span(self, line: int) -> pa.SourceSpan:
        return pa.SourceSpan(self.filename, line, 1, line, 1)

    def _statement_span(self, s) -> pa.SourceSpan:
        """The span of a statement whose source range the parser recorded."""
        if s.col < 0:
            return self._span(s.line)
        return pa.SourceSpan(self.filename, s.start_line, s.col, s.end_line, s.end_col)

    def _espan(self, e) -> pa.SourceSpan:
        """The span of expression node ``e``: the location CPython's
        compiler gives its instruction (0-based columns, the end exclusive)
        when the parser recorded a source range, otherwise its line alone.

        That location is the node's ast range, except that an attribute
        load or a method call whose attribute name ends on a later line
        than the expression starts begins at that name, as CPython's
        update_start_location_to_match_attr does: a traceback through a
        chain of method calls names each call's own line."""
        if e.col < 0:
            return pa.SourceSpan(self.filename, e.line, 1, e.line, 1)
        attr = None
        if isinstance(e, pp._Attr):
            attr = e
        elif isinstance(e, pp._Call) and isinstance(e.func, pp._Attr):
            attr = e.func
        if attr is not None and attr.col >= 0 and attr.end_line != e.start_line:
            name_length = len(attr.name)
            if name_length > attr.end_col:
                return pa.SourceSpan(self.filename, attr.end_line, 1, attr.end_line, 1)
            return pa.SourceSpan(
                self.filename, attr.end_line, attr.end_col - name_length, e.end_line, e.end_col
            )
        return pa.SourceSpan(self.filename, e.start_line, e.col, e.end_line, e.end_col)

    # ---------------------------------------------------------------- statements

    def lift_stmt(self, s) -> pa.Stmt:
        # Explicit dispatch — matches on concrete class identity. Beats
        # getattr(self, f"_s_{type(s).__name__[1:]}") for self-host:
        # scripts/audit_selfhost.py flags dynamic-attr patterns.
        t = type(s)
        if t is pp._Pass:
            return self._s_Pass(s)
        if t is pp._Break:
            return self._s_Break(s)
        if t is pp._Continue:
            return self._s_Continue(s)
        if t is pp._Return:
            return self._s_Return(s)
        if t is pp._Expr:
            return self._s_Expr(s)
        if t is pp._Assign:
            return self._s_Assign(s)
        if t is pp._AugAssign:
            return self._s_AugAssign(s)
        if t is pp._If:
            return self._s_If(s)
        if t is pp._While:
            return self._s_While(s)
        if t is pp._For:
            return self._s_For(s)
        if t is pp._FuncDef:
            return self._s_FuncDef(s)
        if t is pp._ClassDef:
            return self._s_ClassDef(s)
        if t is pp._TypeAlias:
            raise LiftError(
                "PCC-PY-TYPE-ALIAS-UNIMPLEMENTED: lazy type-alias evaluation is not implemented"
            )
        if t is pp._Import:
            return self._s_Import(s)
        if t is pp._ImportFrom:
            return self._s_ImportFrom(s)
        if t is pp._Raise:
            return self._s_Raise(s)
        if t is pp._Try:
            return self._s_Try(s)
        if t is pp._With:
            return self._s_With(s)
        if t is pp._Global:
            return self._s_Global(s)
        if t is pp._Nonlocal:
            return self._s_Nonlocal(s)
        if t is pp._Del:
            return self._s_Del(s)
        if t is pp._Assert:
            return self._s_Assert(s)
        raise LiftError(f"no stmt lifter for {t.__name__}")

    def _s_Pass(self, s: pp._Pass) -> pa.Pass:
        return pa.Pass(self._span(s.line))

    def _s_Break(self, s: pp._Break) -> pa.Break:
        return pa.Break(self._span(s.line))

    def _s_Continue(self, s: pp._Continue) -> pa.Continue:
        return pa.Continue(self._span(s.line))

    def _s_Return(self, s: pp._Return) -> pa.Return:
        val = self.lift_expr(s.value) if s.value is not None else None
        return pa.Return(self._span(s.line), val)

    def _s_Expr(self, s: pp._Expr) -> pa.ExprStmt:
        return pa.ExprStmt(self._span(s.line), self.lift_expr(s.expr))

    def _s_Assign(self, s: pp._Assign) -> pa.Stmt:
        # ``annotation`` field holds either:
        #   - an AST node (``x: int = 1`` — original annotation)
        #   - ``"walrus"`` (inline ``:=``)
        #   - ``None`` (plain assign)
        targets = [self.lift_expr(s.target)]
        value_node = s.value
        if isinstance(value_node, pp._Assign) and value_node.annotation is None:
            # The parser nests the destination chain in target position.
            # Preserve it as ordered destinations, not an inner walrus:
            # ``a = b = rhs`` stores a before b, while ``a = (b := rhs)``
            # stores b first. The latter has the explicit walrus annotation.
            targets.extend(self._chain_assignment_targets(value_node.target))
            value_node = value_node.value
        value = self.lift_expr(value_node)
        ann_type: Optional[pa.Type] = None
        if s.annotation is not None and s.annotation != "walrus":
            marker = ""
            if self.dataclass_scopes and self.dataclass_scopes[-1] == len(self.marker_scopes):
                marker = annotation_marker(s.annotation, self.dataclass_imports)
            ann_type = pa.DynType(marker) if marker else self._lift_annotation(s.annotation)
        return pa.Assign(self._span(s.line), tuple(targets), value, ann_type, s.has_value)

    def _chain_assignment_targets(self, target):
        if isinstance(target, pp._Assign) and target.annotation is None:
            return (self._chain_assignment_targets(target.target)
                    + self._chain_assignment_targets(target.value))
        return [self.lift_expr(target)]

    def _s_AugAssign(self, s: pp._AugAssign) -> pa.AugAssign:
        if self.function_depth == 0 and isinstance(s.target, pp._Name) and s.target.ident == "__doc__":
            self.adds_to_docstring = True
        return pa.AugAssign(
            self._span(s.line),
            self.lift_expr(s.target),
            _node_op(s.op),
            self.lift_expr(s.value),
        )

    def _s_If(self, s: pp._If) -> pa.If:
        # Keep evaluating the guard and its else. A declaration in the
        # static-only suite cannot rebind a runtime class of the same name.
        body = s.body
        if self.type_checking_guards and len(self.marker_scopes) == 1:
            for guard in self.type_checking_guards:
                if guard is s:
                    body = ()
                    break
        return pa.If(
            self._span(s.line),
            self.lift_expr(s.cond),
            self._lift_stmt_list(body),
            self._lift_stmt_list(s.else_body),
        )

    def _s_While(self, s: pp._While) -> pa.While:
        return pa.While(
            self._span(s.line),
            self.lift_expr(s.cond),
            self._lift_stmt_list(s.body),
            self._lift_stmt_list(s.else_body),
        )

    def _s_For(self, s: pp._For) -> pa.For:
        return pa.For(
            self._span(s.line),
            self.lift_expr(s.target),
            self.lift_expr(s.iter),
            self._lift_stmt_list(s.body),
            self._lift_stmt_list(s.else_body),
            bool(getattr(s, "is_async", False)),
        )

    def _s_FuncDef(self, s: pp._FuncDef) -> pa.FuncDef:
        if s.type_params:
            raise LiftError(
                "PCC-PY-TYPE-PARAMS-UNIMPLEMENTED: generic function annotation scopes are not implemented"
            )
        args_list = []
        for p in s.params:
            args_list.append(self._lift_arg(p))
        args = tuple(args_list)
        deco_list = []
        for d in s.decorators or ():
            deco_list.append(self.lift_expr(d))
        decos = tuple(deco_list)
        self.function_depth += 1
        ret_ty = self.enter_marker_scope(s)
        enclosing_walruses = self.generator_walruses
        self.generator_walruses = []
        body = self._lift_stmt_list(s.body)
        if self.generator_walruses:
            body = bind_generator_walruses(args, body, self.generator_walruses)
        self.generator_walruses = enclosing_walruses
        self.exit_marker_scope()
        self.function_depth -= 1
        if s.is_async:
            self.uses_async = True
        return pa.FuncDef(
            self._span(s.line),
            s.name,
            args,
            ret_ty,
            body,
            decos,
            False,
            bool(getattr(s, "is_async", False)),
            s.returns is not None,
        )

    def _lift_arg(self, param) -> pa.Arg:
        if len(param) == 2:
            kind, name = param
            ann = default = None
        else:
            kind, name, ann, default = param
        kmap = {
            "pos": "pos",
            "pos_only": "pos_only",
            "kw_only": "kw_only",
            "*args": "*args",
            "**kwargs": "**kwargs",
            "pos-only-sep": "pos_only",
            "kwonly-sep": "kw_only",
        }
        default_expr = self.lift_expr(default) if default is not None else None
        annotation = self._lift_annotation(ann) if ann is not None else None
        contract = (ann is not None and not self.hints and _annotation_is_builtin_contract(ann)
                    and not _is_own_form_name(_annotation_head_name(ann), self))
        if (kind not in ("*args", "**kwargs") and not self.raw_module
                and _parameter_holds_an_object(annotation, default_expr)):
            annotation = _DYN
            contract = False
        return pa.Arg(name, annotation, default_expr, kmap.get(kind, "pos"), default is not None, contract)

    def annotate_module(self, body) -> None:
        """Publish strings for future annotations, otherwise a lazy accessor."""
        statements = annotated_statements(body)
        if not statements:
            return
        at = first_statement(body)
        if not self.reads_annotations:
            line = statements[0][0].line
            body.insert(at, pp._Assign(
                target=pp._Name(ident="__annotate__", line=line),
                value=pp._Name(ident="NotImplemented", line=line), annotation=None, line=line,
            ))
            return
        # The first directive has not yet been lifted into dataclass_imports.
        if has_future_annotations(body):
            store_module_annotations(body, statements[0][0].line, unparse_annotation)
            return
        body.insert(at, module_annotate_function(statements, self.shared_name_reader))
        note_conditional_annotations(body, statements[0][0].line)

    def _annotation_texts(self, statements):
        """The source texts of the annotations under ``from __future__ import
        annotations``, else None."""
        if not self.dataclass_imports.future:
            return None
        texts = []
        for statement in statements:
            texts.append(unparse_annotation(statement[0].annotation))
        return texts

    def _class_annotations(self, s: pp._ClassDef):
        """The lifted statements that keep the annotations of the class
        ``s``, whose scope is the current one."""
        statements = annotated_statements(s.body)
        if not statements:
            return ()
        typed_dict = False
        for base in s.bases:
            if isinstance(base, pp._Subscript):
                base = base.obj
            if (self.dataclass_imports.member(base)[1] == "TypedDict"
                    or isinstance(base, pp._Name) and base.ident in self.typed_dicts):
                # typeddict_classes.py reads its keys from the function.
                self.typed_dicts.add(s.name)
                typed_dict = True
            elif self.dataclass_imports.is_foreign(base) and declares_only(s.body):
                # If this is a TypedDict class, its metaclass reads the keys.
                typed_dict = True
        # The dataclasses module reads the annotations of the class.
        if not self.reads_annotations and not typed_dict and not completed_at_run_time(s.decorators):
            for statement in statements:
                if statement[1] < 0:
                    return ()  # class_gen.py notes them.
            line = s.line
            return self._lift_stmt_list([pp._Assign(
                target=pp._Name(ident=ANNOTATE_FUNCTION, line=line),
                value=pp._Name(ident="NotImplemented", line=line), annotation=None, line=line,
            )])
        texts = self._annotation_texts(statements)
        if texts is not None and not typed_dict and not any(order >= 0 for _statement, order in statements):
            return self._lift_stmt_list([class_annotation_texts(s, statements, texts)])
        bindings: dict = {}
        scope_bindings(s.body, bindings, [])
        out = []
        made = annotate_function(s, statements, list(bindings), texts, self.shared_name_reader)
        for function in self._lift_stmt_list([made]):
            # CPython's name of the function, whatever the class calls it.
            out.append(_py_ast_node_replace(function, {"source_name": "__annotate__"}))
        return tuple(out)

    def _s_ClassDef(self, s: pp._ClassDef) -> pa.ClassDef:
        if self.runtime_classes:
            s = self.runtime_classes.get(id(s), s)
        if s.type_params:
            raise LiftError(
                "PCC-PY-TYPE-PARAMS-UNIMPLEMENTED: generic class annotation scopes are not implemented"
            )
        bases: list[pa.Expr] = []
        keywords: list[tuple[str, pa.Expr]] = []
        for b in s.bases:
            if isinstance(b, tuple) and len(b) == 4 and b[0] == "__pcc_kwarg__":
                keywords.append((b[1], self.lift_expr(b[2])))
            elif isinstance(b, pp._Assign) and b.annotation is None:
                # ``name=value`` keyword — we encoded kwargs as _Assign.
                keywords.append(
                    (
                        _node_ident(b.target) if isinstance(b.target, pp._Name) else "",
                        self.lift_expr(b.value),
                    )
                )
            elif isinstance(b, pp._Starred) and b.is_kw:
                keywords.append(("**", self.lift_expr(b.value)))
            else:
                bases.append(self.lift_expr(b))
        deco_list = []
        for d in s.decorators:
            decorator = self.lift_expr(d)
            called = d.func if isinstance(d, pp._Call) else d
            if self.dataclass_imports.member(called) == ("dataclasses", "dataclass"):
                # ``@dc.dataclass`` is the same decorator.
                name = pa.Name(decorator.span, _DYN, "dataclass")
                decorator = (_py_ast_node_replace(decorator, {"func": name})
                             if isinstance(decorator, pa.Call) else name)
            deco_list.append(decorator)
        decos = tuple(deco_list)
        if self.reads_annotations:
            note_conditional_annotations(s.body, s.line)
        functions = self.generator_functions
        outside = 0 if functions is None else len(functions)
        self.enter_marker_scope(s)
        if _names_dataclass(deco_list):
            texts = annotation_texts(
                s.name, s.body, self.dataclass_imports, self, self.module_classes,
            )
            self.dataclass_scopes.append(len(self.marker_scopes))
            class_body = self._lift_stmt_list(s.body)
            refuse_conditional_fields(class_body)
            self.dataclass_scopes.pop()
            class_body = with_dataclass_slots(s.name, deco_list, class_body)
            span = self._span(s.line)
            class_body = class_body + (pa.Assign(
                span, (pa.Name(span, _DYN, TYPES_ATTRIBUTE),),
                pa.StrLit(span, pa.StrType("str"), texts),
            ),)
        else:
            class_body = self._lift_stmt_list(s.body)
            for base in s.bases:
                if self.dataclass_imports.member(base) == ("typing", "NamedTuple"):
                    refuse_conditional_fields(class_body)
        class_body = class_body + self._class_annotations(s)
        abstract = self.abstract_decorators()
        self.exit_marker_scope()
        if functions is not None and len(functions) > outside:
            # What the class body defines in front of the class keeps the
            # private names of the class.
            moved = mangle_class_body(s.name, tuple(functions[outside:]))
            del functions[outside:]
            functions.extend(moved)
        return pa.ClassDef(
            self._statement_span(s),
            s.name,
            tuple(bases),
            tuple(keywords),
            # A method's general decorators apply when the class is created,
            # and so do the body's compound statements. Private names are
            # mangled first, before those rewrites add names of their own.
            lower_class_body_statements(
                s.name,
                split_general_method_decorators(
                    mangle_class_body(
                        s.name,
                        drop_superseded_overloads(
                            with_static_attributes(class_body),
                            self.overload_names,
                            self.typing_aliases,
                        ),
                    ),
                    abstract,
                ),
                self.function_depth > 0,
            ),
            decos,
        )

    def _s_Import(self, s: pp._Import) -> pa.Import:
        names_list = []
        for m, a in s.names:
            names_list.append((m, a))
            self.dataclass_imports.note_import(m, a)
            if (m == "typing" or m == "typing_extensions") and not self.keeps_overloads:
                self.typing_aliases.add(a if a else m)
            if m == "pcc" or m.startswith("pcc."):
                self.pcc_names.add(a if a else m.split(".")[0])
        names = tuple(names_list)
        lifted = pa.Import(self._span(s.line), names)
        return self.lazy_imports.place(lifted) if s.is_lazy else lifted

    def _s_ImportFrom(self, s: pp._ImportFrom) -> pa.ImportFrom:
        names_list = []
        imported = s.names
        if s.module == "abc" and not s.level and any(m == "*" for m, _alias in imported):
            imported = [(name, None) for name in _ABC_PUBLIC_NAMES]
        for m, a in imported:
            names_list.append((m, a))
            if not s.level:
                self.dataclass_imports.note_import_from(s.module, m, a)
            else:
                self.dataclass_imports.others.add(a or m)
            if (
                m == "overload"
                and not s.level
                and not self.keeps_overloads
                and (s.module == "typing" or s.module == "typing_extensions")
            ):
                self.overload_names.add(a if a else m)
            if not s.level and s.module and (s.module == "pcc" or s.module.startswith("pcc.")):
                self.pcc_names.add(a if a else m)
        names = tuple(names_list)
        lifted = pa.ImportFrom(self._span(s.line), s.module, names, s.level)
        return self.lazy_imports.place(lifted) if s.is_lazy else lifted

    def _s_Raise(self, s: pp._Raise) -> pa.Raise:
        exc = self.lift_expr(s.exc) if s.exc is not None else None
        cause = self.lift_expr(s.cause) if s.cause is not None else None
        return pa.Raise(self._statement_span(s), exc, cause)

    def _s_Try(self, s: pp._Try) -> pa.Try:
        handlers = []
        for exc_ty, name, body in s.handlers:
            lifted_ty = self.lift_expr(exc_ty) if exc_ty is not None else None
            handlers.append(
                pa.ExceptHandler(
                    lifted_ty,
                    name,
                    self._lift_stmt_list(body),
                    self._span(s.line),
                )
            )
        return pa.Try(
            self._span(s.line),
            self._lift_stmt_list(s.body),
            tuple(handlers),
            self._lift_stmt_list(s.else_body),
            self._lift_stmt_list(s.finally_body),
        )

    def _s_With(self, s: pp._With) -> pa.With:
        item_list = []
        for ctx, name in s.items:
            as_name = None
            if isinstance(name, pp._Attr):
                as_name = self.lift_expr(name)
            elif name:
                as_name = pa.Name(self._span(s.line), _DYN, name)
            item_list.append((self.lift_expr(ctx), as_name))
        items = tuple(item_list)
        return pa.With(
            self._span(s.line),
            items,
            self._lift_stmt_list(s.body),
            bool(getattr(s, "is_async", False)),
        )

    def _s_Global(self, s: pp._Global) -> pa.Global:
        return pa.Global(self._span(s.line), tuple(s.names))

    def _s_Nonlocal(self, s: pp._Nonlocal) -> pa.Nonlocal:
        return pa.Nonlocal(self._span(s.line), tuple(s.names))

    def _s_Del(self, s: pp._Del) -> pa.Delete:
        targets = []
        for t in s.targets:
            targets.append(self.lift_expr(t))
        return pa.Delete(self._span(s.line), tuple(targets))

    def _s_Assert(self, s: pp._Assert):
        # pcc AST has no Assert — desugar to ``if not test: raise AssertionError(msg)``.
        # The raise is located at the test, as CPython locates it: a
        # traceback marks the failed condition.
        span = self._span(s.line)
        test_span = self._espan(s.test)
        not_test = pa.UnaryOp(span, _DYN, "not", self.lift_expr(s.test))
        msg = self.lift_expr(s.msg) if s.msg is not None else None
        args = (msg,) if msg is not None else ()
        exc = pa.Call(
            test_span,
            _DYN,
            pa.Name(test_span, _DYN, "AssertionError"),
            args,
            (),
        )
        raise_stmt = pa.Raise(test_span, exc, None)
        return pa.If(span, not_test, (raise_stmt,), ())

    # ---------------------------------------------------------------- expressions

    def lift_expr(self, e) -> pa.Expr:
        t = type(e)
        if t is pp._Num:
            return self._e_Num(e)
        if t is pp._ComplexNum:
            return self._e_ComplexNum(e)
        if t is pp._Str:
            return self._e_Str(e)
        if t is pp._Bytes:
            return self._e_Bytes(e)
        if t is pp._FString:
            return self._e_FString(e)
        if t is pp._FStringFormat:
            return self._e_FStringFormat(e)
        if t is pp._TString:
            return self._e_TString(e)
        if t is pp._Bool:
            return self._e_Bool(e)
        if t is pp._None:
            return self._e_None(e)
        if t is pp._Name:
            return self._e_Name(e)
        if t is pp._BinOp:
            return self._e_BinOp(e)
        if t is pp._UnaryOp:
            return self._e_UnaryOp(e)
        if t is pp._Compare:
            return self._e_Compare(e)
        if t is pp._BoolOp:
            return self._e_BoolOp(e)
        if t is pp._Call:
            return self._e_Call(e)
        if t is pp._Attr:
            return self._e_Attr(e)
        if t is pp._Subscript:
            return self._e_Subscript(e)
        if t is pp._Slice:
            return self._e_Slice(e)
        if t is pp._List:
            return self._e_List(e)
        if t is pp._Tuple:
            return self._e_Tuple(e)
        if t is pp._Dict:
            return self._e_Dict(e)
        if t is pp._Set:
            return self._e_Set(e)
        if t is pp._Ternary:
            return self._e_Ternary(e)
        if t is pp._Lambda:
            return self._e_Lambda(e)
        if t is pp._Comp:
            return self._e_Comp(e)
        if t is pp._Yield:
            return self._e_Yield(e)
        if t is pp._Await:
            return self._e_Await(e)
        if t is pp._Starred:
            return self._e_Starred(e)
        if t is pp._Assign:
            return self._e_Assign(e)
        try:
            t_name = t.__name__
        except AttributeError:
            t_name = "<no-__name__>"
        # Self-host fallback: nested parser nodes can cross module/class
        # identity boundaries where ``t is pp._X`` fails even though the node
        # shape is intact. Keep this explicit so unsupported raw values still
        # report clearly instead of using dynamic getattr dispatch.
        if t_name == "_Num":
            return self._e_Num(e)
        if t_name == "_ComplexNum":
            return self._e_ComplexNum(e)
        if t_name == "_Str":
            return self._e_Str(e)
        if t_name == "_Bytes":
            return self._e_Bytes(e)
        if t_name == "_FString":
            return self._e_FString(e)
        if t_name == "_FStringFormat":
            return self._e_FStringFormat(e)
        if t_name == "_Bool":
            return self._e_Bool(e)
        if t_name == "_None":
            return self._e_None(e)
        if t_name == "_Name":
            return self._e_Name(e)
        if t_name == "_BinOp":
            return self._e_BinOp(e)
        if t_name == "_UnaryOp":
            return self._e_UnaryOp(e)
        if t_name == "_Compare":
            return self._e_Compare(e)
        if t_name == "_BoolOp":
            return self._e_BoolOp(e)
        if t_name == "_Call":
            return self._e_Call(e)
        if t_name == "_Attr":
            return self._e_Attr(e)
        if t_name == "_Subscript":
            return self._e_Subscript(e)
        if t_name == "_Slice":
            return self._e_Slice(e)
        if t_name == "_List":
            return self._e_List(e)
        if t_name == "_Tuple":
            return self._e_Tuple(e)
        if t_name == "_Dict":
            return self._e_Dict(e)
        if t_name == "_Set":
            return self._e_Set(e)
        if t_name == "_Ternary":
            return self._e_Ternary(e)
        if t_name == "_Lambda":
            return self._e_Lambda(e)
        if t_name == "_Comp":
            return self._e_Comp(e)
        if t_name == "_Yield":
            return self._e_Yield(e)
        if t_name == "_Await":
            return self._e_Await(e)
        if t_name == "_Starred":
            return self._e_Starred(e)
        if t_name == "_Assign":
            return self._e_Assign(e)
        raise LiftError("no expr lifter for " + t_name)

    def _e_Num(self, e: pp._Num) -> pa.Expr:
        span = self._espan(e)
        if e.is_int:
            return pa.IntLit(span, pa.IntType("int", 64, True), int(e.text, 0))
        return pa.FloatLit(
            span, pa.FloatType("float", 64), _parse_float_literal_lift(e.text)
        )

    def _e_ComplexNum(self, e: pp._ComplexNum) -> pa.Expr:
        return pa.ComplexLit(
            self._espan(e),
            pa.ComplexType("complex"),
            0.0,
            _parse_float_literal_lift(e.text),
        )

    def _e_Str(self, e: pp._Str) -> pa.StrLit:
        cooked: list[str] = []
        for raw_text, is_raw in e.parts:
            cooked.append(raw_text if is_raw else _decode_escapes(raw_text))
        return pa.StrLit(self._espan(e), pa.StrType("str"), "".join(cooked))

    def _e_Bytes(self, e: pp._Bytes) -> pa.BytesLit:
        cooked: list[str] = []
        for raw_text, is_raw in e.parts:
            cooked.append(raw_text if is_raw else _decode_escapes(raw_text, True))
        return pa.BytesLit(
            self._espan(e),
            pa.BytesType("bytes"),
            "".join(cooked).encode("latin-1"),
        )

    def _e_FString(self, e: pp._FString) -> pa.Expr:
        span = self._espan(e)
        pieces: list[pa.Expr] = []
        for part in e.parts:
            if type(part) is pp._FStringText:
                text = part.text if part.is_raw else _decode_escapes(part.text)
                if text:
                    pieces.append(pa.StrLit(span, pa.StrType("str"), text))
                continue
            inner = self.lift_expr(part)
            # CPython: ``f"{x}"`` is ``format(x, "")``. The parser
            # strips the ``_FStringFormat`` wrapper for the bare-expr
            # case (no conversion / no spec), so ``part`` lifts to
            # ``inner`` directly. Wrapping in ``str(inner)`` skips the
            # user's ``__format__`` override (e.g. ``Tagged.__format__``
            # in tests/python/test_format_protocol.py). Lower as
            # ``format(inner, "")`` so the runtime ``py_obj_format``
            # path runs ``__format__`` and falls back to ``str`` only
            # for plain objects.
            pieces.append(
                pa.Call(
                    span,
                    pa.StrType("str"),
                    pa.Name(span, _DYN, "format"),
                    (inner, pa.StrLit(span, pa.StrType("str"), "")),
                    (),
                    builtin_callee=True,
                )
            )
        if not pieces:
            return pa.StrLit(span, pa.StrType("str"), "")
        if len(pieces) == 1:
            return pieces[0]
        # CPython joins the parts with BUILD_STRING: the formatted parts are
        # str (``format`` raises otherwise) and are concatenated by value,
        # never through a str subclass's ``__add__``, into an exact str.
        return pa.Call(
            span,
            pa.StrType("str"),
            pa.Name(span, _DYN, "__pcc_fstring_concat"),
            tuple(pieces),
            (),
            builtin_callee=True,
        )

    def _e_TString(self, e: pp._TString) -> pa.Expr:
        """``_template(strings, interpolations)``, whose strings are one more
        than the fields: empty ones stand between and around fields."""
        span = self._espan(e)
        strings: list[pa.Expr] = []
        fields: list[pa.Expr] = []
        text = ""
        for part in e.parts:
            if type(part) is pp._FStringText:
                text += part.text if part.is_raw else _decode_escapes(part.text)
                continue
            strings.append(pa.StrLit(span, pa.StrType("str"), text))
            text = ""
            value = self.lift_expr(part.expr)
            conversion: pa.Expr = pa.NoneLit(span, pa.NoneType("None"))
            if part.conversion is not None:
                conversion = pa.StrLit(span, pa.StrType("str"), part.conversion)
            spec: pa.Expr = pa.StrLit(span, pa.StrType("str"), "")
            if type(part.spec) is pp._FString:
                spec = self._e_FString(part.spec)
            elif part.spec is not None:
                spec = pa.StrLit(span, pa.StrType("str"), part.spec)
            fields.append(pa.Call(
                span, _DYN, pa.Name(span, _DYN, INTERPOLATION),
                (value, pa.StrLit(span, pa.StrType("str"), part.source), conversion, spec), (),
            ))
        strings.append(pa.StrLit(span, pa.StrType("str"), text))
        return pa.Call(
            span, _DYN, pa.Name(span, _DYN, TEMPLATE),
            (pa.TupleExpr(span, _DYN, tuple(strings)), pa.TupleExpr(span, _DYN, tuple(fields))), (),
        )

    def _e_FStringFormat(self, e: pp._FStringFormat) -> pa.Expr:
        span = self._span(e.line)
        inner = self.lift_expr(e.expr)
        conversion = e.conversion
        if conversion == "r":
            inner = pa.Call(
                span, pa.StrType("str"), pa.Name(span, _DYN, "repr"), (inner,), (),
                builtin_callee=True,
            )
        elif conversion == "s":
            inner = pa.Call(
                span, pa.StrType("str"), pa.Name(span, _DYN, "str"), (inner,), (),
                builtin_callee=True,
            )
        elif conversion == "a":
            inner = pa.Call(
                span, pa.StrType("str"), pa.Name(span, _DYN, "ascii"), (inner,), (),
                builtin_callee=True,
            )
        spec = e.spec
        if spec is None or spec == "":
            if conversion is None:
                # CPython semantics: ``f"{x}"`` is ``format(x, "")``,
                # which dispatches to ``x.__format__("")`` and only
                # falls back to ``str(x)`` when ``__format__`` is the
                # default ``object.__format__``. Lowering to ``str(x)``
                # directly skips the user's ``__format__`` override
                # (e.g. ``Tagged.__format__`` in
                # tests/python/test_format_protocol.py). Hand the
                # value to ``format(value, "")`` so custom
                # ``__format__`` runs, and the runtime
                # ``py_obj_format`` path takes care of the str
                # fallback for plain objects.
                inner = pa.Call(
                    span,
                    pa.StrType("str"),
                    pa.Name(span, _DYN, "format"),
                    (inner, pa.StrLit(span, pa.StrType("str"), "")),
                    (),
                    builtin_callee=True,
                )
            return inner
        if type(spec) is pp._FString:
            spec_arg = self._e_FString(spec)
        else:
            spec_arg = pa.StrLit(span, pa.StrType("str"), spec)
        inner = pa.Call(
            span,
            pa.StrType("str"),
            pa.Name(span, _DYN, "format"),
            (inner, spec_arg),
            (),
            builtin_callee=True,
        )
        return inner

    def _e_Bool(self, e: pp._Bool) -> pa.BoolLit:
        return pa.BoolLit(self._espan(e), pa.BoolType("bool"), e.value)

    def _e_None(self, e: pp._None) -> pa.NoneLit:
        return pa.NoneLit(self._espan(e), pa.NoneType("None"))

    def _e_Name(self, e: pp._Name) -> pa.Expr:
        ident = _node_ident(e)
        if ident == "__path__":
            self.names_package_path = True
        if ident == "__debug__":
            return pa.BoolLit(self._espan(e), pa.BoolType("bool"), True)
        return pa.Name(self._espan(e), _DYN, ident)

    def _e_BinOp(self, e: pp._BinOp) -> pa.BinOp:
        return pa.BinOp(
            self._espan(e),
            _DYN,
            _node_op(e.op),
            self.lift_expr(e.lhs),
            self.lift_expr(e.rhs),
        )

    def _e_UnaryOp(self, e: pp._UnaryOp) -> pa.UnaryOp:
        return pa.UnaryOp(
            self._espan(e), _DYN, _node_op(e.op), self.lift_expr(e.operand)
        )

    def _e_Compare(self, e: pp._Compare) -> pa.Compare:
        return pa.Compare(
            self._espan(e),
            _DYN,
            _node_op(e.op),
            self.lift_expr(e.lhs),
            self.lift_expr(e.rhs),
        )

    def _e_BoolOp(self, e: pp._BoolOp) -> pa.Expr:
        vals = []
        for v in e.values:
            vals.append(self.lift_expr(v))
        span = self._espan(e)
        op = _node_op(e.op)
        return self._build_balanced_bool_expr(vals, span, op)

    def _build_balanced_bool_expr(
        self,
        values: list[pa.Expr],
        span: pa.SourceSpan,
        op: str,
    ) -> pa.Expr:
        if len(values) == 1:
            return values[0]
        mid = len(values) // 2
        left = self._build_balanced_bool_expr(values[:mid], span, op)
        right = self._build_balanced_bool_expr(values[mid:], span, op)
        return pa.BoolExpr(span, _DYN, op, left, right)

    def _e_Call(self, e: pp._Call) -> pa.Call:
        args: list[pa.Expr] = []
        kwargs: list[tuple[str, pa.Expr]] = []
        operand_order: list[tuple[str, int]] = []
        consumed = self._consumes_its_iterable(e.func)
        for a in e.args:
            if isinstance(a, tuple) and len(a) == 4 and a[0] == "__pcc_kwarg__":
                kwargs.append((a[1], self.lift_expr(a[2])))
                operand_order.append(("kw", len(kwargs) - 1))
            elif isinstance(a, pp._Assign) and a.annotation is None:
                # ``name=value`` kwarg encoded as _Assign.
                name = _node_ident(a.target)
                kwargs.append((name, self.lift_expr(a.value)))
                operand_order.append(("kw", len(kwargs) - 1))
            elif isinstance(a, pp._Starred):
                # Starred passes through as a Name("*<arg>") sentinel.
                if isinstance(a.value, pp._Comp):
                    inner = self._e_Comp(a.value, True)
                else:
                    inner = self.lift_expr(a.value)
                args.append(
                    pa.Call(
                        self._span(e.line),
                        _DYN,
                        pa.Name(self._span(e.line), _DYN, "*" if not a.is_kw else "**"),
                        (inner,),
                        (),
                    )
                )
                operand_order.append(("arg", len(args) - 1))
            else:
                try:
                    a_name = type(a).__name__
                except AttributeError:
                    a_name = ""
                if isinstance(a, pp._Comp) or a_name == "_Comp":
                    args.append(self._e_Comp(a, consumed))
                else:
                    args.append(self.lift_expr(a))
                operand_order.append(("arg", len(args) - 1))
        ident = _node_ident(e.func) if isinstance(e.func, pp._Name) else ""
        if ident.startswith("__pcc_match_"):
            # The parser's own call for a pattern (py_parse, _parse_match).
            if ident == "__pcc_match_isinstance__":
                ident = "isinstance"
            span = self._espan(e)
            return pa.Call(
                span, _DYN, pa.Name(span, _DYN, ident), tuple(args), (), builtin_callee=True,
            )
        return pa.Call(
            self._espan(e),
            _DYN,
            self.lift_expr(e.func),
            tuple(args),
            tuple(kwargs),
            tuple(operand_order),
        )

    def _e_Attr(self, e: pp._Attr) -> pa.Attr:
        name = _node_attr_name(e)
        return pa.Attr(
            self._espan(e), _DYN, self.lift_expr(e.obj), name
        )

    def _e_Subscript(self, e: pp._Subscript) -> pa.Subscript:
        idx = self.lift_expr(e.idx)
        return pa.Subscript(self._espan(e), _DYN, self.lift_expr(e.obj), idx)

    def _e_Slice(self, e: pp._Slice) -> pa.Slice:
        lo = None if e.lo is None else self.lift_expr(e.lo)
        hi = None if e.hi is None else self.lift_expr(e.hi)
        step = None if e.step is None else self.lift_expr(e.step)
        lo = None if isinstance(lo, pa.NoneLit) else lo
        hi = None if isinstance(hi, pa.NoneLit) else hi
        step = None if isinstance(step, pa.NoneLit) else step
        return pa.Slice(self._espan(e), _DYN, lo, hi, step)

    def _e_List(self, e: pp._List) -> pa.ListExpr:
        elem_list = []
        for x in e.elems:
            elem_list.append(self.lift_expr(x))
        elems = tuple(elem_list)
        return pa.ListExpr(self._espan(e), _DYN, elems)

    def _e_Tuple(self, e: pp._Tuple) -> pa.TupleExpr:
        elem_list = []
        for x in e.elems:
            elem_list.append(self.lift_expr(x))
        elems = tuple(elem_list)
        return pa.TupleExpr(self._espan(e), _DYN, elems)

    def _e_Dict(self, e: pp._Dict) -> pa.DictExpr:
        pairs = []
        for k, v in zip(e.keys, e.values):
            if k is None:
                # ``**mapping`` — encode as (Name("**"), mapping).
                pairs.append(
                    (
                        pa.Name(self._span(e.line), _DYN, "**"),
                        self.lift_expr(v),
                    )
                )
            else:
                pairs.append((self.lift_expr(k), self.lift_expr(v)))
        return pa.DictExpr(self._espan(e), _DYN, tuple(pairs))

    def _e_Set(self, e: pp._Set) -> pa.Call:
        # py_ast has no SetExpr — lower to set([...]) so the downstream
        # pipeline sees a recognizable call.
        arg_list = []
        for x in e.elems:
            arg_list.append(self.lift_expr(x))
        args = tuple(arg_list)
        span = self._espan(e)
        list_literal = pa.ListExpr(span, _DYN, args)
        return pa.Call(
            span, _DYN, pa.Name(span, _DYN, "set"), (list_literal,), (),
            is_set_literal=True,
        )

    def _e_Ternary(self, e: pp._Ternary) -> pa.IfExpr:
        return pa.IfExpr(
            self._espan(e),
            _DYN,
            self.lift_expr(e.cond),
            self.lift_expr(e.then_expr),
            self.lift_expr(e.else_expr),
        )

    def _e_Lambda(self, e: pp._Lambda) -> pa.Expr:
        arg_list = []
        for p in e.params:
            arg_list.append(self._lift_arg(p))
        args = tuple(arg_list)
        span = self._espan(e)
        enclosing_functions = self.generator_functions
        enclosing_walruses = self.generator_walruses
        enclosing_names = self.walrus_names
        enclosing_yields = self.yields
        # A definition in front of the statement would evaluate defaults there.
        as_function = (enclosing_functions is not None and _defaults_move_freely(args)
                       and not self._defaults_read_class(args))
        self.generator_functions = [] if as_function else None
        self.generator_walruses = []
        self.walrus_names = []
        self.yields = 0
        self.marker_scopes.append((False, {}, set()))
        value = self.lift_expr(e.body)
        self.exit_marker_scope()
        functions = self.generator_functions
        walruses = self.generator_walruses
        yields = self.yields
        self.yields = enclosing_yields
        self.generator_functions = enclosing_functions
        self.generator_walruses = enclosing_walruses
        self.walrus_names = enclosing_names
        if as_function and (functions or yields or walrus_target_names(value)):
            # The body needs what only a function has: generator functions, a
            # generator's body (``lambda: (yield)``), or a local that a
            # lambda nested in it can share.
            body = tuple(functions) + (pa.Return(span, value),)
            if walruses:
                body = bind_generator_walruses(args, body, walruses)
            self.generator_count += 1
            name = "__pcc_lambda" + str(self.generator_count) + "__"
            enclosing_functions.append(
                pa.FuncDef(span, name, args, None, body, source_name="<lambda>")
            )
            return pa.Name(span, _DYN, name)
        if enclosing_functions is None and yields:
            self.blocked_definitions += 1
        if yields and as_function:
            # A yielding lambda is a generator function without a name, and
            # only a ``def`` gets a generator's body. Its defaults are names
            # and literals, which the definition in front of the statement
            # evaluates to the same values.
            self.generator_count += 1
            name = "__pcc_lambda" + str(self.generator_count) + "__"
            enclosing_functions.append(
                pa.FuncDef(
                    span, name, args, None, (pa.Return(span, value),),
                    source_name="<lambda>",
                )
            )
            return pa.Name(span, _DYN, name)
        return pa.Lambda(span, _DYN, args, spell_lambda_locals(args, value))

    def _defaults_read_class(self, args) -> bool:
        """Whether a default of ``args`` names a binding of the class body
        around it, which a definition in front of the class cannot read."""
        scope = self.marker_scopes[len(self.marker_scopes) - 1]
        if scope[0]:
            for arg in args:
                if isinstance(arg.default, pa.Name) and arg.default.ident in scope[1]:
                    return True
        return False

    def _consumes_its_iterable(self, func) -> bool:
        if isinstance(func, pp._Name):
            name = _node_ident(func)
            # A function of the program under the same name sees the generator.
            return name in _CONSUMING_BUILTINS and self.marker_binding(name) is None
        if isinstance(func, pp._Attr):
            return _node_attr_name(func) in _CONSUMING_METHODS
        return False

    def _e_Comp(self, e: pp._Comp, consumed: bool = False) -> pa.Call:
        # No first-class comprehension node — lower to a sentinel Call
        # so the lowering stage can rewrite to an explicit loop.
        # ``consumed`` says that the code around a generator expression reads
        # all of its values at once and never sees the generator.
        functions = self.generator_functions
        if e.kind == "gen" and not consumed:
            if functions is None:
                self.blocked_definitions += 1
            else:
                generator = self._function_call(e)
                if generator is not None:
                    return generator
        blocked = self.blocked_definitions
        self.blocked_definitions = 0
        count = 0 if functions is None else len(functions)
        walruses = list(self.walrus_names)
        result = self._comprehension_loop(e, functions)
        wanted = self.blocked_definitions
        self.blocked_definitions = blocked
        if not wanted:
            return result
        # Its body holds a generator expression, or a lambda that has to be a
        # function: each iteration defines that one, in a function too.
        if functions is None:
            self.blocked_definitions += 1  # the outermost one becomes it
            return result
        del functions[count:]
        self.walrus_names = walruses
        made = self._function_call(e)
        return self._comprehension_loop(e, functions) if made is None else made

    def _function_call(self, e: pp._Comp) -> Optional[pa.Call]:
        """_generator_call, or None and nothing placed in front of the
        statement."""
        functions = self.generator_functions
        count = len(functions)
        made = self._generator_call(e)
        if made is None:
            del functions[count:]
            self.generator_functions = functions
        return made

    def _generator_call(self, e: pp._Comp) -> Optional[pa.Call]:
        """A generator expression as the call of a generator function, or None.

        ``(elt for x in xs if cond)`` is ``<genexpr>(iter(xs))`` with

            def <genexpr>(iterator):
                for x in iterator:
                    if cond:
                        yield elt

        placed in front of the statement. The function of a list, set or dict
        comprehension fills one and returns it. As in Python the first iterable is
        evaluated at once and everything else while the generator runs. A
        walrus binds in the enclosing scope (PEP 572), so the function
        declares its name nonlocal or global. An await or ``async for`` makes
        the generator asynchronous: _e_Comp keeps the loop for those, which
        lower_async_generators turns into a function.
        """
        for clause in e.generators:
            if _is_async_iterable(clause[1]):
                return None
        span = self._espan(e)
        self.generator_count += 1
        name = "__pcc_genexpr" + str(self.generator_count) + "__"
        first = pa.Call(
            span, _DYN, pa.Name(span, _DYN, "iter"), (self.lift_expr(e.generators[0][1]),), (),
            builtin_callee=True,
        )
        enclosing_functions = self.generator_functions
        enclosing_names = self.walrus_names
        awaits = self.await_count
        self.walrus_names = []
        body = self._generator_clauses(e, 0, name + "iterator")
        source_name = "<genexpr>"
        if e.kind != "gen":
            source_name = "<" + e.kind + "comp>"
            made = pa.Name(span, _DYN, name + "iteratorvalues")
            empty = pa.Call(span, _DYN, pa.Name(span, _DYN, e.kind), (), (), builtin_callee=True)
            body = (pa.Assign(span, (made,), empty),) + body + (pa.Return(span, made),)
        self.generator_functions = enclosing_functions
        names = self.walrus_names
        if self.await_count != awaits:
            # _e_Comp lifts the expression again, as a loop.
            self.walrus_names = enclosing_names
            return None
        if names:
            global_names = self.marker_scopes[len(self.marker_scopes) - 1][2]
            body = walrus_declarations(span, names, global_names) + body
            if global_names is not None:
                self.generator_walruses.extend(names)
        self.walrus_names = enclosing_names + names
        self.generator_functions.append(
            pa.FuncDef(
                span, name, (pa.Arg(name + "iterator", None, None, "pos"),), None, body,
                source_name=source_name,
            )
        )
        return pa.Call(span, _DYN, pa.Name(span, _DYN, name), (first,), ())

    def _generator_clauses(self, e: pp._Comp, index: int, iterator: str) -> tuple[pa.Stmt, ...]:
        self.generator_functions = []
        if index == len(e.generators):
            span = self._espan(e)
            if e.kind == "dict":
                key, value = _dict_comp_parts(e.elt)
                key = self.lift_expr(key)
                value = self.lift_expr(value)
                target = pa.Subscript(span, _DYN, pa.Name(span, _DYN, iterator + "values"), key)
                return tuple(self.generator_functions) + (pa.Assign(span, (target,), value),)
            value = self.lift_expr(e.elt)
            if e.kind == "gen":
                producer = pa.Name(span, _DYN, "_yield")
            else:
                producer = pa.Attr(span, _DYN, pa.Name(span, _DYN, iterator + "values"),
                                   "append" if e.kind == "list" else "add")
            produce = pa.Call(span, _DYN, producer, (value,), ())
            return tuple(self.generator_functions) + (pa.ExprStmt(span, produce),)
        clause = e.generators[index]
        # A failing iteration is reported at the iterable. The span also names
        # the loop's slot in the generator frame, so two loops never share one.
        span = self._espan(clause[1])
        if clause[1].col < 0:
            span = pa.SourceSpan(self.filename, e.line, index + 1, e.line, index + 1)
        if index == 0:
            iterable = pa.Name(span, _DYN, iterator)
        else:
            iterable = self.lift_expr(clause[1])
        target = self.lift_expr(clause[0])
        functions = tuple(self.generator_functions)
        body = self._generator_conditions(e, index, 0, iterator)
        return functions + (pa.For(span, target, iterable, body),)

    def _generator_conditions(
        self, e: pp._Comp, index: int, position: int, iterator: str
    ) -> tuple[pa.Stmt, ...]:
        conditions = e.generators[index][2]
        if position == len(conditions):
            return self._generator_clauses(e, index + 1, iterator)
        self.generator_functions = []
        condition = self.lift_expr(conditions[position])
        functions = tuple(self.generator_functions)
        body = self._generator_conditions(e, index, position + 1, iterator)
        return functions + (pa.If(self._espan(conditions[position]), condition, body),)

    def _comprehension_loop(self, e: pp._Comp, enclosing_functions) -> pa.Call:
        self.generator_functions = None
        span = self._espan(e)
        sym = {
            "list": "_list_comp",
            "dict": "_dict_comp",
            "set": "_set_comp",
            "gen": "_gen_comp",
        }[e.kind]
        if e.kind == "dict":
            k, v = _dict_comp_parts(e.elt)
            elt = pa.TupleExpr(span, _DYN, (self.lift_expr(k), self.lift_expr(v)))
        else:
            elt = self.lift_expr(e.elt)
        # Flatten generators into a tuple of (target, iter, (ifs,)) calls.
        gens = []
        for gen in e.generators:
            target = gen[0]
            it = gen[1]
            if _is_async_iterable(it):
                self.uses_async = True
                if e.kind != "gen":
                    self.await_count += 1  # it is awaited in this scope
            ifs = gen[2]
            # The first iterable is evaluated in the enclosing scope.
            if not gens:
                self.generator_functions = enclosing_functions
            iterable = self.lift_expr(it)
            self.generator_functions = None
            if_list = []
            for i in ifs:
                if_list.append(self.lift_expr(i))
            gen_call = pa.Call(
                span,
                _DYN,
                pa.Name(span, _DYN, "_gen_clause"),
                (
                    self.lift_expr(target),
                    iterable,
                    pa.TupleExpr(span, _DYN, tuple(if_list)),
                ),
                (),
            )
            gens.append(gen_call)
        self.generator_functions = enclosing_functions
        return pa.Call(span, _DYN, pa.Name(span, _DYN, sym), (elt, *gens), ())

    def _e_Yield(self, e: pp._Yield) -> pa.Call:
        self.yields += 1
        # No yield node — sentinel call.
        span = self._espan(e)
        sym = "_yield_from" if e.is_from else "_yield"
        args = (self.lift_expr(e.value),) if e.value is not None else ()
        return pa.Call(span, _DYN, pa.Name(span, _DYN, sym), args, ())

    def _e_Await(self, e: pp._Await) -> pa.Call:
        span = self._espan(e)
        self.await_count += 1
        return pa.Call(
            span, _DYN, pa.Name(span, _DYN, "__await__"), (self.lift_expr(e.value),), ()
        )

    def _e_Starred(self, e: pp._Starred) -> pa.Call:
        span = self._espan(e)
        return pa.Call(
            span,
            _DYN,
            pa.Name(span, _DYN, "**" if e.is_kw else "*"),
            (self.lift_expr(e.value),),
            (),
        )

    def _e_Assign(self, e: pp._Assign) -> pa.Expr:
        # Walrus / inline assignment in expression position.
        span = self._espan(e)
        if isinstance(e.target, pp._Name):
            self.walrus_names.append(_node_ident(e.target))
        return pa.Call(
            span,
            _DYN,
            pa.Name(span, _DYN, "_walrus"),
            (self.lift_expr(e.target), self.lift_expr(e.value)),
            (),
        )


# Callables that read an iterable argument to its end and never let the program
# see it. all, any and next run a generator expression in place too; the loops
# made for them stop at the deciding item.
_CONSUMING_BUILTINS = frozenset((
    "all", "any", "bytearray", "bytes", "dict", "frozenset", "list", "max", "min", "next", "set",
    "sorted", "sum", "tuple",
))
_CONSUMING_METHODS = frozenset(("extend", "join", "update"))


def _dict_comp_parts(pair) -> tuple:
    """The key and the value of a dict comprehension's element."""
    kind = type(pair).__name__
    if kind == "_Tuple":
        return pair.elems[0], pair.elems[1]
    if kind == "_DictCompElt":
        return pair.key, pair.value
    return pair[0], pair[1]


def _is_async_iterable(node) -> bool:
    """Whether the parser marked a comprehension's iterable as ``async for``."""
    return type(node) is pp._Call and type(node.func) is pp._Name and node.func.ident == "__async_iter__"


# Map a lifted type-expression AST node to a pcc ``Type``. Best effort;
# unknown shapes fall back to ``DynType``.
_TYPE_NAME_MAP = {
    "int": pa.IntType("int", 64, True),
    "i8": pa.IntType("int", 8, True),
    "i16": pa.IntType("int", 16, True),
    "i32": pa.IntType("int", 32, True),
    # Raw machine integers are a distinct semantic projection.  Do not fold
    # them into Python ``int`` here: the type checker/codegen must be able to
    # distinguish explicit wrapping machine arithmetic from arbitrary-
    # precision Python integer arithmetic.
    "i64": pa.IntType("pcc.i64", 64, True),
    "u64": pa.IntType("pcc.u64", 64, False),
    "float": pa.FloatType("float", 64),
    "bool": pa.BoolType("bool"),
    "str": pa.StrType("str"),
    "bytes": pa.BytesType("bytes"),
    "bytearray": pa.ByteArrayType("bytearray"),
    "memoryview": pa.MemoryViewType("memoryview"),
    "None": pa.NoneType("None"),
    "object": _DYN,
    "Any": _DYN,
    # Preserve the mutable/immutable container projection at parse time.
    # Type inference still canonicalizes older DynType(name=...) snapshots.
    "set": pa.SetType("set", _DYN),
    "frozenset": pa.SetType("frozenset", _DYN),
}


# Annotations that name exactly one builtin type whose values are objects.
# ``float`` parameters take native values, ``bool`` ones any object;
# ``Optional[T]`` and ``T | None`` lift to the same type as ``T`` and are not
# contracts.
_CONTRACT_BUILTIN_NAMES = frozenset((
    "int", "str", "bytes", "bytearray", "list", "dict", "tuple", "set",
    "frozenset", "List", "Dict", "Tuple", "Set", "FrozenSet",
))
_CONTRACT_BUILTIN_GENERICS = frozenset((
    "list", "dict", "tuple", "set", "frozenset",
    "List", "Dict", "Tuple", "Set", "FrozenSet",
))


def _imports_pcc(body) -> bool:
    """Whether a module imports pcc's own names, so that it is written for it."""
    for statement in body:
        names = []
        if isinstance(statement, pp._ImportFrom) and not statement.level:
            names = [statement.module]
        elif isinstance(statement, pp._Import):
            names = [entry[0] for entry in statement.names]
        for name in names:
            if name == "pcc" or name.startswith("pcc."):
                return True
    return False


def _is_builtin_type(annotation) -> bool:
    """Whether an annotation names a builtin type that has operations of its
    own here. Machine numbers and the classes of a program are others."""
    if isinstance(annotation, (pa.IntType, pa.StrType, pa.BytesType)):
        return annotation.name in ("int", "str", "bytes")
    if isinstance(annotation, pa.FloatType):
        return annotation.name == "float"
    return isinstance(annotation, (
        pa.BoolType, pa.ByteArrayType, pa.ComplexType, pa.DictType, pa.ListType, pa.MemoryViewType, pa.SetType,
        pa.TupleType))


def _parameter_holds_an_object(annotation, default) -> bool:
    """Whether the number type of a parameter's annotation is only a hint.

    Callers pass None or 1 for ``flag: bool``, and the body may ask which.
    ``timeout: int = None`` means Optional[int], which has no machine number
    for None either.
    """
    if isinstance(annotation, pa.BoolType):
        return True
    return (isinstance(default, pa.NoneLit) and (
        isinstance(annotation, pa.FloatType) or isinstance(annotation, pa.IntType) and annotation.name == "int"))


def _annotation_is_builtin_contract(node) -> bool:
    if isinstance(node, pp._Name):
        return _node_ident(node) in _CONTRACT_BUILTIN_NAMES
    if isinstance(node, pp._Subscript) and isinstance(node.obj, pp._Name):
        return _node_ident(node.obj) in _CONTRACT_BUILTIN_GENERICS
    return False


def _lookup_type_name(name: str) -> pa.Type | None:
    for key, value in _TYPE_NAME_MAP.items():
        if key == name:
            return value
    return None


def _class_type(name: str) -> pa.ClassType:
    return pa.ClassType(name, "", (), ())


# The pcc machine-lane markers, whose arithmetic wraps. They keep that meaning
# only where they resolve to the pcc markers: an unbound bare name, a name
# imported with ``from pcc import``, or an attribute of the pcc package. Any
# other binding (``i64 = int``, ``class Local: i64 = int``) is an ordinary
# value, so the annotation keeps Python ``int`` semantics as it does in
# CPython. The narrower names in _TYPE_NAME_MAP stay boxed Python ints.
_MACHINE_LANE_NAMES = ("i64", "u64")
# The marker_binding value of a name bound to the pcc package.
_PCC_PACKAGE_BINDING = "pcc"
# The marker_binding value of a name that a ``type`` statement binds. An
# annotation that names it says nothing about the representation.
_TYPE_ALIAS_BINDING = "type alias"
# The marker_binding value of a name imported from a module that defines the
# typing forms. ``List`` bound to anything else is the program's own name.
_TYPING_BINDING = "typing"
_TYPING_PACKAGE = "typing package"
_TYPING_EXTENSIONS = "typing extensions package"
_COLLECTIONS_PACKAGE = "collections"
_COLLECTIONS_ABC = "collections.abc"
_BARE_ABC_HINTS = ("Callable", "Sequence")
_PARAMETER_FACTORY = "typing parameter factory"
_PARAMETER_NAMES = ("TypeVar", "TypeVarTuple", "ParamSpec")
_TYPE_CHECKING = "typing.TYPE_CHECKING"
_TYPE_ONLY = "type checking only"
_TYPING_MODULES = ("typing", "typing_extensions", "collections", "collections.abc", "types")
# The marker_binding values of the module abc and of its abstractmethod.
_ABC_BINDING = "abc"
_ABSTRACTMETHOD_BINDING = "abc.abstractmethod"
# ``from abc import *``: the compiler resolves abc's names one by one.
_ABC_PUBLIC_NAMES = (
    "ABC", "ABCMeta", "abstractclassmethod", "abstractmethod", "abstractproperty",
    "abstractstaticmethod", "get_cache_token", "update_abstractmethods",
)
_TYPING_FORM_NAMES = ("List", "Dict", "Set", "Tuple", "FrozenSet", "Optional", "Callable", "Any")
_TYPING_CONTAINERS = {
    "typing.List": "list", "typing.Dict": "dict", "typing.Tuple": "tuple",
    "typing.Set": "set", "typing.FrozenSet": "frozenset",
}


def _bind_marker_name(bindings: dict, name: str, value: str) -> None:
    # Bindings that disagree, such as ``from pcc import i64`` and a later
    # ``i64 = int``, leave an ordinary binding.
    if name in bindings and bindings[name] != value:
        bindings[name] = ""
    else:
        bindings[name] = value


def _bind_marker_target(target, bindings: dict) -> None:
    if isinstance(target, pp._Name):
        _bind_marker_name(bindings, _node_ident(target), "")
    elif isinstance(target, pp._Tuple) or isinstance(target, pp._List):
        for element in target.elems:
            _bind_marker_target(element, bindings)
    elif isinstance(target, pp._Starred):
        _bind_marker_target(target.value, bindings)


def _bind_marker_chain(target, bindings: dict) -> None:
    # ``a = b = rhs`` nests the later destinations as plain assignments.
    if isinstance(target, pp._Assign) and target.annotation is None:
        _bind_marker_chain(target.target, bindings)
        _bind_marker_chain(target.value, bindings)
    else:
        _bind_marker_target(target, bindings)


def _names_dataclass(decorators) -> bool:
    """Whether a lifted decorator list applies ``@dataclass``."""
    for decorator in decorators:
        if isinstance(decorator, pa.Call):
            decorator = decorator.func
        if isinstance(decorator, pa.Name) and decorator.ident == "dataclass":
            return True
        if (isinstance(decorator, pa.Attr) and decorator.name == "dataclass"
                and isinstance(decorator.obj, pa.Name) and decorator.obj.ident == "dataclasses"):
            return True
    return False


_CONTAINER_BINDING = "container display"
# A bare builtin hint says of a container what ``list[int]`` says.
_CONTAINER_CLASSES = ("list", "dict", "set", "tuple")
_EXTERN_BINDING = "pcc.extern"


def _has_native_result_marker(owner, ret_ty, lifter) -> bool:
    """Keep the explicit ABI of a pointer or a foreign export.

    Check the annotation and decorators in the enclosing scope. Importing
    an extern for another function does not change an ordinary Python def.
    """
    if isinstance(ret_ty, pa.ClassType):
        root = (ret_ty.module or ret_ty.name).split(".", 1)[0]
        if lifter.marker_binding(root) in (_EXTERN_BINDING, _PCC_PACKAGE_BINDING):
            return True
    for decorator in owner.decorators or ():
        if isinstance(decorator, pp._Call):
            callee = decorator.func
            while isinstance(callee, pp._Attr):
                callee = callee.obj
            if isinstance(callee, pp._Name):
                if lifter.marker_binding(_node_ident(callee)) in (_EXTERN_BINDING, _PCC_PACKAGE_BINDING):
                    return True
    return False


def _container_display(expr) -> bool:
    return isinstance(expr, (pp._List, pp._Tuple, pp._Set, pp._Dict))


def _ordinary_scalar_result(ty) -> bool:
    return (isinstance(ty, (pa.BoolType, pa.FloatType))
            or isinstance(ty, pa.IntType) and ty.name == "int" and ty.width == 64)


_TEST_BUILTINS = frozenset(("all", "any", "bool", "callable", "hasattr", "isinstance", "issubclass"))
_TEST_METHODS = frozenset(("endswith", "startswith"))


def _is_a_test(expr, bindings) -> bool:
    """Whether an expression gives True or False by its form. ``a and b`` gives
    one of its operands."""
    if isinstance(expr, pp._Bool):
        return True
    if isinstance(expr, pp._Compare):
        return True
    if isinstance(expr, pp._UnaryOp):
        return _node_op(expr.op) == "not"
    if isinstance(expr, pp._BoolOp):
        for value in expr.values:
            if not _is_a_test(value, bindings):
                return False
        return True
    if isinstance(expr, pp._Ternary):
        return _is_a_test(expr.then_expr, bindings) and _is_a_test(expr.else_expr, bindings)
    if isinstance(expr, pp._Call):
        callee = expr.func
        if isinstance(callee, pp._Name):
            return _node_ident(callee) in _TEST_BUILTINS and _node_ident(callee) not in bindings
        return isinstance(callee, pp._Attr) and callee.name in _TEST_METHODS
    return False


def _needs_boxed_result(ret_ty, results, bindings) -> bool:
    """An explicit Python object cannot use a void or numeric result ABI.

    Only a bare return or a literal None proves no result value. A class
    hint cannot establish a layout for a container display, including one
    returned through a local whose bindings all have that shape.
    """
    # A nominal hint with every value return explicitly unchecked gives
    # callers no layout proof. Leave other paths subject to their usual
    # checks, and keep explicit foreign results in enter_marker_scope.
    scalar = _ordinary_scalar_result(ret_ty)
    has_value = False
    all_ignored = True
    for result in results:
        expr = result.value
        if expr is None or isinstance(expr, pp._None):
            if scalar:
                return True
            continue
        has_value = True
        if not result.ignores_result:
            all_ignored = False
        if isinstance(ret_ty, pa.NoneType) or _container_display(expr):
            return True
        if isinstance(ret_ty, pa.BoolType) and not _is_a_test(expr, bindings):
            # Callers may ask which object it was, as ``is None`` does.
            return True
        if isinstance(expr, pp._Name) and bindings.get(_node_ident(expr)) == _CONTAINER_BINDING:
            return True
    # A directive alone cannot change an ordinary numeric call boundary.
    return has_value and all_ignored and not scalar


def scope_bindings(statements, bindings: dict, declared: list, results=None) -> None:
    """Add the names that ``statements`` bind in their own scope.

    Nested function and class bodies are separate scopes and are not read.
    ``global`` and ``nonlocal`` names go to ``declared``, each with whether
    it is global. Where the result layout matters, collect return
    statements in the same scope without walking a second time.
    """
    for s in statements:
        if isinstance(s, pp._Assign):
            if s.has_value:
                value = s.value
                if (isinstance(value, pp._Call) and isinstance(value.func, pp._Name)
                        and value.func.ident == ALIAS and isinstance(s.target, pp._Name)):
                    _bind_marker_name(bindings, _node_ident(s.target), _TYPE_ALIAS_BINDING)
                    continue
                if results is not None and isinstance(s.target, pp._Name) and _container_display(value):
                    _bind_marker_name(bindings, _node_ident(s.target), _CONTAINER_BINDING)
                else:
                    _bind_marker_target(s.target, bindings)
                if isinstance(value, pp._Assign) and value.annotation is None:
                    _bind_marker_chain(value.target, bindings)
        elif results is not None and isinstance(s, pp._Return):
            results.append(s)
        elif isinstance(s, pp._AugAssign):
            _bind_marker_target(s.target, bindings)
        elif isinstance(s, pp._FuncDef) or isinstance(s, pp._ClassDef):
            _bind_marker_name(bindings, s.name, "")
        elif isinstance(s, pp._TypeAlias):
            _bind_marker_name(bindings, s.name, "")
        elif isinstance(s, pp._Import):
            for module, alias in s.names:
                if alias:
                    value = _PCC_PACKAGE_BINDING if module == "pcc" else ""
                    if module == "pcc.extern":
                        value = _EXTERN_BINDING
                    if module == "typing":
                        value = _TYPING_PACKAGE
                    if module == "typing_extensions":
                        value = _TYPING_EXTENSIONS
                    if module in (_COLLECTIONS_PACKAGE, _COLLECTIONS_ABC):
                        value = module
                    if module == "abc":
                        value = _ABC_BINDING
                    _bind_marker_name(bindings, alias, value)
                else:
                    top = module.split(".")[0]
                    value = _PCC_PACKAGE_BINDING if top == "pcc" else ""
                    if top == "typing":
                        value = _TYPING_PACKAGE
                    if top == "typing_extensions":
                        value = _TYPING_EXTENSIONS
                    if top == _COLLECTIONS_PACKAGE:
                        value = top
                    if top == "abc":
                        value = _ABC_BINDING
                    _bind_marker_name(bindings, top, value)
        elif isinstance(s, pp._ImportFrom):
            for name, alias in s.names:
                if name == "*":
                    continue
                value = ""
                if not s.level and s.module == "pcc" and name in _MACHINE_LANE_NAMES:
                    value = name
                elif not s.level and (s.module == "pcc.extern" or (s.module == "pcc" and name == "extern")):
                    value = _EXTERN_BINDING
                elif not s.level and s.module == "typing" and name == "TYPE_CHECKING":
                    value = _TYPE_CHECKING
                elif (not s.level and s.module in ("typing", "typing_extensions")
                      and name in _PARAMETER_NAMES):
                    value = _PARAMETER_FACTORY
                elif (not s.level and s.module in ("typing", "typing_extensions")
                      and "typing." + name in _TYPING_CONTAINERS):
                    value = "typing." + name
                elif not s.level and s.module in ("typing", _COLLECTIONS_ABC) and name in _BARE_ABC_HINTS:
                    value = "typing." + name
                elif not s.level and s.module == _COLLECTIONS_PACKAGE and name == "abc":
                    value = _COLLECTIONS_ABC
                elif not s.level and s.module in _TYPING_MODULES:
                    value = _TYPING_BINDING
                elif not s.level and s.module == "abc" and name == "abstractmethod":
                    value = _ABSTRACTMETHOD_BINDING
                _bind_marker_name(bindings, alias if alias else name, value)
        elif isinstance(s, pp._For):
            _bind_marker_target(s.target, bindings)
            scope_bindings(s.body, bindings, declared, results)
            scope_bindings(s.else_body, bindings, declared, results)
        elif isinstance(s, pp._While) or isinstance(s, pp._If):
            scope_bindings(s.body, bindings, declared, results)
            scope_bindings(s.else_body, bindings, declared, results)
        elif isinstance(s, pp._Try):
            scope_bindings(s.body, bindings, declared, results)
            for _exc_type, name, body in s.handlers:
                if name:
                    _bind_marker_name(bindings, name, "")
                scope_bindings(body, bindings, declared, results)
            scope_bindings(s.else_body, bindings, declared, results)
            scope_bindings(s.finally_body, bindings, declared, results)
        elif isinstance(s, pp._With):
            for _context, target in s.items:
                if target is not None:
                    _bind_marker_target(target, bindings)
            scope_bindings(s.body, bindings, declared, results)
        elif isinstance(s, pp._Global) or isinstance(s, pp._Nonlocal):
            for name in s.names:
                declared.append((name, isinstance(s, pp._Global)))


def _typing_guard_owner(test, bindings, imported) -> str:
    name = ""
    if isinstance(test, pp._Name) and bindings.get(_node_ident(test)) == _TYPE_CHECKING:
        name = _node_ident(test)
    elif (isinstance(test, pp._Attr) and _node_attr_name(test) == "TYPE_CHECKING"
          and isinstance(test.obj, pp._Name)
          and bindings.get(_node_ident(test.obj)) == _TYPING_PACKAGE):
        name = _node_ident(test.obj)
    return name if name in imported else ""


def _runtime_class_suite(cls, bindings, imported, runtime_classes) -> None:
    """Select a proven guard before class statements turn into functions.

    The helper function has no binding for a compile-time typing import.
    Keeping the live suite here also gives its methods and fields the same
    declarations in both the full and signature-only lifts.
    """
    candidates = []
    for stmt in cls.body:
        if isinstance(stmt, pp._If):
            name = _typing_guard_owner(stmt.cond, bindings, imported)
            if name:
                candidates.append((name, stmt))
        elif isinstance(stmt, (pp._Assign, pp._AugAssign)):
            target = stmt.target
            if (isinstance(target, pp._Attr) and isinstance(target.obj, pp._Name)
                    and _node_attr_name(target) == "TYPE_CHECKING"):
                imported.pop(_node_ident(target.obj), None)
    if not candidates:
        return
    # A metaclass can supply its own bindings through __prepare__.
    for base in cls.bases:
        if isinstance(base, (tuple, pp._Assign, pp._Starred)):
            return
    local = {}
    declared = []
    scope_bindings(cls.body, local, declared)
    if declared:
        return
    selected = set()
    for name, stmt in candidates:
        if name not in local and name not in cls.expression_bindings:
            selected.add(id(stmt))
    if not selected:
        return
    body = []
    for stmt in cls.body:
        if id(stmt) in selected:
            body.extend(stmt.else_body)
        else:
            body.append(stmt)
    if body and body[0] is not cls.body[0] and isinstance(body[0], pp._Expr) and isinstance(body[0].expr, pp._Str):
        # A string following a guard or in its else is not a docstring.
        body.insert(0, pp._Pass(cls.line))
    # Never mutate the parser's tree. Later readers can share it.
    runtime_classes[id(cls)] = pp._ClassDef(
        cls.name, cls.bases, body, cls.decorators, cls.line, cls.type_params,
        cls.start_line, cls.col, cls.end_line, cls.end_col, cls.expression_bindings,
    )


def _mark_static_typing_declarations(module, bindings: dict, runtime_classes) -> list:
    """Keep static typing names out of both local and exported layouts.

    Require a direct import before the guard or factory call. Another live
    declaration wins, including one in the else suite. The actual TypeVar
    object and annotation expressions still supply runtime metadata.
    """
    guards = []
    markers = bindings.values()
    if (_TYPING_PACKAGE not in markers and _TYPE_CHECKING not in markers
            and _PARAMETER_FACTORY not in markers and _TYPING_EXTENSIONS not in markers):
        return guards
    imported = {}
    guarded = {}
    factories = {}
    parameters = set()
    live = []
    for stmt in module.body:
        if isinstance(stmt, pp._Import):
            for path, alias in stmt.names:
                if path == "typing":
                    imported[alias or path] = True
                if path in ("typing", "typing_extensions"):
                    owner = alias or path
                    if bindings.get(owner) in (_TYPING_PACKAGE, _TYPING_EXTENSIONS):
                        factories[owner] = "module"
        elif isinstance(stmt, pp._ImportFrom):
            for name, alias in stmt.names:
                if name == "*":
                    imported.clear()
                    factories.clear()
                    parameters.clear()
                elif (not stmt.level and stmt.module in ("typing", "typing_extensions")
                      and name in _PARAMETER_NAMES and bindings.get(alias or name) == _PARAMETER_FACTORY):
                    factories[alias or name] = "callable"
                elif not stmt.level and stmt.module == "typing" and name == "TYPE_CHECKING":
                    imported[alias or name] = True
        elif isinstance(stmt, (pp._Assign, pp._AugAssign)):
            target = stmt.target
            if isinstance(target, pp._Attr) and isinstance(target.obj, pp._Name):
                if _node_attr_name(target) == "TYPE_CHECKING":
                    imported.pop(_node_ident(target.obj), None)
                if _node_attr_name(target) in _PARAMETER_NAMES:
                    factories.pop(_node_ident(target.obj), None)
            if (factories and isinstance(stmt, pp._Assign) and stmt.has_value
                    and isinstance(target, pp._Name) and isinstance(stmt.value, pp._Call)):
                func = stmt.value.func
                if ((isinstance(func, pp._Name) and factories.get(_node_ident(func)) == "callable")
                        or (isinstance(func, pp._Attr) and isinstance(func.obj, pp._Name)
                            and _node_attr_name(func) in _PARAMETER_NAMES
                            and factories.get(_node_ident(func.obj)) == "module")):
                    parameters.add(_node_ident(target))
                    continue
        elif isinstance(stmt, pp._Del):
            for target in stmt.targets:
                if isinstance(target, pp._Name):
                    imported.pop(_node_ident(target), None)
                elif (isinstance(target, pp._Attr) and isinstance(target.obj, pp._Name)
                      and _node_attr_name(target) == "TYPE_CHECKING"):
                    imported.pop(_node_ident(target.obj), None)
        elif isinstance(stmt, pp._ClassDef) and imported:
            _runtime_class_suite(stmt, bindings, imported, runtime_classes)
        elif isinstance(stmt, pp._If):
            if _typing_guard_owner(stmt.cond, bindings, imported):
                guards.append(stmt)
                scope_bindings(stmt.body, guarded, [])
                live.extend(stmt.else_body)
                continue
        live.append(stmt)
    if guarded or parameters:
        runtime = {}
        scope_bindings(live, runtime, [])
        for name in parameters:
            if name not in runtime and name not in module.expression_bindings:
                bindings[name] = _TYPE_ALIAS_BINDING
        for name in guarded:
            if name not in runtime and name not in module.expression_bindings:
                bindings[name] = _TYPE_ONLY
    return guards


def _marker_binding_of(name: str, lifter):
    if lifter is None:
        return None
    return lifter.marker_binding(name)


def _marker_name_type(name: str, lifter):
    """The machine-lane type a bare annotation name denotes, or None."""
    binding = _marker_binding_of(name, lifter)
    if binding is None:
        if name in _MACHINE_LANE_NAMES:
            return _lookup_type_name(name)
        return None
    if binding in _MACHINE_LANE_NAMES:
        return _lookup_type_name(binding)
    return None


def _names_pcc_package(name: str, lifter) -> bool:
    binding = _marker_binding_of(name, lifter)
    if binding is None:
        return name == "pcc"
    return binding == _PCC_PACKAGE_BINDING


def _is_annotation_scope_name(name: str, lifter) -> bool:
    """A type parameter, alias or static-only name carries no layout."""
    return is_type_parameter(name) or _marker_binding_of(name, lifter) in (_TYPE_ALIAS_BINDING, _TYPE_ONLY)


def _annotation_head_name(node) -> str:
    """``List`` of ``List`` and ``List[int]``; "" for another shape."""
    if isinstance(node, pp._Subscript):
        node = node.obj
    return _node_ident(node) if isinstance(node, pp._Name) else ""


def _is_own_form_name(name: str, lifter) -> bool:
    """``List`` or another typing name that the program binds itself."""
    if name not in _TYPING_FORM_NAMES:
        return False
    binding = _marker_binding_of(name, lifter)
    return binding is not None and binding not in (_TYPING_BINDING, "typing." + name)


def _bare_typing_alias(name: str, lifter):
    """Resolve an unparameterized container or abstract type by its import.

    A module or local class called Dict must keep its own identity. Use the
    lexical binding before the typing providers are split across modules.
    """
    owner, dot, member = name.partition(".")
    binding = _marker_binding_of(owner, lifter)
    if dot:
        if binding == _COLLECTIONS_PACKAGE and member.startswith("abc."):
            binding = _COLLECTIONS_ABC
            member = member[4:]
        if (binding in (_TYPING_PACKAGE, _TYPING_EXTENSIONS)
                or binding == _COLLECTIONS_ABC and member in _BARE_ABC_HINTS):
            binding = "typing." + member
        else:
            return None
    if binding == "typing.Callable":
        # The same open signature as Callable[..., Any].
        return pa.FuncType("callable", (), _DYN)
    if binding == "typing.Sequence":
        # As for Sequence[T], the hint cannot choose a tuple, list or
        # user-defined receiver. Let the value select its representation.
        return _DYN
    builtin = _TYPING_CONTAINERS.get(binding)
    if builtin is None:
        return None
    return _lookup_type_name(builtin) or _class_type(builtin)


def _lift_type(node) -> pa.Type:
    """Lift an annotation without scope information (see _lift_type_in)."""
    return _lift_type_in(node, None)


def _lift_type_in(node, lifter) -> pa.Type:
    """Lift an annotation; ``lifter`` supplies the bindings in scope."""
    if node is None:
        return _DYN
    if isinstance(node, pp._Name):
        node_name = _node_ident(node)
        if _is_annotation_scope_name(node_name, lifter):
            return _DYN
        marker = _marker_name_type(node_name, lifter)
        if marker is not None:
            return marker
        alias = _bare_typing_alias(node_name, lifter)
        if alias is not None:
            return alias
        if node_name in _MACHINE_LANE_NAMES:
            return _class_type(node_name)
        if _is_own_form_name(node_name, lifter):
            return _class_type(node_name)
        ty = _lookup_type_name(node_name)
        if ty is not None:
            return ty
        return _class_type(node_name)
    if isinstance(node, pp._None):
        return pa.NoneType("None")
    if isinstance(node, pp._Attr):
        # Builtin projections keep their established tail-name behavior,
        # except machine lanes, which need the pcc package as the owner.
        # Unknown nominal types preserve the qualifier for import resolution;
        # dropping it conflates an imported marker with an unrelated class.
        attr_name = _node_attr_name(node)
        if attr_name in _MACHINE_LANE_NAMES:
            if isinstance(node.obj, pp._Name) and _names_pcc_package(_node_ident(node.obj), lifter):
                return _lookup_type_name(attr_name)
        else:
            ty = _lookup_type_name(attr_name)
            if ty is not None:
                return ty
        parts = [attr_name]
        owner = node.obj
        while isinstance(owner, pp._Attr):
            parts.insert(0, _node_attr_name(owner))
            owner = owner.obj
        if isinstance(owner, pp._Name):
            if _is_annotation_scope_name(_node_ident(owner), lifter):
                return _DYN
            parts.insert(0, _node_ident(owner))
            alias = _bare_typing_alias(".".join(parts), lifter)
            if alias is not None:
                return alias
            return pa.ClassType(parts[-1], ".".join(parts[:-1]), (), ())
        return _DYN
    if isinstance(node, pp._Subscript):
        base = node.obj
        base_name = ""
        if isinstance(base, pp._Name):
            base_name = _node_ident(base)
            if _is_annotation_scope_name(base_name, lifter) or _is_own_form_name(base_name, lifter):
                return _DYN
        elif isinstance(base, pp._Attr):
            base_name = _node_attr_name(base)
            # A qualified typing alias is an advisory hint, not a checked
            # builtin parameter. Do not publish a list or dict layout for
            # an arbitrary result to a caller in another compilation unit.
            if (base_name in ("List", "Dict", "Set", "FrozenSet", "Tuple")
                    and isinstance(base.obj, pp._Name)
                    and _marker_binding_of(_node_ident(base.obj), lifter) == _TYPING_PACKAGE):
                return _DYN
        if base_name:
            if base_name in ("list", "List"):
                return pa.ListType("list", _lift_type_in(node.idx, lifter))
            if base_name == "array":
                inner = node.idx
                if not isinstance(inner, pp._Tuple) or len(inner.elems) != 2:
                    return pa.ValueArrayType("pcc.array", _DYN, -1)
                element_node = inner.elems[0]
                length_node = inner.elems[1]
                if not isinstance(length_node, pp._Num) or not length_node.is_int:
                    return pa.ValueArrayType("pcc.array", _lift_type_in(element_node, lifter), -2)
                return pa.ValueArrayType(
                    "pcc.array",
                    _lift_type_in(element_node, lifter),
                    int(length_node.text, 0),
                )
            if base_name == "i64_buffer":
                length_node = node.idx
                if not isinstance(length_node, pp._Num) or not length_node.is_int:
                    return _DYN
                length = int(length_node.text, 0)
                if length < 1 or length > 1_048_576:
                    return _DYN
                return pa.BytesType("pcc.i64_buffer[" + str(length) + "]")
            if base_name in ("tuple", "Tuple"):
                inner = node.idx
                # ``tuple[T, ...]`` — homogeneous variadic tuple.
                # Phase-1 models this as a ``TupleType`` with an
                # empty ``elems`` and a separate marker so type
                # comparisons treat it as compatible with any
                # TupleType whose elements all subtype ``T``. To
                # stay within the existing dataclass, encode the
                # element type as a length-1 ``elems`` tuple and
                # tag the result via a side channel; the checker
                # consults it via ``_is_variadic_tuple``.
                if (
                    isinstance(inner, pp._Tuple)
                    and len(inner.elems) == 2
                    and isinstance(inner.elems[1], pp._Name)
                    and _node_ident(inner.elems[1]) in ("...", "Ellipsis")
                ):
                    return pa.TupleType("tuple_variadic", (_lift_type_in(inner.elems[0], lifter),))
                if isinstance(inner, pp._Tuple):
                    elem_types = []
                    for x in inner.elems:
                        elem_types.append(_lift_type_in(x, lifter))
                    return pa.TupleType("tuple", tuple(elem_types))
                return pa.TupleType("tuple", (_lift_type_in(inner, lifter),))
            if base_name in ("dict", "Dict"):
                inner = node.idx
                if isinstance(inner, pp._Tuple) and len(inner.elems) == 2:
                    return pa.DictType(
                        "dict", _lift_type_in(inner.elems[0], lifter), _lift_type_in(inner.elems[1], lifter)
                    )
            if base_name in ("set", "Set", "frozenset", "FrozenSet"):
                name = (
                    "frozenset"
                    if base_name in ("frozenset", "FrozenSet")
                    else "set"
                )
                return pa.SetType(name, _lift_type_in(node.idx, lifter))
            if base_name == "Optional":
                # PEP 484 ``Optional[T]`` ≡ ``T | None``. We unwrap
                # ``Optional[<non-primitive>]`` (class shells, ir.X,
                # str, list, dict, tuple) so that
                # ``builder: Optional[ir.IRBuilder]`` resolves to the
                # full IRBuilder schema and ``self.builder.X(...)``
                # dispatches natively. Primitive numeric types
                # (``int``/``float``/``bool``) stay as DynType because
                # pcc Phase 1 unboxes them and has no nullable
                # representation — assigning ``None`` to an unboxed
                # ``i64`` field would corrupt the IR (verified
                # 2026-05-09 against ``self.align: Optional[int]``
                # patterns in ``pcc/ir/ir.py``).
                inner = _lift_type_in(node.idx, lifter)
                if isinstance(inner, (pa.IntType, pa.FloatType, pa.BoolType)):
                    return _DYN
                return inner
            if base_name == "Callable":
                inner = node.idx
                if isinstance(inner, pp._Tuple) and len(inner.elems) == 2:
                    params_node = inner.elems[0]
                    ret_node = inner.elems[1]
                    if isinstance(params_node, pp._List):
                        param_types = []
                        for p in params_node.elems:
                            param_types.append(_lift_type_in(p, lifter))
                        params = tuple(param_types)
                    else:
                        params = ()
                    return pa.FuncType("callable", params, _lift_type_in(ret_node, lifter))
        return _DYN
    if isinstance(node, pp._BinOp) and _node_op(node.op) == "|":
        # PCC has no general Union type yet, but ``T | None`` is exactly the
        # PEP 604 spelling of ``Optional[T]`` handled above.  Preserve the
        # object projection for nullable classes and object containers so a
        # guarded receiver retains its native schema.  Primitive numeric
        # optionals remain Dyn because their normal representation is unboxed
        # and therefore cannot carry None.
        left = _lift_type_in(node.lhs, lifter)
        right = _lift_type_in(node.rhs, lifter)
        if isinstance(left, pa.NoneType):
            inner = right
        elif isinstance(right, pa.NoneType):
            inner = left
        else:
            return _DYN
        if isinstance(inner, (pa.IntType, pa.FloatType, pa.BoolType)):
            return _DYN
        return inner
    if isinstance(node, pp._Str):
        # PEP 484 forward-reference string annotation, e.g.
        # ``self: "L1CodeGen"``. pcc does not run host CPython's
        # ``typing.get_type_hints`` resolver, so we turn the string
        # into a ``ClassType`` shell here and let
        # ``resolve_type_refs`` rebind it against the local + cross-
        # module ``class_types`` table during type inference.
        try:
            parts = node.parts
        except AttributeError:
            return _DYN
        cooked: list[str] = []
        for raw_text, is_raw in parts:
            cooked.append(raw_text if is_raw else _decode_escapes(raw_text))
        name = "".join(cooked).strip()
        if not name or _is_annotation_scope_name(name.split(".", 1)[0], lifter):
            return _DYN
        alias = _bare_typing_alias(name, lifter)
        if alias is not None:
            return alias
        ty = _lookup_type_name(name)
        if ty is not None:
            return ty
        for part in name.split("."):
            if not part.isidentifier():
                # "Node | None" or "ClassVar[int]" is no class's name.
                return _DYN
        return _class_type(name)
    return _DYN


def parse_source(src: str, filename: str, module_name: str) -> pp._Module:
    """The parse nodes of ``src``. The error of source that is no Python says
    where it is; any other failure is named with its module."""
    try:
        return pp.parse(
            src, filename=filename, keeps_annotations=keeps_program_annotations(module_name, filename))
    except (pp.ParseError, pp.LexError) as error:
        raise LiftError(str(error)) from None
    except Exception as error:
        raise LiftError(f"parse failed for {module_name} in {filename}: {type(error).__name__}: {error}") from error


def parse_and_lift(src: str, filename: str, module_name: str) -> pa.Module:
    """Parse ``src`` with the native parser, lift to py_ast.Module."""
    mod = parse_source(src, filename, module_name)
    try:
        lifted = lift_module(mod, filename, module_name)
    except LiftError:
        raise
    except Exception as ex:
        raise LiftError(
            "lift failed for "
            + module_name
            + " in "
            + filename
            + ": "
            + type(ex).__name__
            + ": "
            + str(ex)
        )
    # A freestanding module cannot hold a runtime global, so its lifecycle tags
    # and header offsets are spelled as bare literals at each use.  Resolving a
    # module-scope integer constant is a compile-time binding, so it belongs
    # here rather than at one of the several parse call sites: every path into
    # the frontend comes through this function.  Non-freestanding modules are
    # returned untouched.
    return finish_lifted_module(lifted)


# Library modules tell code generation about their functions with these names
# (codegen.core_helpers). A program does not find them in the module.
_MODULE_MARKERS = ("__pcc_builtin_functions__", "__pcc_recursion_counts__")


def _without_marker_values(module: pa.Module) -> pa.Module:
    """The marker statements as declarations, which bind nothing at run time."""
    body = list(module.body)
    found = False
    for index, statement in enumerate(body):
        if (isinstance(statement, pa.Assign) and statement.has_value and len(statement.targets) == 1
                and isinstance(statement.targets[0], pa.Name)
                and statement.targets[0].ident in _MODULE_MARKERS):
            found = True
            body[index] = pa.Assign(statement.span, statement.targets, statement.value, None, False)
    return pa.Module(module.name, tuple(body), module.docstring) if found else module


def finish_lifted_module(lifted: pa.Module, star_names=(), replaced_names=()) -> pa.Module:
    """The module-level rewrites every lifted module receives.

    ``with vt.scope()`` waits through a method call that can park, and so does
    ``asyncio.run(..., loop_factory=vt.event_loop)``, a
    TypedDict class statement makes its class, a name of typing used as a
    value reads the run-time object, an enum class statement
    reports its members, a class whose bases the program assigns gets them as
    values, a definition whose name an import also binds gets a name of its
    own, freestanding integer constants fold to their values, and a
    builtin named as a value (``f = len``) gets its Python wrapper before
    inference (freestanding and runtime-port modules have none). Every path
    that lifts a module for compilation must finish it here. ``star_names``
    are the names that its star imports can bind, ``replaced_names`` those of
    its definitions that other modules assign, with the marks of
    assigned_bases.py.
    """
    lifted = _without_marker_values(lifted)
    lifted = lower_vthread_scopes(lifted)
    lifted = lower_vthread_loops(lifted)
    lifted = lower_typeddict_classes(lifted)
    lifted = lower_typing_values(lifted)
    lifted = lower_namedtuple_classes(lifted)
    lifted = lower_intenum_classes(lifted)
    lifted = report_enum_members(lifted)
    lifted = lower_assigned_bases(lifted, replaced_names)
    lifted = lower_rebound_definitions(lifted, star_names, replaced_names)
    if not _stream_timing_enabled():
        return inject_builtin_function_values(fold_module_int_constants(lifted))
    started = profile_begin(None)
    folded = fold_module_int_constants(lifted)
    profile_end(None, "lift_finish_constant_fold", started, None)
    return inject_builtin_function_values(folded)


# Stable reader identity for the synchronous dependency-discovery pair only.
_FIELD_DISCOVERY_PARSE_AND_LIFT = parse_and_lift


def _field_discovery_parser_is_original():
    return parse_and_lift is _FIELD_DISCOVERY_PARSE_AND_LIFT
