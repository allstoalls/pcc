"""Closed-world native-export types, defaults, and wire format.

The compilation driver consumes this module through compatibility aliases.  It
contains no compile orchestration or backend selection, only deterministic
export metadata and its bootstrap-safe serialization contract.
"""
from __future__ import annotations

import json
import os

from pcc.frontends.python import pipeline_ast_wire as _pipeline_ast_wire
from pcc.frontends.python import pipeline_ir_text as _pipeline_ir_text
from pcc.frontends.python.codegen.class_override_index import (
    LIBRARY_CLASS, annotate_descendant_class_facts, open_library_classes,
)
from pcc.frontends.python.codegen.default_cells import default_cell_symbol, has_machine_form
from pcc.frontends.python.export_meta import encode_type
from pcc.frontends.python.raw_pointer_types import resolve_raw_pointer_annotation
from pcc.frontends.python.pipeline_modes import PyPipelineError
from pcc.frontends.python.symbol_names import identifier_symbol, module_symbol_suffix
from pcc.frontends.python.type_parameter_names import TYPING_MODULES


_py_ast_field_value = _pipeline_ast_wire._py_ast_field_value
_find_substring = _pipeline_ir_text.find_substring
_NATIVE_EXPORT_WIRE_SCHEMA = "pcc.frontends.python.native_exports.v1"
_NATIVE_EXPORT_INDEXED_SCHEMA = "pcc.frontends.python.native_exports.indexed.v3"


def _is_indexed_native_export(text: str) -> bool:
    return text.startswith(_NATIVE_EXPORT_INDEXED_SCHEMA + "\n")


def _export_explicit_machine_int_abi_type_descriptor(ty):
    """Explicit callable ABI metadata preserves source machine integer lanes."""
    from pcc.frontends.python.py_ast import IntType as _IntType
    if _closed_world_is_node(ty, _IntType):
        name = _py_ast_field_value(ty, "name", "")
        if name != "int":
            width = _py_ast_field_value(ty, "width", 0)
            signed = _py_ast_field_value(ty, "signed", None)
            if (name not in ("pcc.i64", "pcc.u64") or type(width) is not int
                    or width != 64 or signed is not (name == "pcc.i64")):
                raise ValueError("invalid explicit callable machine integer ABI")
            return ("raw_int", name, width, signed)
    return encode_type(ty)


def _export_param_types(args, raw_pointer_names=(), exact_machine_int=False):
    """Return normalized runtime param types for cross-module exports.

    Multi-file extern declarations only need the lowered runtime
    signature shape. Treat missing annotations as DynType and skip the
    bare ``*`` separator, matching codegen's own parameter handling.
    """
    param_tys = []
    for a in args:
        name = _py_ast_field_value(a, "name", "")
        if not isinstance(name, str) or name == "":
            continue
        ann = resolve_raw_pointer_annotation(_export_annotation_or_none(a), raw_pointer_names)
        param_tys.append(
            ("dyn",) if ann is None else
            _export_explicit_machine_int_abi_type_descriptor(ann) if exact_machine_int else encode_type(ann)
        )
    return param_tys


def _export_return_type(ret_ty, raw_pointer_names=(), exact_machine_int=False):
    ret_ty = resolve_raw_pointer_annotation(ret_ty, raw_pointer_names)
    if ret_ty is None:
        return ("dyn",)
    return _export_explicit_machine_int_abi_type_descriptor(ret_ty) if exact_machine_int else encode_type(ret_ty)


def _export_returns_none(ret_ty) -> bool:
    """True when the definition lowers this return to ``ret void``.

    Only explicit ``-> None`` uses the void ABI. The result is carried as a
    plain bool in the export schema because type descriptors can round-trip
    through encode_type/isinstance as ("dyn",) under the self-hosted compiler.
    A missing annotation uses the dynamic object ABI in both the definition
    and every cross-module declaration.
    """
    if ret_ty is None:
        # Unannotated: the DEFINITION lowers the post-inference type, while
        # exports see the raw AST — declaring these void made every
        # unannotated cross-module method call return py_None (56-worker
        # FuncDef-resolution collapse, bisected 2026-08-01). Export dyn and
        # let only explicit -> None annotations go void.
        return False
    from pcc.frontends.python.py_ast import NoneType as _NoneType

    return _closed_world_is_node(ret_ty, _NoneType)


def _export_void_managed_parameter_abi(fd, box_int_abi) -> bool:
    """Prove a void method's source-owned managed-pointer parameter ABI.

    The ordinary wire integer descriptor loses the explicit machine type
    name. Read the actual raw formal annotation before encoding, never infer
    this fact from a decoded descriptor. Unresolved class/type aliases and
    explicit machine/raw/value/scalar lanes do not supply a proof.
    """
    from pcc.frontends.python.py_ast import (
        ByteArrayType as _ByteArrayType, BytesType as _BytesType,
        DictType as _DictType, DynType as _DynType, IntType as _IntType,
        ListType as _ListType, MemoryViewType as _MemoryViewType,
        SetType as _SetType, StrType as _StrType, TupleType as _TupleType,
    )

    if not _export_returns_none(_export_return_ty_or_none(fd)):
        return False
    for arg in _py_ast_field_value(fd, "args", ()):
        if _py_ast_field_value(arg, "name", "") == "":
            continue
        annotation = _py_ast_field_value(arg, "annotation", None)
        if annotation is None:
            continue
        if _closed_world_is_node(annotation, _IntType):
            if (_py_ast_field_value(annotation, "name", "") != "int"
                    or not box_int_abi):
                return False
            continue
        if not _closed_world_is_node(annotation, (
            _DynType, _StrType, _BytesType, _ByteArrayType, _MemoryViewType,
            _ListType, _SetType, _DictType, _TupleType,
        )):
            return False
    return True


def _export_typed_int_unboxed_abi_mode() -> str:
    mode = os.environ.get("PCC_PYTHON_TYPED_INT_ABI", "auto").strip().lower()
    if mode == "0":
        return "off"
    if mode == "off":
        return "off"
    if mode == "false":
        return "off"
    if mode == "boxed":
        return "off"
    if mode == "unsafe-i64":
        return "unsafe-i64"
    if mode == "unsafe_i64":
        return "unsafe-i64"
    if mode == "raw-i64":
        return "unsafe-i64"
    if mode == "raw_i64":
        return "unsafe-i64"
    if mode == "i64":
        return "unsafe-i64"
    return "auto"


def _export_int_literal_fits_i64(expr) -> bool:
    value = int(_py_ast_field_value(expr, "value", 0))
    return -(1 << 63) <= value <= (1 << 63) - 1


def _export_literal_value_or_none(expr):
    return _py_ast_field_value(expr, "value", None)


def _closed_world_node_kind(node) -> str:
    try:
        return type(node).__name__
    except AttributeError:
        return ""


def _closed_world_expected_kind(expected_type) -> str:
    try:
        name = expected_type.__name__
        if isinstance(name, str) and name:
            return name
    except Exception:
        pass
    try:
        text = str(expected_type)
    except Exception:
        return ""
    dot = text.rfind(".")
    end = text.rfind("'")
    if dot >= 0 and end > dot:
        return text[dot + 1 : end]
    return text


def _value_binding_target_names(target, out: set) -> None:
    from pcc.frontends.python.py_ast import (
        Call as _Call,
        ListExpr as _ListExpr,
        Name as _Name,
        TupleExpr as _TupleExpr,
    )
    if _closed_world_is_node(target, _Name):
        out.add(_py_ast_field_value(target, "ident", ""))
    elif _closed_world_is_node(target, (_TupleExpr, _ListExpr)):
        for element in _py_ast_field_value(target, "elems", ()):
            _value_binding_target_names(element, out)
    elif _closed_world_is_node(target, _Call):
        func = _py_ast_field_value(target, "func", None)
        args = _py_ast_field_value(target, "args", ())
        if (_closed_world_is_node(func, _Name) and args
                and _py_ast_field_value(func, "ident", "") in ("*", "__starred__")):
            _value_binding_target_names(args[0], out)


def _collect_value_binding_names(body, out: set) -> None:
    from pcc.frontends.python.py_ast import (
        Assign as _Assign,
        AugAssign as _AugAssign,
        For as _For,
        If as _If,
        Try as _Try,
        While as _While,
        With as _With,
    )
    for stmt in body:
        if _closed_world_is_node(stmt, _Assign):
            if _py_ast_field_value(stmt, "has_value", True):
                for target in _py_ast_field_value(stmt, "targets", ()):
                    _value_binding_target_names(target, out)
        elif _closed_world_is_node(stmt, _AugAssign):
            _value_binding_target_names(_py_ast_field_value(stmt, "target", None), out)
        elif _closed_world_is_node(stmt, _For):
            _value_binding_target_names(_py_ast_field_value(stmt, "target", None), out)
            _collect_value_binding_names(_py_ast_field_value(stmt, "body", ()), out)
            _collect_value_binding_names(_py_ast_field_value(stmt, "else_body", ()), out)
        elif _closed_world_is_node(stmt, (_If, _While)):
            _collect_value_binding_names(_py_ast_field_value(stmt, "body", ()), out)
            _collect_value_binding_names(_py_ast_field_value(stmt, "else_body", ()), out)
        elif _closed_world_is_node(stmt, _With):
            for item in _py_ast_field_value(stmt, "items", ()):
                if item[1] is not None:
                    _value_binding_target_names(item[1], out)
            _collect_value_binding_names(_py_ast_field_value(stmt, "body", ()), out)
        elif _closed_world_is_node(stmt, _Try):
            _collect_value_binding_names(_py_ast_field_value(stmt, "body", ()), out)
            for handler in _py_ast_field_value(stmt, "handlers", ()):
                handler_name = _py_ast_field_value(handler, "name", None)
                if handler_name:
                    out.add(handler_name)
                _collect_value_binding_names(_py_ast_field_value(handler, "body", ()), out)
            _collect_value_binding_names(_py_ast_field_value(stmt, "else_body", ()), out)
            _collect_value_binding_names(_py_ast_field_value(stmt, "finally_body", ()), out)


def scope_binding_counts(body, params=(), module_scope=True) -> dict:
    """How many statements of a scope bind each name.

    A compile-time alias of one binding's value is sound only for a name
    that nothing else binds: another branch, an import or an exception
    handler's fallback can leave a different value for a later read.
    Counted: the scope's parameters, imports, class and function statements,
    assignments with a value, augmented assignments, ``for``, ``with`` and
    ``except`` targets and ``del``, in nested blocks but not in nested
    function or class bodies; each ``global`` (at module scope) or
    ``nonlocal`` (in a function) statement of a nested function counts once
    for its names.
    """
    counts: dict = {}
    for param in params:
        counts[param] = counts.get(param, 0) + 1
    _count_scope_bindings(body, counts, module_scope)
    return counts


def _count_scope_bindings(body, counts: dict, module_scope: bool) -> None:
    from pcc.frontends.python.py_ast import (
        Assign as _Assign,
        AugAssign as _AugAssign,
        ClassDef as _ClassDef,
        Delete as _Delete,
        For as _For,
        FuncDef as _FuncDef,
        If as _If,
        Import as _Import,
        ImportFrom as _ImportFrom,
        Try as _Try,
        While as _While,
        With as _With,
    )
    for stmt in body:
        names: set = set()
        if _closed_world_is_node(stmt, _Assign):
            if _py_ast_field_value(stmt, "has_value", True):
                for target in _py_ast_field_value(stmt, "targets", ()):
                    _value_binding_target_names(target, names)
        elif _closed_world_is_node(stmt, _AugAssign):
            _value_binding_target_names(_py_ast_field_value(stmt, "target", None), names)
        elif _closed_world_is_node(stmt, _Delete):
            for target in _py_ast_field_value(stmt, "targets", ()):
                _value_binding_target_names(target, names)
        elif _closed_world_is_node(stmt, _For):
            _value_binding_target_names(_py_ast_field_value(stmt, "target", None), names)
            _count_scope_bindings(_py_ast_field_value(stmt, "body", ()), counts, module_scope)
            _count_scope_bindings(_py_ast_field_value(stmt, "else_body", ()), counts, module_scope)
        elif _closed_world_is_node(stmt, (_If, _While)):
            _count_scope_bindings(_py_ast_field_value(stmt, "body", ()), counts, module_scope)
            _count_scope_bindings(_py_ast_field_value(stmt, "else_body", ()), counts, module_scope)
        elif _closed_world_is_node(stmt, _With):
            for item in _py_ast_field_value(stmt, "items", ()):
                if item[1] is not None:
                    _value_binding_target_names(item[1], names)
            _count_scope_bindings(_py_ast_field_value(stmt, "body", ()), counts, module_scope)
        elif _closed_world_is_node(stmt, _Try):
            _count_scope_bindings(_py_ast_field_value(stmt, "body", ()), counts, module_scope)
            for handler in _py_ast_field_value(stmt, "handlers", ()):
                handler_name = _py_ast_field_value(handler, "name", None)
                if handler_name:
                    counts[handler_name] = counts.get(handler_name, 0) + 1
                _count_scope_bindings(_py_ast_field_value(handler, "body", ()), counts, module_scope)
            _count_scope_bindings(_py_ast_field_value(stmt, "else_body", ()), counts, module_scope)
            _count_scope_bindings(_py_ast_field_value(stmt, "finally_body", ()), counts, module_scope)
        elif _closed_world_is_node(stmt, _ImportFrom):
            for imported, alias in _py_ast_field_value(stmt, "names", ()):
                if imported != "*":
                    names.add(alias or imported)
        elif _closed_world_is_node(stmt, _Import):
            for imported, alias in _py_ast_field_value(stmt, "names", ()):
                names.add(alias or imported.split(".")[0])
        elif _closed_world_is_node(stmt, (_FuncDef, _ClassDef)):
            names.add(_py_ast_field_value(stmt, "name", ""))
            _count_nested_declarations(_py_ast_field_value(stmt, "body", ()), counts, module_scope)
        for name in names:
            counts[name] = counts.get(name, 0) + 1


def _count_nested_declarations(body, counts: dict, module_scope: bool) -> None:
    """Count the ``global`` (module scope) or ``nonlocal`` statements of
    nested functions and classes: each can rebind the enclosing name."""
    from pcc.frontends.python.py_ast import Global as _Global, Nonlocal as _Nonlocal

    declaration = _Global if module_scope else _Nonlocal
    for stmt in body:
        if _closed_world_is_node(stmt, declaration):
            for name in _py_ast_field_value(stmt, "names", ()):
                counts[name] = counts.get(name, 0) + 1
            continue
        for field in ("body", "else_body", "finally_body"):
            _count_nested_declarations(_py_ast_field_value(stmt, field, ()), counts, module_scope)
        for handler in _py_ast_field_value(stmt, "handlers", ()):
            _count_nested_declarations(_py_ast_field_value(handler, "body", ()), counts, module_scope)


def module_value_binding_names(body) -> set:
    """Module-scope names bound by statements that compute a value.

    Class and function statements and imports bind names whose values the
    compiler resolves; an assignment, loop, ``with`` or ``except`` target
    holds whatever its statement computed when it ran.
    """
    out = set()
    _collect_value_binding_names(body, out)
    return out


def module_function_names(body) -> set:
    """Module-scope names that a ``def`` statement binds.

    As a class base such a name holds a value too: a function that no class
    statement accepts, or what its decorator made of it.
    """
    from pcc.frontends.python.py_ast import ClassDef as _ClassDef, FuncDef as _FuncDef

    names: set = set()
    pending = [body]
    while pending:
        for stmt in pending.pop():
            if _closed_world_is_node(stmt, _FuncDef):
                names.add(_py_ast_field_value(stmt, "name", ""))
            elif not _closed_world_is_node(stmt, _ClassDef):
                for field in ("body", "else_body", "finally_body", "handlers"):
                    pending.append(_py_ast_field_value(stmt, field, ()))
    return names


def function_declared_module_names(body) -> set:
    """Names that functions and classes declare ``global`` and may rebind."""
    counts: dict = {}
    _count_nested_declarations(body, counts, True)
    return set(counts)


def deleted_module_names(body) -> set:
    """Names that a ``del`` statement of the module body unbinds."""
    from pcc.frontends.python.py_ast import (
        ClassDef as _ClassDef, Delete as _Delete, FuncDef as _FuncDef, Name as _Name,
    )

    names: set = set()
    pending = [body]
    while pending:
        for stmt in pending.pop():
            if _closed_world_is_node(stmt, _Delete):
                for target in _py_ast_field_value(stmt, "targets", ()):
                    if _closed_world_is_node(target, _Name):
                        names.add(_py_ast_field_value(target, "ident", ""))
            elif not _closed_world_is_node(stmt, (_FuncDef, _ClassDef)):
                for field in ("body", "else_body", "finally_body", "handlers"):
                    pending.append(_py_ast_field_value(stmt, field, ()))
    return names


def function_bound_module_names(body) -> set:
    """Module names that only a function binds, after a ``global`` statement."""
    counts: dict = {}
    _count_nested_declarations(body, counts, True)
    bindings = scope_binding_counts(body)
    return {name for name in counts if bindings.get(name, 0) == counts[name]}


def module_import_origins(body) -> dict:
    """Local name -> (module, attribute) for the imports a module body binds.

    ``attribute`` is "" for ``import module`` bindings. Imports guarded by
    ``if`` or ``try`` count; a later binding replaces an earlier one.
    """
    from pcc.frontends.python.py_ast import If as _If, Import as _Import, ImportFrom as _ImportFrom, Try as _Try

    origins = {}
    pending = list(body)
    while pending:
        stmt = pending.pop(0)
        if _closed_world_is_node(stmt, _ImportFrom):
            if stmt.level == 0 and stmt.module:
                for imported, alias in stmt.names:
                    origins[alias or imported] = (stmt.module, imported)
        elif _closed_world_is_node(stmt, _Import):
            for module_name, alias in stmt.names:
                if alias:
                    origins[alias] = (module_name, "")
                else:
                    first = module_name.split(".")[0]
                    origins[first] = (first, "")
        elif _closed_world_is_node(stmt, _If):
            pending.extend(stmt.body)
            pending.extend(stmt.else_body)
        elif _closed_world_is_node(stmt, _Try):
            pending.extend(stmt.body)
            for handler in stmt.handlers:
                pending.extend(handler.body)
            pending.extend(stmt.else_body)
            pending.extend(stmt.finally_body)
    return origins


def abc_class_role(expr, origins, rebound_names) -> str:
    """"ABC" or "ABCMeta" when ``expr`` is that value of module abc, through
    an import that no other statement of the module rebinds, else ""."""
    from pcc.frontends.python.py_ast import Attr as _Attr, Name as _Name

    ident = ""
    exported = ""
    if _closed_world_is_node(expr, _Name):
        ident = _py_ast_field_value(expr, "ident", "")
        origin = origins.get(ident)
        if origin is not None and origin[0] == "abc":
            exported = origin[1]
    elif _closed_world_is_node(expr, _Attr):
        owner = _py_ast_field_value(expr, "obj", None)
        if _closed_world_is_node(owner, _Name):
            ident = _py_ast_field_value(owner, "ident", "")
            origin = origins.get(ident)
            if origin is not None and origin[0] == "abc" and not origin[1]:
                exported = _py_ast_field_value(expr, "name", "")
    if exported not in ("ABC", "ABCMeta") or ident in rebound_names:
        return ""
    return exported


def class_declares_interface(stmt) -> bool:
    """Whether a class statement declares what other classes provide: it
    names a metaclass, derives from ABC or Protocol directly, or has an
    abstract method.

    isinstance() can accept a value of an unrelated class for such a class
    (abc.ABCMeta.register, ``__subclasshook__``, ``__instancecheck__``), so a
    test against it says nothing about the value's fields or about what its
    methods return. Names decide: a false positive only loses that knowledge.
    """
    from pcc.frontends.python.py_ast import (
        Attr as _Attr, FuncDef as _FuncDef, Name as _Name, Subscript as _Subscript,
    )

    for key, _value in _py_ast_field_value(stmt, "keywords", ()):
        if key == "metaclass":
            return True
    marks = [(base, "ABC") for base in _py_ast_field_value(stmt, "bases", ())]
    for base in _py_ast_field_value(stmt, "bases", ()):
        if _closed_world_is_node(base, _Subscript):
            base = _py_ast_field_value(base, "obj", None)
        marks.append((base, "Protocol"))
    for member in _py_ast_field_value(stmt, "body", ()):
        if _closed_world_is_node(member, _FuncDef):
            for decorator in _py_ast_field_value(member, "decorators", ()):
                marks.append((decorator, "abstractmethod"))
    for expr, wanted in marks:
        leaf = ""
        if _closed_world_is_node(expr, _Name):
            leaf = _py_ast_field_value(expr, "ident", "")
        elif _closed_world_is_node(expr, _Attr):
            leaf = _py_ast_field_value(expr, "name", "")
        if leaf == wanted:
            return True
    return False


def joins_classes_at_run_time(source: str) -> bool:
    """Whether the text has a call ``type(name, (A, B, ...), namespace)``.

    Such a class takes the fields of several bases, which only the call knows.
    A field that each base's methods read at a fixed slot could then belong to
    two bases, so the classes of the module keep their attributes in the
    instance dictionary (class_is_joined_at_run_time). The text decides: a
    comment that looks like the call only costs that choice.
    """
    at = source.find("type(")
    while at >= 0:
        before = source[at - 1] if at > 0 else " "
        if not (before.isalnum() or before == "_" or before == "."):
            position = at + 5
            depth = 0
            commas = 0
            tuple_items = 0
            opened = False
            while position < len(source):
                char = source[position]
                if char in "([{":
                    if depth == 0 and commas == 1 and char == "(" and not opened:
                        opened = True
                        tuple_items = 1
                    depth += 1
                elif char in ")]}":
                    if depth == 0:
                        break
                    depth -= 1
                    if depth == 0 and opened and commas == 1 and tuple_items >= 2:
                        return True
                elif char == ",":
                    if depth == 0:
                        commas += 1
                        if commas == 2:
                            break
                    elif depth == 1 and opened and commas == 1:
                        rest = position + 1
                        while rest < len(source) and source[rest] in " \t\r\n":
                            rest += 1
                        if rest < len(source) and source[rest] != ")":
                            tuple_items += 1
                position += 1
        at = source.find("type(", at + 5)
    return False


def class_is_joined_at_run_time(stmt) -> bool:
    """Whether a class of such a module keeps its attributes in the instance
    dictionary. ``__slots__``, decorators and class keywords decide the layout
    of a class themselves."""
    from pcc.frontends.python.py_ast import Assign as _Assign, Name as _Name

    if _py_ast_field_value(stmt, "keywords", ()) or _py_ast_field_value(stmt, "decorators", ()):
        return False
    for member in _py_ast_field_value(stmt, "body", ()):
        if _closed_world_is_node(member, _Assign):
            for target in _py_ast_field_value(member, "targets", ()):
                if _closed_world_is_node(target, _Name) and _py_ast_field_value(target, "ident", "") == "__slots__":
                    return False
    return True


def runtime_base_flags(bases, value_names, class_names) -> tuple:
    """Per class base: True when only the class statement's execution knows it.

    CPython evaluates base expressions when the class statement runs. A name
    in ``value_names`` that no class statement in ``class_names`` declares has
    no compile-time class. Nor has an attribute of such a name
    (``_message.MessageMeta`` where ``_message`` is an extension module bound
    by an assignment or a run-time import) or of a class, nor any other
    expression: dropping it from the class left a class with no base at all.
    """
    from pcc.frontends.python.py_ast import Attr as _Attr, Name as _Name
    flags = []
    for base in bases:
        if is_computed_class_base(base, value_names, class_names):
            flags.append(True)
            continue
        named = _closed_world_is_node(base, _Name)
        root = class_base_root(base)
        ident = _py_ast_field_value(root, "ident", "")
        runtime = ident in value_names and ident not in class_names
        if not named and _closed_world_is_node(base, _Attr) and ident in class_names:
            runtime = True
        flags.append(runtime)
    return tuple(flags)


def class_base_root(base):
    """The name a dotted or subscripted class base starts at; None for any
    other expression."""
    from pcc.frontends.python.py_ast import Attr as _Attr, Name as _Name, Subscript as _Subscript

    if _closed_world_is_node(base, _Subscript):
        base = _py_ast_field_value(base, "obj", None)
    while _closed_world_is_node(base, _Attr):
        base = _py_ast_field_value(base, "obj", None)
    return base if _closed_world_is_node(base, _Name) else None


def is_computed_class_base(base, value_names, class_names) -> bool:
    """Whether a class base is more than a name or an attribute, and the
    class it stands for is not one a subscription (``Base[int]``) names.

    ``table["base"]`` and ``Alias[int]`` look alike when the module assigns
    ``table`` and ``Alias``: their value, and its ``__mro_entries__``, decide.
    """
    from pcc.frontends.python.py_ast import Attr as _Attr, Name as _Name, Subscript as _Subscript

    if _closed_world_is_node(base, _Name):
        return False
    root = class_base_root(base)
    if root is None:
        return True
    if not _closed_world_is_node(base, _Subscript):
        return False
    ident = _py_ast_field_value(root, "ident", "")
    if ident in class_names:
        return _closed_world_is_node(_py_ast_field_value(base, "obj", None), _Attr)
    return ident in value_names


def is_unpacked_base(base) -> bool:
    """``*bases`` in a class header."""
    from pcc.frontends.python.py_ast import Call as _Call, Name as _Name

    if not _closed_world_is_node(base, _Call):
        return False
    func = _py_ast_field_value(base, "func", None)
    return (_closed_world_is_node(func, _Name)
            and _py_ast_field_value(func, "ident", "") in ("*", "__starred__"))


def _closed_world_is_node(node, expected_types) -> bool:
    if node is None:
        return False
    if isinstance(expected_types, tuple):
        for expected_type in expected_types:
            if _closed_world_is_node(node, expected_type):
                return True
        return False
    if isinstance(node, expected_types):
        return True
    expected_kind = _closed_world_expected_kind(expected_types)
    return expected_kind != "" and _closed_world_node_kind(node) == expected_kind


def instance_field_assignment_statements(body):
    """One source-ordered field-write walk for inference, exports and layout.

    Nested function/class bodies are separate scopes and are not entered.
    The explicit stack preserves the layout collector's established ordering.
    """
    from pcc.frontends.python.py_ast import Assign, AugAssign, If, While, For, With, Try

    result = []
    pending = list(reversed(body))
    while pending:
        stmt = pending.pop()
        if _closed_world_is_node(stmt, (Assign, AugAssign)):
            if _closed_world_is_node(stmt, Assign) and not _py_ast_field_value(stmt, "has_value", True):
                continue
            result.append(stmt)
            continue
        if _closed_world_is_node(stmt, (If, While, For)):
            pending.extend(reversed(stmt.else_body))
            pending.extend(reversed(stmt.body))
            continue
        if _closed_world_is_node(stmt, With):
            pending.extend(reversed(stmt.body))
            continue
        if _closed_world_is_node(stmt, Try):
            pending.extend(reversed(stmt.finally_body))
            pending.extend(reversed(stmt.else_body))
            for handler in reversed(stmt.handlers):
                pending.extend(reversed(handler.body))
            pending.extend(reversed(stmt.body))
    return result


def class_reassignment_fields(body):
    """Plan a common inferred storage prefix for local class transitions.

    A field inferred from an ordinary self write is an implementation detail,
    not a Python slot. A direct self.__class__ = Other can therefore require
    space for names written by *either* class, in the same order. Inherited
    slots precede this prefix. The runtime checks the final layouts again.
    """
    from pcc.frontends.python.py_ast import (
        Assign, Attr, AugAssign, ClassDef, FuncDef, ListExpr, Name, TupleExpr,
    )

    classes = {}
    for statement in body:
        if not isinstance(statement, ClassDef):
            continue
        if _class_is_dataclass(statement) or _class_is_valueclass(statement):
            continue
        declared_slots = False
        for member in statement.body:
            if isinstance(member, Assign):
                for target in member.targets:
                    if isinstance(target, Name) and target.ident == "__slots__":
                        declared_slots = True
        if not declared_slots:
            classes[statement.name] = statement
    fields = {}
    edges = {}
    for owner, cls in classes.items():
        fields[owner] = set()
        for method in cls.body:
            if not isinstance(method, FuncDef):
                continue
            for write in instance_field_assignment_statements(method.body):
                targets = [write.target] if isinstance(write, AugAssign) else list(write.targets)
                while targets:
                    target = targets.pop()
                    if isinstance(target, (TupleExpr, ListExpr)):
                        targets.extend(target.elems)
                        continue
                    if not (isinstance(target, Attr) and isinstance(target.obj, Name)
                            and target.obj.ident == "self"):
                        continue
                    if target.name != "__class__":
                        fields[owner].add(target.name)
                    elif isinstance(write, Assign) and isinstance(write.value, Name):
                        other = write.value.ident
                        if other in classes and other != owner:
                            edges.setdefault(owner, set()).add(other)
                            edges.setdefault(other, set()).add(owner)
    result = {}
    for origin in edges:
        if origin in result:
            continue
        members = set()
        pending = [origin]
        layout = set()
        while pending:
            name = pending.pop()
            if name in members:
                continue
            members.add(name)
            layout.update(fields[name])
            pending.extend(edges[name])
        ordered = tuple(sorted(layout))
        for name in members:
            result[name] = ordered
    return result


def _export_default_is_native_typed_int_shape(expr) -> bool:
    from pcc.frontends.python.py_ast import BoolLit as _BoolLit
    from pcc.frontends.python.py_ast import IntLit as _IntLit

    if _closed_world_is_node(expr, _IntLit):
        return _export_int_literal_fits_i64(expr)
    if _closed_world_is_node(expr, _BoolLit):
        return True
    return False


def _export_func_has_python_int_signature(fd) -> bool:
    """Recognize the same ordinary-int boundary as the codegen ABI owner."""
    from pcc.frontends.python.py_ast import IntType as _IntType

    if _py_ast_field_value(fd, "name", "") == "__init__":
        return True
    annotations = [_export_return_ty_or_none(fd)]
    for arg in _py_ast_field_value(fd, "args", ()):
        annotations.append(_export_annotation_or_none(arg))
    for annotation in annotations:
        if (
            _closed_world_is_node(annotation, _IntType)
            and _py_ast_field_value(annotation, "name", "") == "int"
        ):
            return True
    return False


def _export_func_uses_unboxed_typed_int_abi(fd, bounded_proof: bool = False) -> bool:
    """Small export-table mirror of the typed-int ABI signature gate.

    This intentionally stays local to ``pipeline.py``: importing
    ``layer1`` here pulls the whole codegen package into the compiled
    pcc_multi+pipeline closure and reintroduces no-libpython fallback.
    """
    from pcc.frontends.python.py_ast import BoolType as _BoolType
    from pcc.frontends.python.py_ast import FloatType as _FloatType
    from pcc.frontends.python.py_ast import IntType as _IntType
    from pcc.frontends.python.py_ast import ListType as _ListType

    mode = _export_typed_int_unboxed_abi_mode()
    if mode == "off":
        return False
    if (
        _py_ast_field_value(fd, "is_async", False)
        or _py_ast_field_value(fd, "is_method", False)
        or len(_py_ast_field_value(fd, "decorators", ())) != 0
    ):
        return False
    if mode == "unsafe-i64" or bounded_proof:
        if not _closed_world_is_node(
            _export_return_ty_or_none(fd),
            (_IntType, _FloatType),
        ):
            return False
    else:
        if not _closed_world_is_node(_export_return_ty_or_none(fd), _FloatType):
            return False
    for arg in _py_ast_field_value(fd, "args", ()):
        arg_name = _py_ast_field_value(arg, "name", "")
        if arg_name == "":
            continue
        if _py_ast_field_value(arg, "kind", "pos") not in (
            "pos",
            "pos_only",
            "kw_only",
        ):
            return False
        if mode == "unsafe-i64" or bounded_proof:
            annotation = _export_annotation_or_none(arg)
            bounded_int_list = (
                bounded_proof
                and _closed_world_is_node(annotation, _ListType)
                and _closed_world_is_node(_py_ast_field_value(annotation, "elem", None), _IntType)
            )
            if not bounded_int_list and not _closed_world_is_node(
                annotation,
                (_IntType, _BoolType, _FloatType),
            ):
                return False
        else:
            if not _closed_world_is_node(_export_annotation_or_none(arg), _FloatType):
                return False
        arg_default = _py_ast_field_value(arg, "default", None)
        if arg_default is not None and not _export_default_is_native_typed_int_shape(
            arg_default
        ):
            return False
    return True


def _export_signed_literal_type_or_none(expr):
    """Type ``-7`` / ``+3.5`` the way ``7`` / ``3.5`` are typed.

    The parser lifts a signed literal as ``UnaryOp`` over the literal, so
    without this a module-level ``FLOOR = -7`` was exported as an untyped
    module global while ``LIMIT = 64`` became a constant.  A raw-int provider
    then stored ``i64`` into a slot the importer declared ``PyObject*`` and
    read the bits back as a tagged small int: ``-7`` arrived as ``-4``.
    """
    from pcc.frontends.python.py_ast import BoolLit as _BoolLit
    from pcc.frontends.python.py_ast import FloatLit as _FloatLit
    from pcc.frontends.python.py_ast import FloatType as _FloatType
    from pcc.frontends.python.py_ast import IntLit as _IntLit
    from pcc.frontends.python.py_ast import IntType as _IntType
    from pcc.frontends.python.py_ast import UnaryOp as _UnaryOp

    if not _closed_world_is_node(expr, _UnaryOp):
        return None
    if _py_ast_field_value(expr, "op", "") not in ("-", "+"):
        return None
    operand = _py_ast_field_value(expr, "operand", None)
    if _closed_world_is_node(operand, (_IntLit, _BoolLit)):
        return _IntType("int")
    if _closed_world_is_node(operand, _FloatLit):
        return _FloatType("float")
    return None


def _export_signed_int_literal_or_none(expr):
    """Return the value of a signed integer literal, else ``None``."""
    from pcc.frontends.python.py_ast import BoolLit as _BoolLit
    from pcc.frontends.python.py_ast import IntLit as _IntLit
    from pcc.frontends.python.py_ast import UnaryOp as _UnaryOp

    if _closed_world_is_node(expr, _IntLit):
        raw = _export_literal_value_or_none(expr)
        return None if raw is None else int(raw)
    if not _closed_world_is_node(expr, _UnaryOp):
        return None
    op = _py_ast_field_value(expr, "op", "")
    if op not in ("-", "+"):
        return None
    operand = _py_ast_field_value(expr, "operand", None)
    if not _closed_world_is_node(operand, (_IntLit, _BoolLit)):
        return None
    raw = _export_literal_value_or_none(operand)
    if raw is None:
        return None
    value = int(raw)
    return -value if op == "-" else value


def _export_static_literal_type(expr):
    """Return a shallow static type for top-level literal containers.

    This feeds the multi-file export table for module globals such as
    ``VALUES = {"a": 1}``.  The defining module still owns and initializes
    the real object; importers only need the storage type so name lookup can
    load the native extern module-global slot instead of falling back to
    CPython import.
    """
    from pcc.frontends.python.py_ast import BinOp as _BinOp
    from pcc.frontends.python.py_ast import BoolLit as _BoolLit
    from pcc.frontends.python.py_ast import BoolType as _BoolType
    from pcc.frontends.python.py_ast import Call as _Call
    from pcc.frontends.python.py_ast import DictExpr as _DictExpr
    from pcc.frontends.python.py_ast import DictType as _DictType
    from pcc.frontends.python.py_ast import DynType as _DynType
    from pcc.frontends.python.py_ast import FloatLit as _FloatLit
    from pcc.frontends.python.py_ast import FloatType as _FloatType
    from pcc.frontends.python.py_ast import IntLit as _IntLit
    from pcc.frontends.python.py_ast import IntType as _IntType
    from pcc.frontends.python.py_ast import ListExpr as _ListExpr
    from pcc.frontends.python.py_ast import ListType as _ListType
    from pcc.frontends.python.py_ast import SetType as _SetType
    from pcc.frontends.python.py_ast import Attr as _Attr
    from pcc.frontends.python.py_ast import Name as _Name
    from pcc.frontends.python.py_ast import NoneLit as _NoneLit
    from pcc.frontends.python.py_ast import NoneType as _NoneType
    from pcc.frontends.python.py_ast import StrLit as _StrLit
    from pcc.frontends.python.py_ast import StrType as _StrType
    from pcc.frontends.python.py_ast import TupleExpr as _TupleExpr
    from pcc.frontends.python.py_ast import TupleType as _TupleType

    if _closed_world_is_node(expr, _StrLit):
        return _StrType("str")
    if _closed_world_is_node(expr, _IntLit):
        return _IntType("int")
    if _closed_world_is_node(expr, _BoolLit):
        return _BoolType("bool")
    if _closed_world_is_node(expr, _FloatLit):
        return _FloatType("float")
    if _closed_world_is_node(expr, _NoneLit):
        return _NoneType("None")
    signed_literal_ty = _export_signed_literal_type_or_none(expr)
    if signed_literal_ty is not None:
        return signed_literal_ty
    if _closed_world_is_node(expr, _BinOp):
        lhs_ty = _export_static_literal_type(
            _py_ast_field_value(expr, "lhs", None)
        )
        rhs_ty = _export_static_literal_type(
            _py_ast_field_value(expr, "rhs", None)
        )
        if (
            _closed_world_is_node(lhs_ty, (_IntType, _BoolType))
            and _closed_world_is_node(rhs_ty, (_IntType, _BoolType))
            and _py_ast_field_value(expr, "op", "")
            in ("+", "-", "*", "//", "%", "&", "|", "^", "<<", ">>")
        ):
            return _IntType("int")
    if _closed_world_is_node(expr, _Name):
        return _DynType("dyn")
    if _closed_world_is_node(expr, _Attr):
        # ``X = other.attr`` — pcc does not statically know the precise
        # type but the export is real (the defining module's init code
        # populates it).  Register as DynType so downstream
        # ``mod.attr`` access on this name resolves via the
        # ``.modvar.<mod>.<name>`` extern instead of falling back to
        # ``py_obj_getattr`` on the module-name string.  Surfaced by
        # numpy/matrixlib/__init__.py:7 ``__all__ = defmatrix.__all__``
        # which made ``_mat.__all__`` in numpy/__init__.py:681 fail with
        # AttributeError.  See investigation
        # ``docs/investigations/python-native-module-alias-module-global-attr-attribute-error.md``.
        return _DynType("dyn")
    if _closed_world_is_node(expr, _Call):
        func = _py_ast_field_value(expr, "func", None)
        if _closed_world_is_node(func, _Name):
            func_name = _py_ast_field_value(func, "ident", "")
            if func_name in ("set", "frozenset", "_set_comp", "__setcomp__"):
                set_name = "frozenset" if func_name == "frozenset" else "set"
                return _SetType(name=set_name, elem=_DynType("dyn"))
    if _closed_world_is_node(expr, _TupleExpr):
        elems = []
        for item in _py_ast_field_value(expr, "elems", ()):
            item_ty = _export_static_literal_type(item)
            elems.append(item_ty if item_ty is not None else _DynType("dyn"))
        return _TupleType(name="tuple", elems=tuple(elems))
    if _closed_world_is_node(expr, _ListExpr):
        elem_ty = _export_common_static_type(
            tuple(
                _export_static_literal_type(item)
                for item in _py_ast_field_value(expr, "elems", ())
            )
        )
        return _ListType(name="list", elem=elem_ty)
    if _closed_world_is_node(expr, _DictExpr):
        key_types = []
        value_types = []
        for key, value in _py_ast_field_value(expr, "pairs", ()):
            key_types.append(_export_static_literal_type(key))
            value_types.append(_export_static_literal_type(value))
        return _DictType(
            name="dict",
            key=_export_common_static_type(tuple(key_types)),
            value=_export_common_static_type(tuple(value_types)),
        )
    return None


def _export_static_all_names(expr):
    from pcc.frontends.python.py_ast import BinOp as _BinOp
    from pcc.frontends.python.py_ast import ListExpr as _ListExpr
    from pcc.frontends.python.py_ast import StrLit as _StrLit
    from pcc.frontends.python.py_ast import TupleExpr as _TupleExpr

    if _closed_world_is_node(expr, (_ListExpr, _TupleExpr)):
        names = []
        for item in _py_ast_field_value(expr, "elems", ()):
            if not _closed_world_is_node(item, _StrLit):
                return None
            value = _export_literal_value_or_none(item)
            if not isinstance(value, str):
                return None
            names.append(value)
        return tuple(names)
    if (
        _closed_world_is_node(expr, _BinOp)
        and _py_ast_field_value(
            expr,
            "op",
            "",
        )
        == "+"
    ):
        lhs = _export_static_all_names(_py_ast_field_value(expr, "lhs", None))
        rhs = _export_static_all_names(_py_ast_field_value(expr, "rhs", None))
        if lhs is None or rhs is None:
            return None
        return lhs + rhs
    return None


def _export_common_static_type(types):
    from pcc.frontends.python.py_ast import DynType as _DynType

    concrete = []
    for ty in types:
        if ty is not None:
            concrete.append(ty)
    if not concrete:
        return _DynType("dyn")
    first = concrete[0]
    first_key = encode_type(first)
    for ty in concrete[1:]:
        if encode_type(ty) != first_key:
            return _DynType("dyn")
    return first


def _decorator_name(dec):
    from pcc.frontends.python.py_ast import Attr, Call, Name

    if _closed_world_is_node(dec, Call):
        return _decorator_name(_py_ast_field_value(dec, "func", None))
    if _closed_world_is_node(dec, Name):
        return _py_ast_field_value(dec, "ident", "")
    if _closed_world_is_node(dec, Attr):
        base = _decorator_name(_py_ast_field_value(dec, "obj", None))
        if base:
            return base + "." + _py_ast_field_value(dec, "name", "")
    return None


def has_semantic_native_decorator(statement, body) -> bool:
    """Whether a def binds the object returned by a runtime decorator."""
    from pcc.frontends.python.codegen.decorator_lowering import lowered_at_declaration

    for decorator in _py_ast_field_value(statement, "decorators", ()):
        name = _decorator_name(decorator)
        if not name or not lowered_at_declaration(name, body):
            return True
    return False


def _split_top_level_type_args(text: str) -> tuple[str, ...]:
    out = []
    start = 0
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        elif ch == "," and depth == 0:
            part = text[start:i].strip()
            if part:
                out.append(part)
            start = i + 1
        i += 1
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return tuple(out)


def _normalise_export_annotation_text(text: str):
    from pcc.frontends.python.py_ast import BoolType as _BoolType
    from pcc.frontends.python.py_ast import ByteArrayType as _ByteArrayType
    from pcc.frontends.python.py_ast import BytesType as _BytesType
    from pcc.frontends.python.py_ast import ClassType as _ClassType
    from pcc.frontends.python.py_ast import ComplexType as _ComplexType
    from pcc.frontends.python.py_ast import DictType as _DictType
    from pcc.frontends.python.py_ast import DynType as _DynType
    from pcc.frontends.python.py_ast import FloatType as _FloatType
    from pcc.frontends.python.py_ast import IntType as _IntType
    from pcc.frontends.python.py_ast import ListType as _ListType
    from pcc.frontends.python.py_ast import SetType as _SetType
    from pcc.frontends.python.py_ast import MemoryViewType as _MemoryViewType
    from pcc.frontends.python.py_ast import NoneType as _NoneType
    from pcc.frontends.python.py_ast import StrType as _StrType
    from pcc.frontends.python.py_ast import TupleType as _TupleType

    text = text.strip()
    if not text:
        return None
    if text == "..." or text == "Ellipsis":
        return None
    if text.startswith("typing."):
        text = text[len("typing.") :]
    if text == "list" or text == "List":
        return _ListType("list", _DynType("dyn"))
    if text in ("set", "Set", "frozenset", "FrozenSet"):
        name = "frozenset" if text in ("frozenset", "FrozenSet") else "set"
        return _SetType(name, _DynType("dyn"))
    if text == "dict" or text == "Dict":
        return _DictType("dict", _DynType("dyn"), _DynType("dyn"))
    if text == "tuple" or text == "Tuple":
        return _TupleType("tuple", (_DynType("dyn"),))
    if text == "str":
        return _StrType("str")
    if text == "int":
        return _IntType("int")
    if text == "bool":
        return _BoolType("bool")
    if text == "float":
        return _FloatType("float")
    if text == "complex":
        return _ComplexType("complex")
    if text == "bytes":
        return _BytesType("bytes")
    if text == "bytearray":
        return _ByteArrayType("bytearray")
    if text == "memoryview":
        return _MemoryViewType("memoryview")
    if text == "None" or text == "NoneType":
        return _NoneType("None")
    if text == "object" or text == "Any":
        return _DynType("dyn")
    open_bracket = _find_substring(text, "[", 0)
    if open_bracket >= 0 and text.endswith("]"):
        head = text[:open_bracket].strip()
        inner = text[open_bracket + 1 : -1]
        if head.startswith("typing."):
            head = head[len("typing.") :]
        args = _split_top_level_type_args(inner)
        if head == "list" or head == "List":
            elem = (
                _normalise_export_annotation_text(args[0]) if len(args) == 1 else None
            )
            return _ListType("list", elem or _DynType("dyn"))
        if head in ("set", "Set", "frozenset", "FrozenSet"):
            elem = (
                _normalise_export_annotation_text(args[0]) if len(args) == 1 else None
            )
            name = "frozenset" if head in ("frozenset", "FrozenSet") else "set"
            return _SetType(name, elem or _DynType("dyn"))
        if head == "dict" or head == "Dict":
            key = _normalise_export_annotation_text(args[0]) if len(args) == 2 else None
            value = (
                _normalise_export_annotation_text(args[1]) if len(args) == 2 else None
            )
            return _DictType(
                "dict",
                key or _DynType("dyn"),
                value or _DynType("dyn"),
            )
        if head == "tuple" or head == "Tuple":
            elems = []
            for arg in args:
                if arg == "..." or arg == "Ellipsis":
                    continue
                elem = _normalise_export_annotation_text(arg)
                elems.append(elem or _DynType("dyn"))
            if not elems:
                elems.append(_DynType("dyn"))
            return _TupleType("tuple", tuple(elems))
        if head == "Optional" and len(args) == 1:
            return _normalise_export_annotation_text(args[0])
        return _DynType("dyn")
    if "." in text:
        last_dot = -1
        i = 0
        while i < len(text):
            if text[i] == ".":
                last_dot = i
            i += 1
        return _ClassType(text[last_dot + 1 :], text[:last_dot], (), ())
    return _ClassType(text, "", (), ())


def _normalise_export_annotation(ann):
    if ann is None:
        return None
    from pcc.frontends.python.py_ast import ClassType as _ClassType
    from pcc.frontends.python.py_ast import DynType as _DynType
    from pcc.frontends.python.py_ast import Type as _Type

    if isinstance(ann, _ClassType):
        class_name = str(getattr(ann, "name", "") or "")
        if class_name == "list":
            from pcc.frontends.python.py_ast import ListType as _ListType

            return _ListType("list", _DynType("dyn"))
        if class_name in ("set", "frozenset"):
            from pcc.frontends.python.py_ast import SetType as _SetType

            return _SetType(class_name, _DynType("dyn"))
        if class_name == "dict":
            from pcc.frontends.python.py_ast import DictType as _DictType

            return _DictType("dict", _DynType("dyn"), _DynType("dyn"))
        if class_name == "tuple":
            from pcc.frontends.python.py_ast import TupleType as _TupleType

            return _TupleType("tuple", (_DynType("dyn"),))
        if class_name == "object":
            return _DynType("dyn")
    if isinstance(ann, _Type):
        return ann
    if isinstance(ann, str):
        text = ann.strip()
    else:
        try:
            text = str(ann.__name__)
        except Exception:
            text = str(ann)
    return _normalise_export_annotation_text(text)


_DEFAULT_FACTORY_BUILTINS = ("list", "dict", "set", "tuple")


def export_dataclass_factory_default(default, field_bindings=("field",)):
    """Normalize field metadata without confusing absence with explicit None."""
    from pcc.frontends.python.py_ast import Attr, Call, DynType, Name, SourceSpan
    if not _closed_world_is_node(default, Call):
        return default
    func = _py_ast_field_value(default, "func", None)
    field_name = ""
    if _closed_world_is_node(func, Name):
        field_name = _py_ast_field_value(func, "ident", "")
    elif _closed_world_is_node(func, Attr):
        owner = _py_ast_field_value(func, "obj", None)
        if _closed_world_is_node(owner, Name):
            field_name = _py_ast_field_value(owner, "ident", "") + "." + _py_ast_field_value(func, "name", "")
    if field_name not in field_bindings:
        return default
    for key, factory in _py_ast_field_value(default, "kwargs", ()):
        if key == "default_factory":
            span = _py_ast_field_value(default, "span", None)
            marker_span = SourceSpan("<pcc-dataclass-factory>", span.line, span.col, span.end_line, span.end_col)
            return Call(marker_span, DynType("dyn"), Name(marker_span, DynType("dyn"), "__pcc_dataclass_factory_default__"), (factory,), ())
        if key == "default":
            return factory
    return None


def dataclass_kw_only(cd) -> bool:
    """Whether the decorator says ``@dataclass(kw_only=True)``."""
    from pcc.frontends.python.py_ast import BoolLit, Call
    for dec in _py_ast_field_value(cd, "decorators", ()):
        if (not _closed_world_is_node(dec, Call)
                or _decorator_name(dec) not in ("dataclass", "dataclasses.dataclass")):
            continue
        for key, value in _py_ast_field_value(dec, "kwargs", ()):
            if key == "kw_only" and _closed_world_is_node(value, BoolLit):
                return bool(_py_ast_field_value(value, "value", False))
    return False


def dataclass_marker(statement) -> str:
    """The marker (dataclass_bodies.py) that annotates a dataclass statement:
    ``ClassVar``, ``InitVar``, ``KW_ONLY`` or empty for an ordinary field."""
    annotation = _py_ast_field_value(statement, "annotation", None)
    name = _py_ast_field_value(annotation, "name", "") if annotation is not None else ""
    return name if name in ("ClassVar", "InitVar", "KW_ONLY") else ""


def dataclass_field_flags(default, field_bindings, kw_only=False, slotted=False) -> str:
    """The options of one dataclass field, one letter each.

    ``i`` init=False, ``r`` repr=False, ``c`` compare=False, ``h`` hash=False,
    ``H`` hash=True, ``q`` hash evaluated by the class body,
    ``k`` keyword only, ``d`` a default and ``f`` a
    default_factory, ``m`` metadata and ``o`` a doc. ``p`` says that the
    class keeps the default under another name, because the class has a slot
    of the field's name. A field without options has no letters. The callers add
    ``v`` for an InitVar and use ``x`` for a ClassVar; neither is a field.
    """
    from pcc.frontends.python.py_ast import Attr, BoolLit, Call, Name, NoneLit
    letters = {"init": ("i", ""), "repr": ("r", ""), "compare": ("c", ""), "hash": ("h", "H"),
               "kw_only": ("", "k")}
    keyword = "k" if kw_only else ""
    if default is None:
        return keyword
    called = ""
    if _closed_world_is_node(default, Call):
        func = _py_ast_field_value(default, "func", None)
        if _closed_world_is_node(func, Name):
            called = _py_ast_field_value(func, "ident", "")
        elif _closed_world_is_node(func, Attr):
            owner = _py_ast_field_value(func, "obj", None)
            if _closed_world_is_node(owner, Name):
                called = _py_ast_field_value(owner, "ident", "") + "." + _py_ast_field_value(func, "name", "")
    if not called or called not in field_bindings:
        return keyword + ("dp" if slotted else "d")
    flags = ""
    for key, value in _py_ast_field_value(default, "kwargs", ()):
        if key == "default":
            flags += "dp" if slotted else "d"
        elif key in ("metadata", "doc"):
            if not _closed_world_is_node(value, NoneLit):
                flags += "m" if key == "metadata" else "o"
        elif key == "default_factory":
            flags += "f"
        elif key in letters:
            if key == "hash" and not _closed_world_is_node(value, BoolLit):
                if not _closed_world_is_node(value, NoneLit):
                    flags += "q"
                continue
            if not _closed_world_is_node(value, BoolLit):
                raise PyPipelineError(
                    "dataclasses.field(" + key + "=...) needs a literal True or False in compiled code"
                )
            chosen = bool(_py_ast_field_value(value, "value", False))
            if key == "kw_only":
                keyword = ""
            flags += letters[key][1 if chosen else 0]
    return keyword + flags


def dataclass_spec_text(fields) -> str:
    """``(name, flags)`` pairs as the text a class publishes: ``x,line:cd``."""
    return ",".join([name + ":" + flags if flags else name for name, flags in fields])


def dataclass_spec_fields(text) -> tuple:
    """The ``(name, flags)`` pairs of ``dataclass_spec_text``."""
    fields = []
    for item in text.split(",") if text else ():
        name, _colon, flags = item.partition(":")
        fields.append((name, flags))
    return tuple(fields)


def export_default_factory_name(default):
    """Name the builtin factory behind ``field(default_factory=F)``.

    A dataclass field default is an AST ``Call`` node.  Nothing downstream of
    the export can rely on that node surviving: the class signature is rebuilt
    from a plain dictionary, and a rebuild that cannot see the node recomputes
    ``has_default`` from it and concludes the field is required.  The symptom
    is a caller that omits the field being rejected with "missing required
    argument", which is how this was found -- a whole runtime module failed to
    self-host because one `field(default_factory=list)` slot could not be
    omitted across a module boundary.

    Returning a plain string keeps the fact transportable, so both the
    ``has_default`` flag and the factory call can be reconstructed.
    """
    if default is None:
        return None
    func = _py_ast_field_value(default, "func", None)
    if func is None:
        return None
    if (_py_ast_field_value(func, "ident", "") == "__pcc_dataclass_factory_default__"
            and _py_ast_field_value(_py_ast_field_value(default, "span", None), "file", "") == "<pcc-dataclass-factory>"):
        arguments = _py_ast_field_value(default, "args", ())
        if len(arguments) == 1:
            name = _py_ast_field_value(arguments[0], "ident", "")
            if name in _DEFAULT_FACTORY_BUILTINS:
                return name
        return None
    if str(_py_ast_field_value(func, "ident", "")) != "field":
        return None
    for key, value in _py_ast_field_value(default, "kwargs", ()) or ():
        if str(key) != "default_factory":
            continue
        name = str(_py_ast_field_value(value, "ident", ""))
        if name in _DEFAULT_FACTORY_BUILTINS:
            return name
    return None


def _export_annotation_or_none(obj):
    return _normalise_export_annotation(_py_ast_field_value(obj, "annotation", None))


def _export_return_ty_or_none(obj):
    return _py_ast_field_value(obj, "return_ty", None)


def _class_is_dataclass(cd) -> bool:
    for dec in _py_ast_field_value(cd, "decorators", ()):
        name = _decorator_name(dec)
        if name in ("dataclass", "dataclasses.dataclass"):
            return True
    return False


def _class_is_valueclass(cd) -> bool:
    for dec in _py_ast_field_value(cd, "decorators", ()):
        name = _decorator_name(dec)
        if name in ("valueclass", "pcc.valueclass"):
            return True
    return False


def annotation_module_bindings(module):
    """Source-verified namespace paths, independent of export worker shards.

    An import proves a lexical path, not that a class exists at that path.
    Class lookup must still consult the exact external export. Rebindings and
    ambiguous star imports invalidate earlier namespace aliases.
    """
    bindings = {}
    _bind_annotation_modules(module.body, module.name, bindings)
    return bindings


def _bind_annotation_modules(body, module_name, bindings) -> None:
    from pcc.frontends.python.py_ast import Assign, ClassDef, FuncDef, Import, ImportFrom
    from pcc.frontends.python.pipeline_closed_world import (
        _closed_world_module_block_assign_targets, _resolve_ast_import_from_module,
    )

    for statement in body:
        if _closed_world_is_node(statement, Import):
            for imported, alias in statement.names:
                local = alias or imported.split(".", 1)[0]
                bindings[local] = imported if alias else local
        elif _closed_world_is_node(statement, ImportFrom):
            owner = _resolve_ast_import_from_module(statement.span.file, module_name, statement)
            for imported, alias in statement.names:
                if imported == "*":
                    bindings.clear()
                    continue
                imported_module = owner + "." + imported
                # Match the existing owned-IR scaffold import replacement in
                # inference/lowering. The facade is deliberately omitted from
                # the native closure; all four names select this provider.
                if owner == "pcc.ir.compat" and imported in ("ir", "ir_py", "ir_c", "ir_passes"):
                    imported_module = "pcc.ir.ir"
                elif owner in TYPING_MODULES:
                    # typing_values.py fetches the names of typing there.
                    imported_module = "typing." + imported
                bindings[alias or imported] = imported_module
        elif _closed_world_is_node(statement, (ClassDef, FuncDef)):
            bindings.pop(statement.name, None)
        elif not (_closed_world_is_node(statement, Assign) and not statement.has_value):
            for local in _closed_world_module_block_assign_targets(statement):
                bindings.pop(local, None)


def _annotation_base(base):
    """Recover a typing marker without asserting a static base layout."""
    from pcc.frontends.python.py_ast import IntLit, Subscript, TupleExpr

    if not _closed_world_is_node(base, Subscript):
        return base
    # assigned_bases.py uses (Base,)[0] when the program can change
    # __bases__. Keep the original hint, never a field or method offset.
    if (_closed_world_is_node(base.obj, TupleExpr) and len(base.obj.elems) == 1
            and _closed_world_is_node(base.idx, IntLit) and base.idx.value == 0):
        return base.obj.elems[0]
    return base.obj  # Protocol[T] and generic records


def _typing_base_path(base, bindings) -> str:
    """The import path a class base expression names, or ""."""
    from pcc.frontends.python.py_ast import Attr, Name

    if _closed_world_is_node(base, Name):
        return bindings.get(base.ident, "")
    if _closed_world_is_node(base, Attr) and _closed_world_is_node(base.obj, Name):
        owner = bindings.get(base.obj.ident, "")
        if owner:
            return owner + "." + base.name
    return ""


_BUILTIN_HINT_BASES = ("str", "bytes", "tuple", "list", "dict", "set", "frozenset")
_TYPING_HINT_BASES = {
    "typing.List": "list", "typing.Dict": "dict", "typing.Set": "set",
    "typing.FrozenSet": "frozenset", "typing.Tuple": "tuple",
}


def builtin_annotation_base(statement, bindings, rebound) -> str:
    """A builtin family in the declaration, for object hints only.

    Runtime class creation still owns the actual MRO. In particular this
    must not put a mutable base back in the native layout's base_names.
    """
    from pcc.frontends.python.py_ast import Name

    for key, value in statement.keywords:
        if key == "metaclass" and _typing_base_path(value, bindings) == "collections._namedtuple_class":
            return "tuple"
    for written in statement.bases:
        base = _annotation_base(written)
        path = _typing_base_path(base, bindings)
        if _closed_world_is_node(base, Name) and base.ident in rebound:
            continue
        if path in _TYPING_HINT_BASES:
            return _TYPING_HINT_BASES[path]
        provider, _, member = path.rpartition(".")
        if provider == "builtins" and member in _BUILTIN_HINT_BASES:
            return member
        if not path and _closed_world_is_node(base, Name) and base.ident in _BUILTIN_HINT_BASES:
            return base.ident
    return ""


def structural_class_names(module, bindings=None) -> tuple:
    """Protocols and typed dictionaries, including those in a top-level if.

    PEP 544 (https://peps.python.org/pep-0544/): such a class is a protocol;
    any object with its members satisfies an annotation naming it, without
    deriving from it. A class that derives from a protocol without listing
    Protocol again is an ordinary nominal class. A TypedDict subclass is
    itself a typed dictionary. An external provider still owns its class
    statement and metaclass, so only the annotation loses its layout.
    """
    if bindings is None:
        bindings = annotation_module_bindings(module)
    protocols = set()
    records = set()
    _add_structural_class_names(module.body, module.name, bindings, protocols, records)
    return protocols, records


def _add_structural_class_names(body, module_name, bindings, protocols, records) -> None:
    from pcc.frontends.python.py_ast import ClassDef, If, Name
    from pcc.frontends.python.typeddict_classes import makes_typed_dict

    for statement in body:
        if _closed_world_is_node(statement, If):
            for block in (statement.body, statement.else_body):
                inner = dict(bindings)
                _bind_annotation_modules(block, module_name, inner)
                _add_structural_class_names(block, module_name, inner, protocols, records)
            continue
        if not _closed_world_is_node(statement, ClassDef):
            continue
        if makes_typed_dict(statement):
            records.add(statement.name)
        for written in statement.bases:
            base = _annotation_base(written)
            path = _typing_base_path(base, bindings)
            if path in ("typing.Protocol", "typing_extensions.Protocol"):
                protocols.add(statement.name)
            if (path in ("typing.TypedDict", "typing_extensions.TypedDict")
                    or _closed_world_is_node(base, Name) and base.ident in records):
                records.add(statement.name)


def _codegen_annotation_module_bindings(module, cache: list):
    """Reuse source-verified bindings inside one compiler-owned AST owner.

    Only the exact frozen lifted Module/tuple body uses the cache. Public
    export analysis and structural/mutable adapters keep their ordinary
    fresh scan. Native import rewriting replaces the Module; the strong
    identity key invalidates without relying on equality or an address ID.
    The private callers only read the returned name-to-module mapping.
    """
    from pcc.frontends.python.py_ast import Module

    if type(module) is not Module or type(module.body) is not tuple:
        return annotation_module_bindings(module)
    if cache and cache[0][0] is module:
        return cache[0][1]
    bindings = annotation_module_bindings(module)
    entry = (module, bindings)
    if cache:
        cache[0] = entry
    else:
        cache.append(entry)
    return bindings


def _qualify_export_type_descriptor(desc, module_bindings):
    """Resolve source module aliases before descriptors leave their owner."""
    if not isinstance(desc, tuple) or not desc:
        return desc
    tag = desc[0]
    if tag in ("class", "valueclass") and len(desc) >= 5:
        owner = desc[2]
        root, separator, suffix = owner.partition(".")
        imported = module_bindings.get(root)
        if imported is not None:
            owner = imported + (separator + suffix if separator else "")
        fields = tuple((name, _qualify_export_type_descriptor(ty, module_bindings))
                       for name, ty in desc[3])
        bases = tuple(_qualify_export_type_descriptor(ty, module_bindings) for ty in desc[4])
        tail = desc[5:]
        if tag == "valueclass" and tail:
            properties = tuple((name, _qualify_export_type_descriptor(ty, module_bindings))
                               for name, ty in tail[0])
            tail = (properties,) + tail[1:]
        return (tag, desc[1], owner, fields, bases) + tail
    if tag in ("list", "set", "frozenset") and len(desc) >= 2:
        return (tag, _qualify_export_type_descriptor(desc[1], module_bindings))
    if tag == "dict" and len(desc) >= 3:
        return (tag, _qualify_export_type_descriptor(desc[1], module_bindings),
                _qualify_export_type_descriptor(desc[2], module_bindings))
    if tag in ("tuple", "func") and len(desc) >= 2:
        items = tuple(_qualify_export_type_descriptor(ty, module_bindings) for ty in desc[1])
        if tag == "func" and len(desc) >= 3:
            return (tag, items, _qualify_export_type_descriptor(desc[2], module_bindings))
        return (tag, items)
    return desc


def _qualify_export_annotation_refs(info, module_bindings) -> None:
    """Normalize annotation fields only; defaults and runtime values are data."""
    for key in ("return_ty", "value_ty", "annotation"):
        if key in info:
            info[key] = _qualify_export_type_descriptor(info[key], module_bindings)
    if "param_types" in info:
        info["param_types"] = tuple(_qualify_export_type_descriptor(ty, module_bindings)
                                    for ty in info["param_types"])
    if "field_types" in info:
        info["field_types"] = tuple((name, _qualify_export_type_descriptor(ty, module_bindings))
                                    for name, ty in info["field_types"])
    for key in ("methods", "call_sig"):
        for child in info.get(key, ()):
            _qualify_export_annotation_refs(child, module_bindings)


def _expand_local_valueclass_type_descriptor(
    desc,
    module_name: str,
    exports: dict,
):
    if not isinstance(desc, tuple) or not desc:
        return desc
    tag = desc[0]
    if tag == "class" and len(desc) >= 3:
        class_name = desc[1]
        info = exports.get(class_name)
        if not (
            isinstance(info, dict)
            and info.get("kind") == "class"
            and bool(info.get("valueclass", False))
        ):
            return desc
        owning_module = desc[2]
        export_owner = info.get("owning_module", module_name)
        if not export_owner:
            export_owner = module_name
        if owning_module not in ("", module_name, export_owner):
            return desc
        fields = tuple(
            (
                field_name,
                _expand_local_valueclass_type_descriptor(
                    field_type,
                    module_name,
                    exports,
                ),
            )
            for field_name, field_type in info.get("field_types", ())
        )
        return (
            "valueclass",
            info.get("class_name", class_name),
            export_owner,
            fields,
            (),
            (),
            True,
            False,
        )
    if tag in ("list", "set", "frozenset") and len(desc) >= 2:
        return (
            tag,
            _expand_local_valueclass_type_descriptor(
                desc[1], module_name, exports
            ),
        )
    if tag == "dict" and len(desc) >= 3:
        return (
            "dict",
            _expand_local_valueclass_type_descriptor(
                desc[1], module_name, exports
            ),
            _expand_local_valueclass_type_descriptor(
                desc[2], module_name, exports
            ),
        )
    if tag == "tuple" and len(desc) >= 2:
        return (
            "tuple",
            tuple(
                _expand_local_valueclass_type_descriptor(
                    item, module_name, exports
                )
                for item in desc[1]
            ),
        )
    if tag == "func" and len(desc) >= 3:
        return (
            "func",
            tuple(
                _expand_local_valueclass_type_descriptor(
                    item, module_name, exports
                )
                for item in desc[1]
            ),
            _expand_local_valueclass_type_descriptor(
                desc[2], module_name, exports
            ),
        )
    return desc


def _expand_local_valueclass_export_refs(
    module_name: str,
    exports: dict,
) -> None:
    for info in exports.values():
        if not isinstance(info, dict):
            continue
        if "return_ty" in info:
            info["return_ty"] = _expand_local_valueclass_type_descriptor(
                info["return_ty"], module_name, exports
            )
        if "param_types" in info:
            info["param_types"] = tuple(
                _expand_local_valueclass_type_descriptor(
                    item, module_name, exports
                )
                for item in info["param_types"]
            )
        call_sig = info.get("call_sig")
        if call_sig is not None:
            for arg in call_sig:
                annotation = arg.get("annotation")
                if annotation is not None:
                    arg["annotation"] = _expand_local_valueclass_type_descriptor(
                        annotation, module_name, exports
                    )
        if info.get("kind") != "class":
            continue
        info["field_types"] = tuple(
            (
                field_name,
                _expand_local_valueclass_type_descriptor(
                    field_type, module_name, exports
                ),
            )
            for field_name, field_type in info.get("field_types", ())
        )
        valueclass_receiver = None
        if bool(info.get("valueclass", False)):
            class_name = info.get("class_name", "")
            export_owner = info.get("owning_module", module_name)
            valueclass_receiver = (
                "valueclass",
                class_name,
                export_owner,
                info["field_types"],
                (),
                (),
                True,
                False,
            )
        for method in info.get("methods", ()):
            method["return_ty"] = _expand_local_valueclass_type_descriptor(
                method["return_ty"], module_name, exports
            )
            method["param_types"] = tuple(
                _expand_local_valueclass_type_descriptor(
                    item, module_name, exports
                )
                for item in method["param_types"]
            )
            if (
                valueclass_receiver is not None
                and method.get("kind") != "static"
                and method["param_types"]
            ):
                method["param_types"] = (
                    valueclass_receiver,
                ) + method["param_types"][1:]
            call_sig = method.get("call_sig")
            if call_sig is None:
                continue
            for arg in call_sig:
                annotation = arg.get("annotation")
                if annotation is None:
                    continue
                arg["annotation"] = _expand_local_valueclass_type_descriptor(
                    annotation,
                    module_name,
                    exports,
                )
            if (
                valueclass_receiver is not None
                and method.get("kind") != "static"
                and call_sig
            ):
                call_sig[0]["annotation"] = valueclass_receiver


def _export_default_native_func_ref(expr, owning_module, top_level_func_names):
    if expr is None or not owning_module:
        return None
    from pcc.frontends.python.py_ast import Name as _Name

    if not _closed_world_is_node(expr, _Name):
        return None
    ident = str(_py_ast_field_value(expr, "ident", ""))
    if ident not in top_level_func_names:
        return None
    return {
        "owning_module": str(owning_module),
        "name": ident,
    }


def _export_default_native_global_ref(expr, owning_module, top_level_func_names):
    """Record a default rooted at the defining module's own global.

    This covers both ``def f(x=MODULE_CONST)`` and attribute chains such as
    ``def f(match=WHITESPACE.match)``.  A cross-module caller cannot re-emit
    the bare root Name in its own namespace; it must load the defining
    module's export first and then apply the recorded attributes.
    """
    if expr is None or not owning_module:
        return None
    from pcc.frontends.python.py_ast import Attr as _Attr
    from pcc.frontends.python.py_ast import Name as _Name

    attrs = []
    root = expr
    while _closed_world_is_node(root, _Attr):
        attr_name = str(_py_ast_field_value(root, "name", ""))
        if not attr_name:
            return None
        attrs.append(attr_name)
        root = _py_ast_field_value(root, "obj", None)
    if not _closed_world_is_node(root, _Name):
        return None
    ident = str(_py_ast_field_value(root, "ident", ""))
    if not ident or ident in top_level_func_names:
        return None
    ref = {
        "owning_module": str(owning_module),
        "name": ident,
    }
    if attrs:
        ref["attrs"] = tuple(reversed(attrs))
    return ref


def _export_module_defines_str_default_cells(ast_body) -> bool:
    """Mirror of ``str_default_cells.emit_module_str_default_cells``.

    Runtime ports and freestanding modules define no default cells, so
    their exports never mark a ``str`` default as cell-backed.
    """
    from pcc.frontends.python.py_ast import Assign as _Assign
    from pcc.frontends.python.py_ast import BoolLit as _BoolLit
    from pcc.frontends.python.py_ast import Name as _Name

    for stmt in ast_body:
        if not _closed_world_is_node(stmt, _Assign):
            continue
        value = _py_ast_field_value(stmt, "value", None)
        if not _closed_world_is_node(value, _BoolLit) or not _py_ast_field_value(value, "value", False):
            continue
        for target in _py_ast_field_value(stmt, "targets", ()):
            if (_closed_world_is_node(target, _Name)
                    and _py_ast_field_value(target, "ident", "")
                    in ("__pcc_runtime_port__", "__pcc_freestanding__")):
                return False
    return True


def export_default_cell(functions, owning_module, class_name, function_name, parameter, default, annotation):
    """The cell where a direct call of another module finds an omitted
    default (codegen.default_cells), or None."""
    if default is None or has_machine_form(annotation):
        return None
    return default_cell_symbol(functions, owning_module, class_name, function_name, parameter, default)


def _export_call_sig(args, owning_module=None, top_level_func_names=(), raw_pointer_names=(),
                     str_default_cells=False, exact_machine_int=False, functions=None, class_name="", function_name=""):
    from pcc.frontends.python.py_ast import StrLit as _StrLit

    sig = []
    top_level_func_names = set(top_level_func_names or ())
    for a in args:
        ann = resolve_raw_pointer_annotation(_export_annotation_or_none(a), raw_pointer_names)
        default = _py_ast_field_value(a, "default", None)
        item = {
            "name": _py_ast_field_value(a, "name", ""),
            "kind": _py_ast_field_value(a, "kind", "pos"),
            "annotation": _export_explicit_machine_int_abi_type_descriptor(ann) if exact_machine_int else encode_type(ann),
            "default": default,
            "has_default": _py_ast_field_value(a, "has_default", False),
        }
        default_native_func = _export_default_native_func_ref(
            default,
            owning_module,
            top_level_func_names,
        )
        if default_native_func is not None:
            item["default_native_func"] = default_native_func
        else:
            default_native_global = _export_default_native_global_ref(
                default,
                owning_module,
                top_level_func_names,
            )
            if default_native_global is not None:
                item["default_native_global"] = default_native_global
        if str_default_cells and owning_module and _closed_world_is_node(default, _StrLit):
            # The defining module's cell holds this default's own object.
            item["default_str_cell"] = str(owning_module)
        if functions is not None:
            cell = export_default_cell(functions, owning_module, class_name, function_name, item["name"], default, ann)
            if cell is not None:
                item["default_cell"] = cell
        sig.append(item)
    return tuple(sig)


_EXPORT_DEFAULT_WIRE_KEY = "__pcc_export_default_v1__"


def _export_default_to_wire(expr):
    if expr is None:
        return {_EXPORT_DEFAULT_WIRE_KEY: "absent"}
    from pcc.frontends.python.py_ast import BoolLit as _BoolLit
    from pcc.frontends.python.py_ast import Call as _Call
    from pcc.frontends.python.py_ast import BytesLit as _BytesLit
    from pcc.frontends.python.py_ast import DictExpr as _DictExpr
    from pcc.frontends.python.py_ast import FloatLit as _FloatLit
    from pcc.frontends.python.py_ast import IntLit as _IntLit
    from pcc.frontends.python.py_ast import ListExpr as _ListExpr
    from pcc.frontends.python.py_ast import Attr as _Attr
    from pcc.frontends.python.py_ast import Name as _Name
    from pcc.frontends.python.py_ast import NoneLit as _NoneLit
    from pcc.frontends.python.py_ast import StrLit as _StrLit
    from pcc.frontends.python.py_ast import TupleExpr as _TupleExpr
    from pcc.frontends.python.py_ast import UnaryOp as _UnaryOp

    if isinstance(expr, _Call):
        func = _py_ast_field_value(expr, "func", None)
        args = _py_ast_field_value(expr, "args", ())
        if (
            isinstance(func, _Name)
            and _py_ast_field_value(func, "ident", "") == "__pcc_dataclass_factory_default__"
            and _py_ast_field_value(_py_ast_field_value(expr, "span", None), "file", "") == "<pcc-dataclass-factory>"
            and len(args) == 1
            and not _py_ast_field_value(expr, "kwargs", ())
        ):
            return {_EXPORT_DEFAULT_WIRE_KEY: "dataclass-factory", "factory": _export_default_to_wire(args[0])}
    if isinstance(expr, _NoneLit):
        return {_EXPORT_DEFAULT_WIRE_KEY: "none"}
    if isinstance(expr, _Name):
        return {
            _EXPORT_DEFAULT_WIRE_KEY: "name",
            "ident": str(_py_ast_field_value(expr, "ident", "")),
        }
    if isinstance(expr, _Attr):
        obj_wire = _export_default_to_wire(_py_ast_field_value(expr, "obj", None))
        if not _export_default_wire_is_safe(obj_wire):
            return {_EXPORT_DEFAULT_WIRE_KEY: "complex"}
        return {
            _EXPORT_DEFAULT_WIRE_KEY: "attr",
            "obj": obj_wire,
            "name": str(_py_ast_field_value(expr, "name", "")),
        }
    if isinstance(expr, _UnaryOp):
        operand_wire = _export_default_to_wire(
            _py_ast_field_value(expr, "operand", None)
        )
        if not _export_default_wire_is_safe(operand_wire):
            return {_EXPORT_DEFAULT_WIRE_KEY: "complex"}
        return {
            _EXPORT_DEFAULT_WIRE_KEY: "unary",
            "op": str(_py_ast_field_value(expr, "op", "")),
            "operand": operand_wire,
        }
    if isinstance(expr, _BoolLit):
        return {
            _EXPORT_DEFAULT_WIRE_KEY: "bool",
            "value": bool(_py_ast_field_value(expr, "value", False)),
        }
    if isinstance(expr, _IntLit):
        return {
            _EXPORT_DEFAULT_WIRE_KEY: "int",
            "value": int(_py_ast_field_value(expr, "value", 0)),
        }
    if isinstance(expr, _FloatLit):
        return {
            _EXPORT_DEFAULT_WIRE_KEY: "float",
            "value": float(_py_ast_field_value(expr, "value", 0.0)),
        }
    if isinstance(expr, _StrLit):
        return {
            _EXPORT_DEFAULT_WIRE_KEY: "str",
            "value": str(_py_ast_field_value(expr, "value", "")),
        }
    if isinstance(expr, _BytesLit):
        raw = _py_ast_field_value(expr, "value", b"")
        values = []
        i = 0
        while i < len(raw):
            values.append(int(raw[i]))
            i += 1
        return {
            _EXPORT_DEFAULT_WIRE_KEY: "bytes",
            "value": values,
        }
    if isinstance(expr, _TupleExpr):
        elems = []
        for elem in _py_ast_field_value(expr, "elems", ()):
            elem_wire = _export_default_to_wire(elem)
            if not _export_default_wire_is_safe(elem_wire):
                return {_EXPORT_DEFAULT_WIRE_KEY: "complex"}
            elems.append(elem_wire)
        return {_EXPORT_DEFAULT_WIRE_KEY: "tuple", "elems": elems}
    if isinstance(expr, _ListExpr):
        elems = []
        for elem in _py_ast_field_value(expr, "elems", ()):
            elem_wire = _export_default_to_wire(elem)
            if not _export_default_wire_is_safe(elem_wire):
                return {_EXPORT_DEFAULT_WIRE_KEY: "complex"}
            elems.append(elem_wire)
        return {_EXPORT_DEFAULT_WIRE_KEY: "list", "elems": elems}
    if isinstance(expr, _DictExpr):
        pairs = []
        for key, item in _py_ast_field_value(expr, "pairs", ()):
            key_wire = _export_default_to_wire(key)
            item_wire = _export_default_to_wire(item)
            if not _export_default_wire_is_safe(
                key_wire
            ) or not _export_default_wire_is_safe(item_wire):
                return {_EXPORT_DEFAULT_WIRE_KEY: "complex"}
            pairs.append((key_wire, item_wire))
        return {_EXPORT_DEFAULT_WIRE_KEY: "dict", "pairs": pairs}
    return {_EXPORT_DEFAULT_WIRE_KEY: "complex"}


def _export_default_wire_is_safe(wire) -> bool:
    if not isinstance(wire, dict):
        return False
    kind = wire.get(_EXPORT_DEFAULT_WIRE_KEY)
    if kind == "complex":
        return False
    if kind in ("tuple", "list"):
        for elem in wire.get("elems", ()):
            if not _export_default_wire_is_safe(elem):
                return False
    if kind == "dict":
        for key, item in wire.get("pairs", ()):
            if not _export_default_wire_is_safe(
                key
            ) or not _export_default_wire_is_safe(item):
                return False
    return True


def _export_default_from_wire(wire):
    if not isinstance(wire, dict):
        return None
    kind = wire.get(_EXPORT_DEFAULT_WIRE_KEY)
    if kind == "absent" or kind == "complex":
        return None
    from pcc.frontends.python.py_ast import BoolLit as _BoolLit
    from pcc.frontends.python.py_ast import Call as _Call
    from pcc.frontends.python.py_ast import BoolType as _BoolType
    from pcc.frontends.python.py_ast import BytesLit as _BytesLit
    from pcc.frontends.python.py_ast import BytesType as _BytesType
    from pcc.frontends.python.py_ast import DictExpr as _DictExpr
    from pcc.frontends.python.py_ast import DictType as _DictType
    from pcc.frontends.python.py_ast import DynType as _DynType
    from pcc.frontends.python.py_ast import FloatLit as _FloatLit
    from pcc.frontends.python.py_ast import FloatType as _FloatType
    from pcc.frontends.python.py_ast import IntLit as _IntLit
    from pcc.frontends.python.py_ast import IntType as _IntType
    from pcc.frontends.python.py_ast import ListExpr as _ListExpr
    from pcc.frontends.python.py_ast import ListType as _ListType
    from pcc.frontends.python.py_ast import Attr as _Attr
    from pcc.frontends.python.py_ast import Name as _Name
    from pcc.frontends.python.py_ast import NoneLit as _NoneLit
    from pcc.frontends.python.py_ast import NoneType as _NoneType
    from pcc.frontends.python.py_ast import SourceSpan as _SourceSpan
    from pcc.frontends.python.py_ast import StrLit as _StrLit
    from pcc.frontends.python.py_ast import StrType as _StrType
    from pcc.frontends.python.py_ast import TupleExpr as _TupleExpr
    from pcc.frontends.python.py_ast import TupleType as _TupleType
    from pcc.frontends.python.py_ast import UnaryOp as _UnaryOp

    span = _SourceSpan("<extern-default>", 0, 0, 0, 0)
    if kind == "dataclass-factory":
        factory = _export_default_from_wire(wire.get("factory"))
        # External declarations only need the omission kind: the live method
        # owns its already captured callable, including a complex expression.
        if factory is None:
            factory = _NoneLit(span, _NoneType("None"))
        marker_span = _SourceSpan("<pcc-dataclass-factory>", 0, 0, 0, 0)
        return _Call(marker_span, _DynType("dyn"), _Name(marker_span, _DynType("dyn"), "__pcc_dataclass_factory_default__"), (factory,), ())
    if kind == "name":
        return _Name(span, _DynType("dyn"), str(wire.get("ident", "")))
    if kind == "attr":
        obj = _export_default_from_wire(wire.get("obj"))
        if obj is None:
            return None
        return _Attr(span, _DynType("dyn"), obj, str(wire.get("name", "")))
    if kind == "unary":
        operand = _export_default_from_wire(wire.get("operand"))
        if operand is None:
            return None
        return _UnaryOp(span, _DynType("dyn"), str(wire.get("op", "")), operand)
    if kind == "none":
        return _NoneLit(span, _NoneType("None"))
    if kind == "bool":
        return _BoolLit(span, _BoolType("bool"), bool(wire.get("value", False)))
    if kind == "int":
        return _IntLit(span, _IntType("int"), int(wire.get("value", 0)))
    if kind == "float":
        return _FloatLit(span, _FloatType("float"), float(wire.get("value", 0.0)))
    if kind == "str":
        return _StrLit(span, _StrType("str"), str(wire.get("value", "")))
    if kind == "bytes":
        return _BytesLit(span, _BytesType("bytes"), bytes(wire.get("value", ())))
    if kind == "tuple":
        elems = tuple(_export_default_from_wire(elem) for elem in wire.get("elems", ()))
        elem_types = tuple(getattr(elem, "ty", _DynType("dyn")) for elem in elems)
        return _TupleExpr(span, _TupleType("tuple", elem_types), elems)
    if kind == "list":
        elems = tuple(_export_default_from_wire(elem) for elem in wire.get("elems", ()))
        elem_ty = getattr(elems[0], "ty", _DynType("dyn")) if elems else _DynType("dyn")
        return _ListExpr(span, _ListType("list", elem_ty), elems)
    if kind == "dict":
        pairs = tuple(
            (
                _export_default_from_wire(pair[0]),
                _export_default_from_wire(pair[1]),
            )
            for pair in wire.get("pairs", ())
        )
        if pairs:
            key_ty = getattr(pairs[0][0], "ty", _DynType("dyn"))
            value_ty = getattr(pairs[0][1], "ty", _DynType("dyn"))
        else:
            key_ty = _DynType("dyn")
            value_ty = _DynType("dyn")
        return _DictExpr(span, _DictType("dict", key_ty, value_ty), pairs)
    return None


def _native_export_arg_to_wire(arg):
    out = {}
    default_safe = True
    for key, value in arg.items():
        if key == "default":
            default_wire = _export_default_to_wire(value)
            default_safe = _export_default_wire_is_safe(default_wire)
            out[key] = default_wire
        else:
            out[key] = _native_export_to_wire(value)
    if not default_safe and not (arg.get("default_native_global") or arg.get("default_native_func") or arg.get("default_cell")):
        out["has_default"] = False
    return out


def _native_export_to_wire(value):
    if isinstance(value, dict):
        if (
            "name" in value
            and "kind" in value
            and "annotation" in value
            and "default" in value
            and "has_default" in value
        ):
            return _native_export_arg_to_wire(value)
        # Most of a table is text, which needs no call of its own.
        out = {}
        for key, item in value.items():
            out[str(key)] = item if isinstance(item, str) else _native_export_to_wire(item)
        return out
    if isinstance(value, (tuple, list)):
        out = []
        for item in value:
            out.append(item if isinstance(item, str) else _native_export_to_wire(item))
        return out
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _native_export_from_wire(value):
    if isinstance(value, dict):
        if _EXPORT_DEFAULT_WIRE_KEY in value:
            return _export_default_from_wire(value)
        out = {}
        for key, item in value.items():
            out[key] = _native_export_from_wire(item)
        return out
    if isinstance(value, list):
        return tuple(_native_export_from_wire(item) for item in value)
    return value


def _native_export_from_owned_wire(value):
    """Consume a private JSON tree without rebuilding its dictionaries.

    Only private JSON decoder boundaries in the wire readers supply this tree.
    Its containers have no external aliases or user-defined callbacks. Shared
    caller inputs must continue to use ``_native_export_from_wire``.
    """

    if isinstance(value, dict):
        if _EXPORT_DEFAULT_WIRE_KEY in value:
            return _export_default_from_wire(value)
        for key, item in value.items():
            if isinstance(item, dict) or isinstance(item, list):
                value[key] = _native_export_from_owned_wire(item)
        return value
    if isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, dict) or isinstance(item, list):
                value[index] = _native_export_from_owned_wire(item)
        return tuple(value)
    return value


# Export fields whose strings are names within a module or a class. A method
# called ``copy`` does not refer to the module ``copy``.
_NAME_ONLY_EXPORT_FIELDS = frozenset((
    "attribute_names", "base_names", "class_name", "class_none_defaults", "dataclass_spec",
    "assigned_methods", "descendant_methods", "descendant_moved_fields", "docstring", "export_name",
    "export_names", "field_names", "ident", "inner_moved_fields", "inner_subclass_names", "name",
    "reassigned_methods",
))


def _native_export_from_owned_wire_collect_refs(value, known_modules, seen, out):
    """Consume a plain JSON shard and find its conservative module references.

    Only private tree nodes from the JSON reader enter this path. The final closure
    is published in module_order, independent of the order in which its work
    list discovers references. Default markers become opaque AST nodes, as in
    the compatibility conversion followed by the reference scan.
    """
    if isinstance(value, dict):
        if _EXPORT_DEFAULT_WIRE_KEY in value:
            return _export_default_from_wire(value)
        for key, item in value.items():
            # JSON object keys are always strings.
            if key in known_modules and key not in seen:
                seen.add(key)
                out.append(key)
            if key in _NAME_ONLY_EXPORT_FIELDS:
                if isinstance(item, dict) or isinstance(item, list):
                    value[key] = _native_export_from_owned_wire(item)
            elif isinstance(item, str):
                if item in known_modules and item not in seen:
                    seen.add(item)
                    out.append(item)
            elif isinstance(item, dict) or isinstance(item, list):
                value[key] = _native_export_from_owned_wire_collect_refs(
                    item, known_modules, seen, out,
                )
        return value
    if isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, str):
                if item in known_modules and item not in seen:
                    seen.add(item)
                    out.append(item)
            elif isinstance(item, dict) or isinstance(item, list):
                value[index] = _native_export_from_owned_wire_collect_refs(
                    item, known_modules, seen, out,
                )
        return tuple(value)
    if isinstance(value, str) and value in known_modules and value not in seen:
        seen.add(value)
        out.append(value)
    return value


def _row_module_references(module_exports, known_modules, out):
    """A module's exports, and in OUT the modules that they refer to. The
    names of the exports themselves refer to none: ``ast`` has a class
    ``keyword``."""
    if not isinstance(module_exports, dict):
        return module_exports
    seen = set()
    for name, exported in module_exports.items():
        module_exports[name] = _native_export_from_owned_wire_collect_refs(
            exported, known_modules, seen, out,
        )
    return module_exports


def _native_export_wire_module_references(value, known_modules, out) -> None:
    """Collect conservative module-name references from one decoded shard.

    ``known_modules`` should be a set: every dict key and string in the shard
    is tested against it, and a list made that test linear in the module
    count (about 10 s of the entry module's native frontend worker).
    """

    seen = set(out)
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, dict):
            for key, item in current.items():
                if isinstance(key, str) and key in known_modules:
                    if key not in seen:
                        seen.add(key)
                        out.append(key)
                pending.append(item)
            continue
        if isinstance(current, (list, tuple)):
            for item in current:
                pending.append(item)
            continue
        if isinstance(current, str) and current in known_modules:
            if current not in seen:
                seen.add(current)
                out.append(current)


def _native_export_indexed_module_name(value) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("invalid indexed frontend export module")
    if "\t" in value or "\n" in value or "\r" in value or "\x00" in value:
        raise ValueError("invalid indexed frontend export module")
    return value


def _write_indexed_native_exports_wire(
    path: str,
    native_exports,
    derived_class_map,
    function_object_uses,
    module_dependencies,
    contextual_modules,
    contextual_host_exports,
) -> None:
    """Write one dependency-indexed file without a per-module file graph.

    The last two rows say where the other rows are, so a worker reads the few
    that its module needs. A Stage1 file has 936 modules in 59 MB.
    """

    dependencies = {}
    known_modules = set(native_exports)
    for module_name in native_exports:
        clean_name = _native_export_indexed_module_name(module_name)
        clean_dependencies = []
        for dependency in module_dependencies.get(module_name, ()):
            dependency_name = str(dependency)
            if (
                dependency_name in known_modules
                and dependency_name != clean_name
                and dependency_name not in clean_dependencies
            ):
                clean_dependencies.append(dependency_name)
        dependencies[clean_name] = tuple(clean_dependencies)

    # Preserve the preflight boundary: every metadata conversion must
    # succeed before opening the destination. Retain rendered lines, not
    # their larger temporary JSON-wire trees, during that preflight.
    metadata_rows = (
        ("D", derived_class_map),
        ("F", function_object_uses),
        ("P", dependencies),
        ("C", contextual_modules),
        ("H", contextual_host_exports),
    )
    metadata_lines = []
    for tag, value in metadata_rows:
        metadata_lines.append(tag + "\t" + json.dumps(_native_export_to_wire(value)) + "\n")
    # Bytes: the places count them, and text would change newlines on Windows.
    with open(path, "wb") as stream:
        line = (_NATIVE_EXPORT_INDEXED_SCHEMA + "\n").encode("utf-8")
        stream.write(line)
        position = len(line)
        metadata_places = {}
        for row_line in metadata_lines:
            line = row_line.encode("utf-8")
            stream.write(line)
            metadata_places[row_line[:1]] = [position, len(line)]
            position += len(line)
        row_line = ""
        metadata_lines.clear()
        module_places = {}
        for module_name, exports in native_exports.items():
            clean_name = _native_export_indexed_module_name(module_name)
            line = (
                "M\t"
                + clean_name
                + "\t"
                + json.dumps(_native_export_to_wire(exports))
                + "\n"
            ).encode("utf-8")
            stream.write(line)
            module_places[clean_name] = [position, len(line)]
            position += len(line)
        stream.write(("I\t" + json.dumps([metadata_places, module_places]) + "\n").encode("utf-8"))
        stream.write(_indexed_export_end(position))


def _indexed_export_end(position: int) -> bytes:
    """The last row, of one length: where the row before it begins."""
    digits = str(position)
    return ("E\t" + "0" * (20 - len(digits)) + digits + "\n").encode("utf-8")


class _PlacedExportRows:
    """Rows of an open exports file by module or tag, read when asked for."""

    def __init__(self, stream, places, prefix: str):
        self._stream = stream
        self._places = places
        self._prefix = prefix

    def __contains__(self, name) -> bool:
        return name in self._places

    def __getitem__(self, name) -> str:
        start, size = self._places[name]
        self._stream.seek(start)
        row = self._stream.read(size)
        begins = (self._prefix + name + "\t").encode("utf-8")
        if len(row) != size or not row.startswith(begins) or row.find(b"\n") != size - 1:
            raise ValueError("indexed frontend native export row is not in its place")
        # As ``_indexed_native_export_rows`` keeps them: whole module rows.
        return row[0 if self._prefix else len(begins) : size - 1].decode("utf-8")

    def get(self, name):
        return self[name] if name in self._places else None


def _placed_native_export_rows(stream):
    """``(metadata, modules, module order)`` of an open file, or None for one
    without places."""
    end_size = len(_indexed_export_end(0))
    stream.seek(0, 2)
    end_start = stream.tell() - end_size
    if end_start <= 0:
        return None
    stream.seek(end_start)
    end = stream.read(end_size)
    if not end.startswith(b"E\t") or not end[2:-1].isdigit():
        return None
    start = int(end[2:-1])
    if not 0 < start < end_start:
        return None
    stream.seek(start)
    places = stream.read(end_start - start).decode("utf-8")
    if not places.startswith("I\t"):
        return None
    metadata, modules = json.loads(places[2:])
    return (_PlacedExportRows(stream, metadata, ""), _PlacedExportRows(stream, modules, "M\t"),
            tuple(modules))


def _indexed_native_export_rows(text: str, defer_payloads: bool = False):
    """Index rows without repeated whole-string UTF-8 slicing.

    The module reader can retain intact rows instead of copying every
    module payload. Other consumers keep the payload-string API.
    """

    lines = text.splitlines()
    if not lines or lines[0] != _NATIVE_EXPORT_INDEXED_SCHEMA:
        raise ValueError("invalid indexed frontend native exports file")
    metadata = {}
    module_payloads = {}
    module_order = []
    for line in lines[1:]:
        if not line:
            continue
        first_tab = line.find("\t")
        if first_tab < 0:
            raise ValueError("invalid indexed frontend native export row")
        tag = line[:first_tab]
        if tag == "M":
            second_tab = line.find("\t", first_tab + 1)
            if second_tab < 0:
                raise ValueError(
                    "invalid indexed frontend native export module row"
                )
            module_name = _native_export_indexed_module_name(
                line[first_tab + 1 : second_tab]
            )
            if module_name in module_payloads:
                raise ValueError(
                    "duplicate indexed frontend native export module"
                )
            if defer_payloads:
                module_payloads[module_name] = line
            else:
                module_payloads[module_name] = line[second_tab + 1 :]
            module_order.append(module_name)
        elif tag in ("D", "F", "P", "C", "H"):
            if tag in metadata:
                raise ValueError(
                    "duplicate indexed frontend native export metadata"
                )
            metadata[tag] = line[first_tab + 1 :]
        elif tag not in ("I", "E"):
            raise ValueError("invalid indexed frontend native export row")
    for required in ("D", "F", "P"):
        if required not in metadata:
            raise ValueError(
                "missing indexed frontend native export metadata"
            )
    if not module_order:
        raise ValueError("indexed frontend native exports contain no modules")
    return metadata, module_payloads, tuple(module_order)


_NEEDS_OBJECT_WIRE = ', "needs_object": true'


def own_derived_classes(module_exports, derived_class_map) -> dict:
    """The derived class of each class of one module that has a single one. A
    library class can have any others."""
    result = {}
    for name, info in module_exports.items():
        if isinstance(info, dict) and info.get("kind") == "class" and not info.get(LIBRARY_CLASS):
            derived = derived_class_map.get(name)
            if isinstance(derived, (tuple, list)) and len(derived) == 2 and isinstance(derived[0], str):
                result[name] = (derived[0], derived[1])
    return result


def module_export_view(native_exports, derived_class_map, root_module: str):
    """One reader's selection, without a trace of the program it came from:
    its modules in name order, and the classes derived from its own."""
    modules = {}
    for name in sorted(native_exports):
        modules[name] = native_exports[name]
    return modules, own_derived_classes(modules.get(root_module, {}), derived_class_map)


def indexed_row_exports(row: str) -> dict:
    """One module's exports, from its row."""
    return _load_export_json(_indexed_module_row_payload(row))


def indexed_row_references(row: str, known_modules) -> list:
    """The modules that a reader of this row follows from its exports."""
    referenced = []
    _row_module_references(indexed_row_exports(row), known_modules, referenced)
    return referenced


def indexed_export_rows(path: str, digest):
    """``(rows, digests, derived classes, host surface, surface readers,
    dependencies)`` of an exports file.

    A row holds one module's exports as text. Its digest leaves out which
    functions the program uses as objects; ``note_function_object`` records
    where that matters. The surface readers are the modules that also decode
    the host surface. None for a file without an index.
    """
    with open(path, "r", encoding="utf-8") as stream:
        text = stream.read()
    if not _is_indexed_native_export(text):
        return None
    metadata, rows, module_order = _indexed_native_export_rows(text, True)
    dependencies = _indexed_native_export_metadata(metadata, "P")
    derived_class_map = _indexed_native_export_metadata(metadata, "D")
    digests = {}
    for name in module_order:
        digests[name] = digest(rows[name].replace(_NEEDS_OBJECT_WIRE, ""))
    surface = ""
    readers = ()
    if "C" in metadata:
        readers = _indexed_native_export_metadata(metadata, "C")
    if readers:
        surface = digest(metadata.get("H", ""))
    return rows, digests, derived_class_map, surface, readers, dependencies


def _load_export_json(text: str):
    # The bounded parser accepts complete private objects only. Keep the
    # original text for arrays, floats, large integers and syntax errors.
    payload = _pipeline_ast_wire._try_owned_json_object(text)
    if payload is None:
        return json.loads(text)
    return payload


def _indexed_native_export_metadata(metadata, tag: str):
    try:
        return _native_export_from_owned_wire(_load_export_json(metadata[tag]))
    except Exception as exc:
        raise ValueError(
            "invalid indexed frontend native export metadata"
        ) from exc


def _indexed_module_row_payload(row: str) -> str:
    # The index already verified both delimiters and the module name.
    first_tab = row.find("\t")
    second_tab = row.find("\t", first_tab + 1)
    return row[second_tab + 1 :]


def _read_indexed_native_exports_wire(text: str, root_module: str = ""):
    metadata, module_payloads, module_order = _indexed_native_export_rows(text, True)
    return _indexed_native_export_view(metadata, module_payloads, module_order, root_module)


# A process that forks workers decodes an exports file once for all of them:
# what file that was, and by module its exports and the modules they refer to.
_shared_exports_file = ()
_shared_exports = {}


def _exports_file_identity(path: str) -> tuple:
    state = os.stat(path)
    return (os.path.abspath(path), state.st_ino, state.st_size, state.st_mtime_ns)


def share_native_exports(path: str) -> None:
    """Decode every module of an exports file for the workers that this
    process forks from now on, or forget the last file for the path ""."""
    global _shared_exports_file, _shared_exports

    _shared_exports_file = ()
    _shared_exports = {}
    if not path:
        return
    identity = _exports_file_identity(path)
    decoded = {}
    with open(path, "rb") as stream:
        placed = _placed_native_export_rows(stream)
        if placed is None:
            return
        rows = placed[1]
        known_modules = set(placed[2])
        for module_name in placed[2]:
            referenced = []
            module_exports = _row_module_references(
                _load_export_json(_indexed_module_row_payload(rows[module_name])), known_modules, referenced,
            )
            if isinstance(module_exports, dict):
                decoded[module_name] = (module_exports, referenced)
    _shared_exports_file = identity
    _shared_exports = decoded


def _indexed_native_export_view(metadata, module_payloads, module_order, root_module: str, shared=None):
    """The exports that the module ``root_module`` sees. ``shared`` has
    decoded modules; each is taken out, since its reader may change it."""
    derived_class_map = _indexed_native_export_metadata(metadata, "D")
    function_object_uses = _indexed_native_export_metadata(metadata, "F")
    module_dependencies = _indexed_native_export_metadata(metadata, "P")
    contextual_modules = ()
    if "C" in metadata:
        contextual_modules = _indexed_native_export_metadata(metadata, "C")
    if not isinstance(derived_class_map, dict) or not isinstance(
        module_dependencies, dict
    ):
        raise ValueError("invalid indexed frontend native export metadata")
    if (
        not isinstance(function_object_uses, tuple)
        or not isinstance(contextual_modules, tuple)
    ):
        raise ValueError("invalid indexed frontend native export metadata")

    # Membership sets: the closure walk below tests every dependency and
    # every referenced name against these.
    if not root_module:
        selected = set(module_order)
    else:
        root_module = _native_export_indexed_module_name(root_module)
        if root_module not in module_payloads:
            raise ValueError(
                "indexed frontend native exports missing root module"
            )
        selected = set()

    contextual_host_exports = {}
    if root_module and root_module in contextual_modules:
        if "H" not in metadata:
            raise ValueError("indexed contextual host exports are missing")
        contextual_host_exports = _indexed_native_export_metadata(metadata, "H")
        if not isinstance(contextual_host_exports, dict):
            raise ValueError("invalid indexed contextual host exports")

    pending = []
    if root_module:
        pending.append(root_module)

    decoded = {}
    known_modules = set(module_order)
    while pending:
        module_name = pending.pop()
        if module_name in selected:
            continue
        found = shared.pop(module_name, None) if shared else None
        if found is not None:
            module_exports, referenced = found
        else:
            row = module_payloads.get(module_name)
            if row is None:
                raise ValueError(
                    "indexed frontend native exports reference missing module"
                )
            referenced = []
            try:
                module_exports = _row_module_references(
                    _load_export_json(_indexed_module_row_payload(row)), known_modules, referenced,
                )
            except Exception as exc:
                raise ValueError(
                    "invalid indexed frontend native export module payload"
                ) from exc
        if not isinstance(module_exports, dict):
            raise ValueError(
                "invalid indexed frontend native export module payload"
            )
        decoded[module_name] = module_exports
        selected.add(module_name)
        # The code of the root names what it imports. Of any other module it
        # sees the exports only, and these name the modules of their types
        # and of the bases of their classes.
        dependencies = (
            module_dependencies.get(module_name, ()) if module_name == root_module else ()
        )
        if not isinstance(dependencies, tuple):
            raise ValueError(
                "invalid indexed frontend native export dependencies"
            )
        for dependency in dependencies:
            if not isinstance(dependency, str) or dependency not in known_modules:
                raise ValueError(
                    "invalid indexed frontend native export dependency"
                )
            if dependency not in selected:
                pending.append(dependency)
        if module_name == root_module:
            # Inference asks for the derived class of a class it compiles,
            # never for that of a class it imports.
            for derived in own_derived_classes(module_exports, derived_class_map).values():
                if derived[0] in known_modules and derived[0] not in referenced:
                    referenced.append(derived[0])
        for referenced_name in referenced:
            if referenced_name not in selected:
                pending.append(referenced_name)

    native_exports = {}
    for module_name in module_order:
        selected_module = module_name in selected
        contextual_module = (
            bool(root_module)
            and root_module in contextual_modules
            and module_name in contextual_host_exports
        )
        if not selected_module and not contextual_module:
            continue
        module_exports = decoded.get(module_name) if selected_module else None
        if module_exports is None and selected_module:
            try:
                row = module_payloads[module_name]
                module_exports = _native_export_from_owned_wire(
                    _load_export_json(_indexed_module_row_payload(row))
                )
            except Exception as exc:
                raise ValueError(
                    "invalid indexed frontend native export module payload"
                ) from exc
            if not isinstance(module_exports, dict):
                raise ValueError(
                    "invalid indexed frontend native export module payload"
                )
        if contextual_module:
            surface_exports = contextual_host_exports.get(module_name)
            if not isinstance(surface_exports, dict):
                raise ValueError("invalid indexed contextual host exports")
            if module_exports is None:
                module_exports = surface_exports
            else:
                for export_name, info in surface_exports.items():
                    if export_name not in module_exports:
                        module_exports[export_name] = info
        if not isinstance(module_exports, dict):
            raise ValueError("invalid indexed contextual host exports")
        native_exports[module_name] = module_exports

    return native_exports, derived_class_map, function_object_uses


def _write_native_exports_wire(
    path: str,
    native_exports,
    derived_class_map,
    function_object_uses=(),
    module_dependencies=None,
    contextual_modules=(),
    contextual_host_exports=None,
    library_modules=(),
) -> None:
    # A module's compile reads only its dependencies' exports; subclasses
    # defined downstream reach it through these facts on its own classes.
    annotate_descendant_class_facts(native_exports)
    if library_modules:
        open_library_classes(native_exports, library_modules)
    if module_dependencies is not None:
        _write_indexed_native_exports_wire(
            path,
            native_exports,
            derived_class_map,
            function_object_uses,
            module_dependencies,
            contextual_modules,
            contextual_host_exports or {},
        )
        return
    native_exports_wire = _native_export_to_wire(native_exports)
    derived_class_map_wire = _native_export_to_wire(derived_class_map)
    payload = {
        "schema": _NATIVE_EXPORT_WIRE_SCHEMA,
        "native_exports": native_exports_wire,
        "derived_class_map": derived_class_map_wire,
        "function_object_uses": _native_export_to_wire(function_object_uses),
    }
    text = json.dumps(payload)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _read_native_exports_wire(path: str, include_function_object_uses: bool = False):
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    return _decode_native_exports_wire(text, include_function_object_uses)


def _decode_native_exports_wire(text: str, include_function_object_uses: bool = False):
    """Decode an already-read native-export wire without further file access."""

    if _is_indexed_native_export(text):
        native_exports, derived_class_map, function_object_uses = (
            _read_indexed_native_exports_wire(text)
        )
        if include_function_object_uses:
            return native_exports, derived_class_map, function_object_uses
        return native_exports, derived_class_map
    payload = json.loads(text)
    if payload.get("schema") != _NATIVE_EXPORT_WIRE_SCHEMA:
        raise ValueError("invalid frontend native exports file")
    native_exports = _native_export_from_owned_wire(
        payload.get("native_exports", {})
    )
    derived_class_map = _native_export_from_owned_wire(
        payload.get("derived_class_map", {})
    )
    if include_function_object_uses:
        function_object_uses = _native_export_from_owned_wire(
            payload.get("function_object_uses", ())
        )
        return native_exports, derived_class_map, function_object_uses
    return native_exports, derived_class_map


def _read_native_exports_wire_for_module(path: str, module_name: str):
    """Read the indexed dependency closure for one native codegen worker.

    Legacy v1 inputs remain readable for replay tooling, but current native
    publication always emits the indexed schema and therefore avoids the full
    export graph on the supported normal path.
    """

    with open(path, "rb") as stream:
        try:
            placed = _placed_native_export_rows(stream)
            if placed is not None:
                shared = None
                if _shared_exports and _shared_exports_file == _exports_file_identity(path):
                    shared = _shared_exports
                native_exports, derived_class_map, _uses = _indexed_native_export_view(
                    placed[0], placed[1], placed[2], module_name, shared,
                )
                return native_exports, derived_class_map, None, True
        except ValueError:
            pass  # The reader of the whole file says what is wrong with it.
        stream.seek(0)
        text = stream.read().decode("utf-8")
    return _decode_native_exports_wire_for_module(text, module_name)


def _decode_native_exports_wire_for_module(text: str, module_name: str):
    """Decode one module's export view from an already verified byte snapshot."""

    if _is_indexed_native_export(text):
        # Inference finds the unique classes among these modules itself.
        native_exports, derived_class_map, _uses = (
            _read_indexed_native_exports_wire(text, module_name)
        )
        return native_exports, derived_class_map, None, True
    native_exports, derived_class_map = _decode_native_exports_wire(text)
    from pcc.frontends.python.type_infer import build_unique_external_class_preload

    external_for_root = {}
    for owner_name, exports in native_exports.items():
        if owner_name != module_name:
            external_for_root[owner_name] = exports
    unique_class_preload = build_unique_external_class_preload(
        external_for_root
    )
    return native_exports, derived_class_map, unique_class_preload, False


def _read_native_exports_wire_raw_modules(path: str):
    """Return raw per-module wire dictionaries for action-key hashing."""

    with open(path, "r", encoding="utf-8") as stream:
        text = stream.read()
    if _is_indexed_native_export(text):
        _metadata, module_payloads, module_order = _indexed_native_export_rows(text)
        out = {}
        for module_name in module_order:
            value = json.loads(module_payloads[module_name])
            if not isinstance(value, dict):
                raise ValueError(
                    "invalid indexed frontend native export module payload"
                )
            out[module_name] = value
        return out
    payload = json.loads(text)
    if payload.get("schema") != _NATIVE_EXPORT_WIRE_SCHEMA:
        raise ValueError("invalid frontend native exports file")
    native_exports = payload.get("native_exports")
    if not isinstance(native_exports, dict):
        raise ValueError("invalid frontend native exports file")
    return native_exports


def _export_method_symbol(
    module_name: str,
    class_name: str,
    method_name: str,
    top_level_func_names,
) -> str:
    sanitised_mod = module_symbol_suffix(module_name)
    if class_name + "_" + method_name in top_level_func_names:
        return f"user_{sanitised_mod}_{identifier_symbol(class_name)}__method_{identifier_symbol(method_name)}"
    return f"user_{sanitised_mod}_{identifier_symbol(class_name)}_{identifier_symbol(method_name)}"
