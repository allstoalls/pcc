"""Phase 3 class + method + super() lowering for pcc_py.

This module lives next to :mod:`layer1` and :mod:`layer2` and is invoked
by the top-level :class:`L1CodeGen` when it encounters a
:class:`~pcc.frontends.python.py_ast.ClassDef` at module scope.

Codegen strategy (Phase 3 scope — see python-frontend-plan.md §3):

* Each ClassDef is lowered to:
    1. A **global variable** that holds a ``PyClassObject*``. Name:
       ``.class.<module>.<name>``. Initialized to NULL; populated by the
       module-init function.
    2. A set of LLVM **method functions** — one per ``def`` in the class
       body. Signature: ``PyObject* user_<module>_<Class>_<method>(
         PyObject* self, <unboxed args...>)``.
    3. Contributions to the **module-init function** that:
       - Collect base class pointers from their own globals
       - Collect field names (a global const-char-pointer array)
       - Call ``py_class_new`` with the above plus ``name``
       - Call ``py_class_add_method`` for each method
       - Store the result in the class global.

* ``self.field`` reads:
    - If the field name is declared on the class, we emit
      ``py_instance_get_field(self, <idx>)``.
    - Otherwise fall back to ``py_obj_getattr``.

* ``self.field = value`` stores similarly via
  ``py_instance_set_field`` or ``py_obj_setattr``.

* ``super().method(args)`` lowers to
  ``py_super_lookup(cls_global, <enclosing_class>, "method")`` —
  currently we materialise the method PyObject* and then dispatch via
  a generic call; for Phase 3 single-dispatch single-class hierarchies
  this path is exercised but not fully tested end-to-end. Calling a
  super-resolved method is done through ``py_obj_call`` after wrapping
  self+args into a tuple.

* ``isinstance(x, Cls)`` uses ``py_isinstance`` on the class global.

* ``MyClass(args)`` is lowered by the caller in :mod:`layer1` via the
  Call-handler, which delegates here for construction.

The module exports a single entry point :class:`ClassLowering` that the
L1 codegen instantiates and calls into. Construction is stateful
because it needs access to the enclosing :class:`L1CodeGen`'s builder
and module.
"""

from __future__ import annotations

from pcc.frontends.python.codegen.generator_lowering import emit_function_auto_park_role
from pcc.frontends.python.private_names import mangle_private_name as _mangle_private_name
from pcc.frontends.python.private_names import source_name as _source_name
from pcc.frontends.python import pipeline_memory

import os
import sys
import time
from typing import Optional, cast

from pcc.ir.compat import ir
from pcc.frontends.python.codegen.freestanding_abi_constants import (
    PY_TYPE_BOOL,
    PY_TYPE_BYTES,
    PY_TYPE_CLASS,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.ir.ir import (
    IRBuilder_current_instruction_count,
    IRBuilder_emit_raw,
    IRBuilder_instruction_text_at,
    IRBuilder_next_value,
    IRBuilder_publish_direct_raw_call,
)

from pcc.frontends.python.export_meta import decode_type
from pcc.frontends.python.codegen.class_override_index import (
    CLASS_ATTRIBUTE_NAMES,
    DESCENDANT_METHODS,
    DESCENDANT_MOVED_FIELDS,
    HAS_DESCENDANT,
    build_export_method_overrides,
    build_export_moved_fields,
    build_export_subclassed_classes,
    class_attribute_names,
    value_binding_names,
)
from pcc.frontends.python.codegen.ownership_lowering import bind_captured_parameter, prepare_rebound_object_parameters
from pcc.frontends.python.codegen.local_bound_lowering import prepare_local_boundness
from pcc.frontends.python.codegen.str_default_cells import str_default_cell_expr
from pcc.frontends.python.py_ast import (
    Arg,
    Assign,
    Attr,
    AugAssign,
    BinOp,
    BoolExpr,
    BoolLit,
    BoolType,
    ByteArrayType,
    BytesType,
    Call,
    ClassDef,
    ClassType,
    ComplexType,
    Compare,
    Delete,
    DictType,
    DictExpr,
    DynType,
    Expr,
    ExprStmt,
    FloatLit,
    FloatType,
    For,
    FuncDef,
    FuncType,
    If,
    IfExpr,
    IntLit,
    IntType,
    ListExpr,
    ListType,
    MemoryViewType,
    Module as AstModule,
    module_assigned_attribute_names,
    Name,
    NoneLit,
    NoneType,
    SetType,
    Pass,
    Return,
    SourceSpan,
    StrLit,
    StrType,
    Subscript,
    Try,
    TupleExpr,
    TupleType,
    Type,
    UnaryOp,
    While,
    With,
    RawPointerType,
    ValueArrayType,
)
from pcc.frontends.python.py_ast_contract import PY_AST_FIELD_NAME_OVERRIDES
from pcc.frontends.python.py_ast import assignment_storage_annotation
from pcc.frontends.python.class_body_statements import run_call_parts
from pcc.frontends.python.dataclass_bodies import IMPORTED_CLASS, TYPES_ATTRIBUTE, UNKNOWN
from pcc.frontends.python.method_decorators import (
    implicit_classmethod,
    public_method_name,
)
from pcc.frontends.python.pipeline_closed_world import resolve_class_base_export
from pcc.frontends.python.pipeline_exports import (
    TYPING_COLLECTIONS_ABC_BASES,
    module_import_origins,
    dataclass_field_flags,
    dataclass_kw_only,
    dataclass_marker,
    dataclass_spec_fields,
    dataclass_spec_text,
)
from pcc.frontends.python.pipeline_import_policy import dataclasses_field_binding_names
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.exact_int_lowering import (
    allocate_forced_exact_int_locals,
    bind_forced_exact_int_parameter,
    collect_function_bindings,
    forced_exact_int_local_names,
    mixed_scalar_object_local_names,
)
from pcc.frontends.python.codegen.builtin_exceptions import BUILTIN_CLASS_KINDS, builtin_exc_tag_or_missing
from pcc.frontends.python.codegen.errors import CPythonValueRequired, L1CodegenError
from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_ATTRS
from pcc.frontends.python.codegen.module_name_lowering import module_symbol_suffix
from pcc.frontends.python.symbol_names import identifier_symbol
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.self_module_contracts import L1_CODEGEN_HOST_ATTR_CONTRACT, PY_AST_FIELD_ORDER_CONTRACT, module_for_class_symbol_contract, module_has_contract

_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_DOUBLE = ir.DoubleType()
_VOID = ir.VoidType()
_CSTR = _I8.as_pointer()  # i8*
_PTR = _I8.as_pointer()  # also i8* (opaque)
_METACLASS_CONFLICT = "__pcc_metaclass_conflict__"
_NO_METACLASS_RETURN = "__pcc_no_metaclass_return__"
_AMBIGUOUS_METACLASS_RETURN = "__pcc_ambiguous_metaclass_return__"
_NATIVE_DEFAULT_FUNC_SENTINEL = "__pcc_native_default_func_ref__"
_NATIVE_DEFAULT_GLOBAL_SENTINEL = "__pcc_native_default_global_ref__"
_DATACLASS_FACTORY_DEFAULT_SENTINEL = "__pcc_dataclass_factory_default__"
_DATACLASS_PREPARED_DEFAULTS_OWNER = "<dataclass-defaults-owner>"


def _dataclass_factory_attribute(field_name: str) -> str:
    """The class attribute that keeps a field(init=False) default_factory."""
    return "__pcc_dataclass_factory_" + field_name + "__"


def _classgen_dataclass_factory_default(parent, default):
    """Mark an expanded dataclass field, never an ordinary function default.

    The signature stores the factory identity. The binder invokes it for each
    omitted argument rather than sharing the result of a definition-time call.
    """
    from pcc.frontends.python.pipeline_import_policy import dataclasses_field_binding_names
    from pcc.frontends.python.pipeline_exports import export_dataclass_factory_default
    return export_dataclass_factory_default(default, dataclasses_field_binding_names(parent.ast_module))


def _classgen_bind_method_arg(
    parent,
    boxed_param_names: set[str],
    auto_root_borrowed_params: bool,
    ir_arg: ir.Value,
    ast_arg: Arg,
    ir_ty: ir.Type,
    bind_ty: Type,
) -> bool:
    # This nonescaping helper receives the method's unchanged local owners.
    # Do not capture the enclosing parent in a lexical cell: the actual
    # compiler-owned receiver and all its other accesses remain direct.
    if ast_arg.name not in boxed_param_names:
        return False
    initial = marshal.marshal_to_object(
        parent.builder,
        parent.module,
        parent.runtime,
        ir_arg,
        bind_ty or DynType(name="dyn"),
    )
    bind_captured_parameter(
        parent, ast_arg.name, initial,
        not isinstance(ir_ty, ir.PointerType), auto_root_borrowed_params,
    )
    return True


def _classgen_factory_capture_statement(statement):
    if not _is_ast_node(statement, ExprStmt) or not _is_ast_node(statement.expr, Call):
        return None
    call = statement.expr
    if (
        _is_ast_node(call.func, Name)
        and call.func.ident == "__pcc_dataclass_factory_capture__"
        and call.span.file == "<pcc-dataclass-factory>"
        and len(call.args) == 2
        and _is_ast_node(call.args[0], StrLit)
    ):
        return call
    return None


def _classgen_extern_default_expr(arg: dict, span: SourceSpan):
    ref = arg.get("default_native_func")
    if isinstance(ref, dict):
        owning_module = ref.get("owning_module")
        name = ref.get("name")
        if owning_module and name:
            return Call(
                span=span,
                ty=DynType(name="dyn"),
                func=Name(span, DynType(name="dyn"), _NATIVE_DEFAULT_FUNC_SENTINEL),
                args=(
                    StrLit(span, StrType(name="str"), str(owning_module)),
                    StrLit(span, StrType(name="str"), str(name)),
                ),
                kwargs=(),
            )
    factory = arg.get("default_factory")
    if isinstance(factory, str) and factory:
        # ``field(default_factory=list)`` and friends.  Rebuilding the call
        # here is what lets the importing module omit the field: the formal
        # keeps a default even though the original Call node did not survive
        # the export dictionary.
        marker_span = SourceSpan("<pcc-dataclass-factory>", 0, 0, 0, 0)
        return Call(
            span=marker_span,
            ty=DynType(name="dyn"),
            func=Name(span, DynType(name="dyn"), _DATACLASS_FACTORY_DEFAULT_SENTINEL),
            args=(Name(span, DynType(name="dyn"), factory),),
            kwargs=(),
        )
    gref = arg.get("default_native_global")
    if isinstance(gref, dict):
        owning_module = gref.get("owning_module")
        name = gref.get("name")
        if owning_module and name:
            default_expr = Call(
                span=span,
                ty=decode_type(gref.get("value_ty")) or DynType(name="dyn"),
                func=Name(span, DynType(name="dyn"), _NATIVE_DEFAULT_GLOBAL_SENTINEL),
                args=(
                    StrLit(span, StrType(name="str"), str(owning_module)),
                    StrLit(span, StrType(name="str"), str(name)),
                ),
                kwargs=(),
            )
            for attr_name in gref.get("attrs", ()):
                default_expr = Attr(
                    span=span,
                    ty=DynType(name="dyn"),
                    obj=default_expr,
                    name=str(attr_name),
                )
            return default_expr
    default = arg.get("default")
    cell = str_default_cell_expr(arg.get("default_str_cell"), default, span)
    if cell is not None:
        return cell
    return default


def _classgen_extern_field_names(
    owning_module: str,
    class_name: str,
    field_names: tuple,
) -> tuple:
    if module_has_contract(owning_module, PY_AST_FIELD_ORDER_CONTRACT):
        override_names = PY_AST_FIELD_NAME_OVERRIDES.get(str(class_name))
        if override_names is not None and tuple(field_names) != tuple(override_names):
            return tuple(override_names)
    return tuple(field_names)


def _classgen_class_name_from_info(info) -> str:
    class_name = getattr(info, "export_class_name", None)
    if class_name is not None:
        return str(class_name)
    text = str(getattr(info, "name", ""))
    idx = -1
    i = len(text) - 1
    while i >= 0:
        if text[i] == ".":
            idx = i
            break
        i -= 1
    if idx >= 0:
        return text[idx + 1 :]
    return text


def _classgen_effective_field_names(info) -> tuple:
    fields = tuple(getattr(info, "field_names", ()) or ())
    owning_module = getattr(info, "owning_module", None)
    if not module_has_contract(owning_module, PY_AST_FIELD_ORDER_CONTRACT):
        try:
            global_name = str(info.global_var.name)
        except Exception:
            global_name = ""
        encoded_owner = module_for_class_symbol_contract(
            global_name,
            PY_AST_FIELD_ORDER_CONTRACT,
        )
        if encoded_owner is not None:
            owning_module = encoded_owner
    if module_has_contract(owning_module, PY_AST_FIELD_ORDER_CONTRACT):
        class_name = _classgen_class_name_from_info(info)
        override_names = PY_AST_FIELD_NAME_OVERRIDES.get(str(class_name))
        if override_names is not None:
            return tuple(override_names)
    return fields


_EXTERN_CLASS_DECL_PLAN_CACHE = {}


def _classgen_extern_args(mdesc, span):
    from pcc.frontends.python.py_ast import Arg as _Arg

    call_sig = mdesc.get("call_sig")
    synth_args = []
    if call_sig is not None:
        for arg in call_sig:
            synth_args.append(
                _Arg(
                    name=arg["name"],
                    annotation=decode_type(arg.get("annotation")),
                    default=_classgen_extern_default_expr(arg, span),
                    kind=arg.get("kind", "pos"),
                    has_default=bool(
                        arg.get("default_factory")
                        or arg.get(
                            "has_default",
                            arg.get("default") is not None,
                        )
                    ),
                )
            )
    else:
        for i, ty in enumerate(mdesc["param_types"]):
            synth_args.append(
                _Arg(
                    name=f"arg{i}" if i > 0 else "self",
                    annotation=decode_type(ty),
                    default=None,
                    kind="pos",
                    has_default=False,
                )
            )
    return tuple(synth_args)


def _extern_class_decl_plan(
    owning_module: str,
    class_name: str,
    field_names: tuple,
    methods: tuple,
):
    cache_key = (
        owning_module,
        class_name,
        id(field_names),
        len(field_names),
        id(methods),
        len(methods),
    )
    cached = _EXTERN_CLASS_DECL_PLAN_CACHE.get(cache_key)
    if cached is not None:
        return cached

    from pcc.frontends.python.py_ast import FuncDef as _FuncDef, SourceSpan as _Span

    span = _Span(
        file="<extern>",
        line=0,
        col=0,
        end_line=0,
        end_col=0,
    )
    synth_defs = {}
    method_plans = []
    for mdesc in methods:
        synth_args = _classgen_extern_args(mdesc, span)
        dataclass_args = None
        dataclass_spec = ""
        if mdesc.get("dataclass_init", False):
            dataclass_args = synth_args
            dataclass_spec = mdesc["dataclass_spec"]
        elif "dataclass_fields" in mdesc:
            dataclass_args = _classgen_extern_args(mdesc["dataclass_fields"], span)
            dataclass_spec = mdesc["dataclass_fields"]["dataclass_spec"]
        mname = mdesc["name"]
        return_ty = decode_type(mdesc["return_ty"])
        synth_defs[mname] = _FuncDef(
            span=span,
            name=mname,
            args=synth_args,
            return_ty=return_ty,
            body=(),
            decorators=(),
            is_async=bool(mdesc.get("is_async", False)),
        )
        decoded_param_types = []
        for raw_ty in mdesc["param_types"]:
            decoded_param_types.append(decode_type(raw_ty))
        # A plain bool survives the schema round trip even where type
        # descriptors degrade to dyn under the self-hosted compiler; fall
        # back to the decoded node for schemas written before the field.
        if "returns_none" in mdesc:
            returns_none = bool(mdesc["returns_none"])
        else:
            returns_none = (
                _classgen_type_name(return_ty) in ("None", "NoneType")
                or _is_ast_node(return_ty, NoneType)
            )
        method_plans.append(
            (
                mname,
                mdesc["kind"],
                mdesc.get("box_int_abi", None),
                tuple(decoded_param_types),
                return_ty,
                mdesc.get("symbol")
                or f"user_{owning_module.replace('.', '_').replace('-', '_')}_{class_name}_{mname}",
                returns_none,
                bool(mdesc.get("may_park", False)),
                dataclass_args,
                dataclass_spec,
            )
        )
    cached = (
        _classgen_extern_field_names(
            owning_module,
            class_name,
            field_names,
        ),
        synth_defs,
        tuple(method_plans),
    )
    _EXTERN_CLASS_DECL_PLAN_CACHE[cache_key] = cached
    return cached


def _classgen_log(parent, label: str) -> None:
    if not os.environ.get("PCC_DEBUG_CODEGEN_PHASES"):
        return
    mod_name = parent.ast_module.name or "<module>"
    sys.stderr.write("[pcc.classgen] " + mod_name + ":" + label + "\n")


def _classgen_function_arg_type(fn, index: int, arg) -> Optional[ir.Type]:
    try:
        return arg.type
    except AttributeError:
        pass
    out = None
    try:
        args = fn.function_type.args
        if index < len(args):
            out = args[index]
    except AttributeError:
        pass
    if out is None:
        try:
            args = fn.ftype.args
            if index < len(args):
                out = args[index]
        except AttributeError:
            pass
    if out is not None:
        try:
            arg.type = out
        except Exception:
            pass
    return out


def _classgen_ensure_value_type(value, ty: ir.Type) -> None:
    try:
        _ = value.type
        return
    except AttributeError:
        pass
    try:
        value.type = ty
    except Exception:
        pass


def _classgen_valueclass_payload_ir_type(ty: Type) -> Optional[ir.Type]:
    """Class-gen local mirror of the valueclass payload ABI.

    Calling back through ``parent._valueclass_payload_ir_type`` from this
    module regresses the raw per-module self-compile probe into CPython
    fallback. Keep this tiny mirror local until the L1 host protocol can
    express this helper as a fully typed native host method.
    """
    if not _is_ast_node(ty, ClassType):
        return None
    if not ty.valueclass:
        return None
    if len(ty.fields) == 0:
        return None
    field_ir_types: list[ir.Type] = []
    for _field_name, field_ty in ty.fields:
        field_ir_ty = _classgen_valueclass_field_payload_ir_type(field_ty)
        if field_ir_ty is None:
            return None
        field_ir_types.append(field_ir_ty)
    # Keep this self-host mirror on the same dynamic scaffold constructor as
    # TypeAbiLoweringMixin.  Unsupported field *types* still return None; an
    # otherwise valid valueclass never changes ABI merely at field eight.
    return ir.LiteralStructType(field_ir_types)


def _classgen_valueclass_field_payload_ir_type(field_ty: Type) -> Optional[ir.Type]:
    if _is_ast_node(field_ty, IntType):
        return _I64
    if _is_ast_node(field_ty, FloatType):
        return _DOUBLE
    if _is_ast_node(field_ty, BoolType):
        return _I1
    if _is_ast_node(field_ty, ClassType) and getattr(field_ty, "valueclass", False):
        return _classgen_valueclass_payload_ir_type(field_ty)
    if _is_ast_node(
        field_ty,
        (
            StrType,
            BytesType,
            ByteArrayType,
            MemoryViewType,
            ListType,
            SetType,
            DictType,
            TupleType,
            ClassType,
            NoneType,
            DynType,
            FuncType,
            ComplexType,
        ),
    ):
        return _PTR
    name = _classgen_type_name(field_ty)
    if name in (
        "str",
        "bytes",
        "bytearray",
        "memoryview",
        "list",
        "dict",
        "tuple",
        "None",
        "dyn",
        "Type",
        "complex",
    ):
        return _PTR
    return None


def _classgen_ir_type_is_pointer(ty) -> bool:
    if ty is None:
        return False
    if isinstance(ty, ir.PointerType):
        return True
    # During self-host, LLVM type objects can cross module boundaries and
    # miss the local isinstance() check. Avoid str(ty) here: formatting a
    # foreign type object can raise while compiling stage code.
    try:
        ty.pointee
        return True
    except AttributeError:
        return False


def _classgen_ir_type_is_void(ty) -> bool:
    if ty is None:
        return False
    if isinstance(ty, ir.VoidType):
        return True
    return str(ty) == "void"


def _classgen_ir_types_match(lhs, rhs) -> bool:
    if lhs is None or rhs is None:
        return False
    if lhs is rhs:
        return True
    if _classgen_ir_type_is_pointer(lhs) and _classgen_ir_type_is_pointer(rhs):
        return True
    try:
        lhs_width = lhs.width
        rhs_width = rhs.width
        return lhs_width == rhs_width
    except AttributeError:
        return False


def _classgen_type_name(ty: Type) -> str:
    if ty is None:
        return ""
    name = ty.name
    if name is None:
        return ""
    return name


def _classgen_str_eq(lhs: str, rhs: str) -> bool:
    lhs_text = str(lhs)
    rhs_text = str(rhs)
    if len(lhs_text) != len(rhs_text):
        return False
    i = 0
    while i < len(lhs_text):
        if lhs_text[i] != rhs_text[i]:
            return False
        i += 1
    return True


def _classgen_name_eq(name, expected: str) -> bool:
    if name is None:
        return False
    return _classgen_str_eq(str(name), expected)


def _classgen_name_endswith(name, suffix: str) -> bool:
    if name is None:
        return False
    return str(name).endswith(suffix)


def _classgen_lookup_class_info(classgen, name: str):
    if name is None:
        return None
    try:
        info = classgen.classes.get(name)
    except Exception:
        info = None
    if info is not None:
        return info
    try:
        for key in classgen.classes:
            if key == name or _classgen_str_eq(key, name):
                return classgen.classes[key]
            info = classgen.classes[key]
            info_name = getattr(info, "name", None)
            if info_name == name or (
                info_name is not None and _classgen_str_eq(info_name, name)
            ):
                return info
    except Exception:
        return None
    return None


def _classgen_dict_get_str(mapping, name: str):
    if mapping is None or name is None:
        return None
    try:
        value = mapping.get(name)
    except Exception:
        value = None
    if value is not None:
        return value
    try:
        for key in mapping:
            if key == name or _classgen_str_eq(key, name):
                return mapping[key]
    except Exception:
        return None
    return None


def _classgen_has_dynamic_field_layout(classgen, info) -> bool:
    """A user metaclass can return a class with another instance layout.

    Declaration/export fields remain useful type information, but they do
    not prove indices in that returned class. Imported and inherited classes
    carry the same uncertainty through the existing closed-world exports.
    """
    # A leaf never needs traversal scratch. Export and metaclass facts
    # remain live across calls, including registrations of later bases.
    pending = None
    seen = None
    current = info
    native_table = classgen.parent._native_module_exports
    module_name = classgen.parent.ast_module.name
    metaclass_names = getattr(classgen, "_metaclass_declarations", None)
    while current is not None:
        if current.metaclass_name is not None:
            return True
        owner = current.owning_module or module_name
        name = current.export_class_name or current.name
        owner_exports = native_table.get(owner) if native_table else None
        export = owner_exports.get(name) if owner_exports else None
        if export and export.get("dynamic_field_layout", False):
            return True
        if owner == module_name:
            if metaclass_names is not None:
                if current.name in metaclass_names:
                    return True
            else:
                # A partial lowering context can still supply raw declarations.
                for cd in classgen._class_defs:
                    if cd.name == current.name:
                        for key, value in cd.keywords:
                            if key == "metaclass":
                                return True
        for base in current.bases_ast:
            if _is_ast_node(base, Name):
                parent = classgen.classes.get(base.ident)
                if parent is not None:
                    if pending is None:
                        pending = []
                        seen = {id(info)}
                    # Aliases can register the same class under several names.
                    # Visit each object at most once, even in a wide diamond.
                    key = id(parent)
                    if key not in seen:
                        seen.add(key)
                        pending.append(parent)
        current = pending.pop() if pending else None
    return False


# BaseException's data members, getset descriptors in CPython. An exception
# subclass instance keeps them in its exception state (py_exc_state), so a
# self write of one keeps no fixed slot: it goes through the runtime.
_EXCEPTION_STATE_MEMBERS = ("args", "__cause__", "__context__", "__suppress_context__", "__traceback__")


def _classgen_direct_field_index(classgen, info, name: str):
    if info is None or name is None:
        return None
    if name in _EXCEPTION_STATE_MEMBERS and classgen._class_subclasses_exception(info):
        return None
    if _classgen_has_dynamic_field_layout(classgen, info):
        return None
    fields = _classgen_effective_field_names(info)
    i = 0
    while i < len(fields):
        if _classgen_str_eq(fields[i], name):
            return i
        i += 1
    return None


def _classgen_value_type_or_none(value):
    try:
        return value.type
    except AttributeError:
        return None


def _classgen_arg_type_or_none(args, index: int):
    try:
        arg = args[index]
        return arg.type
    except AttributeError:
        return None
    except IndexError:
        return None


def _classgen_annotation_is_object_param(parent, annotation: Optional[Type]) -> bool:
    if annotation is None:
        return True
    name = _classgen_type_name(annotation)
    if name in (
        "str",
        "bytes",
        "bytearray",
        "memoryview",
        "list",
        "dict",
        "tuple",
        "None",
        "complex",
        "dyn",
        "Type",
        "FuncType",
    ):
        return True
    if _is_ast_node(annotation, (StrType, TupleType, NoneType, DynType, ClassType)):
        return True
    if _is_ast_node(annotation, IntType) or name == "int":
        return name == "int"
    return False


def _classgen_emit_int_literal_fallback(parent, expr):
    try:
        value = expr.value
    except AttributeError:
        return None
    if parent._int_exprs_are_boxed():
        return parent._emit_int_literal_object(int(value))
    return ir.Constant(_I64, int(value))


def _classgen_emit_bool_literal_fallback(parent, expr):
    try:
        value = expr.value
    except AttributeError:
        return None
    return ir.Constant(_I1, 1 if bool(value) else 0)


def _classgen_utf8_byte_values(payload: str) -> list[int]:
    out: list[int] = []
    i = 0
    n = len(payload)
    while i < n:
        cp = ord(payload[i])
        if cp <= 127:
            out.append(cp)
        elif cp <= 2047:
            out.append(192 | (cp >> 6))
            out.append(128 | (cp & 63))
        elif cp <= 65535:
            out.append(224 | (cp >> 12))
            out.append(128 | ((cp >> 6) & 63))
            out.append(128 | (cp & 63))
        else:
            out.append(240 | (cp >> 18))
            out.append(128 | ((cp >> 12) & 63))
            out.append(128 | ((cp >> 6) & 63))
            out.append(128 | (cp & 63))
        i += 1
    return out


def _classgen_emit_str_literal_object(parent, value: str):
    existing = parent._str_obj_pool.get(value)
    if existing is None:
        data = _classgen_utf8_byte_values(value)
        body = data + [0]
        data_ty = ir.ArrayType(_I8, len(body))
        obj_ty = ir.LiteralStructType(
            [
                _I64,
                _I32,
                _I32,
                _I64,
                _I64,
                _I64,
                data_ty,
            ]
        )
        parent._str_counter = parent._str_counter + 1
        gv = ir.GlobalVariable(
            parent.module,
            obj_ty,
            name=".pystr.obj." + str(parent._str_counter),
        )
        gv.linkage = "internal"
        gv.global_constant = False
        gv.initializer = ir.Constant(
            obj_ty,
            [
                ir.Constant(_I64, 1),
                ir.Constant(_I32, 4),
                ir.Constant(_I32, 1),
                ir.Constant(_I64, len(data)),
                ir.Constant(_I64, -1),
                ir.Constant(_I64, -1),
                ir.Constant(data_ty, body),
            ],
        )
        parent._str_obj_pool[value] = gv
        existing = gv
    parent._note_never_gc_object(existing)
    return existing


def _classgen_emit_str_literal_fallback(parent, expr):
    try:
        value = expr.value
    except AttributeError:
        return None
    return _classgen_emit_str_literal_object(parent, value)


def _classgen_emit_none_literal_fallback(parent):
    gv = declare_runtime_global(parent.module, "py_None")
    return parent.builder.load(gv, name="classgen.none")


def _classgen_literal_fallback(parent, expr, annotation: Optional[Type] = None):
    if annotation is not None:
        ann_name = _classgen_type_name(annotation)
        if ann_name == "str":
            return _classgen_emit_str_literal_fallback(parent, expr)
        if _is_ast_node(annotation, StrType):
            return _classgen_emit_str_literal_fallback(parent, expr)
        if ann_name == "int":
            return _classgen_emit_int_literal_fallback(parent, expr)
        if _is_ast_node(annotation, IntType):
            return _classgen_emit_int_literal_fallback(parent, expr)
        if ann_name == "bool":
            return _classgen_emit_bool_literal_fallback(parent, expr)
        if _is_ast_node(annotation, BoolType):
            return _classgen_emit_bool_literal_fallback(parent, expr)
        if ann_name == "None":
            return _classgen_emit_none_literal_fallback(parent)
        if _is_ast_node(annotation, NoneType):
            return _classgen_emit_none_literal_fallback(parent)
    if _is_ast_node(expr, IntLit):
        if parent._int_exprs_are_boxed():
            return parent._emit_int_literal_object(int(expr.value))
        return ir.Constant(_I64, int(expr.value))
    if _is_ast_node(expr, BoolLit):
        return ir.Constant(_I1, 1 if bool(expr.value) else 0)
    if _is_ast_node(expr, StrLit):
        return _classgen_emit_str_literal_object(parent, expr.value)
    if _is_ast_node(expr, NoneLit):
        return _classgen_emit_none_literal_fallback(parent)
    try:
        ty = expr.ty
    except AttributeError:
        return None
    name = _classgen_type_name(ty)
    if name == "str":
        return _classgen_emit_str_literal_fallback(parent, expr)
    if _is_ast_node(ty, StrType):
        return _classgen_emit_str_literal_fallback(parent, expr)
    if name == "int":
        return _classgen_emit_int_literal_fallback(parent, expr)
    if _is_ast_node(ty, IntType):
        return _classgen_emit_int_literal_fallback(parent, expr)
    if name == "bool":
        return _classgen_emit_bool_literal_fallback(parent, expr)
    if _is_ast_node(ty, BoolType):
        return _classgen_emit_bool_literal_fallback(parent, expr)
    if name == "None":
        return _classgen_emit_none_literal_fallback(parent)
    if _is_ast_node(ty, NoneType):
        return _classgen_emit_none_literal_fallback(parent)
    return None


def _classgen_emit_container_literal_fallback(parent, expr):
    def expr_ty(node):
        try:
            return node.ty
        except AttributeError:
            return DynType(name="dyn")

    def emit_obj(node):
        raw = _classgen_emit_arg_expr(parent, node)
        raw_ty = _classgen_value_type_or_none(raw)
        if _classgen_value_is_null(raw):
            ident = getattr(node, "ident", None)
            if ident is not None:
                recovered = _classgen_current_name_load(
                    parent,
                    ident,
                    raw_ty,
                    expr_ty(node),
                )
                if recovered is not None:
                    return recovered
            return raw
        if _classgen_ir_type_is_pointer(raw_ty):
            return raw
        return marshal.marshal_to_object(
            parent.builder,
            parent.module,
            parent.runtime,
            raw,
            expr_ty(node),
        )

    kind = _node_kind_name(expr)
    if isinstance(expr, ListExpr) or _classgen_str_eq(kind, "ListExpr"):
        n = len(expr.elems)
        out = parent.builder.call(
            parent.runtime["py_list_new"],
            [ir.Constant(_I64, n)],
            name=parent._fresh("classgen.list"),
        )
        idx = 0
        while idx < n:
            elem = expr.elems[idx]
            elem_obj = emit_obj(elem)
            parent.builder.call(
                parent.runtime["py_list_append"],
                [out, elem_obj],
            )
            idx += 1
        return out
    if isinstance(expr, TupleExpr) or _classgen_str_eq(kind, "TupleExpr"):
        n = len(expr.elems)
        out = parent.builder.call(
            parent.runtime["py_tuple_new"],
            [ir.Constant(_I64, n)],
            name=parent._fresh("classgen.tuple"),
        )
        idx = 0
        while idx < n:
            elem = expr.elems[idx]
            elem_obj = emit_obj(elem)
            parent.builder.call(
                parent.runtime["py_tuple_set_item"],
                [out, ir.Constant(_I64, idx), elem_obj],
            )
            idx += 1
        return out
    if isinstance(expr, DictExpr) or _classgen_str_eq(kind, "DictExpr"):
        out = parent.builder.call(
            parent.runtime["py_dict_new"],
            [],
            name=parent._fresh("classgen.dict"),
        )
        idx = 0
        n = len(expr.pairs)
        while idx < n:
            key_expr, val_expr = expr.pairs[idx]
            key_obj = emit_obj(key_expr)
            val_obj = emit_obj(val_expr)
            parent.builder.call(
                parent.runtime["py_dict_set"],
                [out, key_obj, val_obj],
            )
            idx += 1
        return out
    return None


def _classgen_i32_index_constant(idx: int) -> ir.Constant:
    if idx == 0:
        return ir.Constant(_I32, 0)
    if idx == 1:
        return ir.Constant(_I32, 1)
    if idx == 2:
        return ir.Constant(_I32, 2)
    if idx == 3:
        return ir.Constant(_I32, 3)
    if idx == 4:
        return ir.Constant(_I32, 4)
    if idx == 5:
        return ir.Constant(_I32, 5)
    if idx == 6:
        return ir.Constant(_I32, 6)
    if idx == 7:
        return ir.Constant(_I32, 7)
    return ir.Constant(_I32, idx)


def _classgen_expr_has_func(expr) -> bool:
    try:
        func = expr.func
    except AttributeError:
        return _classgen_str_eq(_node_kind_name(expr), "Call")
    return func is not None


def _classgen_emit_dynamic_attr_value(
    parent,
    expr,
    expected_ir_ty=None,
    annotation: Optional[Type] = None,
):
    kind = _node_kind_name(expr)
    if not _classgen_str_eq(kind, "Attr"):
        return None
    obj = expr.obj
    attr_name = expr.name
    if _classgen_str_eq(_node_kind_name(obj), "Name"):
        obj_ident = obj.ident
    else:
        obj_ident = ""
    if getattr(parent, "_native_module_exports", None) is not None:
        native_export = parent._native_module_expr_export_info(obj, attr_name)
        if native_export is not None:
            exact_value = parent._emit_expr(expr)
            return _classgen_maybe_unbox_recovered_arg(
                parent,
                exact_value,
                expected_ir_ty,
                annotation,
            )
    if obj_ident:
        env = getattr(parent, "env", None)
        slot = _classgen_dict_get_str(env, obj_ident)
        storage_ir_ty = None
        if slot is not None:
            try:
                storage_ir_ty = slot[1]
            except (IndexError, TypeError):
                storage_ir_ty = None
        if (
            storage_ir_ty is not None
            and not _classgen_ir_type_is_pointer(storage_ir_ty)
        ):
            try:
                exact_value = parent._emit_expr(expr)
            except Exception:
                exact_value = None
            exact_ir_ty = _classgen_value_type_or_none(exact_value)
            if (
                exact_ir_ty is not None
                and not _classgen_value_is_null(exact_value)
            ):
                return exact_value
    obj_val = None
    if obj_ident:
        obj_val = _classgen_current_name_load(parent, obj_ident, _PTR, None)
    if obj_val is None:
        if obj_ident:
            obj_val = parent._emit_name(obj)
        else:
            obj_val = parent._emit_expr(obj)
    attr_ptr = _classgen_attr_name_ptr(parent, attr_name)
    raw = IRBuilder_next_value(parent.builder, "classgen.arg." + attr_name, _PTR)
    obj_ref_text = _classgen_value_ref_text(obj_val)
    attr_ref_text = _classgen_value_ref_text(attr_ptr)
    record = IRBuilder_emit_raw(
        parent.builder,
        str(raw)
        + " = call ptr (ptr, ptr) @py_obj_getattr(ptr "
        + obj_ref_text
        + ", ptr "
        + attr_ref_text
        + ")",
    )
    IRBuilder_publish_direct_raw_call(
        parent.builder,
        record,
        str(raw),
        _PTR,
        "@py_obj_getattr",
        ("ptr", "ptr"),
        (obj_ref_text, attr_ref_text),
    )
    parent._emit_attribute_error_if_null(
        raw,
        attr_name,
        getattr(expr, "span", None),
    )
    return _classgen_maybe_unbox_recovered_arg(
        parent,
        raw,
        expected_ir_ty,
        annotation,
    )


def _classgen_attr_name_ptr(parent, name: str) -> ir.Value:
    stable_name: str = name
    attr_pool: dict[str, ir.GlobalVariable] = parent._attr_pool
    module: ir.Module = parent.module
    existing = attr_pool.get(stable_name)
    if existing is None:
        data = _classgen_utf8_byte_values(stable_name) + [0]
        arr_ty = ir.ArrayType(_I8, len(data))
        sym = ".pyattr." + identifier_symbol(stable_name)
        if sym in module.globals:
            sym = ".pyattr." + identifier_symbol(stable_name) + "." + str(len(attr_pool))
        gv = ir.GlobalVariable(module, arr_ty, name=sym)
        gv.linkage = "internal"
        gv.global_constant = True
        gv.initializer = ir.Constant(arr_ty, data)
        attr_pool[stable_name] = gv
        existing = gv
        name_text = sym
    else:
        typed_existing: ir.GlobalVariable = existing
        name_text = typed_existing.name
    expr = (
        "getelementptr inbounds ("
        + str(existing.value_type)
        + ", "
        + str(existing.type)
        + " @"
        + name_text
        + ", i32 0, i32 0)"
    )
    return ir.Value(ir.PointerType(_I8), expr)


def _classgen_emit_arg_expr(parent, expr, annotation: Optional[Type] = None):
    kind = _node_kind_name(expr)
    if _classgen_str_eq(kind, "Attr"):
        attr_value = _classgen_emit_dynamic_attr_value(parent, expr, None, annotation)
        if attr_value is not None:
            return attr_value
        classgen = getattr(parent, "class_lowering", None)
        if classgen is not None:
            recovered_attr = _classgen_recover_attr_value(
                classgen,
                parent,
                expr,
                None,
                annotation,
            )
            if recovered_attr is not None:
                return recovered_attr
    if _classgen_str_eq(kind, "ListExpr"):
        container_fallback = _classgen_emit_container_literal_fallback(parent, expr)
        if container_fallback is not None:
            return container_fallback
    if _classgen_str_eq(kind, "TupleExpr"):
        container_fallback = _classgen_emit_container_literal_fallback(parent, expr)
        if container_fallback is not None:
            return container_fallback
    if _classgen_str_eq(kind, "DictExpr"):
        container_fallback = _classgen_emit_container_literal_fallback(parent, expr)
        if container_fallback is not None:
            return container_fallback
    if _is_ast_node(expr, ListExpr):
        container_fallback = _classgen_emit_container_literal_fallback(parent, expr)
        if container_fallback is not None:
            return container_fallback
    if _is_ast_node(expr, TupleExpr):
        container_fallback = _classgen_emit_container_literal_fallback(parent, expr)
        if container_fallback is not None:
            return container_fallback
    if _is_ast_node(expr, DictExpr):
        container_fallback = _classgen_emit_container_literal_fallback(parent, expr)
        if container_fallback is not None:
            return container_fallback

    is_attr_expr = False
    try:
        _obj = expr.obj
        _name = expr.name
    except AttributeError:
        pass
    else:
        if _obj is not None and _name is not None:
            is_attr_expr = True
    try:
        value = parent._emit_expr(expr)
    except Exception:
        if is_attr_expr:
            return ir.Value(_PTR, "null")
        raise
    if _classgen_value_type_or_none(value) is not None:
        if not _classgen_value_is_null(value):
            return value
        fallback = _classgen_literal_fallback(parent, expr, annotation)
        if fallback is not None:
            return fallback
        container_fallback = _classgen_emit_container_literal_fallback(parent, expr)
        if container_fallback is not None:
            return container_fallback
        return value
    fallback = _classgen_literal_fallback(parent, expr, annotation)
    if fallback is not None:
        return fallback
    container_fallback = _classgen_emit_container_literal_fallback(parent, expr)
    if container_fallback is not None:
        return container_fallback
    return value


def _classgen_builder_call(builder, fn, args):
    n_args = len(args)
    if n_args == 0:
        return builder.call(fn, ())
    if n_args == 1:
        return builder.call(fn, (args[0],))
    if n_args == 2:
        return builder.call(fn, (args[0], args[1]))
    if n_args == 3:
        return builder.call(fn, (args[0], args[1], args[2]))
    if n_args == 4:
        return builder.call(fn, (args[0], args[1], args[2], args[3]))
    if n_args == 5:
        return builder.call(fn, (args[0], args[1], args[2], args[3], args[4]))
    if n_args == 6:
        return builder.call(
            fn,
            (args[0], args[1], args[2], args[3], args[4], args[5]),
        )
    if n_args == 7:
        return builder.call(
            fn,
            (args[0], args[1], args[2], args[3], args[4], args[5], args[6]),
        )
    return builder.call(fn, args)


def _classgen_fn_type_or_none(fn):
    fty = getattr(fn, "ftype", None)
    if fty is not None:
        return fty
    fty = getattr(fn, "function_type", None)
    if fty is not None:
        return fty
    ty = getattr(fn, "type", None)
    pointee = getattr(ty, "pointee", None)
    if pointee is not None and getattr(pointee, "return_type", None) is not None:
        return pointee
    return None


def _classgen_fn_ref(fn) -> str:
    name = getattr(fn, "name", None)
    if name is not None:
        return "@" + name
    return str(fn)


def _classgen_ir_type_text_or_ptr(ty) -> str:
    if ty is None:
        return "ptr"
    if not ty:
        return "ptr"
    text = str(ty)
    if not text:
        return "ptr"
    return text


def _classgen_value_ref_text(value) -> str:
    ref = getattr(value, "_ref", None)
    if ref:
        ref_text = str(ref)
        if ref_text == "null":
            ty = getattr(value, "type", None)
            ty_text = _classgen_ir_type_text_or_ptr(ty)
            if ty_text == "i1":
                return "false"
            if len(ty_text) > 1 and ty_text[0] == "i" and ty_text[1:].isdigit():
                return "0"
        return ref_text
    index = getattr(value, "index", None)
    if index is not None:
        return "%." + str(index + 1)
    text = str(value)
    if text == "null":
        ty = getattr(value, "type", None)
        ty_text = _classgen_ir_type_text_or_ptr(ty)
        if ty_text == "i1":
            return "false"
        if len(ty_text) > 1 and ty_text[0] == "i" and ty_text[1:].isdigit():
            return "0"
    if text:
        return text
    return "null"


def _classgen_ref_text_is_null(ref_text: str) -> bool:
    text = ref_text.strip()
    return text == "null" or text.endswith(" null")


def _classgen_bool_literal_ref_text(expr, expected_ir_ty) -> str:
    if _classgen_ir_type_text_or_ptr(expected_ir_ty) != "i1":
        return ""
    try:
        value = expr.value
    except AttributeError:
        return ""
    if _is_ast_node(expr, BoolLit):
        return "true" if bool(value) else "false"
    if _classgen_str_eq(_node_kind_name(expr), "BoolLit"):
        return "true" if bool(value) else "false"
    try:
        ty = expr.ty
    except AttributeError:
        return ""
    if _classgen_type_name(ty) == "bool" or _is_ast_node(ty, BoolType):
        return "true" if bool(value) else "false"
    return ""


def _classgen_value_is_null(value) -> bool:
    return _classgen_ref_text_is_null(_classgen_value_ref_text(value))


def _classgen_current_param_ref_text(parent, ident: str) -> str:
    fd = getattr(parent, "current_func_def", None)
    if fd is None:
        return ""
    runtime_args = fd.args
    runtime_index = 0
    i = 0
    while i < len(runtime_args):
        arg = runtime_args[i]
        if arg.name != "":
            if arg.name == ident:
                return "%." + str(runtime_index + 1)
            runtime_index += 1
        i += 1
    return ""


def _classgen_maybe_unbox_recovered_arg(
    parent,
    value,
    expected_ir_ty,
    annotation: Optional[Type],
):
    if value is None:
        return None
    if expected_ir_ty is None:
        return value
    value_ty = _classgen_value_type_or_none(value)
    if (
        expected_ir_ty is not None
        and not _classgen_ir_type_is_pointer(expected_ir_ty)
        and _classgen_ir_type_is_pointer(value_ty)
    ):
        target_ty = annotation
        if target_ty is None:
            expected_text = str(expected_ir_ty)
            if expected_text == "i64":
                target_ty = IntType(name="int")
            elif expected_text == "i1":
                target_ty = BoolType(name="bool")
        if target_ty is None:
            return value
        return marshal.marshal_from_object(
            parent.builder,
            parent.module,
            parent.runtime,
            value,
            target_ty,
        )
    return value


def _classgen_current_name_load(
    parent,
    ident: str,
    expected_ir_ty=None,
    annotation: Optional[Type] = None,
):
    env = parent.env
    if env is not None and ident in env:
        slot = env.get(ident)
        if slot is not None and len(slot) > 0:
            alloca = slot[0]
            if alloca is not None:
                value = parent.builder.load(alloca, name="classgen.arg." + ident)
                if expected_ir_ty is None or expected_ir_ty is _PTR:
                    return value
                return _classgen_maybe_unbox_recovered_arg(
                    parent,
                    value,
                    expected_ir_ty,
                    annotation,
                )
    module_globals = parent._module_globals
    if module_globals is not None and ident in module_globals:
        slot = module_globals.get(ident)
        if slot is not None and len(slot) > 0:
            gv = slot[0]
            if gv is not None:
                value = parent.builder.load(gv, name="classgen.arg." + ident)
                if expected_ir_ty is None or expected_ir_ty is _PTR:
                    return value
                return _classgen_maybe_unbox_recovered_arg(
                    parent,
                    value,
                    expected_ir_ty,
                    annotation,
                )
    return None


def _classgen_recover_attr_value(
    classgen,
    parent,
    expr,
    expected_ir_ty=None,
    annotation: Optional[Type] = None,
):
    kind = _node_kind_name(expr)
    if not _classgen_str_eq(kind, "Attr"):
        return None
    obj = expr.obj
    attr_name = expr.name
    if _classgen_str_eq(_node_kind_name(obj), "Name"):
        obj_ident = obj.ident
    else:
        obj_ident = ""
    if not obj_ident:
        return None
    info = None
    if obj_ident == "self" or obj_ident == "cls":
        info = getattr(parent, "current_class", None)
    else:
        env = getattr(parent, "env", None)
        if env is not None:
            slot = _classgen_dict_get_str(env, obj_ident)
            if slot is not None:
                try:
                    declared_ty = slot[2]
                except (IndexError, TypeError):
                    declared_ty = None
                if declared_ty is not None:
                    try:
                        declared_name = parent._class_hint_from_annotation(declared_ty)
                    except Exception:
                        declared_name = None
                    if declared_name is None:
                        declared_name = _classgen_type_name(declared_ty)
                    if declared_name is not None:
                        info = _classgen_lookup_class_info(classgen, declared_name)
        hint = None
        if info is None:
            env_class_hint = getattr(parent, "env_class_hint", None)
            hint = _classgen_dict_get_str(env_class_hint, obj_ident)
            if hint is not None:
                info = _classgen_lookup_class_info(classgen, hint)
        if info is None:
            try:
                hint = parent._class_hint_for_expr(obj)
            except Exception:
                hint = None
            if hint is None:
                env_class_hint = getattr(parent, "env_class_hint", None)
                if env_class_hint is not None:
                    hint = _classgen_dict_get_str(env_class_hint, obj_ident)
            if hint is not None:
                info = _classgen_lookup_class_info(classgen, hint)
        if info is None:
            info = _classgen_local_assignment_class_info(classgen, parent, obj_ident)
    if info is not None:
        idx = _classgen_direct_field_index(classgen, info, attr_name)
        if idx is not None and not classgen.field_slot_is_stable(
                info, classgen.private_field_key(attr_name), idx):
            idx = None
        if idx is None:
            idx = classgen.lookup_field_index(info, attr_name)
        if idx is not None:
            self_val = _classgen_current_name_load(parent, obj_ident, _PTR, None)
            if self_val is None:
                try:
                    self_val = parent._emit_expr(obj)
                except Exception:
                    return None
            raw = classgen.emit_declared_field_load(
                attr_name, idx, self_val, parent._receiver_class_is_proven(obj),
                "classgen.arg." + attr_name,
            )
            parent._emit_attribute_error_if_null(raw, attr_name, expr.span)
            return _classgen_maybe_unbox_recovered_arg(
                parent,
                raw,
                expected_ir_ty,
                annotation,
            )
    return _classgen_emit_dynamic_attr_value(parent, expr, expected_ir_ty, annotation)


def _classgen_local_assignment_class_info(classgen, parent, ident: str):
    fd = getattr(parent, "current_func_def", None)
    if fd is None:
        return None
    found = None
    work = [getattr(fd, "body", ())]
    while work:
        body = work.pop()
        i = 0
        while i < len(body):
            stmt = body[i]
            targets = getattr(stmt, "targets", ())
            for target in targets:
                try:
                    target_ident = target.ident
                except AttributeError:
                    target_ident = None
                target_matches = False
                if target_ident is not None:
                    target_text = str(target_ident)
                    ident_text = str(ident)
                    if len(target_text) == len(ident_text):
                        target_matches = True
                        text_i = 0
                        while text_i < len(target_text):
                            if target_text[text_i] != ident_text[text_i]:
                                target_matches = False
                                break
                            text_i += 1
                if target_matches:
                    try:
                        value = stmt.value
                    except AttributeError:
                        value = None
                    hint = _classgen_expr_class_hint(classgen, parent, value)
                    if hint is not None:
                        found = _classgen_lookup_class_info(classgen, hint)
            child = getattr(stmt, "body", ())
            if child:
                work.append(child)
            child = getattr(stmt, "else_body", ())
            if child:
                work.append(child)
            child = getattr(stmt, "finally_body", ())
            if child:
                work.append(child)
            handlers = getattr(stmt, "handlers", ())
            h_i = 0
            while h_i < len(handlers):
                handler = handlers[h_i]
                child = getattr(handler, "body", ())
                if child:
                    work.append(child)
                h_i += 1
            i += 1
    return found


def _classgen_expr_class_hint(classgen, parent, expr):
    if expr is None:
        return None
    try:
        func = expr.func
    except AttributeError:
        return None
    try:
        callee = func.ident
    except AttributeError:
        callee = None
    if callee is not None and callee in classgen.classes:
        return callee
    try:
        method_name = func.name
        receiver_expr = func.obj
    except AttributeError:
        return None
    receiver_hint = None
    try:
        receiver_ident = receiver_expr.ident
    except AttributeError:
        receiver_ident = None
    if receiver_ident == "self" or receiver_ident == "cls":
        cur = getattr(parent, "current_class", None)
        if cur is not None:
            receiver_hint = cur.name
    if receiver_hint is None:
        try:
            receiver_hint = parent._class_hint_for_expr(receiver_expr)
        except Exception:
            receiver_hint = None
    if receiver_hint is None:
        return None
    direct_info = _classgen_lookup_class_info(classgen, receiver_hint)
    direct_hint = _classgen_method_return_hint_from_info(
        classgen,
        parent,
        direct_info,
        method_name,
    )
    if direct_hint is not None:
        return direct_hint
    method_info = parent._resolve_method_mro(receiver_hint, method_name)
    if method_info is None:
        return None
    method_owner_name = getattr(method_info, "name", None)
    if method_owner_name is None:
        return None
    method_fd = classgen._find_method_def(method_owner_name, method_name)
    if method_fd is None:
        return None
    try:
        ret_hint = parent._class_hint_from_annotation(method_fd.return_ty)
    except Exception:
        ret_hint = None
    if ret_hint is not None:
        return ret_hint
    return None


def _classgen_method_return_hint_from_info(classgen, parent, info, method_name: str):
    if info is None:
        return None
    method_defs = getattr(info, "method_defs", ())
    i = 0
    while i < len(method_defs):
        pair = method_defs[i]
        name = pair[0]
        if name == method_name:
            fd = pair[1]
            try:
                ret_hint = parent._class_hint_from_annotation(fd.return_ty)
            except Exception:
                ret_hint = None
            if ret_hint is not None:
                return ret_hint
            ret_name = getattr(fd.return_ty, "name", None)
            if ret_name in classgen.classes:
                return ret_name
        i += 1
    return None


def _classgen_recover_method_call_arg(
    classgen,
    parent,
    expr,
    expected_ir_ty=None,
    annotation: Optional[Type] = None,
):
    start_index = IRBuilder_current_instruction_count(parent.builder)
    value = _classgen_emit_arg_expr(parent, expr, annotation)
    if _classgen_value_is_null(value):
        ident = getattr(expr, "ident", None)
        if ident is not None:
            recovered = _classgen_current_name_load(
                parent,
                ident,
                expected_ir_ty,
                annotation,
            )
            if recovered is not None:
                value = recovered
        elif getattr(expr, "obj", None) is not None and getattr(expr, "name", None):
            recovered = _classgen_recover_attr_value(
                classgen,
                parent,
                expr,
                expected_ir_ty,
                annotation,
            )
            if recovered is not None:
                value = recovered
    value_ty = _classgen_value_type_or_none(value)
    expected_is_object = expected_ir_ty is not None and _classgen_ir_type_is_pointer(
        expected_ir_ty
    )
    if (
        expected_is_object
        and value_ty is not None
        and not _classgen_ir_type_is_pointer(value_ty)
    ):
        value = marshal.marshal_to_object(
            parent.builder,
            parent.module,
            parent.runtime,
            value,
            expr.ty,
        )
    else:
        value = _classgen_maybe_unbox_recovered_arg(
            parent,
            value,
            expected_ir_ty,
            annotation,
        )
    if _classgen_value_is_null(value):
        recent_ref = _classgen_recent_value_ref_text(parent.builder, start_index)
        if recent_ref:
            value_ty = expected_ir_ty if expected_ir_ty is not None else _PTR
            value = ir.Value(value_ty, recent_ref)
    return value


def _classgen_recover_self_method_call_value(
    classgen,
    parent,
    expr,
    expected_ir_ty=None,
    annotation: Optional[Type] = None,
):
    func = getattr(expr, "func", None)
    method_name = getattr(func, "name", "")
    obj = getattr(func, "obj", None)
    obj_ident = getattr(obj, "ident", "")
    if not method_name or (obj_ident != "self" and obj_ident != "cls"):
        return None
    info = getattr(parent, "current_class", None)
    if info is None:
        return None
    method_fn = info.methods.get(method_name)
    if method_fn is None:
        return None
    self_val = _classgen_current_name_load(parent, obj_ident, _PTR, None)
    if self_val is None:
        return None
    method_ast = classgen._find_method_def(info.name, method_name)
    declared = [a for a in (method_ast.args[1:] if method_ast else ()) if a.name != ""]
    call_args = [self_val]
    fn_args = getattr(method_fn, "args", ())
    expr_args = getattr(expr, "args", ())
    i = 0
    while i < len(expr_args):
        arg_expr = expr_args[i]
        arg_ann = None
        if i < len(declared):
            arg_ann = declared[i].annotation
        arg_expected_ir_ty = None
        param_index = i + 1
        if param_index < len(fn_args):
            arg_expected_ir_ty = _classgen_arg_type_or_none(fn_args, param_index)
        value = _classgen_recover_method_call_arg(
            classgen,
            parent,
            arg_expr,
            arg_expected_ir_ty,
            arg_ann,
        )
        call_args.append(value)
        i += 1
    value = _classgen_builder_call(parent.builder, method_fn, call_args)
    return _classgen_maybe_unbox_recovered_arg(
        parent,
        value,
        expected_ir_ty,
        annotation,
    )


def _classgen_recover_call_value(
    classgen,
    parent,
    expr,
    expected_ir_ty=None,
    annotation: Optional[Type] = None,
):
    try:
        func = expr.func
    except AttributeError:
        return None
    recovered = _classgen_recover_self_method_call_value(
        classgen,
        parent,
        expr,
        expected_ir_ty,
        annotation,
    )
    if recovered is not None:
        return recovered
    try:
        if getattr(func, "obj", None) is not None and getattr(func, "name", None):
            value = parent._emit_method_call(expr)
        else:
            value = parent._emit_call(expr)
    except Exception:
        return None
    return _classgen_maybe_unbox_recovered_arg(
        parent,
        value,
        expected_ir_ty,
        annotation,
    )


def _classgen_recent_value_ref_text(builder, start_index: int) -> str:
    count = IRBuilder_current_instruction_count(builder)
    i = count - 1
    while i >= start_index:
        line = IRBuilder_instruction_text_at(builder, i)
        eq = line.find(" = ")
        if eq > 0 and line.startswith("%"):
            return line[:eq]
        i -= 1
    return ""


def _classgen_recent_attr_call_matches(builder, start_index: int, ref: str) -> bool:
    if not ref:
        return False
    count = IRBuilder_current_instruction_count(builder)
    i = start_index
    prefix = ref + " = "
    while i < count:
        line = IRBuilder_instruction_text_at(builder, i)
        if line.startswith(prefix):
            if ("py_instance_get_field" in line or "py_obj_getattr" in line
                    or "py_obj_get_declared_field" in line):
                return True
        i += 1
    return False


def _classgen_cname_const_ref(classgen, name: str) -> str:
    data = _classgen_utf8_byte_values(name) + [0]
    n = len(data)
    arr_ty = ir.ArrayType(_I8, n)
    gv_name = classgen._fresh(".classgen.attr.name")
    gv = ir.GlobalVariable(classgen.parent.module, arr_ty, name=gv_name)
    gv.linkage = "internal"
    gv.global_constant = True
    gv.initializer = ir.Constant(arr_ty, data)
    gv_name = getattr(gv, "name", "")
    if not gv_name:
        return "null"
    return (
        "getelementptr inbounds (["
        + str(n)
        + " x i8], ptr @"
        + gv_name
        + ", i32 0, i32 0)"
    )


def _classgen_emit_discarded_call(
    builder,
    fn,
    args,
    arg_type_texts,
    arg_ref_texts,
    returns_void: bool,
) -> None:
    ret_ty = _VOID if returns_void else _PTR
    n_args = len(args)
    arg_types = ""
    i = 0
    while i < n_args:
        if i > 0:
            arg_types = arg_types + ", "
        arg_types = arg_types + str(arg_type_texts[i])
        i += 1
    sig_text = str(ret_ty)
    sig_text = sig_text + " ("
    sig_text = sig_text + arg_types
    sig_text = sig_text + ")"

    args_text = ""
    i = 0
    while i < n_args:
        if i > 0:
            args_text = args_text + ", "
        args_text = args_text + str(arg_type_texts[i])
        args_text = args_text + " "
        args_text = args_text + str(arg_ref_texts[i])
        i += 1
    call_text = "call "
    call_text = call_text + sig_text
    call_text = call_text + " "
    call_text = call_text + _classgen_fn_ref(fn)
    call_text = call_text + "("
    call_text = call_text + args_text
    call_text = call_text + ")"
    callee_ref = _classgen_fn_ref(fn)
    if str(ret_ty) == "void":
        record = IRBuilder_emit_raw(builder, call_text)
        IRBuilder_publish_direct_raw_call(
            builder,
            record,
            None,
            ret_ty,
            callee_ref,
            arg_type_texts,
            arg_ref_texts,
        )
    else:
        result = IRBuilder_next_value(builder, "", ret_ty)
        record = IRBuilder_emit_raw(builder, str(result) + " = " + call_text)
        IRBuilder_publish_direct_raw_call(
            builder,
            record,
            str(result),
            ret_ty,
            callee_ref,
            arg_type_texts,
            arg_ref_texts,
        )


# The members the runtime serves to list and set subclasses from those
# builtins' native namespaces (py_class.py _container_namespace_fill).
_CONTAINER_SUBCLASS_RUNTIME_MEMBERS = {
    "list": frozenset((
        "append", "clear", "copy", "count", "extend", "index", "insert", "pop",
        "remove", "reverse", "sort", "__iter__", "__len__", "__getitem__",
        "__setitem__", "__delitem__", "__contains__", "__add__", "__mul__",
        "__rmul__", "__iadd__", "__imul__", "__reversed__", "__repr__", "__eq__",
        "__ne__", "__lt__", "__le__", "__gt__", "__ge__", "__init__",
    )),
    "set": frozenset((
        "add", "clear", "copy", "discard", "difference", "difference_update",
        "intersection", "intersection_update", "isdisjoint", "issubset",
        "issuperset", "pop", "remove", "symmetric_difference",
        "symmetric_difference_update", "union", "update", "__iter__", "__len__",
        "__contains__", "__or__", "__ror__", "__ior__", "__and__", "__rand__",
        "__iand__", "__sub__", "__rsub__", "__isub__", "__xor__", "__rxor__",
        "__ixor__", "__repr__", "__eq__", "__ne__", "__lt__", "__le__", "__gt__",
        "__ge__", "__init__",
    )),
}


def _classgen_owned_module_base_error(class_name: str, qualified: str) -> ClassLoweringError:
    return ClassLoweringError(
        "PCC-PY-OWNED-MODULE-BASE-UNIMPLEMENTED: class " + repr(class_name)
        + " subclasses " + qualified
        + ", which compiler-owned lowering provides without a native class"
    )


def _classgen_subscripted_base_error(class_name: str, detail: str) -> ClassLoweringError:
    return ClassLoweringError(
        "PCC-PY-SUBSCRIPTED-BASE-UNIMPLEMENTED: class " + repr(class_name) + " " + detail
    )


# Builtin types whose subscription CPython 3.15 answers with __class_getitem__
# (types.GenericAlias, whose __mro_entries__ is the origin type). ``type`` is
# subscribed through its metaclass slot instead and behaves the same way.
_CLASSGEN_SUBSCRIPTABLE_BUILTIN_TYPES = (
    "list", "dict", "set", "frozenset", "tuple", "type", "frozendict",
    "enumerate", "memoryview", "slice", "classmethod", "staticmethod",
    "BaseExceptionGroup", "ExceptionGroup",
)
_CLASSGEN_UNSUBSCRIPTABLE_BUILTIN_TYPES = (
    "object", "int", "float", "complex", "bool", "str", "bytes", "bytearray",
    "range", "property", "super", "zip", "map", "filter", "reversed",
)


def _classgen_builtin_type_is_unsubscriptable(ident: str) -> bool:
    if ident in _CLASSGEN_SUBSCRIPTABLE_BUILTIN_TYPES:
        return False
    if ident in _CLASSGEN_UNSUBSCRIPTABLE_BUILTIN_TYPES:
        return True
    return _builtin_exception_tag_for_base_name(ident) is not None


class ClassLoweringError(Exception):
    """Raised when a ClassDef shape is malformed or unsupported."""


def _builtin_exception_tag_for_base_name(name: str) -> Optional[int]:
    """Return the pcc builtin-exception tag for a class base name.

    This calls the shared codegen metadata module instead of reading through
    getattr(parent, ...): the self-hosted runtime does not yet expose Python
    class attributes through instance getattr, and losing this base breaks
    ``except Exception`` for user-defined exception subclasses.
    """

    tag = builtin_exc_tag_or_missing(name)
    if tag >= 0:
        return tag
    return None


def _expr_is_yield_sentinel(expr: Expr) -> bool:
    return (
        _is_ast_node(expr, Call)
        and _is_ast_node(expr.func, Name)
        and expr.func.ident
        in (
            "_yield",
            "__yield__",
            "_yield_from",
            "__yield_from__",
        )
    )


def _funcdef_has_yield_sentinel(fd: FuncDef) -> bool:
    work = list(fd.body)
    idx = 0
    while idx < len(work):
        stmt = work[idx]
        idx += 1
        if _is_ast_node(stmt, ExprStmt):
            if _expr_is_yield_sentinel(stmt.expr):
                return True
            continue
        if _is_ast_node(stmt, Return):
            if stmt.value is not None and _expr_is_yield_sentinel(stmt.value):
                return True
            continue
        if _is_ast_node(stmt, If):
            work.extend(stmt.body)
            work.extend(stmt.else_body)
            continue
        if _is_ast_node(stmt, While):
            work.extend(stmt.body)
            work.extend(stmt.else_body)
            continue
        if _is_ast_node(stmt, For):
            work.extend(stmt.body)
            work.extend(stmt.else_body)
            continue
        if _is_ast_node(stmt, With):
            work.extend(stmt.body)
            continue
        if _is_ast_node(stmt, Try):
            work.extend(stmt.body)
            for handler in stmt.handlers:
                work.extend(handler.body)
            work.extend(stmt.else_body)
            work.extend(stmt.finally_body)
            continue
    return False


class ClassInfo:
    """Per-class metadata gathered at declaration time.

    Attributes:
        name: Simple class name (no module prefix).
        global_var: ``i8*`` global variable holding the runtime
            PyClassObject* pointer. Initialised to NULL at emit-time.
        bases_ast: Base-class AST :class:`Name` nodes. Phase 3 only
            supports base names that resolve to ``ClassInfo`` entries in
            the enclosing module.
        field_names: Ordered list of declared instance-field names. The
            field index exposed to ``py_instance_get_field`` equals the
            index into this list.
        methods: Mapping ``method_name -> ir.Function``. Method functions
            are declared here but their bodies are emitted by the parent
            :class:`L1CodeGen` via its normal FuncDef path.
    """

    def __init__(
        self, name: str, global_var: ir.GlobalVariable, bases_ast: tuple[Expr, ...]
    ):
        self.name = name
        self.global_var = global_var
        # The ``__class__`` cell of a module-scope class statement (run once
        # per module): filled with the class the statement created right
        # after its body, before decorators replace or publish it.
        # Function-local classes use a per-execution cell local instead.
        self.class_cell_var: Optional[ir.GlobalVariable] = None
        self.bases_ast = bases_ast
        # Per base: True when the base is a value the class statement reads
        # when it runs (a local, a parameter, a cell). Such a class takes its
        # instance layout from its bases at run time and keeps its own
        # attributes in the instance dictionary.
        self.runtime_bases: tuple = ()
        self.dynamic_layout = False
        # ``__slots__`` of a dynamic-layout class, laid out when its class
        # statement runs (None: it declares none), and whether they list
        # ``__dict__``.
        self.runtime_slot_names: Optional[tuple[str, ...]] = None
        self.runtime_slots_keep_dict = False
        # Names of own methods decorated with abc.abstractmethod; the class
        # statement passes them to the runtime abc hook.
        self.abstract_methods: tuple = ()
        self.field_names: list[str] = []
        self.field_types: dict[str, Type] = {}
        self.owning_module: Optional[str] = None
        self.export_class_name: Optional[str] = name
        self.class_attrs: dict[str, tuple[ir.GlobalVariable, Type]] = {}
        self.class_attr_values: dict[str, Expr] = {}
        self.class_attr_initializers: list[tuple[str, Expr]] = []
        # The names whose last binding in the class body is a value and not
        # a def (class_override_index.class_attribute_names).
        self.attribute_names: frozenset = frozenset()
        self.firstlineno = 1
        self.methods: dict[str, ir.Function] = {}
        self.method_defs: list[tuple[str, FuncDef]] = []
        self.init_fn: Optional[ir.Function] = None
        self.init_param_types: list[ir.Type] = []
        self.init_returns_void = False
        # Stable function operands for runtime method registration.
        # The self-hosted compiler can hit class-identity edge cases while
        # rendering Function objects; the LLVM symbol spelling is fixed at
        # declaration time, so keep that reference separately.
        self.method_refs: dict[str, ir.Value] = {}
        # Method kind map: 'instance' (default), 'static', 'classmethod',
        # 'property_getter'. Drives argument marshalling and call-site
        # dispatch. Populated by :meth:`_declare_method`.
        self.method_kinds: dict[str, str] = {}
        # Cross-module method descriptors carry the same closed-world
        # continuation ABI bit as function exports.  Local methods are keyed
        # by exact FuncDef ids on the parent codegen; extern methods use this
        # explicit name set because their FuncDef nodes are synthesized.
        self.may_park_methods: set[str] = set()
        # For @property methods, track the getter function separately
        # from the stored-name slot so attribute access fires the
        # getter rather than a field lookup.
        self.properties: dict[str, ir.Function] = {}
        # Matching @<name>.setter functions so ``obj.<name> = value``
        # dispatches to the right function.
        self.property_setters: dict[str, ir.Function] = {}
        # Matching @<name>.deleter functions so ``del obj.<name>``
        # dispatches to the right function.
        self.property_deleters: dict[str, ir.Function] = {}
        # The (possibly @dataclass-expanded) ClassDef AST — needed so
        # call-site lookups (e.g. ``_find_method_def``) see synthetic
        # methods, not just what the user wrote.
        self.expanded_cd: "ClassDef | None" = None
        # Cross-module extern classes synthesize FuncDef stubs from export
        # metadata so kwargs/default resolution can use normal method
        # lowering. Keep this as a declared pcc field; dynamic post-init
        # attributes are not reliable in the native object layout.
        self.extern_method_defs: dict[str, FuncDef] = {}
        self.enum_members: dict[str, int] = {}
        self.enum_string_members: dict[str, str] = {}
        self.protocol_members: list[str] = []
        self.runtime_decorators: tuple[Expr, ...] = ()
        self.metaclass_name: Optional[str] = None
        self.slots_only = False
        self.struct_sequence = False
        self.dataclass_frozen = False
        self.dataclass_init_args = None
        # Every field with its options, also those the constructor lacks.
        self.dataclass_spec = ""
        self.dataclass_generated_init = False
        self.valueclass = False

    def binds_attribute(self, name: str) -> bool:
        """Whether the class body binds ``name`` to a value (``b = f``, or a
        decorated ``def b``), which hides a base class's method ``b``."""
        return name in self.attribute_names


class ClassLowering:
    """Codegen helper bound to an :class:`L1CodeGen` instance.

    The parent codegen creates one :class:`ClassLowering` per module
    (shared across the two compile passes), then calls
    :meth:`declare_class` and :meth:`emit_methods`; each ``class``
    statement creates its class where it executes
    (:meth:`emit_class_statement_init`).
    """

    def __init__(self, parent: L1CodeGen):
        # parent: L1CodeGen — avoid importing to sidestep a circular
        # dependency. We only use .module, .ast_module, .runtime,
        # .functions, ._user_symbol, etc.
        self.parent = parent
        # class_name -> ClassInfo
        self.classes: dict[str, ClassInfo] = {}
        # Counter for unique global names.
        self._uniq = 0
        # Pool of interned const-char*[] globals for field-name arrays.
        self._field_arr_pool: dict[tuple[str, ...], ir.GlobalVariable] = {}
        # Pool of interned const-char* globals for class/attr names.
        self._cname_pool: dict[str, ir.GlobalVariable] = {}
        # Pool for bases pointer arrays keyed by the tuple of global
        # variable names.
        self._base_arr_pool: dict[tuple[str, ...], ir.GlobalVariable] = {}
        self._metaclass_declarations: set[str] = set()
        # Classes whose own statement gives isinstance() a metaclass to ask.
        self._asking_declarations: set[str] = set()
        self._class_init_outline_sites: list[tuple[str, str, int, int, int, int, int]] = []
        self._dataclass_init_args = {}
        self._dataclass_specs = {}
        self._dataclass_generated_init = {}
        self._external_method_overrides = None
        self._external_subclassed = None
        self._external_moved_fields = None
        # (class identity, field) -> whether every subclass keeps the slot.
        self._field_slot_stability: dict[tuple[str, str], bool] = {}
        self._assigned_attribute_names = None
        self._reassignment_fields = None
        # Module-scope names bound by value statements; see
        # _module_runtime_base_flags.
        self._module_value_names = None
        self._module_binding_counts = None
        self._module_import_origins = None
        # Module name -> whether it imports a C extension (_base_names_extension_value).
        self._extension_module_paths = {}
        # pipeline_exports.typing_compile_time_names of the module body.
        self._typing_compile_time = None
        self._dispatch_descendants = None

    # ------------------------------------------------------ declaration

    def _fresh(self, hint: str) -> str:
        self._uniq += 1
        return identifier_symbol(hint) + "." + str(self._uniq)

    def _module_runtime_base_flags(self, bases, local_flags, module_attributes) -> tuple:
        """Per base: True when only the class statement's execution knows it.

        CPython evaluates the base expressions when the class statement runs.
        A call, or a name that a module-level assignment, loop, ``with`` or
        ``except`` binds and no class statement declares, has no compile-time
        class: the statement builds its class from the base's value, as for a
        function-local class whose bases are locals (``local_flags``, from
        hoisting). Leaving such a base out of the native class dropped every
        inherited attribute. A name an import binds without a module of this
        compile providing it is such a name too
        (_run_time_import_name_set).
        """
        from pcc.frontends.python.pipeline_exports import runtime_base_flags

        value_names = self.module_value_names()
        imported = self.parent._run_time_import_name_set()
        if imported:
            value_names = value_names | imported
        flags = runtime_base_flags(bases, value_names, self.classes)
        any_runtime = False
        merged = []
        for index, runtime in enumerate(flags):
            if index in module_attributes or (index < len(local_flags) and local_flags[index]):
                runtime = True
            if not runtime and (self._base_names_extension_value(bases[index])
                                or self._base_names_module_value(bases[index])):
                runtime = True
            merged.append(runtime)
            any_runtime = any_runtime or runtime
        if not any_runtime:
            return ()
        return tuple(merged)

    def _base_names_module_value(self, base) -> bool:
        """True when a base names a value that a compiled module computes.

        ``class Lazy(types.ModuleType)``: the module assigns the name, no
        class statement declares it, so only running the module gives the
        base.
        """
        qualified = self._base_import_qualified(base)
        separator = qualified.rfind(".")
        if separator <= 0:
            return False
        exports = (self.parent._native_module_exports or {}).get(qualified[:separator])
        if not exports:
            return False
        export = exports.get(qualified[separator + 1:])
        return isinstance(export, dict) and export.get("kind") == "module_global"

    def _base_names_extension_value(self, base) -> bool:
        """True when a base names a value of an imported C extension module.

        ``class Generated(metademo.Meta)`` or ``from metademo import Meta``:
        only loading the extension gives the base (a C type, or a metatype
        as for protobuf's MessageMeta), so the class statement builds its
        class from the value (py_class_new_runtime_layout) instead of
        dropping it.
        """
        qualified = self._base_import_qualified(base)
        cache = self._extension_module_paths
        separator = qualified.rfind(".")
        while separator > 0:
            module_name = qualified[:separator]
            found = cache.get(module_name)
            if found is None:
                found = self.parent._resolve_pcc_native_extension_path(module_name) is not None
                cache[module_name] = found
            if found:
                return True
            separator = module_name.rfind(".")
        return False

    def module_value_names(self) -> set:
        """Module-scope names bound by statements that compute a value
        (pipeline_exports.module_value_binding_names), computed once."""
        from pcc.frontends.python.pipeline_exports import module_value_binding_names

        names = self._module_value_names
        if names is None:
            names = module_value_binding_names(self.parent.ast_module.body)
            self._module_value_names = names
        return names

    def module_binding_counts(self) -> dict:
        """Per module-scope name, how many statements bind it
        (pipeline_exports.scope_binding_counts), computed once."""
        from pcc.frontends.python.pipeline_exports import scope_binding_counts

        counts = self._module_binding_counts
        if counts is None:
            counts = scope_binding_counts(self.parent.ast_module.body)
            self._module_binding_counts = counts
        return counts

    def _reject_owned_module_bases(self, cd: ClassDef, runtime_bases) -> None:
        """Reject a base naming a compiler-owned module's value that has no class.

        Imports from compiler-owned modules (threading, typing, enum, ...)
        bind names that dedicated lowering implements, mostly without a
        native class. Such a base was dropped from the native class, so the
        class silently lost every inherited attribute. Class lowering itself
        implements Enum, IntEnum, typing's Generic and Protocol markers and
        abc.ABC and abc.ABCMeta; runtime and declared classes are ordinary bases.
        """
        from pcc.frontends.python.pipeline_import_policy import (
            CLASS_LOWERING_OWNED_BASES,
            owned_base_module,
        )

        for index, base in enumerate(cd.bases):
            if index < len(runtime_bases) and runtime_bases[index]:
                continue
            target = base
            if _is_ast_node(target, Subscript):
                target = target.obj
            qualified = self._base_import_qualified(target)
            if not qualified or qualified in CLASS_LOWERING_OWNED_BASES:
                continue
            separator = qualified.rfind(".")
            if not owned_base_module(qualified[:separator]):
                continue
            raise _classgen_owned_module_base_error(cd.name, qualified)

    def _base_import_qualified(self, target) -> str:
        """The dotted import name a Name or Attr base expression denotes.

        "" when the expression does not start at an import binding of this
        module, or a class statement of this module rebinds its root name.
        """
        origins = self._module_import_origins
        if origins is None:
            origins = module_import_origins(self.parent.ast_module.body)
            self._module_import_origins = origins
        qualified = ""
        if _is_ast_node(target, Name):
            origin = origins.get(target.ident)
            if target.ident not in self.classes and origin is not None and origin[1]:
                qualified = origin[0] + "." + origin[1]
        elif _is_ast_node(target, Attr):
            parts = []
            node = target
            while _is_ast_node(node, Attr):
                parts.insert(0, node.name)
                node = node.obj
            if _is_ast_node(node, Name) and node.ident not in self.classes:
                origin = origins.get(node.ident)
                if origin is not None and not origin[1]:
                    qualified = origin[0]
                    for part in parts:
                        qualified = qualified + "." + part
        return qualified

    def _base_is_owned_module_name(self, target) -> bool:
        from pcc.frontends.python.pipeline_import_policy import owned_base_module

        qualified = self._base_import_qualified(target)
        separator = qualified.rfind(".")
        return separator > 0 and owned_base_module(qualified[:separator])

    def _subscripted_base_origin(self, cd: ClassDef, base):
        """The base a subscripted base ``X[...]`` contributes, or None.

        A base that is not a class is replaced by its ``__mro_entries__``
        result (Language Reference 3.3.3.1). For the alias subscribing a
        typing generic class makes, and for a builtin's types.GenericAlias,
        that is the origin ``X`` alone: ``class G(B[int])`` has the bases of
        ``class G(B)``. typing's own subscripted forms (Generic[T],
        Protocol[T], List[int], ...) stay with owned-base lowering (None).
        """
        target = base.obj
        if not (_is_ast_node(target, Name) or _is_ast_node(target, Attr)):
            raise _classgen_subscripted_base_error(
                cd.name, "subscripts a computed value as a base; only a named class is lowered"
            )
        if self._base_is_owned_module_name(target):
            return None
        if not _is_ast_node(target, Name):
            return target
        ident = target.ident
        if ident in self.classes:
            kind = self._class_subscription_kind(ident, set())
            if kind == "custom":
                raise _classgen_subscripted_base_error(
                    cd.name, "subscripts " + repr(ident)
                    + ", whose __class_getitem__ result and __mro_entries__ are not lowered"
                )
            if kind == "":
                raise _classgen_subscripted_base_error(
                    cd.name, "subscripts " + repr(ident)
                    + ", which is not subscriptable (CPython raises TypeError)"
                )
            return target
        if (
            not self._base_import_qualified(target)
            and not self.parent._iterator_builtin_is_shadowed(ident)
            and _classgen_builtin_type_is_unsubscriptable(ident)
        ):
            raise _classgen_subscripted_base_error(
                cd.name, "subscripts builtin " + repr(ident)
                + ", which is not subscriptable (CPython raises TypeError)"
            )
        return target

    def _class_subscription_kind(self, ident: str, seen: set) -> str:
        """How CPython subscribes this module's class ``ident``.

        "custom" when it or a base of this module defines __class_getitem__,
        "" when nothing in its bases provides subscription, else "generic":
        a typing generic base, a builtin generic container, or a base only
        known elsewhere (an import or a run-time value).
        """
        if ident in seen:
            return ""
        seen.add(ident)
        info = self.classes[ident]
        if info.owning_module is not None and info.owning_module != self.parent.ast_module.name:
            # An imported class: its export lists base names without the
            # typing markers, so its own module decides its subscription.
            return "generic"
        if self._find_method_def(info.name, "__class_getitem__") is not None:
            return "custom"
        kind = ""
        for base in info.bases_ast:
            base_kind = "generic"
            if _is_ast_node(base, Name) and base.ident in self.classes:
                base_kind = self._class_subscription_kind(base.ident, seen)
            elif self._typing_base_marker(base):
                # typing's Generic and Protocol: the run-time
                # __class_getitem__ checks the type parameters.
                base_kind = "generic"
            elif _is_ast_node(base, Name) or _is_ast_node(base, Attr):
                if self._base_is_owned_module_name(base):
                    # Bare typing/abc/enum markers: Protocol, ABC, Enum.
                    base_kind = ""
                elif (
                    _is_ast_node(base, Name)
                    and not self._base_import_qualified(base)
                    and not self.parent._iterator_builtin_is_shadowed(base.ident)
                    and _classgen_builtin_type_is_unsubscriptable(base.ident)
                ):
                    base_kind = ""
            if base_kind == "custom":
                return "custom"
            if base_kind == "generic":
                kind = "generic"
        return kind

    def _abc_marker(self, expr) -> str:
        """"abc.ABC" or "abc.ABCMeta" when ``expr`` names that abc value.

        abc is a compile-time-only import: its provider module never runs,
        so these names have no run-time binding to read. ``ABC`` lowers to
        the runtime's abc.ABC class and ``metaclass=ABCMeta`` makes the class
        ABCMeta-managed. A local or a class statement of the same name is
        that binding instead. A module global that a statement also assigns
        (``except ImportError: ABCMeta = type``) holds the imported value
        until a statement rebinds it. The marker identifies the import,
        not the current value: read a rebound metaclass from its slot.
        """
        origins = self._module_import_origins
        if origins is None:
            origins = module_import_origins(self.parent.ast_module.body)
            self._module_import_origins = origins
        ident = ""
        exported = ""
        if _is_ast_node(expr, Name):
            origin = origins.get(expr.ident)
            if origin is not None and origin[0] == "abc":
                ident = expr.ident
                exported = origin[1]
        elif _is_ast_node(expr, Attr) and _is_ast_node(expr.obj, Name):
            origin = origins.get(expr.obj.ident)
            if origin is not None and origin[0] == "abc" and not origin[1]:
                ident = expr.obj.ident
                exported = expr.name
        if exported not in ("ABC", "ABCMeta"):
            return ""
        if ident in self.classes or ident in self.parent.env:
            return ""
        if ident in self.module_value_names() and not _is_ast_node(expr, Name):
            # The import binds only its own names, not a module alias that
            # ``abc.ABC`` reads through.
            return ""
        return "abc." + exported

    def _typing_marker(self, expr) -> str:
        """"typing.Generic", "typing.Protocol" or "typing.TypeVar" when
        ``expr`` names that typing value, else "".

        typing is a compile-time-only import: its provider module never
        runs. These names have run-time values in the owned _typing module
        (py_typing_attr). A local, a class statement or a module-level value
        binding of the same name is that binding instead; the import stores
        the value in such a module global (import lowering).
        """
        ident, exported = self._typing_import_export(expr)
        if exported not in ("Generic", "Protocol", "TypeVar"):
            return ""
        if ident in self.classes or ident in self.module_value_names() or ident in self.parent.env:
            return ""
        return "typing." + exported

    def _typing_import_export(self, expr) -> tuple:
        """(local name, typing export) when a Name or ``typing.X`` names a
        typing export through a typing import, else ("", "")."""
        origins = self._module_import_origins
        if origins is None:
            origins = module_import_origins(self.parent.ast_module.body)
            self._module_import_origins = origins
        if _is_ast_node(expr, Name):
            origin = origins.get(expr.ident)
            if origin is not None and origin[0] == "typing":
                return expr.ident, origin[1]
        elif _is_ast_node(expr, Attr) and _is_ast_node(expr.obj, Name):
            origin = origins.get(expr.obj.ident)
            if origin is not None and origin[0] == "typing" and not origin[1]:
                return expr.obj.ident, expr.name
        return "", ""

    def _typing_compile_time_names(self) -> tuple:
        from pcc.frontends.python.pipeline_exports import typing_compile_time_names

        names = self._typing_compile_time
        if names is None:
            names = typing_compile_time_names(self.parent.ast_module.body)
            self._typing_compile_time = names
        return names

    def _typing_expr_is_compile_time(self, expr) -> bool:
        """Whether ``expr`` names a typing form without a run-time value (a
        typing alias such as List[int], or a compile-time-only TypeVar)."""
        names, typing_modules, _typevars = self._typing_compile_time_names()
        if _is_ast_node(expr, Name):
            return expr.ident in names
        if _is_ast_node(expr, Attr):
            return (_is_ast_node(expr.obj, Name) and expr.obj.ident in typing_modules
                    and expr.name not in ("Generic", "Protocol", "TypeVar"))
        if _is_ast_node(expr, Subscript):
            return self._typing_expr_is_compile_time(expr.obj) or self._typing_expr_is_compile_time(expr.idx)
        if _is_ast_node(expr, BinOp):
            return expr.op == "|" and (self._typing_expr_is_compile_time(expr.lhs)
                                       or self._typing_expr_is_compile_time(expr.rhs))
        if _is_ast_node(expr, TupleExpr) or _is_ast_node(expr, ListExpr):
            for element in expr.elems:
                if self._typing_expr_is_compile_time(element):
                    return True
        return False

    def _typing_base_marker(self, expr) -> str:
        """The typing class a base expression names: Generic or Protocol.

        A module global that a statement also assigns (``except
        ImportError: Protocol = None``) holds the class its import stored
        until a statement rebinds it. As a bare base it is a run-time base
        that reads the global; the class structure (Protocol[T] as a base,
        __orig_bases__, subscription) follows the typing class.
        """
        ident, exported = self._typing_import_export(expr)
        if exported != "Generic" and exported != "Protocol":
            return ""
        if ident in self.classes or ident in self.parent.env:
            return ""
        if ident in self.module_value_names() and not _is_ast_node(expr, Name):
            # The import stores only a name it binds itself, not a module
            # alias that ``typing.Generic`` reads through.
            return ""
        return "typing." + exported

    def _subscript_is_typing_alias(self, target) -> bool:
        """Whether ``target[...]`` makes a typing alias (typing._GenericAlias)
        rather than a builtin's types.GenericAlias.

        Generic[...].__mro_entries__ returns no base when a later base is a
        typing alias. A typing class (Generic, Protocol, List...), a class of
        another module and a class of this module whose first subscription
        provider in its bases is typing's make one; list[...], tuple[...]
        and a class that subscripts through a builtin container do not.
        """
        if _is_ast_node(target, Name) and target.ident in self.classes:
            return self._class_subscribes_through_typing(target.ident, set())
        if self._base_is_owned_module_name(target):
            return True
        if (
            _is_ast_node(target, Name)
            and not self._base_import_qualified(target)
            and not self.parent._iterator_builtin_is_shadowed(target.ident)
            and target.ident in ("list", "tuple", "dict", "set", "frozenset", "type")
        ):
            return False
        return True

    def _class_subscribes_through_typing(self, ident: str, seen: set) -> bool:
        if ident in seen:
            return False
        seen.add(ident)
        info = self.classes[ident]
        if info.owning_module is not None and info.owning_module != self.parent.ast_module.name:
            return True
        for base in info.bases_ast:
            if self._typing_base_marker(base):
                return True
            if _is_ast_node(base, Name) and base.ident in self.classes:
                if self._class_subscribes_through_typing(base.ident, seen):
                    return True
                continue
            if (
                _is_ast_node(base, Name)
                and not self._base_import_qualified(base)
                and not self.parent._iterator_builtin_is_shadowed(base.ident)
                and base.ident in ("list", "tuple", "dict", "set", "frozenset", "type")
            ):
                return False
        return False

    def _runtime_metaclass_value(self, cd: ClassDef, info: ClassInfo):
        """Metaclass operands without a local class declaration.

        An imported ABCMeta can also arrive via an ordinary variable. Use
        its current value, not an import alias frozen at compile time.
        """
        if info.metaclass_name is not None:
            return None
        expr = self._class_metaclass_expr(cd)
        if expr is None:
            return None
        if self._abc_marker(expr) == "abc.ABCMeta":
            return expr
        if _is_ast_node(expr, Name) and (
            expr.ident in self.module_value_names() or expr.ident in self.parent.env
        ):
            return expr
        return None

    def _metaclass_is_abcmeta(self, value) -> bool:
        """Whether a ``metaclass=`` value is abc.ABCMeta itself, through an
        import that nothing rebinds. ABCMeta keeps the instance layout and
        what calling the class returns."""
        return (self._abc_marker(value) == "abc.ABCMeta"
                and not (_is_ast_node(value, Name) and value.ident in self.module_value_names()))

    def class_asks_metaclass(self, info: ClassInfo) -> bool:
        """Whether isinstance() with the class may have to ask a metaclass:
        its own statement or that of a class above it names one or derives
        from abc.ABC, or only the run-time bases can tell."""
        pending = [info]
        seen = set()
        module_name = self.parent.ast_module.name
        native_table = self.parent._native_module_exports
        while pending:
            current = pending.pop()
            if id(current) in seen:
                continue
            seen.add(id(current))
            if (current.metaclass_name is not None or current.dynamic_layout
                    or current.name in self._asking_declarations):
                return True
            owner = current.owning_module or module_name
            exports = native_table.get(owner) if native_table else None
            export = exports.get(current.export_class_name or current.name) if exports else None
            if export and export.get("asks_metaclass", False):
                return True
            for base in current.bases_ast:
                if _is_ast_node(base, Name):
                    parent = self.classes.get(base.ident)
                    if parent is not None:
                        pending.append(parent)
        return False

    def _class_may_be_abc_managed(self, cd: ClassDef, info: ClassInfo) -> bool:
        """Whether the class statement must run the runtime abc hook.

        A class is ABCMeta-managed when its metaclass is ABCMeta or one of
        its bases is managed; only then can it have abstract methods that
        refuse instantiation. object, builtin types and builtin exceptions
        never are, so a class over only those skips the hook unless its own
        body marks a method abstract.
        """
        if info.abstract_methods:
            return True
        if info.metaclass_name is not None or self._runtime_metaclass_value(cd, info) is not None:
            # A user metaclass can itself derive from abc.ABCMeta.
            return True
        for index, base in enumerate(info.bases_ast):
            if index < len(info.runtime_bases) and info.runtime_bases[index]:
                return True
            if self._abc_marker(base) == "abc.ABC":
                return True
            if _is_ast_node(base, Name) and base.ident in self.classes:
                return True
        return False

    def _class_may_have_init_subclass(self, info: ClassInfo) -> bool:
        """Whether a base of the class can define ``__init_subclass__``.

        object's hook does nothing without keywords and builtin types and
        builtin exceptions inherit it, so a class over only those skips the
        run-time step. A class base of this or another compiled module, a
        run-time base and typing's Generic and Protocol can define it.
        """
        for index, base in enumerate(info.bases_ast):
            if index < len(info.runtime_bases) and info.runtime_bases[index]:
                return True
            if _is_ast_node(base, Name) and base.ident in self.classes:
                return True
            if self._typing_base_marker(base):
                return True
        return False

    def _emit_class_init_subclass(self, cd: ClassDef, info: ClassInfo, class_root, abort_flag) -> None:
        """Call the parent's ``__init_subclass__`` on the class just made.

        type.__new__ does it after ``__set_name__`` and before the class
        decorators and abc's class-creation step (Language Reference
        3.3.3.2). The hook can retain the class, so the definition error
        edge must no longer dismantle it.
        """
        if not self._class_may_have_init_subclass(info):
            return
        builder = self.parent.builder
        if abort_flag is not None:
            builder.store(ir.Constant(ir.IntType(1), 0), abort_flag)
        current_class = builder.load(class_root, name=self._fresh("init_subclass.class.current"))
        status = builder.call(
            self.parent.runtime["py_class_init_subclass"], [current_class],
            name=self._fresh("init_subclass.status"),
        )
        self.parent._slot_call_check_status(status, "__init_subclass__", cd.span)

    def _metaclass_defines_init(self, info: ClassInfo) -> bool:
        """Whether the class's metaclass, or a metaclass it derives from,
        defines ``__init__`` in this module."""
        metaclass_name = getattr(info, "metaclass_name", None)
        if not metaclass_name or metaclass_name == _METACLASS_CONFLICT:
            return False
        pending = [metaclass_name]
        seen = set()
        while pending:
            name = pending.pop()
            meta_info = self.classes.get(name)
            if meta_info is None or name in seen:
                continue
            seen.add(name)
            if "__init__" in meta_info.methods:
                return True
            pending.extend(self._class_declared_base_names(meta_info))
        return False

    def _emit_class_metaclass_init(self, cd: ClassDef, info: ClassInfo, class_root, abort_flag) -> None:
        """Run the metaclass's ``__init__`` on the class just made.

        type.__call__ runs it after ``__new__`` (which ends with
        ``__init_subclass__``) and before the class decorators. The hook can
        retain the class, so the definition error edge must no longer
        dismantle it.
        """
        if info.dynamic_layout or not self._metaclass_defines_init(info):
            return
        builder = self.parent.builder
        if abort_flag is not None:
            builder.store(ir.Constant(ir.IntType(1), 0), abort_flag)
        current_class = builder.load(class_root, name=self._fresh("metaclass.init.class.current"))
        status = builder.call(
            self.parent.runtime["py_class_metaclass_init"], [current_class],
            name=self._fresh("metaclass.init.status"),
        )
        self.parent._slot_call_check_status(status, "__init__", cd.span)

    def _emit_class_abc_init(self, cd: ClassDef, info: ClassInfo, class_root) -> None:
        """Run abc's class-creation step on the class the statement made."""
        if not self._class_may_be_abc_managed(cd, info):
            return
        builder = self.parent.builder
        root = 0
        value = self._runtime_metaclass_value(cd, info)
        if value is not None and self._metaclass_is_abcmeta(value):
            root = 1
        names = info.abstract_methods
        current_class = builder.load(class_root, name=self._fresh("abc.class.current"))
        status = builder.call(
            self.parent.runtime["py_class_init_abc"],
            [current_class, self._field_names_global(names),
             ir.Constant(_I64, len(names)), ir.Constant(_I64, root)],
            name=self._fresh("abc.init"),
        )
        self.parent._slot_call_check_status(status, "abc class creation", cd.span)

    def _normalize_native_class_bases(self, cd: ClassDef) -> tuple:
        """Bind qualified owned bases to their collision-safe class identities.

        Field inheritance, method lookup and runtime MRO construction all use
        the same Name-based class registry. Resolve admitted module exports
        before those consumers run instead of silently discarding Attr bases.
        """
        from pcc.frontends.python.pipeline_import_policy import (
            CLASS_LOWERING_OWNED_BASES,
            COMPILE_TIME_ONLY_IMPORT_MODULES,
            owned_base_module,
        )

        bases = []
        runtime_attributes = []
        changed = False
        bare_protocol = False
        for base in cd.bases:
            if self._typing_base_marker(base) == "typing.Protocol":
                bare_protocol = True
        for base_index, base in enumerate(cd.bases):
            if _is_ast_node(base, Subscript):
                marker = self._typing_base_marker(base.obj)
                if marker and self._typing_expr_is_compile_time(base.idx):
                    # Its type arguments have no run-time value (a TypeVar
                    # bound to typing.Callable, say): the marker keeps its
                    # compile-time handling and contributes no base.
                    bases.append(base)
                    continue
                if marker == "typing.Generic":
                    # typing._GenericAlias.__mro_entries__: Generic[...]
                    # adds no base when the bases name Protocol or a later
                    # base is a typing alias, which brings Generic itself.
                    changed = True
                    later_alias = False
                    for later in cd.bases[base_index + 1:]:
                        if _is_ast_node(later, Subscript) and self._subscript_is_typing_alias(later.obj):
                            later_alias = True
                    if not bare_protocol and not later_alias:
                        bases.append(base.obj)
                    continue
                if marker == "typing.Protocol":
                    changed = True
                    bases.append(base.obj)
                    continue
                origin_base = self._subscripted_base_origin(cd, base)
                if origin_base is not None:
                    base = origin_base
                    changed = True
            alias_base = self._typing_collections_abc_base(
                base.obj if _is_ast_node(base, Subscript) else base
            )
            if alias_base is not None:
                base = alias_base
                changed = True
            export = None
            if _is_ast_node(base, Attr):
                export = self.parent._native_module_expr_export_info(base.obj, base.name)
                if export is None and _is_ast_node(base.obj, Name):
                    export = self.parent._native_builtin_compiled_export_info(base.obj.ident, base.name)
                # A stub's export table can omit a name entirely. Neither
                # its presence nor its absence gives that name a runtime
                # class: use the same owned-base policy in both cases.
                if export is not None:
                    qualified = export[0] + "." + base.name
                else:
                    qualified = self._base_import_qualified(base)
                if qualified.rpartition(".")[0] in COMPILE_TIME_ONLY_IMPORT_MODULES:
                    if qualified not in CLASS_LOWERING_OWNED_BASES:
                        raise _classgen_owned_module_base_error(cd.name, qualified)
                    bases.append(base)
                    continue
            if export is not None:
                module_name, exported = export
                if exported.get("kind") == "class":
                    owner = exported.get("owning_module", module_name)
                    class_name = exported.get("class_name", base.name)
                    base_info = self.declare_extern_class(
                        owning_module=owner,
                        class_name=class_name,
                        field_names=exported.get("field_names", ()),
                        methods=exported.get("methods", ()),
                        local_name=owner + "." + class_name,
                        field_types=exported.get("field_types", ()),
                    )
                    base = Name(base.span, base.ty, base_info.name)
                    changed = True
                elif exported.get("kind") == "module_global":
                    runtime_attributes.append(len(bases))
                else:
                    raise ClassLoweringError("native class base is not a class: " + module_name + "." + base.name)
            elif _is_ast_node(base, Attr):
                from pcc.frontends.python.pipeline_closed_world import qualified_class_base_name
                qualified = qualified_class_base_name(
                    base, self.parent.ast_module.body, cd,
                    self.parent.ast_module.name or "", cd.span.file,
                )
                owner, separator, leaf = qualified.rpartition(".")
                table = self.parent._native_module_exports or {}
                if separator and owner in table:
                    # A compiled module may publish a class via globals()[key].
                    # Execute the original attribute read at the class statement
                    # so both the actual base and a missing attribute survive.
                    # Context-only exports and compiler stubs have no such module.
                    if (owned_base_module(owner)
                            or not self.parent._native_export_module_in_program(owner)
                            or leaf in table[owner]):
                        raise ClassLoweringError("native class base is unavailable: " + qualified)
                    runtime_attributes.append(len(bases))
            bases.append(base)
        if not changed:
            return cd, runtime_attributes
        normalized = ClassDef(cd.span, cd.name, tuple(bases), cd.keywords,
                              self._class_body_with_orig_bases(cd), cd.decorators,
                              cd.source_name)
        return normalized, runtime_attributes

    def _typing_collections_abc_base(self, target):
        """``collections.abc.X`` for a base naming typing's alias of it.

        typing.Sequence[T].__mro_entries__ returns collections.abc.Sequence
        (CPython also appends Generic when no later base brings it; pcc's
        class keeps no Generic base).  The class is reached through the
        module's own import of collections.abc, which runs before the class
        statement; without one the base stays an owned typing name.
        """
        if not (_is_ast_node(target, Name) or _is_ast_node(target, Attr)):
            return None
        leaf = TYPING_COLLECTIONS_ABC_BASES.get(self._base_import_qualified(target))
        if leaf is None:
            return None
        from pcc.frontends.python.py_ast import Import, ImportFrom

        span = target.span
        dyn = DynType(name="dyn")
        module_expr = None
        pending = list(self.parent.ast_module.body)
        while pending:
            stmt = pending.pop(0)
            if _is_ast_node(stmt, Import):
                for module_name, alias in stmt.names:
                    if module_name != "collections.abc":
                        continue
                    if alias:
                        module_expr = Name(span, dyn, alias)
                    else:
                        module_expr = Attr(span, dyn, Name(span, dyn, "collections"), "abc")
            elif _is_ast_node(stmt, ImportFrom):
                if stmt.level == 0 and stmt.module == "collections":
                    for imported, alias in stmt.names:
                        if imported == "abc":
                            module_expr = Name(span, dyn, alias or imported)
            elif _is_ast_node(stmt, If):
                pending.extend(stmt.body)
                pending.extend(stmt.else_body)
            elif _is_ast_node(stmt, Try):
                pending.extend(stmt.body)
                for handler in stmt.handlers:
                    pending.extend(handler.body)
                pending.extend(stmt.else_body)
                pending.extend(stmt.finally_body)
        if module_expr is None:
            return None
        return Attr(span, dyn, module_expr, leaf)

    def _class_body_with_orig_bases(self, cd: ClassDef) -> tuple:
        """The class body, recording ``__orig_bases__`` for subscripted bases.

        When a base has ``__mro_entries__`` (a subscripted generic class),
        CPython's __build_class__ stores the original bases tuple as
        ``__orig_bases__`` in the class namespace; typing's
        ``__init_subclass__`` collects the type parameters from it. The
        assignment evaluates the original base expressions first in the
        body, after a docstring. A typing form other than Generic, Protocol
        and TypeVar (List[int], a TypeVar bound to Callable...) has no
        run-time value, so a class whose bases subscript one records nothing.
        """
        subscripted = False
        for base in cd.bases:
            if not _is_ast_node(base, Subscript):
                continue
            subscripted = True
            if self._typing_expr_is_compile_time(base.idx):
                return cd.body
            if self._typing_base_marker(base.obj):
                continue
            if (_is_ast_node(base.obj, Name) and base.obj.ident in self.classes) or (
                    not self._base_is_owned_module_name(base.obj)):
                continue
            return cd.body
        if not subscripted:
            return cd.body
        dyn = DynType(name="dyn")
        record = Assign(
            cd.span,
            (Name(cd.span, dyn, "__orig_bases__"),),
            TupleExpr(cd.span, dyn, tuple(cd.bases)),
        )
        body = list(cd.body)
        position = 0
        if body and _is_ast_node(body[0], ExprStmt) and _is_ast_node(body[0].expr, StrLit):
            position = 1
        body.insert(position, record)
        return tuple(body)

    def declare_class(self, cd: ClassDef) -> ClassInfo:
        """First-pass: register the class and declare all its methods.

        Populates ``self.classes[cd.name]`` and declares the module-level
        global + each method function. Returns the :class:`ClassInfo`.
        """
        if cd.name in self.classes:
            raise ClassLoweringError(f"duplicate class definition for {cd.name!r}")
        # ``@dataclass`` is supported by synthesizing ``__init__`` /
        # ``__repr__`` / ``__eq__`` into the class body. Every other
        # decorator expression is evaluated and applied to the completed class
        # object where the class statement executes (``_emit_class_init``);
        # compile-time/no-op decorators remain stripped here.
        valueclass = _class_has_valueclass_decorator(cd)
        dataclass_options = _dataclass_options(cd)
        if valueclass:
            dataclass_options["frozen"] = True
        original_cd = cd
        cd, runtime_attributes = self._normalize_native_class_bases(cd)
        runtime_decorators: list[Expr] = []
        for dec in original_cd.decorators:
            dname = _simple_decorator_name(dec)
            if (
                self._class_decorator_is_noop(dec)
                or _is_dataclass_decorator_name(dname)
                or _is_valueclass_decorator_name(dname)
            ):
                continue
            runtime_decorators.append(dec)
        cd = self._maybe_expand_dataclass(cd)
        expanded = cd is not original_cd
        if cd.decorators:
            cd = ClassDef(
                span=cd.span,
                name=cd.name,
                bases=cd.bases,
                keywords=cd.keywords,
                decorators=(),
                body=cd.body,
                source_name=cd.source_name,
            )
        if cd.keywords and any(
            not self._class_keyword_is_noop(cd, k) for k, _ in cd.keywords
        ):
            raise NotImplementedError(
                f"Layer 1 does not handle class keyword arguments on {cd.name!r} "
                "(metaclass / kw-based class bases are out of scope)"
            )

        module = self.parent.module
        g_name = self._class_global_name(cd.name)
        existing = module.globals.get(g_name)
        if isinstance(existing, ir.GlobalVariable):
            raise ClassLoweringError(
                f"class global {g_name!r} already exists — duplicate class?"
            )
        gv = ir.GlobalVariable(module, _PTR, name=g_name)
        # In multi-file compile mode, other modules may reference this
        # class via ``declare_extern_class`` — leave linkage as the
        # default (external) so the linker can resolve the reference.
        # Use ``internal`` only when this module is compiled solo.
        # Use direct attribute access rather than getattr-with-default:
        # under pcc-py self-host the latter can return the default for
        # instance attrs that ARE set externally (see investigation
        # ``pcc1-self-host-generator-ctx-slot``).
        if self.parent._native_module_exports is None:
            gv.linkage = "internal"
        gv.initializer = ir.Constant(_PTR, None)
        cell_gv = None
        if cd.name not in self.parent._hoisted_class_capture_params:
            cell_gv = ir.GlobalVariable(module, _PTR, name=".class.cell." + g_name[len(".class."):])
            cell_gv.linkage = "internal"
            cell_gv.initializer = ir.Constant(_PTR, None)

        runtime_bases = self._module_runtime_base_flags(
            cd.bases, self.parent._local_class_runtime_bases.get(cd.name, ()),
            runtime_attributes,
        )
        self._reject_owned_module_bases(cd, runtime_bases)
        if not runtime_bases:
            for base_expr in cd.bases:
                if not _is_ast_node(base_expr, Name):
                    continue
                base_info = self.classes.get(base_expr.ident)
                if base_info is not None and base_info.dynamic_layout:
                    # The base's instance layout is only known once its
                    # own class statement has run; so is this one's.
                    runtime_bases = tuple(False for _ in cd.bases)
                    break
        # Seed field_names with the parents' declared fields.
        # Use an order-preserving set-like approach via dict.fromkeys.
        fields_ordered = {}
        for base_expr in (() if runtime_bases else cd.bases):
            if not _is_ast_node(base_expr, Name) or base_expr.ident == "object":
                continue
            parent_info = self.classes.get(base_expr.ident)
            pf_names = []
            if parent_info is not None:
                pf_names = parent_info.field_names
            else:
                native_table = (
                    getattr(self.parent, "_native_module_exports", None) or {}
                )
                for mod_exports in native_table.values():
                    rem_info = mod_exports.get(base_expr.ident)
                    if isinstance(rem_info, dict) and rem_info.get("kind") == "class":
                        pf_names = rem_info.get("field_names", ())
                        break
            for pf in pf_names:
                fields_ordered[pf] = True

        info = ClassInfo(name=cd.name, global_var=gv, bases_ast=cd.bases)
        info.class_cell_var = cell_gv
        info.runtime_bases = runtime_bases
        info.dynamic_layout = bool(runtime_bases)
        info.runtime_decorators = tuple(runtime_decorators)
        for statement in cd.body:
            if _is_ast_node(statement, Assign):
                for target in statement.targets:
                    if (_is_ast_node(target, Name)
                            and target.ident == "__pcc_struct_sequence__"
                            and _is_ast_node(statement.value, BoolLit)
                            and statement.value.value):
                        info.struct_sequence = True
        info.metaclass_name = self._resolve_metaclass_name_for_class(cd)
        info.dataclass_frozen = bool(dataclass_options.get("frozen", False))
        info.dataclass_init_args = self._dataclass_init_args.get(cd.name)
        info.dataclass_spec = self._dataclass_specs.get(cd.name, "")
        info.dataclass_generated_init = self._dataclass_generated_init.get(cd.name, False)
        info.valueclass = valueclass
        if self._reassignment_fields is None:
            self._reassignment_fields = {}
            if self.method_name_assigned_in_module("__class__"):
                from pcc.frontends.python.pipeline_exports import class_reassignment_fields

                self._reassignment_fields = class_reassignment_fields(self.parent.ast_module.body)
        if not runtime_bases:
            for shared_name in self._reassignment_fields.get(cd.name, ()):
                fields_ordered[shared_name] = True
        info.field_names = list(fields_ordered.keys())
        if expanded:
            info.expanded_cd = cd
        self.classes[cd.name] = info
        self._dispatch_descendants = None
        # A later declaration of the same name cannot undo an earlier
        # explicit metaclass. Keep the conservative union, even when the
        # expression could not be resolved to a known metaclass name.
        for keyword, value in cd.keywords:
            if keyword == "metaclass":
                self._asking_declarations.add(cd.name)
                if not self._metaclass_is_abcmeta(value):
                    self._metaclass_declarations.add(cd.name)
                break
        for base in cd.bases:
            if self._abc_marker(base) == "abc.ABC":
                self._asking_declarations.add(cd.name)

        # Expanded dataclasses own declaration-order constructor fields.
        # Publishing the initializer after the body must not let earlier
        # methods' self writes reorder the physical instance layout.
        if expanded:
            if info.dataclass_generated_init and not info.dynamic_layout:
                # A field(init=False) without a default has a slot but no
                # assignment in the constructor.
                for field_name, flags in dataclass_spec_fields(info.dataclass_spec):
                    if "v" in flags or "x" in flags:
                        continue  # an InitVar or a ClassVar has no slot
                    field_name = _mangle_private_name(cd.name, field_name)
                    if field_name not in info.field_names:
                        info.field_names.append(field_name)
            for statement in cd.body:
                if _is_ast_node(statement, FuncDef) and statement.name == "__init__":
                    self._collect_method_instance_fields(cd, statement, info)
                    break
        # Walk the class body: collect fields from __init__ self-writes
        # and class-level annotations. Ensure __slots__ are added first.
        self._collect_fields_and_declare_methods(cd, info)
        if not info.valueclass:
            first_span = original_cd.decorators[0].span if original_cd.decorators else cd.span
            info.firstlineno = first_span.line if first_span is not None else 1
            if "__firstlineno__" not in info.class_attrs:
                self._declare_class_attr(info, "__firstlineno__", IntLit(
                    span=cd.span, ty=IntType(name="int"),
                    value=info.firstlineno,
                ))
            if "__static_attributes__" not in info.class_attrs:
                self._declare_class_attr(info, "__static_attributes__", TupleExpr(
                    span=cd.span, ty=TupleType(name="tuple", elems=()), elems=(),
                ))
        source_module_name = self.parent.ast_module.name
        if module_has_contract(source_module_name, PY_AST_FIELD_ORDER_CONTRACT):
            info.owning_module = source_module_name
            info.export_class_name = cd.name
            override_names = PY_AST_FIELD_NAME_OVERRIDES.get(cd.name)
            if override_names is not None:
                info.field_names = list(override_names)
        if (
            module_has_contract(source_module_name, L1_CODEGEN_HOST_ATTR_CONTRACT)
            and cd.name == "L1CodeGen"
        ):
            for host_attr_name in L1_CODEGEN_HOST_ATTRS:
                if host_attr_name not in info.field_names:
                    info.field_names.append(host_attr_name)
        self._declare_metaclass_literal_attrs(cd, info)
        return info

    def _resolve_metaclass_name_for_class(self, cd: ClassDef) -> Optional[str]:
        for key, value in cd.keywords:
            if key == "metaclass":
                return self._resolve_metaclass_expr_name(cd, value)
        return self._resolve_metaclass_name_from_bases(cd)

    def _resolve_metaclass_expr_name(self, cd: ClassDef, value: Expr) -> Optional[str]:
        if _is_ast_node(value, Name):
            if value.ident in self.classes:
                return value.ident
            return self._resolve_module_class_alias_before(value.ident, cd)
        if _is_ast_node(value, Call) and _is_ast_node(value.func, Name):
            return self._resolve_function_returning_class_name_before(
                value.func.ident,
                cd,
            )
        if _is_ast_node(value, IfExpr):
            then_name = self._resolve_metaclass_expr_name(cd, value.then_e)
            else_name = self._resolve_metaclass_expr_name(cd, value.else_e)
            if then_name is not None and then_name == else_name:
                return then_name
        if _is_ast_node(value, BoolExpr):
            left_name = self._resolve_metaclass_expr_name(cd, value.left)
            right_name = self._resolve_metaclass_expr_name(cd, value.right)
            if left_name is not None and left_name == right_name:
                return left_name
            if (
                value.op == "or"
                and left_name is None
                and right_name is not None
                and self._resolve_metaclass_expr_is_falsey(cd, value.left)
            ):
                return right_name
        return None

    def _resolve_metaclass_expr_is_falsey(
        self,
        cd: ClassDef,
        value: Expr,
    ) -> bool:
        if _is_ast_node(value, NoneLit):
            return True
        if _is_ast_node(value, BoolLit):
            return getattr(value, "value", True) == False
        if _is_ast_node(value, Call) and _is_ast_node(value.func, Name):
            return self._resolve_function_returning_falsey_before(
                value.func.ident,
                cd,
            )
        if _is_ast_node(value, BoolExpr):
            if value.op == "and":
                return self._resolve_metaclass_expr_is_falsey(cd, value.left)
            if value.op == "or":
                return self._resolve_metaclass_expr_is_falsey(
                    cd, value.left
                ) and self._resolve_metaclass_expr_is_falsey(cd, value.right)
        return False

    def _resolve_function_returning_falsey_before(
        self,
        func_name: str,
        before_cd: ClassDef,
    ) -> bool:
        for stmt in self.parent.ast_module.body:
            if stmt is before_cd:
                break
            if not _is_ast_node(stmt, FuncDef) or stmt.name != func_name:
                continue
            for body_stmt in stmt.body:
                if _is_ast_node(body_stmt, Return):
                    return self._resolve_return_value_is_falsey(body_stmt.value)
            return False
        return False

    def _resolve_return_value_is_falsey(
        self,
        value: Optional[Expr],
    ) -> bool:
        if value is None:
            return True
        if _is_ast_node(value, NoneLit):
            return True
        if _is_ast_node(value, BoolLit):
            return getattr(value, "value", True) == False
        return False

    def _resolve_function_returning_class_name_before(
        self,
        func_name: str,
        before_cd: ClassDef,
    ) -> Optional[str]:
        for stmt in self.parent.ast_module.body:
            if stmt is before_cd:
                break
            if not _is_ast_node(stmt, FuncDef) or stmt.name != func_name:
                continue
            name = self._resolve_body_returning_class_name_before(
                stmt.body,
                before_cd,
            )
            if name == _NO_METACLASS_RETURN or name == _AMBIGUOUS_METACLASS_RETURN:
                return None
            return name
        return None

    def _resolve_return_value_class_name_before(
        self,
        value: Optional[Expr],
        before_cd: ClassDef,
    ) -> str:
        if not _is_ast_node(value, Name):
            return _AMBIGUOUS_METACLASS_RETURN
        if value.ident in self.classes:
            return value.ident
        alias = self._resolve_module_class_alias_before(value.ident, before_cd)
        if alias is None:
            return _AMBIGUOUS_METACLASS_RETURN
        return alias

    def _merge_metaclass_return_names(self, lhs: str, rhs: str) -> str:
        if lhs == _AMBIGUOUS_METACLASS_RETURN:
            return _AMBIGUOUS_METACLASS_RETURN
        if rhs == _AMBIGUOUS_METACLASS_RETURN:
            return _AMBIGUOUS_METACLASS_RETURN
        if lhs == _NO_METACLASS_RETURN:
            return rhs
        if rhs == _NO_METACLASS_RETURN:
            return lhs
        if lhs == rhs:
            return lhs
        return _AMBIGUOUS_METACLASS_RETURN

    def _resolve_stmt_returning_class_name_before(
        self,
        stmt,
        before_cd: ClassDef,
    ) -> str:
        if _is_ast_node(stmt, Return):
            return self._resolve_return_value_class_name_before(
                stmt.value,
                before_cd,
            )
        if _node_kind_name(stmt) == "If":
            body_name = self._resolve_body_returning_class_name_before(
                stmt.body,
                before_cd,
            )
            else_name = self._resolve_body_returning_class_name_before(
                stmt.else_body,
                before_cd,
            )
            if body_name == _NO_METACLASS_RETURN:
                if else_name == _NO_METACLASS_RETURN:
                    return _NO_METACLASS_RETURN
                return _AMBIGUOUS_METACLASS_RETURN
            if else_name == _NO_METACLASS_RETURN:
                return _AMBIGUOUS_METACLASS_RETURN
            if body_name == else_name:
                return body_name
            return _AMBIGUOUS_METACLASS_RETURN
        return _NO_METACLASS_RETURN

    def _resolve_body_returning_class_name_before(
        self,
        body,
        before_cd: ClassDef,
    ) -> str:
        selected = _NO_METACLASS_RETURN
        for body_stmt in body:
            stmt_name = self._resolve_stmt_returning_class_name_before(
                body_stmt,
                before_cd,
            )
            selected = self._merge_metaclass_return_names(selected, stmt_name)
            if selected == _AMBIGUOUS_METACLASS_RETURN:
                return selected
        return selected

    def _resolve_module_class_alias_before(
        self, alias_name: str, before_cd: ClassDef
    ) -> Optional[str]:
        for stmt in self.parent.ast_module.body:
            if stmt is before_cd:
                break
            if not _is_ast_node(stmt, Assign) or len(stmt.targets) != 1:
                continue
            target = stmt.targets[0]
            if not (
                _is_ast_node(target, Name)
                and target.ident == alias_name
                and _is_ast_node(stmt.value, Name)
            ):
                continue
            target_name = stmt.value.ident
            if target_name in self.classes:
                return target_name
        return None

    def _resolve_metaclass_name_from_bases(self, cd: ClassDef) -> Optional[str]:
        selected: Optional[str] = None
        for base_expr in cd.bases:
            if not _is_ast_node(base_expr, Name) or base_expr.ident == "object":
                continue
            base_info = self.classes.get(base_expr.ident)
            if base_info is None:
                continue
            candidate = base_info.metaclass_name
            if candidate is None:
                continue
            if selected is None:
                selected = candidate
                continue
            if candidate == selected:
                continue
            if self._class_info_is_subclass(candidate, selected):
                selected = candidate
                continue
            if self._class_info_is_subclass(selected, candidate):
                continue
            return _METACLASS_CONFLICT
        return selected

    def _class_info_is_subclass(
        self,
        class_name: str,
        base_name: str,
        seen: Optional[set[str]] = None,
    ) -> bool:
        if class_name == base_name:
            return True
        if seen is None:
            seen = set()
        if class_name in seen:
            return False
        seen.add(class_name)
        info = self.classes.get(class_name)
        if info is None:
            return False
        for base_expr in info.bases_ast:
            if not _is_ast_node(base_expr, Name) or base_expr.ident == "object":
                continue
            if self._class_info_is_subclass(base_expr.ident, base_name, seen):
                return True
        return False

    # ------------------------------------------------------ @dataclass

    def _dataclass_self_attr(self, span: SourceSpan, field_name: str) -> Attr:
        return Attr(
            span=span,
            ty=DynType(name="dyn"),
            obj=Name(span=span, ty=DynType(name="dyn"), ident="self"),
            name=field_name,
        )

    def _dataclass_other_attr(self, span: SourceSpan, field_name: str) -> Attr:
        return Attr(
            span=span,
            ty=DynType(name="dyn"),
            obj=Name(span=span, ty=DynType(name="dyn"), ident="other"),
            name=field_name,
        )

    def _dataclass_field_tuple(
        self,
        span: SourceSpan,
        var_name: str,
        field_names: list[str],
    ) -> TupleExpr:
        elem_ty = DynType(name="dyn")
        elems = tuple(
            Attr(
                span=span,
                ty=elem_ty,
                obj=Name(span=span, ty=DynType(name="dyn"), ident=var_name),
                name=field_name,
            )
            for field_name in field_names
        )
        return TupleExpr(
            span=span,
            ty=TupleType(name="tuple", elems=tuple(elem_ty for _ in elems)),
            elems=elems,
        )

    def _dataclass_match_args(
        self,
        cd: ClassDef,
        options: dict,
        body: list,
        field_names: list[str],
    ) -> tuple:
        """``__match_args__`` as CPython's ``@dataclass`` defines it.

        The field names in constructor order, unless the decorator says
        ``match_args=False`` or the class body assigns the name itself.
        A ``@valueclass`` is not a dataclass and gets nothing.
        """
        if not _class_has_dataclass_decorator(cd) or not options.get("match_args", True):
            return ()
        for stmt in body:
            if _is_ast_node(stmt, Assign) and any(
                _is_ast_node(target, Name) and target.ident == "__match_args__"
                for target in stmt.targets
            ):
                return ()
        span = cd.span
        str_ty = StrType(name="str")
        elems = tuple(StrLit(span=span, ty=str_ty, value=name) for name in field_names)
        value = TupleExpr(
            span=span,
            ty=TupleType(name="tuple", elems=tuple(str_ty for _ in elems)),
            elems=elems,
        )
        target = Name(span=span, ty=DynType(name="dyn"), ident="__match_args__")
        return (Assign(span=span, targets=(target,), value=value, annotation=None),)

    def _dataclass_synthetic_repr(
        self,
        cd: ClassDef,
        field_names: list[str],
    ) -> FuncDef:
        span = cd.span
        str_ty = StrType(name="str")
        # The receiver's class, which may be a subclass of this one.
        qualname = Attr(
            span, DynType("dyn"), self._dataclass_self_attr(span, "__class__"), "__qualname__",
        )
        expr: Expr = BinOp(
            span=span, ty=str_ty, op="+",
            lhs=Call(
                span, str_ty, Name(span, DynType("dyn"), "str"), (qualname,), (),
                builtin_callee=True,
            ),
            rhs=StrLit(span=span, ty=str_ty, value="("),
        )
        for idx, field_name in enumerate(field_names):
            if idx:
                expr = BinOp(
                    span=span,
                    ty=str_ty,
                    op="+",
                    lhs=expr,
                    rhs=StrLit(span=span, ty=str_ty, value=", "),
                )
            expr = BinOp(
                span=span,
                ty=str_ty,
                op="+",
                lhs=expr,
                rhs=StrLit(span=span, ty=str_ty, value=field_name + "="),
            )
            field_repr = Call(
                span=span,
                ty=str_ty,
                func=Name(span=span, ty=DynType(name="dyn"), ident="repr"),
                args=(self._dataclass_self_attr(span, field_name),),
                kwargs=(),
                builtin_callee=True,
            )
            expr = BinOp(span=span, ty=str_ty, op="+", lhs=expr, rhs=field_repr)
        expr = BinOp(
            span=span,
            ty=str_ty,
            op="+",
            lhs=expr,
            rhs=StrLit(span=span, ty=str_ty, value=")"),
        )
        return FuncDef(
            span=span,
            name="__repr__",
            args=(Arg("self", None, None, "pos", False),),
            return_ty=str_ty,
            body=(Return(span=span, value=expr),),
            decorators=(),
            is_method=True,
            is_async=False,
        )

    def _dataclass_synthetic_compare(
        self,
        cd: ClassDef,
        field_names: list[str],
        method_name: str,
        op: str,
    ) -> FuncDef:
        span = cd.span
        bool_ty = BoolType(name="bool")
        dynamic = DynType(name="dyn")
        self_name = Name(span=span, ty=dynamic, ident="self")
        other_name = Name(span=span, ty=dynamic, ident="other")
        # Follow Lib/dataclasses.py. A class mismatch must permit the
        # reflected comparison, including for classes with no fields.
        same_class = Compare(
            span=span, ty=bool_ty, op="is",
            lhs=self._dataclass_other_attr(span, "__class__"),
            rhs=self._dataclass_self_attr(span, "__class__"),
        )
        prefix = ()
        if method_name == "__eq__":
            prefix = (
                If(
                    span=span,
                    cond=Compare(span=span, ty=bool_ty, op="is", lhs=self_name, rhs=other_name),
                    body=(Return(span=span, value=BoolLit(span=span, ty=bool_ty, value=True)),),
                    else_body=(),
                ),
            )
            # a == b and c == d must not look up c or d on a false
            # result. Preserve that result object and truth-test it once.
            # A tuple would also skip __eq__ on identical field objects.
            result: Expr = BoolLit(span=span, ty=bool_ty, value=True)
            for index in range(len(field_names) - 1, -1, -1):
                field_name = field_names[index]
                term = Compare(
                    span=span, ty=dynamic, op="==",
                    lhs=self._dataclass_self_attr(span, field_name),
                    rhs=self._dataclass_other_attr(span, field_name),
                )
                if index == len(field_names) - 1:
                    result = term
                else:
                    result = BoolExpr(span=span, ty=dynamic, op="and", left=term, right=result)
        else:
            result = Compare(
                span=span, ty=dynamic, op=op,
                lhs=self._dataclass_field_tuple(span, "self", field_names),
                rhs=self._dataclass_field_tuple(span, "other", field_names),
            )
        body = prefix + (
            If(
                span=span, cond=same_class,
                body=(Return(span=span, value=result),),
                else_body=(
                    Return(span=span, value=Name(span=span, ty=dynamic, ident="NotImplemented")),
                ),
            ),
        )
        return FuncDef(
            span=span,
            name=method_name,
            args=(
                Arg("self", None, None, "pos", False),
                Arg("other", dynamic, None, "pos", False),
            ),
            return_ty=dynamic,
            body=body,
            decorators=(),
            is_method=True,
            is_async=False,
        )

    def _dataclass_synthetic_hash(
        self,
        cd: ClassDef,
        field_names: list[str],
    ) -> FuncDef:
        """CPython's @dataclass(frozen=True) with default eq synthesizes
        ``__hash__ = hash(field tuple)``.  Without this, the generic
        "__eq__ present and no __hash__ -> __hash__ = None" rule (correct
        for ordinary classes and unfrozen dataclasses) made every frozen
        dataclass unhashable: d[(Inner(1), Inner(2))] raised
        "unhashable type" where CPython hashes it.  Hashing the field
        tuple keeps the hash/eq contract, including for nested frozen
        dataclasses (their synthesized __hash__ recurses through the
        tuple hash)."""
        span = cd.span
        int_ty = IntType(name="int")
        tup = self._dataclass_field_tuple(span, "self", field_names)
        result = Call(
            span=span,
            ty=int_ty,
            func=Name(span=span, ty=DynType(name="dyn"), ident="hash"),
            args=(tup,),
            kwargs=(),
            builtin_callee=True,
        )
        return FuncDef(
            span=span,
            name="__hash__",
            args=(Arg("self", None, None, "pos", False),),
            return_ty=int_ty,
            body=(Return(span=span, value=result),),
            decorators=(),
            is_method=True,
            is_async=False,
        )

    def _dataclass_types(self, statement: Assign, user_has_init: bool) -> Assign:
        """The annotation texts a dataclass publishes for its docstring, with
        the module of each imported class. A leading "!" says that the
        constructor is the program's own; line ``__init__`` has its parameters."""
        lines = []
        for line in statement.value.value.split("\n"):
            name, _tab, text = line.partition("\t")
            pieces = text.split(IMPORTED_CLASS)
            resolved = pieces[0]
            for piece in pieces[1:]:
                end = 0
                while end < len(piece) and (piece[end].isalnum() or piece[end] == "_"):
                    end += 1
                info = self.classes.get(piece[:end])
                if info is None or not info.owning_module:
                    resolved = UNKNOWN
                    break
                resolved += info.owning_module + "." + info.name + piece[end:]
            lines.append(name + "\t" + resolved if name else "")
        if user_has_init and not any(line.startswith("__init__\t") for line in lines):
            lines.append("__init__\t" + UNKNOWN)
        value = ("!" if user_has_init else "") + "\n".join(lines)
        return Assign(
            statement.span, statement.targets,
            StrLit(statement.span, StrType(name="str"), value), None,
        )

    def _maybe_expand_dataclass(self, cd: ClassDef) -> ClassDef:
        """If ``cd`` carries a ``@dataclass`` decorator, synthesize
        ``__init__`` (and keep the other runtime-expected methods as
        TODO) and return a rewritten ClassDef with the decorator
        stripped. Otherwise return ``cd`` unchanged."""
        if not _class_has_dataclass_decorator(
            cd
        ) and not _class_has_valueclass_decorator(cd):
            return cd
        options = _dataclass_options(cd)
        if _class_has_valueclass_decorator(cd):
            options["frozen"] = True

        # Override by name without moving the first declaration. Imported
        # bases carry the same generated field signature as local bases.
        fields = {}
        for base_expr in reversed(cd.bases):
            if not _is_ast_node(base_expr, Name):
                continue
            base_info = self.classes.get(base_expr.ident)
            if base_info is None:
                continue
            base_args = base_info.dataclass_init_args
            if base_args is None:
                continue
            base_arguments = {}
            for default_index, a in enumerate(base_args):
                if a.name not in ("", "self"):
                    base_arguments[a.name] = (default_index, a)
            base_spec = dataclass_spec_fields(base_info.dataclass_spec)
            for base_field, base_flags in base_spec:
                if base_field not in base_arguments:
                    # field(init=False): the class supplies any default.
                    fields[base_field] = (None, None, base_flags)
                    continue
                default_index, a = base_arguments[base_field]
                default = a.default
                if (
                    _is_ast_node(default, Call)
                    and _is_ast_node(default.func, Name)
                    and default.func.ident == _DATACLASS_FACTORY_DEFAULT_SENTINEL
                    and default.span.file == "<pcc-dataclass-factory>"
                ):
                    span = default.span
                    factory = Call(
                        span, DynType("dyn"),
                        Name(span, DynType("dyn"), "__pcc_dataclass_inherited_factory__"),
                        (Name(cd.span, DynType("dyn"), base_expr.ident), IntLit(span, IntType("int"), default_index)), (),
                    )
                    default = Call(span, DynType("dyn"), default.func, (factory,), ())
                elif a.has_default:
                    # Inherit the object already captured by the base
                    # declaration, not its class-local default expression.
                    # That name is out of scope in the child, and even
                    # a resolvable expression must not be evaluated twice.
                    span = SourceSpan("<pcc-dataclass-default>", 0, 0, 0, 0)
                    default = Call(
                        span, DynType("dyn"),
                        Name(span, DynType("dyn"), "__pcc_dataclass_inherited_default__"),
                        (Name(cd.span, DynType("dyn"), base_expr.ident), IntLit(span, IntType("int"), default_index)), (),
                    )
                fields[a.name] = (_classgen_annotation_or_none(a), default, base_flags)

        remaining_body: list = []
        field_bindings = dataclasses_field_binding_names(self.parent.ast_module)
        class_kw_only = dataclass_kw_only(cd)
        types_statement = None
        for stmt in cd.body:
            ann = _classgen_annotation_or_none(stmt)
            is_dataclass_field = (
                _is_ast_node(stmt, Assign)
                and len(stmt.targets) == 1
                and _is_ast_node(stmt.targets[0], Name)
                and ann is not None
            )
            if (ann is None and _is_ast_node(stmt, Assign) and _is_ast_node(stmt.targets[0], Name)
                    and stmt.targets[0].ident == TYPES_ATTRIBUTE):
                types_statement = stmt
                continue
            marker = dataclass_marker(stmt) if is_dataclass_field else ""
            if marker == "KW_ONLY":
                class_kw_only = True
                continue
            if marker == "ClassVar":
                fields[stmt.targets[0].ident] = (None, None, "x")
                if stmt.has_value:
                    remaining_body.append(Assign(stmt.span, stmt.targets, stmt.value, None))
                continue
            if is_dataclass_field:
                name = stmt.targets[0].ident
                flags = dataclass_field_flags(
                    stmt.value if stmt.has_value else None, field_bindings, class_kw_only,
                )
                if marker == "InitVar":
                    flags = "v" + flags
                    ann = DynType("dyn")
                default = (
                    _classgen_dataclass_factory_default(self.parent, stmt.value)
                    if stmt.has_value else None
                )
                if not _class_has_valueclass_decorator(cd):
                    ann = assignment_storage_annotation(
                        ann, default if default is not None else stmt.value, stmt.has_value,
                    )
                if (
                    _is_ast_node(default, Call)
                    and _is_ast_node(default.func, Name)
                    and default.func.ident == _DATACLASS_FACTORY_DEFAULT_SENTINEL
                    and default.span.file == "<pcc-dataclass-factory>"
                    and "i" in flags
                ):
                    # No constructor argument carries the factory: the class
                    # keeps it, and every construction calls it.
                    remaining_body.append(Assign(
                        stmt.span,
                        (Name(stmt.span, DynType("dyn"), _dataclass_factory_attribute(name)),),
                        default.args[0], None,
                    ))
                    default = None
                elif (
                    _is_ast_node(default, Call)
                    and _is_ast_node(default.func, Name)
                    and default.func.ident == _DATACLASS_FACTORY_DEFAULT_SENTINEL
                    and default.span.file == "<pcc-dataclass-factory>"
                ):
                    capture_name = self._fresh("__pcc_dataclass_factory_" + cd.name + "_" + name)
                    capture = Call(
                        default.span, DynType("dyn"),
                        Name(default.span, DynType("dyn"), "__pcc_dataclass_factory_capture__"),
                        (StrLit(default.span, StrType("str"), capture_name), default.args[0]), (),
                    )
                    remaining_body.append(ExprStmt(default.span, capture))
                    default = Call(default.span, default.ty, default.func, (Name(default.span, DynType("dyn"), capture_name),), ())
                elif default is not None and not _class_has_valueclass_decorator(cd):
                    # The class namespace and constructor signature share the
                    # same definition-time object. Publish once in source
                    # order, then capture that class-local name in __init__.
                    remaining_body.append(Assign(stmt.span, stmt.targets, default, stmt.annotation))
                    default = Name(default.span, ann or DynType("dyn"), name)
                # Required fields have no initializer; explicit None remains
                # a real default in the generated constructor signature.
                fields[name] = (ann, default, flags)
                continue
            remaining_body.append(stmt)

        # Build synthetic __init__(self, <fields>): self.<f> = <f>.
        span = cd.span
        init_args: list = [
            Arg(
                name="self",
                annotation=None,
                default=None,
                kind="pos",
                has_default=False,
            )
        ]
        init_stmts: list = []
        positional_names: list[str] = []
        repr_names: list[str] = []
        compare_names: list[str] = []
        hash_names: list[str] = []
        keyword_args: list = []
        dynamic = DynType(name="dyn")
        post_init_arguments: list = []
        for fname, field in fields.items():
            ann, default, flags = field
            if "x" in flags:
                continue
            if "v" in flags:
                post_init_arguments.append(Name(span, dynamic, fname))
                argument = Arg(
                    name=fname, annotation=ann, default=default,
                    kind="kw_only" if "k" in flags else "pos", has_default=default is not None,
                )
                if "k" in flags:
                    keyword_args.append(argument)
                else:
                    positional_names.append(fname)
                    init_args.append(argument)
                continue
            if "r" not in flags:
                repr_names.append(fname)
            if "c" not in flags:
                compare_names.append(fname)
            if "H" in flags or ("h" not in flags and "c" not in flags):
                hash_names.append(fname)
            if "i" in flags:
                if "d" not in flags and "f" not in flags:
                    continue
                attribute = _dataclass_factory_attribute(fname) if "f" in flags else fname
                initial = Attr(
                    span, dynamic,
                    Attr(span, dynamic, Name(span, dynamic, "self"), "__class__"), attribute,
                )
                if "f" in flags:
                    initial = Call(span, dynamic, initial, (), ())
                init_stmts.append(Assign(
                    span, (Attr(span, dynamic, Name(span, dynamic, "self"), fname),), initial, None,
                ))
                continue
            argument = Arg(
                name=fname,
                annotation=ann,
                default=default,
                kind="kw_only" if "k" in flags else "pos",
                has_default=default is not None,
            )
            if "k" in flags:
                keyword_args.append(argument)
            else:
                positional_names.append(fname)
                init_args.append(argument)
            init_stmts.append(
                Assign(
                    span=span,
                    targets=(
                        Attr(
                            span=span,
                            ty=DynType(name="dyn"),
                            obj=Name(span=span, ty=DynType(name="dyn"), ident="self"),
                            name=fname,
                        ),
                    ),
                    value=Name(span=span, ty=(ann or DynType(name="dyn")), ident=fname),
                    annotation=None,
                )
            )
        init_args.extend(keyword_args)
        user_has_post_init = any(
            _is_ast_node(s, FuncDef) and s.name == "__post_init__"
            for s in remaining_body
        )
        inherited_post_init = False
        pending_post_init_bases = list(cd.bases)
        seen_post_init_bases = {}
        while pending_post_init_bases and not inherited_post_init:
            base_expr = pending_post_init_bases.pop()
            if not _is_ast_node(base_expr, Name):
                continue
            base_name = base_expr.ident
            if base_name in seen_post_init_bases:
                continue
            seen_post_init_bases[base_name] = True
            base_info = self.classes.get(base_name)
            if base_info is None:
                continue
            if base_info.expanded_cd is None:
                # An imported class publishes its methods, inherited ones too.
                inherited_post_init = (
                    self.parent._resolve_method_mro(base_name, "__post_init__") is not None
                )
                continue
            for base_stmt in base_info.expanded_cd.body:
                if (
                    _is_ast_node(base_stmt, FuncDef)
                    and base_stmt.name == "__post_init__"
                ):
                    inherited_post_init = True
                    break
            if not inherited_post_init:
                pending_post_init_bases.extend(base_info.expanded_cd.bases)
        if user_has_post_init or inherited_post_init:
            init_stmts.append(
                ExprStmt(
                    span=span,
                    expr=Call(
                        span=span,
                        ty=DynType(name="dyn"),
                        func=Attr(
                            span=span,
                            ty=DynType(name="dyn"),
                            obj=Name(
                                span=span,
                                ty=DynType(name="dyn"),
                                ident="self",
                            ),
                            name="__post_init__",
                        ),
                        args=tuple(post_init_arguments),
                        kwargs=(),
                    ),
                )
            )
        if not init_stmts:
            init_stmts = [Pass(span=span)]

        final_line = cd.span.line
        for statement in cd.body:
            final_line = max(final_line, statement.span.line, statement.span.end_line)
        init_span = SourceSpan(cd.span.file, final_line + 1, 0, final_line + 1, 0)
        synthetic_init = FuncDef(
            span=init_span,
            name="__init__",
            args=tuple(init_args),
            return_ty=NoneType(name="None"),
            body=tuple(init_stmts),
            decorators=(),
            is_method=True,
            is_async=False,
        )

        # Only add a synthetic __init__ if the user didn't define one
        # themselves.
        user_has_init = any(
            _is_ast_node(s, FuncDef) and s.name == "__init__" for s in remaining_body
        )
        # Field declarations remain separate from the live constructor. A
        # user-defined or later rebound __init__ does not redefine fields.
        self._dataclass_init_args[cd.name] = tuple(init_args)
        spec = dataclass_spec_text([(fname, field[2]) for fname, field in fields.items()])
        self._dataclass_specs[cd.name] = spec
        self._dataclass_generated_init[cd.name] = not user_has_init
        new_body = list(remaining_body)
        new_body.extend(self._dataclass_match_args(cd, options, remaining_body, positional_names))
        # dataclasses.fields(), is_dataclass() and replace() read this text; a
        # valueclass is a dataclass too.
        new_body.append(Assign(
            span, (Name(span, dynamic, "__pcc_dataclass_fields__"),),
            StrLit(span, StrType(name="str"), spec), None,
        ))
        if types_statement is not None:
            new_body.append(self._dataclass_types(types_statement, user_has_init))
        if not user_has_init:
            new_body.append(synthetic_init)
        existing_methods = {s.name for s in new_body if _is_ast_node(s, FuncDef)}
        insert_at = 1 if not user_has_init else 0
        # CPython's dataclass options: repr=False and eq=False add no method
        # (eq=False keeps the inherited identity __eq__ and __hash__);
        # __hash__ is synthesized for unsafe_hash=True or eq and frozen,
        # unless the class body sets __hash__ itself.
        explicit_hash = "__hash__" in existing_methods
        for body_stmt in remaining_body:
            if _is_ast_node(body_stmt, Assign):
                for target in body_stmt.targets:
                    if _is_name_node(target) and target.ident == "__hash__":
                        explicit_hash = True
        if bool(options.get("repr", True)) and "__repr__" not in existing_methods:
            new_body.insert(insert_at, self._dataclass_synthetic_repr(cd, repr_names))
            insert_at += 1
        if bool(options.get("eq", True)) and "__eq__" not in existing_methods:
            new_body.insert(
                insert_at,
                self._dataclass_synthetic_compare(cd, compare_names, "__eq__", "=="),
            )
            insert_at += 1
        if not explicit_hash and (
            bool(options.get("unsafe_hash", False))
            or (bool(options.get("frozen", False)) and bool(options.get("eq", True)))
        ):
            # frozen + (default) eq: CPython synthesizes __hash__ rather
            # than clearing it; see _dataclass_synthetic_hash.
            new_body.insert(
                insert_at,
                self._dataclass_synthetic_hash(cd, hash_names),
            )
            insert_at += 1
        if bool(options.get("order", False)):
            for method_name, op in (
                ("__lt__", "<"),
                ("__le__", "<="),
                ("__gt__", ">"),
                ("__ge__", ">="),
            ):
                if method_name not in existing_methods:
                    new_body.insert(
                        insert_at,
                        self._dataclass_synthetic_compare(
                            cd,
                            compare_names,
                            method_name,
                            op,
                        ),
                    )
                    insert_at += 1

        return ClassDef(
            span=cd.span,
            name=cd.name,
            bases=cd.bases,
            keywords=cd.keywords,
            decorators=(),
            body=tuple(new_body),
            source_name=cd.source_name,
        )

    def _class_decorator_is_noop(self, dec: Expr) -> bool:
        dname = _simple_decorator_name(dec)
        return dname in (
            "runtime_checkable",
            "typing.runtime_checkable",
            "final",
            "typing.final",
            "valueclass",
            "pcc.valueclass",
            "set_module",
            "_set_module",
        )

    def _base_expr_matches_name(
        self,
        expr: Expr,
        names: tuple[str, ...],
        seen: set[str],
    ) -> bool:
        if _is_ast_node(expr, Name):
            if expr.ident in names:
                return True
            if expr.ident in seen:
                return False
            seen.add(expr.ident)
            info = self.classes.get(expr.ident)
            if info is None:
                return False
            for base in info.bases_ast:
                if self._base_expr_matches_name(base, names, seen):
                    return True
            return False
        if _is_ast_node(expr, Attr):
            return expr.name in names
        if _is_ast_node(expr, Subscript):
            return self._base_expr_matches_name(expr.obj, names, seen)
        return False

    def _class_has_base_named(
        self,
        cd: ClassDef,
        names: tuple[str, ...],
    ) -> bool:
        for base in cd.bases:
            if self._base_expr_matches_name(base, names, set()):
                return True
        return False

    def _class_keyword_is_noop(self, cd: ClassDef, key: str) -> bool:
        if key == "metaclass":
            return True
        if self._class_keyword_supported_by_metaclass(cd, key):
            return True
        if key in ("total", "closed", "extra_items"):
            return self._class_has_base_named(cd, ("TypedDict",))
        return False

    def _class_keyword_supported_by_metaclass(
        self,
        cd: ClassDef,
        key: str,
    ) -> bool:
        metaclass_name = self._resolve_metaclass_name_for_class(cd)
        if metaclass_name is None:
            return False
        meta_info = self.classes.get(metaclass_name)
        if meta_info is None:
            return False
        for method_name in ("__prepare__", "__new__"):
            if method_name not in meta_info.methods:
                continue
            fd = self._find_method_def(metaclass_name, method_name)
            if fd is not None and self._func_accepts_keyword(fd, key):
                return True
        return False

    def _func_accepts_keyword(self, fd: FuncDef, key: str) -> bool:
        for arg in fd.args:
            if arg.kind == "**kwargs":
                return True
            if arg.name == key and arg.kind != "pos_only":
                return True
        return False

    def _class_global_name(self, cname: str) -> str:
        mod = self.parent.ast_module.name or "mod"
        sanitised_mod = module_symbol_suffix(mod)
        return f".class.{sanitised_mod}.{identifier_symbol(cname)}"

    def _top_level_function_exists(self, name: str) -> bool:
        for stmt in self.parent.ast_module.body:
            if _is_ast_node(stmt, FuncDef) and stmt.name == name:
                return True
        return False

    def _method_symbol(self, class_name: str, method_name: str) -> str:
        mod = self.parent.ast_module.name or "mod"
        sanitised_mod = module_symbol_suffix(mod)
        if self._top_level_function_exists(class_name + "_" + method_name):
            return f"user_{sanitised_mod}_{identifier_symbol(class_name)}__method_{identifier_symbol(method_name)}"
        return f"user_{sanitised_mod}_{identifier_symbol(class_name)}_{identifier_symbol(method_name)}"

    def _collect_fields_and_declare_methods(
        self, cd: ClassDef, info: ClassInfo
    ) -> None:
        """Scan the class body to find declared fields and methods."""
        enum_like = self._is_enum_like_class(cd)
        protocol_like = self._is_protocol_like_class(cd)
        next_enum_value = 1
        abstract_methods: list[str] = []
        rebound = _rebound_class_names(cd.body)
        info.attribute_names = frozenset(class_attribute_names(info.name, cd.body))
        for statement_index, stmt in enumerate(cd.body):
            if (statement_index == 0 and _is_ast_node(stmt, ExprStmt)
                    and _is_ast_node(stmt.expr, StrLit)):
                self._declare_class_attr(info, "__doc__", stmt.expr)
                continue
            if _is_ast_node(stmt, Pass):
                continue
            run = run_call_parts(stmt)
            if run is not None:
                # The names a compound statement of the body may bind.
                for bound_name in run[1]:
                    self._declare_class_binding(info, bound_name)
                continue
            if _is_ast_node(stmt, Assign):
                if not stmt.has_value:
                    if protocol_like:
                        for target in stmt.targets:
                            if (_is_ast_node(target, Name)
                                    and not target.ident.startswith("_")
                                    and target.ident not in info.protocol_members):
                                info.protocol_members.append(target.ident)
                    continue
                alias_source = None
                property_fget_alias = False
                alias_targets: list[Name] = []
                if _is_ast_node(stmt.value, Name) and stmt.value.ident in info.methods:
                    alias_source = stmt.value.ident
                    for target in stmt.targets:
                        if _is_ast_node(target, Name):
                            alias_targets.append(target)
                        else:
                            alias_source = None
                            break
                elif (
                    _is_ast_node(stmt.value, Attr)
                    and stmt.value.name == "fget"
                    and _is_ast_node(stmt.value.obj, Name)
                    and info.method_kinds.get(stmt.value.obj.ident) == "property_getter"
                ):
                    alias_source = stmt.value.obj.ident
                    property_fget_alias = True
                    for target in stmt.targets:
                        if _is_ast_node(target, Name):
                            alias_targets.append(target)
                        else:
                            alias_source = None
                            break
                elif self._is_walrus_sentinel(stmt.value):
                    chain_target, final_value = stmt.value.args
                    if (
                        _is_ast_node(final_value, Name)
                        and final_value.ident in info.methods
                    ):
                        alias_source = final_value.ident
                        for target in stmt.targets:
                            if _is_ast_node(target, Name):
                                alias_targets.append(target)
                            else:
                                alias_source = None
                                break
                        if alias_source is not None:
                            alias_targets.extend(
                                self._collect_chained_assignment_targets(chain_target)
                            )
                # info keeps one method for a name, so an alias of or to a
                # name bound again is an ordinary attribute.
                aliases = alias_source is not None and alias_source not in rebound
                for target in alias_targets:
                    if target.ident in rebound:
                        aliases = False
                if aliases:
                    for target in alias_targets:
                        self._declare_method_alias(info, target.ident, alias_source)
                        if property_fget_alias:
                            info.method_kinds[target.ident] = "instance"
                    continue
                # Class-level assignments are class attributes. Instance
                # fields come from dataclass expansion or ``self.x`` writes.
                for t in stmt.targets:
                    unpack_pairs = self._class_attr_unpack_pairs(t, stmt.value)
                    if unpack_pairs is not None:
                        for attr_name, attr_value in unpack_pairs:
                            self._declare_class_attr(info, attr_name, attr_value)
                        continue
                    if _is_ast_node(t, Name):
                        if (
                            _is_ast_node(stmt.value, Name)
                            and stmt.value.ident in info.methods
                            and stmt.value.ident not in rebound
                            and t.ident not in rebound
                        ):
                            src_name = stmt.value.ident
                            info.methods[t.ident] = info.methods[src_name]
                            src_ref = info.method_refs.get(src_name)
                            if src_ref is not None:
                                info.method_refs[t.ident] = src_ref
                            info.method_kinds[t.ident] = info.method_kinds.get(
                                src_name,
                                "instance",
                            )
                            for method_name, method_def in reversed(info.method_defs):
                                if method_name == src_name:
                                    info.method_defs.append((t.ident, method_def))
                                    break
                            continue
                        if t.ident == "__slots__":
                            self._declare_slots(info, stmt.value)
                        if enum_like and not t.ident.startswith("_"):
                            enum_value = self._enum_member_value(
                                stmt.value,
                                next_enum_value,
                            )
                            if enum_value is not None:
                                info.enum_members[t.ident] = enum_value
                                next_enum_value = max(
                                    next_enum_value,
                                    enum_value + 1,
                                )
                            elif _is_ast_node(stmt.value, StrLit):
                                info.enum_string_members[t.ident] = str(
                                    stmt.value.value
                                )
                        if (
                            protocol_like
                            and _classgen_annotation_or_none(stmt) is not None
                            and not t.ident.startswith("_")
                            and t.ident not in info.protocol_members
                        ):
                            info.protocol_members.append(t.ident)
                        self._declare_class_attr(info, t.ident, stmt.value)
                        if self._is_walrus_sentinel(stmt.value):
                            chain_target, final_value = stmt.value.args
                            for (
                                chained_name
                            ) in self._collect_chained_assignment_targets(chain_target):
                                self._declare_class_attr(
                                    info,
                                    chained_name.ident,
                                    final_value,
                                )
                continue
            if _is_ast_node(stmt, Delete):
                for target in stmt.targets:
                    if _is_ast_node(target, Name):
                        info.class_attrs.pop(target.ident, None)
                        info.class_attr_values.pop(target.ident, None)
                        self._remove_class_attr_initializers(info, target.ident)
                continue
            if _is_ast_node(stmt, FuncDef):
                self._declare_method(cd, stmt, info)
                if self._func_is_abstract(stmt):
                    abstract_methods.append(stmt.name)
                self._collect_method_instance_fields(cd, stmt, info)
                continue
            # Ignore anything else (nested classes etc.) until a later
            # phase picks them up.
            # Only the leading string expression is class documentation.

        # The class statement hands these to the runtime abc hook, which
        # marks their functions and computes __abstractmethods__ as
        # ABCMeta.__new__ does; a class abc does not manage has none.
        unique_abstract: list[str] = []
        for name in abstract_methods:
            if name not in unique_abstract:
                unique_abstract.append(name)
        info.abstract_methods = tuple(unique_abstract)

    def _collect_method_instance_fields(
        self,
        cd: ClassDef,
        fd: FuncDef,
        info: ClassInfo,
    ) -> None:
        """Discover ``self`` writes across control flow and unpack targets."""
        from pcc.frontends.python.pipeline_exports import instance_field_assignment_statements

        def add_target(target, value_expr) -> None:
            if _is_ast_node(target, (TupleExpr, ListExpr)):
                for elem in target.elems:
                    add_target(elem, value_expr)
                return
            if not (
                _is_ast_node(target, Attr)
                and _is_ast_node(target.obj, Name)
                and target.obj.ident == "self"
                and target.name != "__class__"
            ):
                return
            if info.dynamic_layout:
                return
            field_name = _mangle_private_name(cd.name, target.name)
            if field_name not in info.field_names:
                info.field_names.append(field_name)
            field_ty = getattr(target, "ty", None)
            if field_ty is None or _is_ast_node(field_ty, DynType):
                field_ty = getattr(value_expr, "ty", None)
            if field_ty is not None:
                info.field_types[field_name] = field_ty

        for stmt in instance_field_assignment_statements(fd.body):
            if _is_ast_node(stmt, Assign):
                for target in stmt.targets:
                    add_target(target, stmt.value)
                continue
            if _is_ast_node(stmt, AugAssign):
                add_target(stmt.target, stmt.value)

    def _is_enum_like_class(self, cd: ClassDef) -> bool:
        for base in cd.bases:
            if _is_ast_node(base, Name) and base.ident in ("Enum", "IntEnum"):
                return True
            if (
                _is_ast_node(base, Attr)
                and base.name in ("Enum", "IntEnum")
                and _is_ast_node(base.obj, Name)
                and self.parent._native_builtin_module_for_name(base.obj.ident)
                == "enum"
            ):
                return True
        return False

    def _is_protocol_like_class(self, cd: ClassDef) -> bool:
        for base in cd.bases:
            if _is_ast_node(base, Name) and base.ident == "Protocol":
                return True
        return False

    def _enum_member_value(self, value_expr: Expr, next_auto: int) -> Optional[int]:
        if _is_ast_node(value_expr, BoolLit):
            return 1 if value_expr.value else 0
        if _is_ast_node(value_expr, IntLit):
            return int(value_expr.value)
        if (
            _is_ast_node(value_expr, Call)
            and not value_expr.args
            and not value_expr.kwargs
        ):
            if _is_ast_node(value_expr.func, Name) and value_expr.func.ident == "auto":
                return next_auto
            if (
                _is_ast_node(value_expr.func, Attr)
                and value_expr.func.name == "auto"
                and _is_ast_node(value_expr.func.obj, Name)
                and self.parent._native_builtin_module_for_name(
                    value_expr.func.obj.ident
                )
                == "enum"
            ):
                return next_auto
        return None

    def _func_is_abstract(self, fd: FuncDef) -> bool:
        for dec in fd.decorators:
            dname = _simple_decorator_name(dec)
            if (
                _classgen_name_eq(dname, "abstractmethod")
                or _classgen_name_eq(dname, "abc.abstractmethod")
                or _classgen_name_eq(dname, "abstractclassmethod")
                or _classgen_name_eq(dname, "abc.abstractclassmethod")
                or _classgen_name_eq(dname, "abstractstaticmethod")
                or _classgen_name_eq(dname, "abc.abstractstaticmethod")
                or _classgen_name_eq(dname, "abstractproperty")
                or _classgen_name_eq(dname, "abc.abstractproperty")
            ):
                return True
        return False

    def _declare_metaclass_literal_attrs(
        self,
        cd: ClassDef,
        info: ClassInfo,
    ) -> None:
        metaclass_name = info.metaclass_name
        if metaclass_name is None:
            return
        for stmt in self.parent.ast_module.body:
            if not _is_ast_node(stmt, ClassDef) or stmt.name != metaclass_name:
                continue
            for body_stmt in stmt.body:
                if not _is_ast_node(body_stmt, FuncDef):
                    continue
                if body_stmt.name == "__prepare__":
                    self._declare_prepare_literal_namespace_attrs(info, body_stmt)
                    continue
                if body_stmt.name != "__new__":
                    continue
                for inner in body_stmt.body:
                    if not _is_ast_node(inner, Assign) or len(inner.targets) != 1:
                        continue
                    target = inner.targets[0]
                    if not (
                        _is_ast_node(target, Subscript)
                        and _is_ast_node(target.obj, Name)
                        and target.obj.ident == "ns"
                        and _is_ast_node(target.idx, StrLit)
                    ):
                        continue
                    if _is_ast_node(inner.value, (StrLit, IntLit, BoolLit, NoneLit)):
                        self._declare_class_attr(
                            info,
                            target.idx.value,
                            inner.value,
                        )
            return

    def _declare_prepare_literal_namespace_attrs(
        self,
        info: ClassInfo,
        fd: FuncDef,
    ) -> None:
        for stmt in fd.body:
            if not _is_ast_node(stmt, Return):
                continue
            value = stmt.value
            if not _is_ast_node(value, DictExpr):
                continue
            for key_expr, value_expr in value.pairs:
                if not _is_ast_node(key_expr, StrLit):
                    continue
                attr_name = key_expr.value
                if attr_name in info.methods or attr_name in info.class_attr_values:
                    continue
                if _is_ast_node(value_expr, Name):
                    fn = self.parent.functions.get(value_expr.ident)
                    if fn is not None:
                        info.methods[attr_name] = fn
                        info.method_refs[attr_name] = ir.Value(
                            fn.type,
                            "@" + str(fn.name),
                        )
                        info.method_kinds[attr_name] = "instance"
                        continue
                if _is_ast_node(value_expr, (StrLit, IntLit, BoolLit, NoneLit)):
                    self._declare_class_attr(info, attr_name, value_expr)
            return

    def _resolve_preceding_class_literal_defaults(
        self,
        fd: FuncDef,
        info: ClassInfo,
    ) -> FuncDef:
        """Snapshot safe class-body constants used by method defaults.

        Python evaluates a method default while executing the surrounding
        class body, so a bare name may resolve to an earlier class attribute.
        Preserve safe constants for the direct native ABI. Nonliteral defaults
        are evaluated by source-ordered class initialization and retained in
        the runtime signature; calls must not consult a later class rebind.
        """
        resolved_args: list[Arg] = []
        changed = False
        for arg in fd.args:
            default = arg.default
            if _is_ast_node(default, Name):
                class_attr_name = self.mangle_private_attr_name(
                    info,
                    default.ident,
                )
                class_value = info.class_attr_values.get(class_attr_name)
                if _is_ast_node(
                    class_value,
                    (IntLit, FloatLit, StrLit, BoolLit, NoneLit),
                ):
                    default = class_value
                    changed = True
            resolved_args.append(
                Arg(
                    name=arg.name,
                    annotation=arg.annotation,
                    default=default,
                    kind=arg.kind,
                    has_default=arg.has_default,
                    annotation_contract=arg.annotation_contract,
                )
            )
        if not changed:
            return fd
        return FuncDef(
            span=fd.span,
            name=fd.name,
            args=tuple(resolved_args),
            return_ty=fd.return_ty,
            body=fd.body,
            decorators=fd.decorators,
            is_method=fd.is_method,
            is_async=fd.is_async,
            has_return_annotation=fd.has_return_annotation,
            manual_pointer_abi=fd.manual_pointer_abi,
            source_name=fd.source_name,
        )

    def _declare_method(self, cd: ClassDef, fd: FuncDef, info: ClassInfo) -> None:
        """Declare one method function. Body is emitted separately."""
        fd = self._resolve_preceding_class_literal_defaults(fd, info)
        kind = "instance"
        for dec in fd.decorators:
            dname = _simple_decorator_name(dec)
            if _classgen_name_eq(dname, "staticmethod"):
                kind = "static"
            elif _classgen_name_eq(dname, "classmethod"):
                kind = "classmethod"
            elif self.parent._native_builtin_value_kind_for_expr(dec) in (
                    "pcc.virtual_thread.continuation_factory", "pcc.virtual_thread.transparent_call"):
                continue
            elif (
                _classgen_name_eq(dname, "property")
                or _classgen_name_eq(dname, "cached_property")
                or _classgen_name_eq(dname, "functools.cached_property")
            ):
                kind = "property_getter"
            elif _classgen_name_endswith(dname, ".setter"):
                # ``@<name>.setter`` — Phase-3 follow-up: pair with the
                # existing property entry.
                kind = "property_setter"
            elif _classgen_name_endswith(dname, ".deleter"):
                kind = "property_deleter"
            elif (
                _classgen_name_eq(dname, "abstractmethod")
                or _classgen_name_eq(dname, "abc.abstractmethod")
                or _classgen_name_eq(dname, "abstractclassmethod")
                or _classgen_name_eq(dname, "abc.abstractclassmethod")
                or _classgen_name_eq(dname, "abstractstaticmethod")
                or _classgen_name_eq(dname, "abc.abstractstaticmethod")
                or _classgen_name_eq(dname, "abstractproperty")
                or _classgen_name_eq(dname, "abc.abstractproperty")
            ):
                # pcc doesn't enforce abstractness at compile time;
                # treat as a no-op decorator so the method is declared
                # as a regular instance method and the class lowering
                # proceeds. Runtime instantiation of a class with an
                # unimplemented abstract method will happily run the
                # (usually ``raise NotImplementedError``) body — pcc
                # matches Python's non-strict behaviour here.
                continue
            elif _classgen_name_eq(dname, "errstate") or _classgen_name_endswith(
                dname,
                ".errstate",
            ):
                # Warning/numeric-state decorators are metadata for pcc's
                # closed-world no-libpython path. They do not alter the native
                # method's call shape.
                continue
            elif (
                # functools.cache and lru_cache never get here: py_lift
                # applies them at class creation (method_decorators).
                (
                    _classgen_name_endswith(dname, ".cache")
                    and not _classgen_name_eq(dname, "functools.cache")
                )
                or _classgen_name_endswith(dname, ".cached")
                or (
                    dname is not None
                    and "Cache" in str(dname)
                    and _classgen_name_endswith(dname, ".me")
                )
            ):
                # Memoization decorators preserve the method ABI. pcc can
                # safely compile the uncached body when the cache wrapper is
                # not needed for correctness.
                continue
            elif _is_ast_node(dec, Call) and (
                _classgen_name_eq(_simple_decorator_name(dec.func), "TOKEN")
                or _classgen_name_eq(_simple_decorator_name(dec.func), "lex.TOKEN")
            ):
                # PLY regex decorators only annotate token regexes for
                # runtime reflection. They do not change the method's
                # call shape, so a compile-time no-op is sufficient.
                continue
            else:
                raise NotImplementedError(
                    f"Layer 1 does not handle decorator {dname!r} on method "
                    f"{cd.name}.{fd.name}"
                )
        # For @<name>.setter / @<name>.deleter we keep the getter's
        # "property_getter" entry intact — mutators are looked up
        # separately by scanning the AST decorators at emit time.
        if self.parent._funcdef_is_continuation_factory(fd):
            if kind != "instance" or (fd.name.startswith("__") and fd.name.endswith("__")):
                raise L1CodegenError("continuation_factory requires an ordinary instance method")
            if not isinstance(fd.return_ty, DynType):
                raise L1CodegenError("continuation_factory requires an inferred or Any return type")
        if kind == "instance" and implicit_classmethod(fd.name):
            kind = "classmethod"
        if kind != "property_setter" and kind != "property_deleter":
            info.method_kinds[fd.name] = kind

        box_int_abi = (
            self.parent._should_box_python_ints()
            if info.valueclass
            else self.parent._funcdef_uses_boxed_int_abi(
                fd, c_abi_sym=self.parent._func_c_abi_export_symbol(fd)
            )
        )
        if kind == "static":
            # No receiver prepended. All params are declared-only.
            decl_args = fd.args
        elif not fd.args:
            raise NotImplementedError(
                f"method {cd.name}.{fd.name} must have at least one argument "
                "(the 'self' receiver)"
            )
        else:
            decl_args = fd.args

        # Build LLVM signature: static methods omit the receiver, all
        # other kinds carry an i8* (PyInstance / PyClass pointer) as the
        # first param. Subsequent params go through the parent's type
        # logic.
        if kind == "static":
            param_types: list[ir.Type] = []
            iter_args = decl_args
        else:
            receiver_ty = _PTR
            if info.valueclass and decl_args:
                payload_ty = _classgen_valueclass_payload_ir_type(
                    decl_args[0].annotation
                )
                if payload_ty is not None:
                    receiver_ty = payload_ty
            param_types = [receiver_ty]
            iter_args = decl_args[1:]
        for arg in iter_args:
            # Bare ``*`` separator: no runtime slot — matches the
            # top-level ``_declare_user_function`` filter so the
            # generated method signature matches what the caller +
            # ``_resolve_call_kwargs`` produce.
            if arg.name == "":
                continue
            ir_ty, _ = self.parent._param_ir_and_bind_type(
                arg,
                require_annotation=False,
                owner_name=f"{cd.name}.{fd.name}",
                box_int_params=box_int_abi,
            )
            param_types.append(ir_ty)

        is_generator = (
            self.parent._funcdef_has_yield_sentinel(fd)
            or cd.name + "." + fd.name
            in getattr(self.parent, "_vthread_may_park_method_keys", set())
        )
        if is_generator:
            ret_ty = _PTR
        elif (
            _classgen_type_name(fd.return_ty) in ("None", "NoneType")
            or _is_ast_node(fd.return_ty, NoneType)
        ):
            ret_ty = _VOID
        elif box_int_abi and _is_ast_node(fd.return_ty, IntType) and fd.return_ty.name == "int":
            ret_ty = _PTR
        else:
            ret_ty = self.parent._map_type(fd.return_ty)
        if fd.is_async and isinstance(ret_ty, ir.VoidType):
            ret_ty = _PTR

        fnty = ir.FunctionType(ret_ty, param_types, var_arg=False)
        sym = self._method_symbol(cd.name, fd.name)
        if kind == "property_setter":
            sym = sym + ".setter"
        if kind == "property_deleter":
            sym = sym + ".deleter"
        existing = self.parent.module.globals.get(sym)
        if isinstance(existing, ir.Function):
            fn = existing
        else:
            fn = ir.Function(self.parent.module, fnty, name=sym)
            fn.linkage = "external"
        runtime_decl_args = [a for a in decl_args if a.name != ""]
        if kind == "static":
            for ir_arg, ast_arg in zip(fn.args, runtime_decl_args):
                ir_arg.name = identifier_symbol(ast_arg.name)
        else:
            fn.args[0].name = identifier_symbol(runtime_decl_args[0].name)  # "self" or "cls"
            for ir_arg, ast_arg in zip(fn.args[1:], runtime_decl_args[1:]):
                ir_arg.name = identifier_symbol(ast_arg.name)
        # Methods named via ``@<name>.setter`` / ``@<name>.deleter``
        # re-declare a previously emitted FuncDef — their ``fd.name`` is
        # the property name, so we register them separately rather than
        # overwriting the getter in ``info.methods``.
        if kind == "property_setter":
            info.property_setters[fd.name] = fn
        elif kind == "property_deleter":
            info.property_deleters[fd.name] = fn
        else:
            info.method_defs.append((fd.name, fd))
            if fd.name == "__init__":
                info.init_fn = fn
                info.init_param_types = list(param_types)
                info.init_returns_void = _classgen_ir_type_is_void(ret_ty)
            info.methods[fd.name] = fn
            info.method_refs[fd.name] = ir.Value(fn.type, "@" + sym)
            if kind == "property_getter":
                info.properties[fd.name] = fn

    def _declare_method_alias(
        self,
        info: ClassInfo,
        alias_name: str,
        src_name: str,
    ) -> None:
        info.methods[alias_name] = info.methods[src_name]
        src_ref = info.method_refs.get(src_name)
        if src_ref is not None:
            info.method_refs[alias_name] = src_ref
        info.method_kinds[alias_name] = info.method_kinds.get(src_name, "instance")
        for method_name, method_def in reversed(info.method_defs):
            if method_name == src_name:
                info.method_defs.append((alias_name, method_def))
                break

    def _class_attr_global_name(self, class_name: str, attr_name: str) -> str:
        mod = self.parent.ast_module.name or "mod"
        sanitised_mod = module_symbol_suffix(mod)
        return f".classattr.{sanitised_mod}.{identifier_symbol(class_name)}.{identifier_symbol(attr_name)}"

    def mangle_private_attr_name(self, info: ClassInfo, attr_name: str) -> str:
        """Return the lexical Python spelling for a class-private attribute."""
        return _mangle_private_name(info.name, attr_name)

    def _class_attr_unpack_pairs(
        self,
        target: Expr,
        value_expr: Expr,
    ) -> Optional[list[tuple[str, Expr]]]:
        if not (
            _is_ast_node(target, TupleExpr) and _is_ast_node(value_expr, TupleExpr)
        ):
            return None
        target_elems = target.elems
        value_elems = value_expr.elems
        if len(target_elems) != len(value_elems):
            return None
        pairs: list[tuple[str, Expr]] = []
        for target_elem, value_elem in zip(target_elems, value_elems):
            if _is_ast_node(target_elem, Name):
                pairs.append((target_elem.ident, value_elem))
                continue
            nested = self._class_attr_unpack_pairs(target_elem, value_elem)
            if nested is None:
                return None
            pairs.extend(nested)
        return pairs

    def _declare_class_attr(
        self,
        info: ClassInfo,
        attr_name: str,
        value_expr: Expr,
    ) -> None:
        attr_name = self.mangle_private_attr_name(info, attr_name)
        info.class_attr_initializers.append((attr_name, value_expr))
        if attr_name in info.class_attrs:
            info.class_attr_values[attr_name] = value_expr
            return
        g_name = self._class_attr_global_name(info.name, attr_name)
        existing = self.parent.module.globals.get(g_name)
        if isinstance(existing, ir.GlobalVariable):
            gv = existing
        else:
            gv = ir.GlobalVariable(self.parent.module, _PTR, name=g_name)
            gv.linkage = "internal"
            gv.initializer = ir.Constant(_PTR, None)
        info.class_attrs[attr_name] = (gv, value_expr.ty)
        info.class_attr_values[attr_name] = value_expr

    def _declare_class_binding(self, info: ClassInfo, attr_name: str) -> None:
        """Declare a class attribute a statement may bind, with no initializer.

        A compound statement of the body stores it into the namespace when
        the class is created (class_body_statements), or leaves it unbound.
        """
        attr_name = self.mangle_private_attr_name(info, attr_name)
        if attr_name in info.class_attrs:
            return
        g_name = self._class_attr_global_name(info.name, attr_name)
        existing = self.parent.module.globals.get(g_name)
        if isinstance(existing, ir.GlobalVariable):
            gv = existing
        else:
            gv = ir.GlobalVariable(self.parent.module, _PTR, name=g_name)
            gv.linkage = "internal"
            gv.initializer = ir.Constant(_PTR, None)
        info.class_attrs[attr_name] = (gv, DynType(name="dyn"))

    def _remove_class_attr_initializers(
        self,
        info: ClassInfo,
        attr_name: str,
    ) -> None:
        attr_name = self.mangle_private_attr_name(info, attr_name)
        kept: list[tuple[str, Expr]] = []
        for name, expr in info.class_attr_initializers:
            if name != attr_name:
                kept.append((name, expr))
        info.class_attr_initializers = kept

    def _is_walrus_sentinel(self, expr: Expr) -> bool:
        return (
            _is_ast_node(expr, Call)
            and _is_ast_node(expr.func, Name)
            and expr.func.ident in ("_walrus", "__walrus__")
            and len(expr.args) == 2
        )

    def _collect_chained_assignment_targets(self, expr: Expr) -> list[Name]:
        """Return Name targets encoded in py_lift's chained-assign sentinel."""
        if _is_ast_node(expr, Name):
            return [cast(Name, expr)]
        if self._is_walrus_sentinel(expr):
            out: list[Name] = []
            for arg in expr.args:
                out.extend(self._collect_chained_assignment_targets(arg))
            return out
        return []

    def _declare_slots(self, info: ClassInfo, value_expr: Expr) -> None:
        slot_names = _slot_names_from_expr(value_expr)
        if slot_names is None:
            raise NotImplementedError(
                f"Layer 1 only supports literal string/list/tuple __slots__ "
                f"on class {info.name!r}"
            )
        if info.dynamic_layout:
            # The bases' layout is only known when the class statement runs,
            # so the slots join it there and the methods reach them by name
            # (py_class_new_runtime_slots_layout).
            runtime_slots: list[str] = []
            for slot_name in slot_names:
                if slot_name in ("__dict__", "__weakref__"):
                    continue
                runtime_slots.append(_mangle_private_name(info.name, slot_name))
            info.runtime_slot_names = tuple(runtime_slots)
            info.runtime_slots_keep_dict = "__dict__" in slot_names
            return
        info.slots_only = "__dict__" not in slot_names
        for slot_name in slot_names:
            if slot_name in ("__dict__", "__weakref__"):
                continue
            field_name = _mangle_private_name(info.name, slot_name)
            if field_name not in info.field_names:
                info.field_names.append(field_name)

    # ------------------------------------------------------ extern class

    def declare_extern_class(
        self,
        owning_module: str,
        class_name: str,
        field_names: tuple,
        methods: tuple,
        local_name: str = None,
        field_types: tuple = (),
    ) -> ClassInfo:
        """Declare a class imported from a sibling multi-file module.

        Creates an ``external`` class global and declares each method
        function with a matching signature. Registers the resulting
        :class:`ClassInfo` under ``local_name`` (or ``class_name``)
        in ``self.classes`` so ``MyClass(args)`` / ``obj.method()``
        dispatch through the normal pcc-native path.

        ``methods`` is a tuple of dicts with keys ``name``, ``kind``,
        ``param_types`` (tuple of ``Type`` including a leading
        placeholder for self/cls when kind != 'static'), ``return_ty``.
        """
        local = local_name or class_name
        sanitised_mod = module_symbol_suffix(owning_module)
        g_name = f".class.{sanitised_mod}.{identifier_symbol(class_name)}"
        qualified = f"{owning_module}.{class_name}"
        existing = self.classes.get(local)
        # Recursive edges use the canonical name. A populated base list
        # means this branch has already been declared, including its parents.
        # A forward declaration with missing bases still needs the walk.
        if (
            local == qualified and existing is not None
            and existing.global_var.name == g_name and existing.bases_ast
        ):
            return existing

        # Extern declarations can be created before type-driven registration
        # reaches ``_ensure_class_type_registered``.  Recover the base graph
        # from the same closed-world export table here so an early declaration
        # does not permanently look like a root class.  That graph is needed
        # both for inherited field layout and for deciding whether a hinted
        # receiver can dispatch directly without skipping a subclass override.
        extern_bases_ast = ()
        has_valueclass_export = False
        extern_valueclass = False
        extern_runtime_layout = False
        extern_attribute_names = ()
        native_table = getattr(self.parent, "_native_module_exports", None)
        if isinstance(native_table, dict):
            module_exports = native_table.get(owning_module)
            if isinstance(module_exports, dict):
                class_export = module_exports.get(class_name)
                if (
                    isinstance(class_export, dict)
                    and class_export.get("kind") == "class"
                ):
                    extern_runtime_layout = bool(class_export.get("runtime_layout", False))
                    extern_attribute_names = class_export.get(CLASS_ATTRIBUTE_NAMES, ())
                    if (class_export.get("owning_module", owning_module) == owning_module
                            and class_export.get("class_name", class_name) == class_name
                            and "valueclass" in class_export):
                        has_valueclass_export = True
                        extern_valueclass = bool(class_export["valueclass"])
                    raw_base_names = class_export.get("base_names", ())
                    if isinstance(raw_base_names, (tuple, list)):
                        base_nodes = []
                        stub_span = SourceSpan(
                            file="<extern>",
                            line=0,
                            col=0,
                            end_line=0,
                            end_col=0,
                        )
                        for base_name in raw_base_names:
                            if base_name == "object":
                                continue
                            resolved_base = resolve_class_base_export(native_table, owning_module, base_name)
                            if resolved_base is not None:
                                base_module, base_export = resolved_base
                                base_owner = base_export.get("owning_module", base_module)
                                base_class_name = base_export["class_name"]
                                canonical = base_owner + "." + base_class_name
                                if canonical == qualified:
                                    raise ClassLoweringError("cyclic native class base: " + canonical)
                                base_info = self.declare_extern_class(
                                    owning_module=base_owner,
                                    class_name=base_class_name,
                                    field_names=base_export.get("field_names", ()),
                                    methods=base_export.get("methods", ()),
                                    local_name=canonical,
                                    field_types=base_export.get("field_types", ()),
                                )
                                base_name = base_info.name
                            base_nodes.append(
                                Name(
                                    span=stub_span,
                                    ty=DynType(name="dyn"),
                                    ident=base_name,
                                )
                            )
                        extern_bases_ast = tuple(base_nodes)

        if existing is not None and existing.global_var.name == g_name:
            # Already declared correctly — return existing.
            if not existing.bases_ast and extern_bases_ast:
                existing.bases_ast = extern_bases_ast
                self._dispatch_descendants = None
            if has_valueclass_export:
                existing.valueclass = extern_valueclass
            return existing
        qualified_existing = self.classes.get(qualified)
        if qualified_existing is not None:
            if not qualified_existing.bases_ast and extern_bases_ast:
                qualified_existing.bases_ast = extern_bases_ast
                self._dispatch_descendants = None
            if has_valueclass_export:
                qualified_existing.valueclass = extern_valueclass
            if existing is None:
                self.classes[local] = qualified_existing
                self._dispatch_descendants = None
            return qualified_existing
        own = self.classes.get(class_name)
        if own is not None and own.global_var.name == g_name:
            # The compiled module's own class, reached through another
            # module's base graph (a consumer's subclass of it). A stub here
            # would lack the class attributes, so MRO lookups that pass
            # through it would miss a data descriptor the class defines.
            return own

        mod_module = self.parent.module
        existing_g = mod_module.globals.get(g_name)
        if isinstance(existing_g, ir.GlobalVariable):
            gv = existing_g
        else:
            gv = ir.GlobalVariable(mod_module, _PTR, name=g_name)
            gv.linkage = "external"

        # Collision check: if the short name is taken by a different class,
        # or if we are forced by local_name, use a qualified primary key.
        primary_key = local
        if existing is not None and existing.global_var.name != g_name:
            primary_key = f"{owning_module}.{class_name}"

        # Check if already declared under the qualified name.
        if primary_key in self.classes:
            primary_existing = self.classes[primary_key]
            if not primary_existing.bases_ast and extern_bases_ast:
                primary_existing.bases_ast = extern_bases_ast
                self._dispatch_descendants = None
            if has_valueclass_export:
                primary_existing.valueclass = extern_valueclass
            return primary_existing

        effective_field_names, synth_defs, method_plans = _extern_class_decl_plan(
            owning_module,
            class_name,
            field_names,
            methods,
        )

        info = ClassInfo(
            name=primary_key,
            global_var=gv,
            bases_ast=extern_bases_ast,
        )
        info.owning_module = owning_module
        info.export_class_name = class_name
        # Methodless valueclasses have no receiver signature from which the
        # legacy method loop can recover their projection. The defining
        # module's class export owns this flag, including through local aliases.
        info.valueclass = extern_valueclass
        # Built from run-time base values: no compile-time MRO or layout.
        info.dynamic_layout = extern_runtime_layout
        info.attribute_names = frozenset(extern_attribute_names)
        info.field_names = list(effective_field_names)
        if not isinstance(field_types, tuple):
            field_types = ()
        for field_entry in field_types:
            try:
                field_name, raw_field_ty = field_entry
            except Exception:
                continue
            field_ty = (
                raw_field_ty
                if _is_ast_node(raw_field_ty, Type)
                else decode_type(raw_field_ty)
            )
            if field_ty is not None:
                info.field_types[str(field_name)] = field_ty
        self.classes[primary_key] = info
        self._dispatch_descendants = None

        # Register qualified name as a secondary key if not already primary.
        if qualified != primary_key:
            self.classes[qualified] = info
        info.extern_method_defs = synth_defs
        if primary_key == local or local not in self.classes:
            self.classes[local] = info

        # Indexed access instead of a wide for-target unpack: 7-element
        # tuple unpacking in a for header is a known self-host hazard
        # (pcc1 tuple-unpack investigations).
        for method_plan in method_plans:
            mname = method_plan[0]
            kind = method_plan[1]
            raw_box_int_abi = method_plan[2]
            decoded_param_types = method_plan[3]
            ret = method_plan[4]
            sym = method_plan[5]
            plan_returns_none = method_plan[6]
            plan_may_park = bool(method_plan[7])
            info.method_kinds[mname] = kind
            if plan_may_park:
                info.may_park_methods.add(mname)
            box_int_abi = (
                self.parent._should_box_python_ints()
                if raw_box_int_abi is None
                else bool(raw_box_int_abi)
            )
            if kind == "static":
                param_types = [
                    self.parent._abi_ir_type(
                        t,
                        box_int_abi=box_int_abi,
                    )
                    for t in decoded_param_types
                ]
            else:
                receiver_ty = _PTR
                if decoded_param_types:
                    decoded_receiver_ty = decoded_param_types[0]
                    if (
                        _is_ast_node(decoded_receiver_ty, ClassType)
                        and decoded_receiver_ty.valueclass
                    ):
                        if not has_valueclass_export:
                            info.valueclass = True
                        payload_ty = _classgen_valueclass_payload_ir_type(
                            decoded_receiver_ty
                        )
                        if payload_ty is not None:
                            receiver_ty = payload_ty
                param_types = [receiver_ty] + [
                    self.parent._abi_ir_type(
                        t,
                        box_int_abi=box_int_abi,
                    )
                    for t in decoded_param_types[1:]
                ]
            # Mirror declare_method's return lowering exactly: a ``-> None``
            # (or unannotated) definition emits ``ret void``, so the
            # cross-module declaration must be void too — declaring it as
            # PyObject* made callers root leftover x0 (cross-module
            # return-ABI drift; see
            # docs/investigations/libpy-runtime-pcc-archive-pure-c-chain-crashes.md).
            # ``plan_returns_none`` is a schema-carried bool because type
            # descriptors degrade to dyn under the self-hosted compiler.
            method_is_async = bool(
                mname in synth_defs and synth_defs[mname].is_async
            )
            if plan_may_park:
                ret_ir = _PTR
            elif plan_returns_none and method_is_async:
                ret_ir = _PTR
            elif plan_returns_none:
                ret_ir = _VOID
            else:
                ret_ir = self.parent._abi_ir_type(ret, box_int_abi=box_int_abi)
            fnty = ir.FunctionType(ret_ir, param_types, var_arg=False)
            existing = mod_module.globals.get(sym)
            if isinstance(existing, ir.Function):
                fn = existing
            else:
                fn = ir.Function(mod_module, fnty, name=sym)
                fn.linkage = "external"
            info.methods[mname] = fn
            info.method_refs[mname] = ir.Value(fn.type, "@" + sym)
            if mname == "__init__":
                info.dataclass_init_args = method_plan[8]
                info.dataclass_spec = method_plan[9]
                info.init_fn = fn
                info.init_param_types = list(param_types)
                info.init_returns_void = _classgen_ir_type_is_void(ret_ir)
            if kind == "property_getter":
                info.properties[mname] = fn
        return info

    # ------------------------------------------------------ method bodies

    def emit_methods(self, cd: ClassDef) -> None:
        """Second-pass: emit each method's body."""
        _classgen_log(self.parent, "methods begin " + cd.name)
        info = self.classes[cd.name]
        # If we rewrote the class (e.g. @dataclass), iterate over the
        # expanded body so synthetic methods get their bodies emitted.
        if info.expanded_cd is not None:
            cd = info.expanded_cd
        stmt_index = 0
        for stmt in cd.body:
            if _is_ast_node(stmt, FuncDef):
                _classgen_log(
                    self.parent,
                    "method begin " + cd.name + "." + stmt.name + " " + str(stmt_index),
                )
                if _funcdef_is_property_setter(stmt):
                    fn = info.property_setters.get(stmt.name)
                elif _funcdef_is_property_deleter(stmt):
                    fn = info.property_deleters.get(stmt.name)
                else:
                    fn = info.methods.get(stmt.name)
                if fn is None:
                    _classgen_log(
                        self.parent,
                        "method skipped "
                        + cd.name
                        + "."
                        + stmt.name
                        + " "
                        + str(stmt_index),
                    )
                    stmt_index += 1
                    continue
                try:
                    self._emit_method_body(cd, stmt, fn, info)
                except BaseException:
                    _classgen_log(self.parent, "method error")
                    raise
                _classgen_log(
                    self.parent,
                    "method end " + cd.name + "." + stmt.name + " " + str(stmt_index),
                )
            stmt_index += 1
        _classgen_log(self.parent, "methods end " + cd.name)

    def _emit_method_body(
        self,
        cd: ClassDef,
        fd: FuncDef,
        fn: ir.Function,
        info: ClassInfo,
    ) -> None:
        """Lower a method body. Reuses the parent codegen's statement
        machinery by temporarily rebinding its state.
        """
        if len(getattr(fn, "blocks", ())) > 0:
            return
        parent = self.parent
        # Coarse method-owner attribution only. Do not use the per-statement
        # debug route as a timing oracle or read clocks on the normal off path.
        timed = str(os.environ.get("PCC_PY_FRONTEND_WORKER_TIMING", "") or "").strip().lower() in (
            "1", "true", "yes", "on",
        )
        detail = (timed and os.environ.get("PCC_PROFILE_WORKER_GC_DETAIL", "") == "1"
                  and pipeline_memory.worker_gc_detail_enabled(parent.ast_module.name or "<module>"))
        started = time.monotonic() if timed else 0.0
        gc_stamps = [None] * 8 if detail else None
        if detail:
            gc_stamps[0] = pipeline_memory.worker_gc_detail_stamp()
        snapshot_end = 0.0
        binding_end = 0.0
        boundness_end = 0.0
        body_end = 0.0
        return_end = 0.0
        finalize_end = 0.0
        completed = False
        route = "ordinary"
        # Preserve outer state — we may be called mid-module-init
        # bookkeeping and we must not clobber a function-in-progress.
        saved_builder = parent.builder
        saved_fn = parent.current_function
        saved_fd = parent.current_func_def
        saved_entry_block = getattr(parent, "_current_entry_block", None)
        saved_env = parent.env
        saved_env_class_hint = parent.env_class_hint
        saved_env_class_object_hint = parent.env_class_object_hint
        saved_env_list_elem_class_hint = parent.env_list_elem_class_hint
        saved_loops = parent.loop_stack
        saved_box_int_locals = parent._box_int_locals
        saved_exact_int_flags = parent._exact_int_env_flags
        saved_cpy_env_flags = parent._cpy_env_flags
        saved_cpy_values = parent._cpy_values
        saved_owned_cpy_values = parent._owned_cpy_values
        saved_planned_exact_int_local_names = (
            parent._planned_exact_int_local_names
        )
        saved_planned_object_local_names = parent._planned_object_local_names
        saved_ir_builder_flags = getattr(parent, "_ir_builder_env_flags", {})
        saved_class = getattr(parent, "current_class", None)
        saved_global_names = getattr(parent, "_current_global_names", set())
        saved_async_body_depth = getattr(parent, "_async_body_depth", 0)
        saved_kind = getattr(parent, "current_method_kind", None)
        saved_owned_local_names = parent._owned_local_names
        saved_owned_local_has_value = parent._owned_local_has_value
        saved_owned_local_flag_slots = parent._owned_local_flag_slots
        saved_owned_local_flag_allocas = parent._owned_local_flag_allocas
        saved_for_target_owned_names = getattr(
            parent,
            "_for_target_owned_names",
            set(),
        )
        saved_gc_rooted_local_names = parent._gc_rooted_local_names
        saved_gc_rooted_local_order = getattr(parent, "_gc_rooted_local_order", [])
        saved_borrowed_gc_rooted_local_names = parent._borrowed_gc_rooted_local_names
        saved_pinned_gc_rooted_local_names = parent._pinned_gc_rooted_local_names
        saved_active_handler_excs = parent._active_handler_excs
        # Snapshot the user-function name table — a method body may
        # encounter ``from .sibling import name`` (handled by
        # ``_emit_import_from`` → ``_bind_native_cross_module_imports``)
        # which sets ``self.functions[name] = sibling_extern_fn``.  Without
        # restoring on exit, a later top-level ``def name(...)`` reads back
        # the polluted entry, attaches its body to the sibling extern, and
        # the local symbol stays declared-but-undefined → link error
        # ``Undefined symbols: _user_<this_module>_<name>``.  See
        # docs/investigations/python-class-method-body-from-import-leaks-functions-binding.md.
        saved_functions = dict(parent.functions)
        saved_container_temp_root_slot_names = getattr(
            parent,
            "_container_temp_root_slot_names",
            [],
        )
        saved_current_param_names = getattr(parent, "_current_param_names", set())
        saved_lambda_lexical_shadow_names = getattr(
            parent,
            "_lambda_lexical_shadow_names",
            set(),
        )
        if bool(getattr(parent, "_codegen_trace_enabled", False)):
            saved_trace_stmt_index = parent._codegen_current_stmt_index
            saved_trace_stmt_kind = parent._codegen_current_stmt_kind
            saved_trace_expr_kind = parent._codegen_current_expr_kind
            parent._codegen_current_stmt_index = -1
            parent._codegen_current_stmt_kind = ""
            parent._codegen_current_expr_kind = ""
            if getattr(parent, "_codegen_trace_set_stmt_context", None) is not None:
                parent._codegen_trace_set_stmt_context(-1, "")
            if getattr(parent, "_codegen_trace_push", None) is not None:
                parent._codegen_trace_push(
                    "function",
                    -1,
                    "",
                    "",
                    parent._codegen_trace_span(fd),
                )
        else:
            saved_trace_stmt_index = -1
            saved_trace_stmt_kind = ""
            saved_trace_expr_kind = ""
        kind = info.method_kinds.get(fd.name, "instance")
        if timed:
            snapshot_end = time.monotonic()
            if detail:
                gc_stamps[1] = pipeline_memory.worker_gc_detail_stamp()

        try:
            # Foreign-local tags and SSA ownership belong to one function's
            # bindings, just like env. A prior method's local must not retag
            # this method's same-named native parameter. Explicit captures
            # establish their own provenance when their bindings are emitted;
            # module-level foreign bindings retain their separate metadata.
            parent._cpy_env_flags = {}
            parent._cpy_values = set()
            parent._owned_cpy_values = set()
            if not parent._funcdef_is_continuation_factory(fd) and (
                parent._funcdef_has_yield_sentinel(fd)
                or cd.name + "." + fd.name
                in getattr(parent, "_vthread_may_park_method_keys", set())
            ):
                parent._emit_generator_wrapper_function(
                    fd,
                    fn,
                    self._method_symbol(cd.name, fd.name),
                    info,
                    kind,
                )
                if timed:
                    route = "continuation"
                    binding_end = snapshot_end
                    if detail:
                        gc_stamps[2] = gc_stamps[1]
                    boundness_end = snapshot_end
                    if detail:
                        gc_stamps[3] = gc_stamps[1]
                    body_end = time.monotonic()
                    if detail:
                        gc_stamps[4] = pipeline_memory.worker_gc_detail_stamp()
                    return_end = body_end
                    if detail:
                        gc_stamps[5] = gc_stamps[4]
                    completed = True
                return

            # Pick an entry-block name that doesn't collide with any
            # parameter. ``entry`` is the default, but methods like
            # ``__init__(self, entry, ...)`` would trip LLVM's label-vs-
            # SSA-name shared namespace.
            param_names = {a.name for a in fd.args if a.name != ""}
            entry_label = "entry"
            while entry_label in param_names:
                entry_label = entry_label + "_"
            entry = fn.append_basic_block(name=entry_label)
            parent.builder = ir.IRBuilder(entry)
            parent.current_function = fn
            parent.current_func_def = fd
            # Target-language handlers are scoped to this method.  Reset the
            # compiler's active-handler IR stack at the method boundary so a
            # value from another generated function cannot cross into ``fn``.
            parent._active_handler_excs = []
            parent._current_entry_block = entry
            parent._current_global_names = parent._collect_explicit_global_names(
                fd.body
            )
            box_int_abi = (
                parent._should_box_python_ints()
                if info.valueclass
                else parent._funcdef_uses_boxed_int_abi(
                    fd, c_abi_sym=parent._func_c_abi_export_symbol(fd)
                )
            )
            binding_plan = collect_function_bindings(parent, fd)
            forced_exact_int_names = forced_exact_int_local_names(
                parent,
                fd,
                parent._current_global_names,
                box_int_abi,
                binding_plan[1],
            )
            parent.env = {}
            parent.env_class_hint = {}
            parent.env_class_object_hint = {}
            parent.env_list_elem_class_hint = {}
            parent._ir_builder_env_flags = {}
            parent.loop_stack = []
            parent._box_int_locals = box_int_abi
            parent._owned_local_names = set()
            parent._owned_local_has_value = set()
            parent._owned_local_flag_slots = {}
            parent._owned_local_flag_allocas = {}
            parent._for_target_owned_names = set()
            parent._gc_rooted_local_names = set()
            parent._gc_rooted_local_order = []
            parent._borrowed_gc_rooted_local_names = set()
            parent._pinned_gc_rooted_local_names = set()
            parent._container_temp_root_slot_names = []
            parent._exact_int_env_flags = {
                name: True for name in forced_exact_int_names
            }
            parent._planned_exact_int_local_names = set(forced_exact_int_names)
            parent._planned_object_local_names = set(
                mixed_scalar_object_local_names(
                    parent,
                    fd,
                    parent._current_global_names,
                    binding_plan[1],
                )
            )
            parent._async_body_depth = saved_async_body_depth + (
                1 if fd.is_async else 0
            )
            parent.current_class = info  # type: ignore[attr-defined]
            parent.current_method_kind = kind  # type: ignore[attr-defined]
            # Filter the bare ``*`` kw-only separator — it has no IR slot.
            runtime_args = [a for a in fd.args if a.name != ""]
            boxed_param_names = set(
                getattr(parent, "_closure_boxed_params", {}).get(
                    f"{cd.name}.{fd.name}",
                    getattr(parent, "_closure_boxed_params", {}).get(fd.name, ()),
                )
            )
            auto_root_borrowed_params = not getattr(
                parent,
                "_suppress_implicit_gc_roots",
                False,
            )

            from pcc.frontends.python.codegen.param_contract_lowering import (
                emit_parameter_contract_checks,
                parameter_contract_tag,
            )
            check_contracts = (
                parent._func_c_abi_export_symbol(fd) is None
                and not getattr(parent, "_runtime_port_module", False)
                and not getattr(parent, "_freestanding_module", False)
            )
            contract_checks = []
            if kind == "static":
                # No implicit receiver. Walk declared args directly.
                parent._current_param_names = {a.name for a in runtime_args}
                for arg_index, (ir_arg, ast_arg) in enumerate(
                    zip(fn.args, runtime_args)
                ):
                    ir_ty = _classgen_function_arg_type(fn, arg_index, ir_arg)
                    if ir_ty is None:
                        raise AttributeError("type")
                    _classgen_ensure_value_type(ir_arg, ir_ty)
                    _decl_ir_ty, bind_ty = parent._param_ir_and_bind_type(
                        ast_arg,
                        require_annotation=False,
                        owner_name=f"{cd.name}.{fd.name}",
                        box_int_params=box_int_abi,
                    )
                    contract_tag = (
                        parameter_contract_tag(ast_arg, bind_ty, ir_ty)
                        if check_contracts else None
                    )
                    if contract_tag is not None:
                        contract_checks.append((ir_arg, ast_arg, contract_tag))
                    if _classgen_bind_method_arg(
                        parent, boxed_param_names, auto_root_borrowed_params,
                        ir_arg, ast_arg, ir_ty, bind_ty,
                    ):
                        continue
                    if bind_forced_exact_int_parameter(
                        parent,
                        ast_arg,
                        ir_arg,
                        ir_ty,
                        bind_ty,
                    ):
                        continue
                    slot = parent.builder.alloca(ir_ty, name=f"{ast_arg.name}.addr")
                    parent.builder.store(ir_arg, slot)
                    parent.env[ast_arg.name] = (slot, ir_ty, bind_ty)
                    if auto_root_borrowed_params and (
                        parent._is_object(bind_ty)
                        or (
                            isinstance(bind_ty, IntType)
                            and bind_ty.name == "int"
                            and isinstance(ir_ty, ir.PointerType)
                        )
                    ):
                        parent._ensure_borrowed_local_gc_root(
                            ast_arg.name,
                            slot,
                            ir_ty,
                        )
                    if (
                        auto_root_borrowed_params
                        and parent._is_valueclass_payload_type(bind_ty)
                    ):
                        parent._ensure_valueclass_payload_gc_roots(
                            ast_arg.name,
                            slot,
                            bind_ty,
                        )
            else:
                # First argument is the receiver (``self`` or ``cls``).
                recv_name = runtime_args[0].name if runtime_args else "self"
                parent._current_param_names = {a.name for a in runtime_args}
                recv_ir_ty = _PTR
                if info.valueclass and runtime_args:
                    payload_ty = _classgen_valueclass_payload_ir_type(
                        runtime_args[0].annotation
                    )
                    if payload_ty is not None:
                        recv_ir_ty = payload_ty
                recv_arg = fn.args[0]
                _classgen_ensure_value_type(recv_arg, recv_ir_ty)
                self_slot = parent.builder.alloca(recv_ir_ty, name=f"{recv_name}.addr")
                parent.builder.store(recv_arg, self_slot)
                # The receiver's bind type honours an explicit ``ClassType``
                # annotation when type-infer placed one on the first arg.
                # This wires through the multi-file ``derived_class_map``
                # propagation so a mixin method's ``self`` resolves against
                # the derived class's full schema rather than the bare
                # mixin's empty fields. Non-class annotations stay DynType
                # for back-compat with existing dispatch paths.
                recv_bind_ty: Type = DynType(name="dyn")
                if runtime_args and _is_ast_node(runtime_args[0].annotation, ClassType):
                    recv_bind_ty = runtime_args[0].annotation
                if runtime_args and _classgen_bind_method_arg(
                    parent, boxed_param_names, auto_root_borrowed_params,
                    recv_arg,
                    runtime_args[0],
                    recv_ir_ty,
                    recv_bind_ty,
                ):
                    pass
                elif runtime_args and bind_forced_exact_int_parameter(
                    parent,
                    runtime_args[0],
                    recv_arg,
                    recv_ir_ty,
                    recv_bind_ty,
                ):
                    pass
                else:
                    parent.env[recv_name] = (self_slot, recv_ir_ty, recv_bind_ty)
                    if auto_root_borrowed_params and parent._is_object(recv_bind_ty):
                        parent._ensure_borrowed_local_gc_root(
                            recv_name,
                            self_slot,
                            recv_ir_ty,
                        )
                    if (
                        auto_root_borrowed_params
                        and parent._is_valueclass_payload_type(recv_bind_ty)
                    ):
                        parent._ensure_valueclass_payload_gc_roots(
                            recv_name,
                            self_slot,
                            recv_bind_ty,
                        )

                for offset, (ir_arg, ast_arg) in enumerate(
                    zip(fn.args[1:], runtime_args[1:])
                ):
                    arg_index = offset + 1
                    ir_ty = _classgen_function_arg_type(fn, arg_index, ir_arg)
                    if ir_ty is None:
                        raise AttributeError("type")
                    _classgen_ensure_value_type(ir_arg, ir_ty)
                    _decl_ir_ty, bind_ty = parent._param_ir_and_bind_type(
                        ast_arg,
                        require_annotation=False,
                        owner_name=f"{cd.name}.{fd.name}",
                        box_int_params=box_int_abi,
                    )
                    contract_tag = (
                        parameter_contract_tag(ast_arg, bind_ty, ir_ty)
                        if check_contracts else None
                    )
                    if contract_tag is not None:
                        contract_checks.append((ir_arg, ast_arg, contract_tag))
                    if _classgen_bind_method_arg(
                        parent, boxed_param_names, auto_root_borrowed_params,
                        ir_arg, ast_arg, ir_ty, bind_ty,
                    ):
                        continue
                    if bind_forced_exact_int_parameter(
                        parent,
                        ast_arg,
                        ir_arg,
                        ir_ty,
                        bind_ty,
                    ):
                        continue
                    slot = parent.builder.alloca(ir_ty, name=f"{ast_arg.name}.addr")
                    parent.builder.store(ir_arg, slot)
                    parent.env[ast_arg.name] = (slot, ir_ty, bind_ty)
                    if auto_root_borrowed_params and (
                        parent._is_object(bind_ty)
                        or (
                            isinstance(bind_ty, IntType)
                            and bind_ty.name == "int"
                            and isinstance(ir_ty, ir.PointerType)
                        )
                    ):
                        parent._ensure_borrowed_local_gc_root(
                            ast_arg.name,
                            slot,
                            ir_ty,
                        )
                    if (
                        auto_root_borrowed_params
                        and parent._is_valueclass_payload_type(bind_ty)
                    ):
                        parent._ensure_valueclass_payload_gc_roots(
                            ast_arg.name,
                            slot,
                            bind_ty,
                        )

            allocate_forced_exact_int_locals(
                parent,
                forced_exact_int_names,
                parent._current_global_names,
            )
            parent._lambda_lexical_shadow_names = set(parent._current_param_names)
            if auto_root_borrowed_params:
                prepare_rebound_object_parameters(parent, fd, boxed_param_names)
            if timed:
                binding_end = time.monotonic()
                if detail:
                    gc_stamps[2] = pipeline_memory.worker_gc_detail_stamp()
            prepare_local_boundness(parent, fd, binding_plan)
            binding_plan = None
            parent._emit_application_safepoint()
            emit_parameter_contract_checks(parent, fd, contract_checks)
            contract_checks = None
            if timed:
                boundness_end = time.monotonic()
                if detail:
                    gc_stamps[3] = pipeline_memory.worker_gc_detail_stamp()

            # Emit statements via the parent's normal emitter. In debug mode,
            # mirror L1CodeGen._emit_user_function's direct statement tracing so
            # self-host crashes inside class methods identify the exact source
            # statement instead of only the enclosing method.
            if os.environ.get("PCC_DEBUG_CODEGEN_PHASES"):
                _classgen_log(
                    parent,
                    "method body len "
                    + cd.name
                    + "."
                    + fd.name
                    + " "
                    + str(len(fd.body)),
                )
                body_index = 0
                for raw_stmt in fd.body:
                    span = getattr(raw_stmt, "span", None)
                    loc = ""
                    if span is not None:
                        loc = ":" + str(span.line) + ":" + str(span.col)
                    _classgen_log(
                        parent,
                        "method raw "
                        + cd.name
                        + "."
                        + fd.name
                        + " "
                        + str(body_index)
                        + " "
                        + type(raw_stmt).__name__
                        + loc,
                    )
                    body_index += 1
                direct_index = 0
                for direct_stmt in fd.body:
                    if parent._builder_block_is_terminated():
                        _classgen_log(
                            parent,
                            "method stmt stop terminated "
                            + cd.name
                            + "."
                            + fd.name
                            + " "
                            + str(direct_index),
                        )
                        break
                    try:
                        parent._codegen_trace_set_stmt_context(
                            direct_index,
                            type(direct_stmt).__name__,
                        )
                    except Exception:
                        pass
                    span = getattr(direct_stmt, "span", None)
                    loc = ""
                    if span is not None:
                        loc = ":" + str(span.line) + ":" + str(span.col)
                    _classgen_log(
                        parent,
                        "method stmt begin "
                        + cd.name
                        + "."
                        + fd.name
                        + " "
                        + str(direct_index)
                        + " "
                        + type(direct_stmt).__name__
                        + loc,
                    )
                    parent._emit_stmt(direct_stmt)
                    _classgen_log(
                        parent,
                        "method stmt end "
                        + cd.name
                        + "."
                        + fd.name
                        + " "
                        + str(direct_index)
                        + " "
                        + type(direct_stmt).__name__,
                    )
                    direct_index += 1
            else:
                parent._emit_stmts(fd.body)
            if timed:
                body_end = time.monotonic()
                if detail:
                    gc_stamps[4] = pipeline_memory.worker_gc_detail_stamp()

            # Default-return for missing terminator.
            if not parent._builder_block_is_terminated():
                if isinstance(fn.function_type.return_type, ir.VoidType):
                    parent._emit_owned_local_cleanup()
                    parent.builder.ret_void()
                elif isinstance(fn.function_type.return_type, ir.PointerType):
                    parent._emit_owned_local_cleanup()
                    none_gv = declare_runtime_global(parent.module, "py_None")
                    parent.builder.ret(parent.builder.load(none_gv))
                else:
                    parent._emit_owned_local_cleanup()
                    parent.builder.ret(parent._zero_of(fn.function_type.return_type))
            if timed:
                return_end = time.monotonic()
                if detail:
                    gc_stamps[5] = pipeline_memory.worker_gc_detail_stamp()
                completed = True
        except CPythonValueRequired as exc:
            # The stub below replaces the body that holds the CPython value.
            if parent._strict_first_cpy_call(fn) is None:
                parent._codegen_trace_dump(exc)
                raise
            if timed:
                # Incomplete ordinary phase partition: retain the attempted
                # lowering interval under its distinct deferred-stub route.
                route = "deferred_stub"
                binding_end = snapshot_end
                if detail:
                    gc_stamps[2] = gc_stamps[1]
                boundness_end = snapshot_end
                if detail:
                    gc_stamps[3] = gc_stamps[1]
                body_end = time.monotonic()
                if detail:
                    gc_stamps[4] = pipeline_memory.worker_gc_detail_stamp()
                return_end = body_end
                if detail:
                    gc_stamps[5] = gc_stamps[4]
                completed = True
        except BaseException as exc:
            parent._codegen_trace_dump(exc)
            raise
        finally:
            stubbed = parent._strict_stub_user_function_with_cpy_fallback(fn, fd)
            if not stubbed and parent._func_c_abi_export_symbol(fd) is None:
                parent._instrument_python_activation(
                    fn, self._class_source_qualname(cd) + "." + _source_name(fd))
            if timed and completed:
                finalize_end = time.monotonic()
                if detail:
                    gc_stamps[6] = pipeline_memory.worker_gc_detail_stamp()
                if stubbed and route == "ordinary":
                    route = "ordinary_stub"
            parent.builder = saved_builder
            parent.current_function = saved_fn
            parent.current_func_def = saved_fd
            parent._current_entry_block = saved_entry_block
            parent._current_global_names = saved_global_names
            parent.env = saved_env
            parent.env_class_hint = saved_env_class_hint
            parent.env_class_object_hint = saved_env_class_object_hint
            parent.env_list_elem_class_hint = saved_env_list_elem_class_hint
            parent.loop_stack = saved_loops
            parent._box_int_locals = saved_box_int_locals
            parent._exact_int_env_flags = saved_exact_int_flags
            parent._cpy_env_flags = saved_cpy_env_flags
            parent._cpy_values = saved_cpy_values
            parent._owned_cpy_values = saved_owned_cpy_values
            parent._planned_exact_int_local_names = (
                saved_planned_exact_int_local_names
            )
            parent._planned_object_local_names = saved_planned_object_local_names
            parent._async_body_depth = saved_async_body_depth
            parent._ir_builder_env_flags = saved_ir_builder_flags
            parent.current_class = saved_class  # type: ignore[attr-defined]
            parent.current_method_kind = saved_kind  # type: ignore[attr-defined]
            parent._lambda_lexical_shadow_names = saved_lambda_lexical_shadow_names
            parent._owned_local_names = saved_owned_local_names
            parent._owned_local_has_value = saved_owned_local_has_value
            parent._owned_local_flag_slots = saved_owned_local_flag_slots
            parent._owned_local_flag_allocas = saved_owned_local_flag_allocas
            parent._for_target_owned_names = saved_for_target_owned_names
            parent._gc_rooted_local_names = saved_gc_rooted_local_names
            parent._gc_rooted_local_order = saved_gc_rooted_local_order
            parent._borrowed_gc_rooted_local_names = (
                saved_borrowed_gc_rooted_local_names
            )
            parent._pinned_gc_rooted_local_names = saved_pinned_gc_rooted_local_names
            parent._active_handler_excs = saved_active_handler_excs
            # Restore the saved function table; see saved_functions above.
            # Only undo OVERWRITES of pre-existing keys (the leak case).
            # New keys added during method emission (e.g. nested ``def``
            # helpers inside the method body that are legitimately exposed
            # to the rest of the module) must NOT be dropped — doing so
            # caused stage2 bootstrap to fail with
            # ``AttributeError: blocks`` when later code referenced those
            # missing entries.
            for _key, _val in saved_functions.items():
                parent.functions[_key] = _val
            parent._container_temp_root_slot_names = (
                saved_container_temp_root_slot_names
            )
            parent._current_param_names = saved_current_param_names
            if bool(getattr(parent, "_codegen_trace_enabled", False)):
                parent._codegen_current_stmt_index = saved_trace_stmt_index
                parent._codegen_current_stmt_kind = saved_trace_stmt_kind
                parent._codegen_current_expr_kind = saved_trace_expr_kind
            if timed and completed:
                ended = time.monotonic()
                if detail:
                    gc_stamps[7] = pipeline_memory.worker_gc_detail_stamp()
                    pipeline_memory.worker_gc_detail_emit(
                        parent.ast_module.name or "<module>", "method", fn.name, route,
                        ("start", "snapshot", "binding", "boundness", "body", "return", "finalize", "end"),
                        tuple(gc_stamps),
                    )
                # Absolute same-clock boundaries permit offline subtraction
                # of nested method intervals. These are inclusive method
                # measurements, not independent worker CPU samples.
                sys.stderr.write(
                    "pcc frontend class method phase pid=" + str(os.getpid())
                    + " module=" + (parent.ast_module.name or "<module>")
                    + " class=" + cd.name
                    + " method=" + fd.name
                    + " symbol=" + fn.name
                    + " route=" + route
                    + " start_ms=" + str(int(started * 1000))
                    + " snapshot_end_ms=" + str(int(snapshot_end * 1000))
                    + " binding_end_ms=" + str(int(binding_end * 1000))
                    + " boundness_end_ms=" + str(int(boundness_end * 1000))
                    + " body_end_ms=" + str(int(body_end * 1000))
                    + " return_end_ms=" + str(int(return_end * 1000))
                    + " finalize_end_ms=" + str(int(finalize_end * 1000))
                    + " end_ms=" + str(int(ended * 1000))
                    + "\n"
                )

    # ------------------------------------------------------ module init

    def prepare_class_init_outlines(self) -> None:
        """Retain direct source positions before closure hoisting changes body."""
        self._class_init_outline_sites = []
        for ordinal, statement in enumerate(self.parent.ast_module.body):
            if not _is_ast_node(statement, ClassDef):
                continue
            # Declaration may strip no-op decorators. Preserve the original
            # exclusion before normalization, for both runtime entrypoints.
            if statement.decorators or statement.keywords:
                continue
            span = statement.span
            if span is None:
                continue
            self._class_init_outline_sites.append((
                statement.name, span.file, span.line, span.col,
                span.end_line, span.end_col, ordinal,
            ))

    def _class_init_outline_ordinal(self, cd: ClassDef) -> int:
        # Empty capture tuples still denote a function-local class.  The
        # module copy is a declaration, never an extra runtime definition.
        if cd.name in self.parent._hoisted_class_capture_params:
            return -1
        span = cd.span
        if span is None:
            return -1
        found = -1
        for site in self._class_init_outline_sites:
            if (
                site[0] == cd.name and site[1] == span.file
                and site[2] == span.line and site[3] == span.col
                and site[4] == span.end_line and site[5] == span.end_col
            ):
                if found >= 0:
                    return -1
                found = site[6]
        return found

    def _class_init_outline_literal(self, expr: Expr) -> bool:
        # A closed syntax subset avoids sharing a caller's import/lexical
        # resolution decisions.  The body still performs every allocation.
        pending = [expr]
        while pending:
            current = pending.pop()
            if _is_ast_node(current, (NoneLit, StrLit)):
                continue
            if not _is_ast_node(current, TupleExpr):
                return False
            pending.extend(current.elems)
        return True

    def _class_init_outline_is_closed(self, cd: ClassDef, info: ClassInfo) -> bool:
        if (
            cd.decorators or cd.keywords or info.runtime_decorators
            or info.metaclass_name is not None or info.expanded_cd is not None
            or info.owning_module is not None or info.valueclass
            or info.dataclass_generated_init or info.dataclass_init_args is not None
            or info.struct_sequence or info.enum_members or info.enum_string_members
            or info.protocol_members
        ):
            return False
        # An ordinary base may itself have a dynamic default, so it need not
        # qualify for outlining.  Its object is reloaded from the same global
        # on every invocation.  Imported/special/metaclass ancestry stays inline.
        ordinal = self._class_init_outline_ordinal(cd)
        if ordinal < 0:
            return False
        pending = [(base, ordinal) for base in info.bases_ast]
        visited = set()
        while pending:
            base, upper_ordinal = pending.pop()
            if not _is_ast_node(base, Name):
                return False
            if base.ident == "object":
                if self.parent._iterator_builtin_is_shadowed("object"):
                    return False
                continue
            base_ordinal = -1
            for site in self._class_init_outline_sites:
                if site[0] == base.ident:
                    if base_ordinal >= 0:
                        return False
                    base_ordinal = site[6]
            if base_ordinal < 0 or base_ordinal >= upper_ordinal:
                return False
            if base.ident in visited:
                continue
            visited.add(base.ident)
            base_info = self.classes.get(base.ident)
            if (
                base_info is None or base_info is info
                or base_info.owning_module is not None
                or base_info.metaclass_name is not None
                or base_info.valueclass or base_info.expanded_cd is not None
                or base_info.dataclass_generated_init
                or base_info.dataclass_init_args is not None
                or base_info.struct_sequence or base_info.enum_members
                or base_info.enum_string_members or base_info.protocol_members
                or base_info.runtime_decorators
            ):
                return False
            pending.extend((ancestor, base_ordinal) for ancestor in base_info.bases_ast)
        for statement in cd.body:
            if _is_ast_node(statement, Pass):
                continue
            if _is_ast_node(statement, ExprStmt):
                if not _is_ast_node(statement.expr, StrLit):
                    return False
                continue
            if _is_ast_node(statement, Assign):
                if (
                    len(statement.targets) != 1
                    or not _is_ast_node(statement.targets[0], Name)
                    or statement.annotation is not None or not statement.has_value
                    or not self._class_init_outline_literal(statement.value)
                ):
                    return False
                continue
            if not _is_ast_node(statement, FuncDef):
                return False
            if statement.decorators or statement.is_async or statement.manual_pointer_abi:
                return False
            # Arg.annotation contains normalized inferred Type metadata.  It
            # is not an indication that source had an evaluated annotation.
            types = [statement.return_ty]
            for argument in statement.args:
                types.append(argument.annotation)
                if argument.has_default and (
                    argument.default is None
                    or not self._class_init_outline_literal(argument.default)
                ):
                    return False
            for declared_ty in types:
                if declared_ty is None:
                    continue
                if _is_ast_node(declared_ty, (RawPointerType, ValueArrayType)):
                    return False
                if self.parent._is_valueclass_payload_type(declared_ty):
                    return False
        for declared_ty in info.field_types.values():
            if _is_ast_node(declared_ty, (RawPointerType, ValueArrayType)):
                return False
            if self.parent._is_valueclass_payload_type(declared_ty):
                return False
        return True

    def _maybe_emit_class_init_outline(self, cd: ClassDef, info: ClassInfo) -> bool:
        parent = self.parent
        if parent.current_func_def is not None:
            return False
        ordinal = self._class_init_outline_ordinal(cd)
        if ordinal < 0 or not self._class_init_outline_is_closed(cd, info):
            return False
        target = parent._current_try_err_block()
        cpy_target = parent._cpy_operand_cleanup_block
        if cpy_target is not None and cpy_target is not target:
            # A scalar failure result cannot distinguish two different outer
            # cleanup programs.  Keep such sites on their existing inline path.
            return False
        suffix = module_symbol_suffix(parent.module.name or "mod")
        if (
            "continuation" in suffix or "__gen_resume" in suffix
            or "__vthread_resume" in suffix
        ):
            # Those spellings carry special stackmap call classification.
            return False
        name = "__pcc_class_init_body_" + suffix + "_" + str(ordinal)
        if parent.module.globals.get(name) is not None:
            # Its class statement emits the body once; the module has no
            # second class initializer that could reuse it.
            raise L1CodegenError("duplicate class-init outline declaration: " + name)
        fnty = ir.FunctionType(_I32, [], var_arg=False)
        helper = ir.Function(parent.module, fnty, name=name)
        helper.linkage = "internal"
        helper.attributes.add("noinline")
        self._emit_class_init_outline_body(cd, info, helper)
        if target is None:
            target = parent._ensure_fn_err_exit()
        status = parent.builder.call(helper, [], name=self._fresh("class.init.status"))
        ok = parent.builder.icmp_signed(
            "==", status, ir.Constant(_I32, 1), name=self._fresh("class.init.ok"),
        )
        continuation = parent.current_function.append_basic_block(
            name=self._fresh("class.init.done"),
        )
        # The body already appended its original source frame and unwound its
        # owners.  A direct status edge also propagates bridge-only failures.
        parent.builder.cbranch(ok, continuation, target)
        parent.builder.position_at_end(continuation)
        return True

    def _emit_class_init_outline_body(
        self,
        cd: ClassDef,
        info: ClassInfo,
        helper: ir.Function,
    ) -> None:
        """Emit an admitted module-class definition in its own IR function.

        The caller owns eligibility and the internal noinline i32 ()
        declaration. This is a machine-code boundary, not a Python function
        activation: source frames and temporary rooting remain module-mode.
        """
        parent = self.parent
        if helper.module is not parent.module or helper.blocks:
            raise L1CodegenError("class outline requires an empty same-module helper")

        saved_builder = parent.builder
        saved_function = parent.current_function
        saved_func_def = parent.current_func_def
        saved_entry_block = parent._current_entry_block
        saved_alloca_function = parent._entry_alloca_insert_before_function
        saved_alloca_index = parent._entry_alloca_insert_index
        saved_edge_function = parent._entry_inline_edge_anchor_function
        saved_edge_record = parent._entry_inline_edge_anchor_record
        saved_di_scope = parent._di_scope
        saved_env = parent.env
        saved_env_class_hint = parent.env_class_hint
        saved_env_class_object_hint = parent.env_class_object_hint
        saved_env_list_elem_class_hint = parent.env_list_elem_class_hint
        saved_box_int_locals = parent._box_int_locals
        saved_exact_int_flags = parent._exact_int_env_flags
        saved_planned_exact_int_names = parent._planned_exact_int_local_names
        saved_planned_object_names = parent._planned_object_local_names
        saved_ir_builder_flags = parent._ir_builder_env_flags
        saved_threading_flags = parent._threading_env_flags
        saved_threading_list_flags = parent._threading_list_elem_flags
        saved_weak_dict_flags = parent._weak_dict_env_flags
        saved_weakref_flags = parent._weakref_env_flags
        saved_native_file_flags = parent._native_file_env_flags
        saved_native_fileinput_flags = parent._native_fileinput_env_flags
        saved_literal_dict_bindings = parent._literal_dict_expr_bindings
        saved_virtual_literal_dict_bindings = parent._virtual_literal_dict_expr_bindings
        saved_cpy_env_flags = parent._cpy_env_flags
        saved_cpy_values = parent._cpy_values
        saved_owned_cpy_values = parent._owned_cpy_values
        saved_async_body_depth = parent._async_body_depth
        saved_owned_names = parent._owned_local_names
        saved_owned_has_value = parent._owned_local_has_value
        saved_owned_flags = parent._owned_local_flag_slots
        saved_owned_allocas = parent._owned_local_flag_allocas
        saved_for_target_owned_names = parent._for_target_owned_names
        saved_rooted_names = parent._gc_rooted_local_names
        saved_rooted_order = parent._gc_rooted_local_order
        saved_borrowed_rooted_names = parent._borrowed_gc_rooted_local_names
        saved_pinned_rooted_names = parent._pinned_gc_rooted_local_names
        saved_except_binding_names = parent._except_binding_names
        saved_param_names = parent._current_param_names
        saved_lambda_shadow_names = parent._lambda_lexical_shadow_names
        saved_global_names = parent._current_global_names
        saved_loop_stack = parent.loop_stack
        saved_class = parent.current_class
        saved_method_kind = parent.current_method_kind
        saved_try_error = parent._try_err_block
        saved_cpy_cleanup = parent._cpy_operand_cleanup_block
        saved_active_handlers = parent._active_handler_excs
        saved_handled_scopes = parent._handled_exception_scopes
        saved_finally_stack = parent._finally_stack
        saved_emitting_finally = parent._emitting_finally
        saved_generator_stack = parent._generator_ctx_stack
        saved_generator_with_names = parent._generator_with_context_names
        saved_for_join_stack = parent._for_join_stmt_stack
        saved_return_cleanup_roots = parent._return_cleanup_roots
        saved_container_root_names = parent._container_temp_root_slot_names
        saved_result_sinks = parent._slot_call_result_sinks
        saved_cleanup_function = parent._slot_call_cleanup_function
        saved_cleanup_blocks = parent._slot_call_cleanup_blocks
        # These contexts are lazily installed by the existing class/lambda
        # lowerers. Their inactive value is None, including after restoration.
        saved_namespace_context = getattr(parent, "_class_namespace_context", None)
        saved_class_body_scope = parent._class_body_scope
        saved_abort_context = getattr(parent, "_class_definition_abort_context", None)
        saved_lambda_adapter_scope = getattr(parent, "_lambda_adapter_root_scope", None)
        saved_prefer_native = parent._prefer_native_callable_values
        saved_last_call_arg_owned = getattr(parent, "_last_call_arg_owned_temp", False)
        saved_fresh_ctor_value = parent._last_fresh_direct_native_ctor_value
        saved_trace_stmt_index = parent._codegen_current_stmt_index
        saved_trace_stmt_kind = parent._codegen_current_stmt_kind
        saved_trace_expr_kind = parent._codegen_current_expr_kind

        try:
            entry = helper.append_basic_block(name="entry")
            parent.builder = ir.IRBuilder(entry)
            parent.current_function = helper
            parent.current_func_def = None
            parent._current_entry_block = entry
            parent._entry_alloca_insert_before_function = None
            parent._entry_alloca_insert_index = -1
            parent._entry_inline_edge_anchor_function = None
            parent._entry_inline_edge_anchor_record = None
            # Module statements currently carry no subprogram locations.
            # Do not inherit a caller's DISubprogram or mutate its builder's
            # debug_location when restoring this source-only code boundary.
            parent._di_scope = parent._di_file
            parent.env = {}
            parent.env_class_hint = {}
            parent.env_class_object_hint = {}
            parent.env_list_elem_class_hint = {}
            parent._box_int_locals = parent._should_box_python_ints()
            parent._exact_int_env_flags = {}
            parent._planned_exact_int_local_names = set()
            parent._planned_object_local_names = set()
            parent._ir_builder_env_flags = {}
            parent._threading_env_flags = {}
            parent._threading_list_elem_flags = {}
            parent._weak_dict_env_flags = {}
            parent._weakref_env_flags = {}
            parent._native_file_env_flags = {}
            parent._native_fileinput_env_flags = {}
            parent._literal_dict_expr_bindings = {}
            parent._virtual_literal_dict_expr_bindings = set()
            parent._cpy_env_flags = {}
            parent._cpy_values = set()
            parent._owned_cpy_values = set()
            parent._async_body_depth = 0
            parent._owned_local_names = set()
            parent._owned_local_has_value = set()
            parent._owned_local_flag_slots = {}
            parent._owned_local_flag_allocas = {}
            parent._for_target_owned_names = set()
            parent._gc_rooted_local_names = set()
            parent._gc_rooted_local_order = []
            parent._borrowed_gc_rooted_local_names = set()
            parent._pinned_gc_rooted_local_names = set()
            parent._except_binding_names = set()
            parent._current_param_names = set()
            parent._lambda_lexical_shadow_names = set()
            parent._current_global_names = set()
            parent.loop_stack = []
            parent.current_class = None
            parent.current_method_kind = None
            parent._try_err_block = None
            parent._cpy_operand_cleanup_block = None
            parent._active_handler_excs = []
            parent._handled_exception_scopes = []
            parent._finally_stack = []
            parent._emitting_finally = False
            parent._generator_ctx_stack = []
            parent._generator_with_context_names = []
            parent._for_join_stmt_stack = []
            parent._return_cleanup_roots = []
            parent._container_temp_root_slot_names = []
            parent._slot_call_result_sinks = []
            parent._slot_call_cleanup_function = None
            parent._slot_call_cleanup_blocks = {}
            parent._class_namespace_context = None
            parent._class_body_scope = None
            parent._class_definition_abort_context = None
            parent._lambda_adapter_root_scope = None
            parent._prefer_native_callable_values = True
            parent._last_call_arg_owned_temp = False
            parent._last_fresh_direct_native_ctor_value = None
            parent._codegen_current_stmt_index = -1
            parent._codegen_current_stmt_kind = ""
            parent._codegen_current_expr_kind = ""

            # Keep module-owned registries in place: error/root/traceback
            # records are keyed by their physical function or value owner.
            # The new i32 function's existing error epilogue returns zero.
            parent._ensure_fn_err_exit()
            self._emit_class_init(cd, info)
            if not parent._builder_block_is_terminated():
                # Class construction itself retires its lexical LIFO roots.
                # This handles any persistent helper-owned registrations;
                # it must not replace or duplicate the class cleanup chains.
                parent._emit_owned_local_cleanup()
                parent.builder.ret(ir.Constant(_I32, 1))
            # Deliberately no _instrument_python_activation call: an outline
            # must not consume an additional Python recursion activation.
        except BaseException as exc:
            # Match function/method emission: retain the failing helper and
            # expression context until its diagnostic has been recorded.
            parent._codegen_trace_dump(exc)
            raise
        finally:
            parent.builder = saved_builder
            parent.current_function = saved_function
            parent.current_func_def = saved_func_def
            parent._current_entry_block = saved_entry_block
            parent._entry_alloca_insert_before_function = saved_alloca_function
            parent._entry_alloca_insert_index = saved_alloca_index
            parent._entry_inline_edge_anchor_function = saved_edge_function
            parent._entry_inline_edge_anchor_record = saved_edge_record
            parent._di_scope = saved_di_scope
            parent.env = saved_env
            parent.env_class_hint = saved_env_class_hint
            parent.env_class_object_hint = saved_env_class_object_hint
            parent.env_list_elem_class_hint = saved_env_list_elem_class_hint
            parent._box_int_locals = saved_box_int_locals
            parent._exact_int_env_flags = saved_exact_int_flags
            parent._planned_exact_int_local_names = saved_planned_exact_int_names
            parent._planned_object_local_names = saved_planned_object_names
            parent._ir_builder_env_flags = saved_ir_builder_flags
            parent._threading_env_flags = saved_threading_flags
            parent._threading_list_elem_flags = saved_threading_list_flags
            parent._weak_dict_env_flags = saved_weak_dict_flags
            parent._weakref_env_flags = saved_weakref_flags
            parent._native_file_env_flags = saved_native_file_flags
            parent._native_fileinput_env_flags = saved_native_fileinput_flags
            parent._literal_dict_expr_bindings = saved_literal_dict_bindings
            parent._virtual_literal_dict_expr_bindings = saved_virtual_literal_dict_bindings
            parent._cpy_env_flags = saved_cpy_env_flags
            parent._cpy_values = saved_cpy_values
            parent._owned_cpy_values = saved_owned_cpy_values
            parent._async_body_depth = saved_async_body_depth
            parent._owned_local_names = saved_owned_names
            parent._owned_local_has_value = saved_owned_has_value
            parent._owned_local_flag_slots = saved_owned_flags
            parent._owned_local_flag_allocas = saved_owned_allocas
            parent._for_target_owned_names = saved_for_target_owned_names
            parent._gc_rooted_local_names = saved_rooted_names
            parent._gc_rooted_local_order = saved_rooted_order
            parent._borrowed_gc_rooted_local_names = saved_borrowed_rooted_names
            parent._pinned_gc_rooted_local_names = saved_pinned_rooted_names
            parent._except_binding_names = saved_except_binding_names
            parent._current_param_names = saved_param_names
            parent._lambda_lexical_shadow_names = saved_lambda_shadow_names
            parent._current_global_names = saved_global_names
            parent.loop_stack = saved_loop_stack
            parent.current_class = saved_class
            parent.current_method_kind = saved_method_kind
            parent._try_err_block = saved_try_error
            parent._cpy_operand_cleanup_block = saved_cpy_cleanup
            parent._active_handler_excs = saved_active_handlers
            parent._handled_exception_scopes = saved_handled_scopes
            parent._finally_stack = saved_finally_stack
            parent._emitting_finally = saved_emitting_finally
            parent._generator_ctx_stack = saved_generator_stack
            parent._generator_with_context_names = saved_generator_with_names
            parent._for_join_stmt_stack = saved_for_join_stack
            parent._return_cleanup_roots = saved_return_cleanup_roots
            parent._container_temp_root_slot_names = saved_container_root_names
            parent._slot_call_result_sinks = saved_result_sinks
            parent._slot_call_cleanup_function = saved_cleanup_function
            parent._slot_call_cleanup_blocks = saved_cleanup_blocks
            parent._class_namespace_context = saved_namespace_context
            parent._class_body_scope = saved_class_body_scope
            parent._class_definition_abort_context = saved_abort_context
            parent._lambda_adapter_root_scope = saved_lambda_adapter_scope
            parent._prefer_native_callable_values = saved_prefer_native
            parent._last_call_arg_owned_temp = saved_last_call_arg_owned
            parent._last_fresh_direct_native_ctor_value = saved_fresh_ctor_value
            parent._codegen_current_stmt_index = saved_trace_stmt_index
            parent._codegen_current_stmt_kind = saved_trace_stmt_kind
            parent._codegen_current_expr_kind = saved_trace_expr_kind


    def emit_class_statement_init(self, cd: ClassDef) -> None:
        info = self.classes.get(cd.name)
        if info is None:
            return
        if not self._maybe_emit_class_init_outline(cd, info):
            if self._emit_class_init(cd, info) is None:
                return
        parent = self.parent
        if parent._builder_block_is_terminated():
            return
        # A completed class statement binds its decorated result immediately.
        # A later cyclic import must see this class before the final module
        # namespace synchronization. The registered class global owns it across
        # the publication call, including allocation and moving collection.
        value = parent.builder.load(info.global_var, name=self._fresh("class.binding.current"))
        parent._note_global_backed_value(value, info.global_var)
        parent._publish_module_scope_import_binding(cd.name, value)
        parent._emit_post_call_err_check(cd.span)

    def emit_local_class_statement_init(self, cd: ClassDef) -> None:
        """Construct and bind a function-local class at its source position."""
        info = self.classes.get(cd.name)
        if info is None:
            raise L1CodegenError(
                "function-local class has no predeclared metadata: " + cd.name
            )
        cls_ptr = self._emit_class_init(cd, info, publish_global=False)
        if cls_ptr is None:
            return

        parent = self.parent
        name_cell = parent._local_class_name_cells.get(cd.name)
        if name_cell is not None:
            # The class's methods read its name, so the enclosing function
            # keeps that name in a cell: bind the class into the cell.
            cell = parent._emit_name(Name(span=cd.span, ty=DynType(name="dyn"), ident=name_cell))
            parent.builder.call(
                parent.runtime["py_list_setitem"],
                [cell, ir.Constant(_I64, 0), parent._value_available_at_insertion_point(cls_ptr)],
                name=self._fresh("local.class.cell.bind"),
            )
            parent._emit_post_call_err_check(cd.span)
            # The cell retained the class; consume the construction result.
            parent._gc_release(
                cls_ptr,
                parent._release_context_label("local-class:" + cd.name),
            )
            return
        slot = parent.env.get(cd.name)
        if slot is None:
            alloca = parent._alloca_in_entry(
                _PTR,
                name=cd.name + ".class.addr",
                init_null=True,
            )
            parent.env[cd.name] = (
                alloca,
                _PTR,
                ClassType(
                    name=cd.name,
                    module=parent.ast_module.name or "",
                ),
            )
        else:
            alloca, ir_ty, _declared_ty = slot
            if not _classgen_ir_type_is_pointer(ir_ty):
                raise L1CodegenError(
                    "function-local class binding has non-object storage: "
                    + cd.name
                )

        parent._ensure_owned_local_gc_root(cd.name, alloca, _PTR)
        owned_flag = parent._ensure_owned_local_flag(cd.name, alloca)
        parent.builder.call(
            parent.runtime["pcc_gc_store_root"],
            [parent._as_gc_ptr(alloca), cls_ptr],
        )
        # The root store retained the replacement and released any previous
        # binding.  Consume the fresh class-construction result.
        parent._gc_release(
            cls_ptr,
            parent._release_context_label("local-class:" + cd.name),
        )
        parent._owned_local_names.add(cd.name)
        parent._owned_local_has_value.add(cd.name)
        parent.builder.store(ir.Constant(_I1, 1), owned_flag)
        from pcc.frontends.python.codegen.local_bound_lowering import mark_local_bound
        mark_local_bound(parent, cd.name)
        parent.env_class_object_hint[cd.name] = info.name

    def _emit_class_cell_fill(self, cd: ClassDef, info: ClassInfo, class_root) -> None:
        """Fill the ``__class__`` cell with the class this statement built.

        CPython's type.__new__ sets the cell once the body has run and before
        __set_name__, __init_subclass__ and decorators can call a method, so
        zero-argument super() names the defining class even when a decorator
        replaces it. A method called while the body still runs sees an
        empty cell.
        """
        parent = self.parent
        builder = parent.builder
        current = builder.load(class_root, name=self._fresh("class.cell.value"))
        cell_name = parent._local_class_cells.get(cd.name)
        if cell_name is not None:
            cell = parent._emit_name(Name(span=cd.span, ty=DynType(name="dyn"), ident=cell_name))
            status = builder.call(
                parent.runtime["py_list_setitem"],
                [cell, ir.Constant(_I64, 0), current],
                name=self._fresh("class.cell.fill"),
            )
            del status
            parent._emit_post_call_err_check(cd.span)
            return
        if info.class_cell_var is not None:
            builder.store(current, info.class_cell_var)

    def _emit_metaclass_conflict_typeerror(self, cd: ClassDef) -> None:
        msg_ptr = self.parent._pooled_cstr_ptr("metaclass conflict", ".exc.msg")
        exc = self.parent.builder.call(
            self.parent.runtime["py_exc_new"],
            [ir.Constant(_I64, 3), msg_ptr],
            name=self._fresh("exc.TypeError"),
        )
        self.parent.builder.call(self.parent.runtime["py_raise"], [exc])
        frame_exc = self.parent.builder.call(
            self.parent.runtime["py_current_exception"],
            [],
            name=self._fresh("raise.frame.exc"),
        )
        self.parent._emit_exception_frame(frame_exc, cd.span)
        err_target = self.parent._current_try_err_block()
        if err_target is None:
            err_target = self.parent._ensure_fn_err_exit()
        self.parent.builder.branch(err_target)
        cont = self.parent.current_function.append_basic_block(
            name=self._fresh("metaclass.conflict.cont"),
        )
        self.parent.builder.position_at_end(cont)

    def _evaluate_class_decorators(self, info: ClassInfo):
        """Evaluate a class statement's decorator expressions, top to bottom.

        Python evaluates them before the bases and the body. Each value gets
        its own root, after an empty root for the class being decorated;
        the cleanup that releases them becomes the error target of the rest
        of the statement. Returns None when the class has no decorators to
        apply, else the state ``_apply_class_decorators`` consumes.
        """
        if not info.runtime_decorators:
            return None
        parent = self.parent
        saved_try = parent._try_err_block
        saved_cpy = parent._cpy_operand_cleanup_block
        target = saved_try if saved_try is not None else parent._ensure_fn_err_exit()
        roots = [parent._new_slot_call_root("class.decorated")]
        for decorator in info.runtime_decorators:
            parent._try_err_block = parent._slot_call_cleanup_block(tuple(roots), target)
            parent._cpy_operand_cleanup_block = parent._try_err_block
            roots.append(parent._emit_slot_call_operand(decorator, "class.decorator"))
        parent._try_err_block = parent._slot_call_cleanup_block(tuple(roots), target)
        parent._cpy_operand_cleanup_block = parent._try_err_block
        return tuple(roots), target, saved_try, saved_cpy

    def _release_class_decorators(self, decorators) -> None:
        if decorators is None:
            return
        roots, _target, saved_try, saved_cpy = decorators
        self.parent._release_slot_call_roots(roots)
        self.parent._try_err_block = saved_try
        self.parent._cpy_operand_cleanup_block = saved_cpy

    def _apply_class_decorators(self, cd: ClassDef, cls_ptr, decorators):
        """Rebind ``C = dec_1(...dec_n(C))``; the result is a NEW owner.

        ``cls_ptr`` is the class statement's NEW owner and is consumed. Each
        decorator, innermost first, is called with the previous value
        through the ordinary call protocol, so any callable applies and
        whatever it returns is what the name binds.
        """
        parent = self.parent
        builder = parent.builder
        roots, target, saved_try, saved_cpy = decorators
        current = roots[0]
        held = list(roots)

        def guard() -> None:
            parent._try_err_block = parent._slot_call_cleanup_block(tuple(held), target)
            parent._cpy_operand_cleanup_block = parent._try_err_block

        builder.call(
            parent.runtime["pcc_gc_store_root"], [parent._as_gc_ptr(current), cls_ptr],
        )
        # The root retained the class; consume the construction result.
        parent._gc_release(
            cls_ptr, parent._release_context_label("class-decorator-input:" + cd.name),
        )
        for decorator in reversed(roots[1:]):
            result = parent._new_slot_call_root("class.decorator.result")
            held.append(result)
            guard()
            parent._emit_slot_call_from_roots(
                decorator, (current,), (), result, tuple(held), target, cd.span,
                "class.decorator",
            )
            # The call has released its argument roots; errors unwind ours.
            guard()
            # The previous value gives way to the decorator's result.
            builder.call(
                parent.runtime["pcc_gc_store_root"],
                [parent._as_gc_ptr(current), ir.Constant(_PTR, None)],
            )
            moved = parent._emit_root_slot_move(
                current,
                result,
                name=self._fresh("class.decorator.move"),
            )
            parent._slot_call_check_status(moved, "class decorator result move", cd.span)
            parent._release_slot_call_roots((result,))
            held.pop()
            guard()
        # The decorator values are released before the result leaves its
        # root, so no raw pointer survives a release.
        parent._release_slot_call_roots(roots[1:])
        held = [current]
        guard()
        decorated = parent._take_slot_call_root(current)
        parent._try_err_block = saved_try
        parent._cpy_operand_cleanup_block = saved_cpy
        return decorated

    def _root_produced_bases(self, base_lifetimes, base_values, base_owned, base_error_target) -> None:
        while len(base_lifetimes) < len(base_values):
            position = len(base_lifetimes)
            root = self.parent._enter_container_temp_root(
                base_values[position], self._fresh(".base.root"),
            )
            base_lifetimes.append((root, base_owned[position]))
            cleanup = self.parent._make_cpy_operand_cleanup_block(
                (), (), base_error_target, "class.bases.unwind",
                rooted_pcc_lifetimes=tuple(base_lifetimes),
            )
            self.parent._try_err_block = cleanup
            self.parent._cpy_operand_cleanup_block = cleanup


    def _emit_class_init(
        self,
        cd: ClassDef,
        info: ClassInfo,
        *,
        publish_global: bool = True,
    ) -> Optional[ir.Value]:
        # Statement entrypoints receive the source ClassDef, while module init
        # receives the declared one. Every entry executes the expanded body
        # that owns synthetic factory captures and their method signatures.
        if info.expanded_cd is not None:
            cd = info.expanded_cd
        decorators = self._evaluate_class_decorators(info)
        if info.metaclass_name == _METACLASS_CONFLICT:
            self._emit_metaclass_conflict_typeerror(cd)
            self._release_class_decorators(decorators)
            return None
        builder = self.parent.builder
        runtime = self.parent.runtime
        class_error_target = self.parent._current_try_err_block()

        # 1. Class name C-string.
        name_ptr = self._cname_ptr(self._class_source_name(cd))

        # 2. Field names array — const char*[]. For n_fields == 0 pass NULL.
        field_names = _classgen_effective_field_names(info)
        n_fields = len(field_names)
        if n_fields == 0:
            field_arr = ir.Constant(_PTR, None)
        else:
            field_arr = self._field_names_global(tuple(field_names))

        # 3. Base classes array.
        base_values: list[ir.Value] = []
        # With run-time bases every base value is rooted as it is produced:
        # evaluating a later base can reach a safepoint that moves a class,
        # and an exception unwinds the roots taken so far.
        base_lifetimes: list[tuple[ir.Value, bool]] = []
        base_owned: list[bool] = []
        base_error_target = self.parent._current_try_err_block()
        if base_error_target is None and info.dynamic_layout:
            base_error_target = self.parent._ensure_fn_err_exit()
        saved_base_try = self.parent._try_err_block
        saved_base_cpy = self.parent._cpy_operand_cleanup_block

        for base_index, b in enumerate(info.bases_ast):
            if info.dynamic_layout:
                while len(base_owned) < len(base_values):
                    base_owned.append(False)
                ClassLowering._root_produced_bases(self, base_lifetimes, base_values, base_owned, base_error_target)
                if info.runtime_bases[base_index]:
                    value = self.parent._emit_expr(b)
                    base_owned.append(self.parent._owned_release_needed(value, b))
                    base_values.append(value)
                    continue
            abc_base = self._abc_marker(b)
            if abc_base:
                helper = "py_abc_metaclass" if abc_base == "abc.ABCMeta" else "py_abc_class"
                base_values.append(builder.call(
                    runtime[helper], [], name=self._fresh(".base.abc"),
                ))
                self.parent._emit_post_call_err_check(cd.span)
                continue
            typing_base = self._typing_base_marker(b)
            if typing_base:
                # typing.Generic or typing.Protocol, borrowed from the owned
                # _typing module, which keeps it; py_class_new takes its own
                # reference.
                base_values.append(builder.call(
                    runtime["py_typing_base"],
                    [self.parent._attr_name_ptr(typing_base[len("typing."):])],
                    name=self._fresh(".base.typing"),
                ))
                self.parent._emit_post_call_err_check(cd.span)
                continue
            if not _is_ast_node(b, Name):
                # Foreign / qualified bases such as
                # ``ctypes.Structure`` are left out of the native
                # base array. The derived class still compiles and can
                # use attribute fallback paths, but native layout/MRO
                # does not attempt to model the external base.
                continue
            if b.ident == "object":
                # Skip — implicit object root is added by py_class_new
                # when n_bases == 0. A mixed "explicit object + other
                # bases" case would add object twice; unsupported here.
                continue
            base_info = self.classes.get(b.ident)
            if base_info is not None:
                base_values.append(
                    self._load_class_object(base_info, f".base.{b.ident}")
                )
                continue
            if b.ident == "tuple" and (
                self.parent._native_builtin_value_for_name(b.ident) != "builtins.tuple"
                or self.parent._iterator_builtin_is_shadowed(b.ident)
            ):
                raise ClassLoweringError(
                    "native class base 'tuple' is rebound and is not a resolved class"
                )
            if (b.ident in ("list", "set")
                    and not self.parent._iterator_builtin_is_shadowed(b.ident)):
                # The builtin joins native C3 like str and tuple; the class is
                # marked below so that MRO entry answers from list's or set's
                # native namespace and instances keep their own container.
                base_values.append(builder.call(
                    runtime["py_builtin_type_for_tag"],
                    [ir.Constant(_I64, PY_TYPE_LIST if b.ident == "list" else PY_TYPE_SET)],
                    name=self._fresh(f".base.{b.ident}"),
                ))
                continue
            if (b.ident == "type"
                    and not self.parent._iterator_builtin_is_shadowed(b.ident)):
                # A metaclass keeps builtin type among its bases, so its
                # __bases__, __mro__ and issubclass(Meta, type) match
                # CPython. Its instances are classes type.__new__ makes,
                # never native instances of this layout.
                base_values.append(builder.call(
                    runtime["py_builtin_type_for_tag"],
                    [ir.Constant(_I64, PY_TYPE_CLASS)],
                    name=self._fresh(".base.type"),
                ))
                continue
            if (b.ident in ("frozenset", "bytearray")
                    and not self.parent._iterator_builtin_is_shadowed(b.ident)):
                # An instance would need the container's own storage, which
                # no native class layout provides; dropping the base like a
                # foreign one made such instances empty plain objects.
                raise ClassLoweringError(
                    "PCC-PY-BUILTIN-CONTAINER-BASE-UNIMPLEMENTED: class "
                    + repr(cd.name) + " subclasses builtin " + repr(b.ident)
                    + ", whose native instances have no " + b.ident + " storage"
                )
            if b.ident in ("str", "tuple") or (
                    b.ident in ("int", "float", "bytes", "bool", "memoryview")
                    and not self.parent._iterator_builtin_is_shadowed(b.ident)):
                # Canonical builtin bases participate in native C3 and layout;
                # an instance keeps its str, tuple, int, float or bytes value
                # in the appended payload owner. User classes with these
                # names were resolved above. Creating the class raises
                # TypeError for bool and memoryview, which accept no subclass.
                base_tag = {
                    "str": PY_TYPE_STR, "tuple": PY_TYPE_TUPLE,
                    "int": PY_TYPE_INT, "float": PY_TYPE_FLOAT,
                    "bytes": PY_TYPE_BYTES, "bool": PY_TYPE_BOOL,
                    "memoryview": PY_TYPE_MEMORYVIEW,
                }[b.ident]
                base_values.append(builder.call(
                    runtime["py_builtin_type_for_tag"],
                    [ir.Constant(_I64, base_tag)],
                    name=self._fresh(f".base.{b.ident}"),
                ))
                continue
            if (b.ident in ("range", "slice")
                    and not self.parent._iterator_builtin_is_shadowed(b.ident)):
                # Neither accepts a subclass: creating the class raises.
                if b.ident == "slice":
                    final_base = builder.call(runtime["py_slice_type"], [], name=self._fresh(".base.slice"))
                else:
                    final_base = builder.call(
                        runtime["py_iter_adapter_type"],
                        [ir.Constant(_I64, BUILTIN_CLASS_KINDS["range"])],
                        name=self._fresh(".base.range"),
                    )
                base_values.append(final_base)
                continue
            exc_tag = _builtin_exception_tag_for_base_name(b.ident)
            if exc_tag is not None:
                base_values.append(
                    builder.call(
                        runtime["py_exc_builtin_class"],
                        [ir.Constant(_I64, exc_tag)],
                        name=self._fresh(f".base.exc.{b.ident}"),
                    )
                )
                continue
            if base_info is None:
                # Foreign base class (imported from CPython-backed module
                # such as ``llvmlite.ir.ModulePass``). We cannot model its
                # layout on the pcc side, so skip it: the derived class
                # stays structurally compatible with the pcc runtime while
                # method calls through ``self`` fall through to the
                # CPython dispatch path.
                continue

        if info.dynamic_layout:
            while len(base_owned) < len(base_values):
                base_owned.append(False)
            ClassLowering._root_produced_bases(self, base_lifetimes, base_values, base_owned, base_error_target)
            base_values = [
                builder.call(
                    runtime["pcc_gc_load_ptr"],
                    [ir.Constant(_PTR, None), self.parent._as_gc_ptr(root)],
                    name=self._fresh(".base.current"),
                )
                for root, _owned in base_lifetimes
            ]
        n_bases = len(base_values)
        if n_bases == 0:
            bases_ptr = ir.Constant(_PTR, None)
        else:
            bases_ptr = self._load_bases_array(cd.name, base_values)

        # 4. Create the class object. For class-header keyword arguments,
        # call the known metaclass hooks instead of dropping the keywords.
        # This keeps the focused pcc1 path aligned with CPython's
        # ``__prepare__(..., **kwargs)`` / ``__new__(..., **kwargs)``
        # propagation while leaving keyword-free static class lowering on
        # the historical fast path.
        bases_arg = bases_ptr
        if bases_arg.type != _PTR:
            bases_arg = builder.bitcast(bases_arg, _PTR, name=self._fresh(".bases.i8p"))
        field_arg = field_arr
        if field_arg.type != _PTR:
            field_arg = builder.bitcast(
                field_arg, _PTR, name=self._fresh(".fnames.i8p")
            )
        prepared_attr_objects: dict[str, ir.Value] = {}
        prepared_method_objects: dict[str, ir.Value] = {}
        annotation_targets_prepared = False
        prepared = self._maybe_emit_metaclass_prepared_namespace_constructor(cd, info, prepared_method_objects)
        if prepared is not None:
            cls_ptr, prepared_attr_objects = prepared
            annotation_targets_prepared = True
        else:
            generic_prepared = (
                self._maybe_emit_metaclass_generic_prepared_namespace_constructor(
                    cd,
                    info,
                    prepared_method_objects,
                )
            )
            if generic_prepared is not None:
                cls_ptr, prepared_attr_objects = generic_prepared
                annotation_targets_prepared = True
            else:
                cls_ptr = self._maybe_emit_metaclass_dynamic_constructor(cd, info)
            if cls_ptr is None:
                cls_ptr = self._maybe_emit_metaclass_static_constructor(cd, info)
            if cls_ptr is None:
                cls_ptr = self._maybe_emit_metaclass_inherited_constructor(cd, info)
            if cls_ptr is None:
                cls_ptr = self._maybe_emit_metaclass_keyword_constructor(cd, info)
        fresh_builtin_class = cls_ptr is None
        if cls_ptr is not None and info.runtime_slot_names is not None:
            raise L1CodegenError(
                "__slots__ on class " + info.name
                + " whose metaclass builds it when its class statement runs"
            )
        if cls_ptr is None and info.dynamic_layout and info.runtime_slot_names is not None:
            # Its slots follow the layout the bases supply; a layout
            # conflict raises CPython's TypeError.
            slot_names = info.runtime_slot_names
            cls_ptr = builder.call(
                runtime["py_class_new_runtime_slots_layout"],
                [
                    name_ptr,
                    bases_arg,
                    ir.Constant(_I32, n_bases),
                    self._field_names_global(slot_names),
                    ir.Constant(_I32, len(slot_names)),
                    ir.Constant(_I32, 1 if info.runtime_slots_keep_dict else 0),
                ],
                name=self._fresh(f"class.{cd.name}"),
            )
            self.parent._emit_post_call_err_check(cd.span)
        elif cls_ptr is None and info.dynamic_layout:
            # The bases supply the instance layout their compiled methods
            # index; a layout conflict raises CPython's TypeError.
            cls_ptr = builder.call(
                runtime["py_class_new_runtime_layout"],
                [name_ptr, bases_arg, ir.Constant(_I32, n_bases)],
                name=self._fresh(f"class.{cd.name}"),
            )
            self.parent._emit_post_call_err_check(cd.span)
        elif cls_ptr is None:
            cls_ptr = builder.call(
                runtime["py_class_new"],
                [
                    name_ptr,
                    bases_arg,
                    ir.Constant(_I32, n_bases),
                    field_arg,
                    ir.Constant(_I32, n_fields),
                ],
                name=self._fresh(f"class.{cd.name}"),
            )
        if info.dynamic_layout:
            # Leave the base roots (LIFO) before the class body roots the
            # new class, whichever constructor made it.
            self.parent._release_rooted_pcc_lifetimes(tuple(base_lifetimes))
            self.parent._try_err_block = saved_base_try
            self.parent._cpy_operand_cleanup_block = saved_base_cpy
        class_body_root = self.parent._enter_container_temp_root(cls_ptr, self._fresh("class.body"))
        body_error_target = self.parent._current_try_err_block()
        if body_error_target is None:
            body_error_target = self.parent._ensure_fn_err_exit()
        self.parent._try_err_block = self.parent._make_cpy_operand_cleanup_block(
            (), (), body_error_target, "class.body.unwind",
            rooted_pcc_lifetimes=((class_body_root, True),),
        )
        class_body_cleanup = self.parent._try_err_block
        class_abort_flag = None
        if fresh_builtin_class and not getattr(info, "metaclass_name", None) and self._class_metaclass_expr(cd) is None:
            # The builtin constructor made this object for this definition.
            # Its namespace has a separate owner even though classes remain
            # immortal. Drop that owner only while the class cannot escape.
            class_abort_flag = self.parent._alloca_in_entry(
                ir.IntType(1), name=self._fresh("class.definition.abort"),
            )
            builder.store(ir.Constant(ir.IntType(1), 1), class_abort_flag)
            saved_block = builder._block
            check = self.parent.current_function.append_basic_block(self._fresh("class.definition.unwind"))
            rollback = self.parent.current_function.append_basic_block(self._fresh("class.definition.rollback"))
            builder.position_at_end(check)
            builder.cbranch(builder.load(class_abort_flag), rollback, class_body_cleanup)
            builder.position_at_end(rollback)
            builder.call(runtime["py_class_abort_definition_slots"], [self.parent._as_gc_ptr(class_body_root)])
            builder.branch(class_body_cleanup)
            builder.position_at_end(saved_block)
            class_body_cleanup = check
            self.parent._try_err_block = check
        saved_class_body_cpy = self.parent._cpy_operand_cleanup_block
        # The constructor's NEW owner must be rooted before metaclass or
        # header metadata can allocate or report an exception.
        self.parent._cpy_operand_cleanup_block = class_body_cleanup
        self._maybe_emit_class_metaclass_slot(cd, info, class_body_root)
        if info.slots_only:
            builder.call(runtime["py_class_mark_slots_only"], [cls_ptr])
        if info.valueclass:
            builder.call(runtime["py_class_mark_valueclass"], [cls_ptr])
        if self._class_subclasses_dict(info):
            builder.call(runtime["py_class_mark_dict_subclass"], [cls_ptr])
        if self._class_builtin_container_base(info) is not None:
            builder.call(runtime["py_class_mark_builtin_container_subclass"], [cls_ptr])
        if self._class_subclasses_exception(info):
            builder.call(runtime["py_class_mark_exception_subclass"], [cls_ptr])
        # CPython's class body namespace starts with ``__module__`` and
        # ``__qualname__``; ``repr(cls)``, ``object.__repr__`` and pickling
        # read them.  The entry module is ``__main__`` as for ``__name__``.
        if "__module__" not in info.class_attr_values:
            module_name = "__main__"
            if self.parent._skip_program_main and self.parent.ast_module.name:
                module_name = self.parent.ast_module.name
            builder.call(
                runtime["py_class_setattr_raw"],
                [
                    cls_ptr,
                    self._cname_ptr("__module__"),
                    self.parent._emit_str_literal(module_name),
                ],
            )
        if "__qualname__" not in info.class_attr_values:
            builder.call(
                runtime["py_class_setattr_raw"],
                [
                    cls_ptr,
                    self._cname_ptr("__qualname__"),
                    self.parent._emit_str_literal(self._class_source_qualname(cd)),
                ],
            )

        method_defs_by_name = {mname: fd for mname, fd in info.method_defs}

        # The class-local namespace remains a live owner throughout default
        # evaluation. Cached attribute globals identify bindings only.
        saved_namespace_context = getattr(self.parent, "_class_namespace_context", None)
        saved_abort_context = getattr(self.parent, "_class_definition_abort_context", None)
        self.parent._class_definition_abort_context = (info, class_abort_flag)
        namespace_bindings = {}
        namespace_root = None
        self.parent._class_namespace_context = None
        if not annotation_targets_prepared:
            namespace_root = self.parent._new_slot_call_root("class.definition.namespace")
            namespace_cleanup = self.parent._slot_call_cleanup_block(
                (namespace_root,), class_body_cleanup,
            )
            self.parent._try_err_block = namespace_cleanup
            self.parent._cpy_operand_cleanup_block = namespace_cleanup
            self.parent._slot_call_runtime_call(
                "py_class_getattr", (class_body_root,), result_slot=namespace_root,
                suffix_args=(self._cname_ptr("__dict__"),), span=cd.span,
            )
            self.parent._guard_cpy_value_not_null(self.parent.builder.load(namespace_root))
            self.parent._class_namespace_context = (
                self.parent.current_function, namespace_root,
                namespace_bindings, dict(self.parent.env),
            )

        # Execute attribute initializers and method definitions in source order.
        # A method's signature owns its evaluated default objects from this point.
        missing_env = object()
        saved_class_attr_env = {}
        class_body_names = {}
        for statement in cd.body:
            if _is_ast_node(statement, Assign):
                for target in statement.targets:
                    if _is_ast_node(target, Name):
                        class_body_names[self.mangle_private_attr_name(info, target.ident)] = target.ident
        published_names = []
        for statement in cd.body:
            run = run_call_parts(statement)
            if run is not None:
                published_names.extend(self.mangle_private_attr_name(info, name) for name in run[1])
        for attr_name in (tuple(info.class_attr_values) + tuple(info.methods)
                          + tuple(class_body_names.values()) + tuple(published_names)):
            saved_class_attr_env[attr_name] = self.parent.env.get(attr_name, missing_env)
        # Each ordinary lexical method value remains in an authoritative
        # owner. Prepared constructor values retain their external pin/owner
        # until their individual publication copies them into a local root.
        namespace_methods = {name: (None, value) for name, value in prepared_method_objects.items()}
        class_body_lifetimes = []
        events = []
        event_index = 0
        for statement_index, statement in enumerate(cd.body):
            if _is_ast_node(statement, FuncDef):
                if _funcdef_is_property_setter(statement):
                    events.append((statement.span.line, statement_index, "property_setter", statement.name, statement))
                elif _funcdef_is_property_deleter(statement):
                    events.append((statement.span.line, statement_index, "property_deleter", statement.name, statement))
            if _is_ast_node(statement, Assign) and not statement.has_value:
                events.append((statement.span.line, statement_index, "annotation", "", statement))
                event_index += 1
            capture = _classgen_factory_capture_statement(statement)
            if capture is not None:
                capture_name = capture.args[0].value
                saved_class_attr_env[capture_name] = self.parent.env.get(capture_name, missing_env)
                events.append((capture.span.line, statement_index, "factory", capture_name, capture))
                event_index += 1
            elif run_call_parts(statement) is not None:
                events.append((statement.span.line, statement_index, "run", "", statement))
                event_index += 1
            elif (_is_ast_node(statement, ExprStmt)
                    and not _is_ast_node(statement.expr, StrLit)):
                # An expression statement runs for its effects, in order
                # with the body's bindings (a string literal does nothing).
                events.append((statement.span.line, statement_index, "statement", "", statement))
                event_index += 1
        for attr_name, value_expr in info.class_attr_initializers:
            span = getattr(value_expr, "span", None)
            line = span.line if span is not None else 0
            source_index = event_index
            for statement_index, statement in enumerate(cd.body):
                if _is_ast_node(statement, Assign) and statement.value is value_expr:
                    source_index = statement_index
                    break
            events.append((line, source_index, "attr", attr_name, value_expr))
            event_index += 1
        for mname, mfunc in info.methods.items():
            method_def = method_defs_by_name.get(mname)
            span = getattr(method_def, "span", None)
            line = span.line if span is not None else 0
            # Statement order breaks a tie on one line, as it does for
            # attributes: a split method (py_lift) and the assignment of its
            # decorated value share their line, and the function comes first.
            source_index = event_index
            for statement_index, statement in enumerate(cd.body):
                if statement is method_def or (
                        method_def is not None and _is_ast_node(statement, FuncDef)
                        and statement.name == method_def.name):
                    source_index = statement_index
            if method_def is not None and mname != method_def.name:
                for statement in cd.body:
                    if _is_ast_node(statement, Assign) and any(_is_ast_node(target, Name) and target.ident == mname for target in statement.targets):
                        line = statement.span.line
                        break
            events.append((line, source_index, "method", mname, method_def))
            event_index += 1
        events.sort(key=lambda event: (event[0], event[1]))
        # A comprehension, generator expression or lambda in the body does
        # not see the body's bindings (class_body_scope.py).
        saved_class_body_scope = self.parent._class_body_scope
        self.parent._class_body_scope = (
            self.parent.current_function, saved_class_attr_env, missing_env,
            self._class_source_qualname(cd),
        )
        try:
            for _line, _index, event_kind, attr_name, value_expr in events:
                if event_kind == "annotation":
                    if not annotation_targets_prepared:
                        self.parent._emit_assign(value_expr)
                    continue
                if event_kind == "statement":
                    self.parent._emit_stmts((value_expr,))
                    continue
                if event_kind == "run":
                    run_name, bound_names, hidden_names = run_call_parts(value_expr)
                    self._emit_class_body_run(
                        value_expr.span, run_name, hidden_names, namespace_bindings, class_body_root,
                    )
                    # Later reads of these names look the namespace up first.
                    for bound_name in bound_names:
                        attr_name = self.mangle_private_attr_name(info, bound_name)
                        declaration = info.class_attrs[attr_name][0]
                        self.parent.env[attr_name] = (declaration, _PTR, DynType(name="dyn"))
                        namespace_bindings[attr_name] = (declaration, attr_name)
                    continue
                if event_kind == "factory":
                    if prepared_method_objects:
                        continue
                    capture_root, owns_capture = self._emit_dataclass_factory_capture(value_expr)
                    class_body_lifetimes.append(("factory", capture_root, owns_capture))
                    continue
                if event_kind == "attr" and attr_name == "__doc__" and not fresh_builtin_class:
                    # The body already supplied documentation in the
                    # metaclass namespace. __new__ may replace/delete it or
                    # return a different class; preserve that actual result.
                    continue
                if event_kind in ("method", "property_setter", "property_deleter"):
                    if event_kind == "method":
                        method_root = self._emit_class_method_publication(
                            cd, info, class_body_root, attr_name, info.methods[attr_name],
                            value_expr, namespace_methods, prepared_method_objects,
                        )
                    else:
                        accessor_kind = "setter" if event_kind == "property_setter" else "deleter"
                        method_root = self._emit_property_descriptor_class_attr(
                            cd, info, class_body_root, attr_name, accessor_kind,
                            value_expr, namespace_methods,
                        )
                    if method_root is not None:
                        target = self.parent._current_try_err_block()
                        if target is None:
                            target = self.parent._ensure_fn_err_exit()
                        self.parent._try_err_block = self.parent._slot_call_cleanup_block((method_root,), target)
                        self.parent._cpy_operand_cleanup_block = self.parent._try_err_block
                        class_body_lifetimes.append(("method", method_root, True))
                        namespace_methods[attr_name] = (method_root, None)
                        self.parent.env[attr_name] = (method_root, _PTR, DynType(name="dyn"))
                        # A split method's undecorated function is never stored
                        # in the namespace: the class body reads it from its root.
                        namespace_key = (
                            self.mangle_private_attr_name(info, attr_name)
                            if attr_name == public_method_name(attr_name) else None
                        )
                        namespace_bindings[attr_name] = (method_root, namespace_key)
                    continue
                self._emit_class_attribute_initializer(info, cls_ptr, attr_name, value_expr, prepared_attr_objects, class_body_root)
                namespace_bindings[attr_name] = (self.parent.env[attr_name][0], attr_name)
                original_name = class_body_names.get(attr_name)
                if original_name is not None and original_name != attr_name:
                    self.parent.env[original_name] = self.parent.env[attr_name]
                    namespace_bindings[original_name] = (self.parent.env[original_name][0], attr_name)
            if info.dataclass_init_args is not None:
                defaults_target = self.parent._current_try_err_block()
                prepared_defaults = prepared_method_objects.get(_DATACLASS_PREPARED_DEFAULTS_OWNER)
                if prepared_defaults is not None:
                    defaults = self.parent._new_slot_call_root("dataclass.prepared.defaults")
                    self.parent._try_err_block = self.parent._slot_call_cleanup_block((defaults,), defaults_target)
                    self.parent._cpy_operand_cleanup_block = self.parent._try_err_block
                    borrowed = self.parent._alloca_in_entry(_PTR, name=self._fresh("dataclass.prepared.owner"), init_null=True)
                    self.parent.builder.store(prepared_defaults, borrowed)
                    self.parent._slot_call_copy_source(defaults, borrowed, borrowed=True, span=cd.span)
                else:
                    initializer = namespace_methods.get("__init__", (None, None))[0]
                    defaults = self._emit_dataclass_defaults_root(cd, info, initializer)
                self.parent._try_err_block = self.parent._slot_call_cleanup_block((defaults,), defaults_target)
                self.parent._cpy_operand_cleanup_block = self.parent._try_err_block
                status = self.parent.builder.call(
                    runtime["py_class_write_namespace_slots"],
                    [self.parent._as_gc_ptr(class_body_root),
                     self._cname_ptr("__pcc_dataclass_defaults__"),
                     self.parent._as_gc_ptr(defaults), ir.Constant(_I64, 0)],
                )
                self.parent._slot_call_check_status(status, "dataclass declaration defaults", cd.span)
                self.parent._release_slot_call_roots((defaults,))
                self.parent._try_err_block = defaults_target
                self.parent._cpy_operand_cleanup_block = defaults_target
        finally:
            for method_name, method_obj in prepared_method_objects.items():
                if method_name == _DATACLASS_PREPARED_DEFAULTS_OWNER:
                    self.parent.builder.call(runtime["py_func_release_default_snapshot"], [method_obj])
            # Factory captures and methods can interleave. Their lexical
            # module frames must unwind in actual reverse registration order.
            for lifetime_kind, lifetime_root, owns_lifetime in reversed(class_body_lifetimes):
                if lifetime_kind == "method":
                    self.parent._release_slot_call_roots((lifetime_root,))
                else:
                    capture_value = self.parent.builder.call(
                        runtime["pcc_gc_load_ptr"], [ir.Constant(_PTR, None), lifetime_root],
                        name=self._fresh("class.factory.current"),
                    )
                    self.parent._leave_container_temp_root(lifetime_root)
                    if owns_lifetime:
                        self.parent._gc_release(capture_value)
            self.parent._class_namespace_context = saved_namespace_context
            self.parent._class_body_scope = saved_class_body_scope
            self.parent._class_definition_abort_context = saved_abort_context
            if namespace_root is not None:
                self.parent._release_slot_call_roots((namespace_root,))
            self.parent._try_err_block = class_body_cleanup
            self.parent._cpy_operand_cleanup_block = saved_class_body_cpy
            for attr_name, old_env in saved_class_attr_env.items():
                if old_env is missing_env:
                    self.parent.env.pop(attr_name, None)
                else:
                    self.parent.env[attr_name] = old_env
        self._emit_class_cell_fill(cd, info, class_body_root)
        hash_attr = info.class_attr_values.get("__hash__")
        hash_is_none = _is_ast_node(hash_attr, NoneLit)
        eq_clears_hash = (
            ("__eq__" in info.methods or "__eq__" in info.class_attr_values)
            and "__hash__" not in info.methods
            and "__hash__" not in info.class_attr_values
        )
        if hash_is_none or eq_clears_hash:
            none_gv = declare_runtime_global(self.parent.module, "py_None")
            none_obj = builder.load(none_gv, name=self._fresh("hash.none"))
            builder.call(
                runtime["py_class_add_method"],
                [cls_ptr, self._cname_ptr("__hash__"), none_obj],
            )
            if eq_clears_hash:
                # The namespace holds it too, as vars() and Hashable see it.
                builder.call(
                    runtime["py_class_setattr_raw"],
                    [cls_ptr, self._cname_ptr("__hash__"), none_obj],
                )
        if info.struct_sequence:
            seal = self.parent.module.globals.get("py_class_mark_structseq")
            if seal is None:
                seal = ir.Function(self.parent.module,
                    ir.FunctionType(ir.VoidType(), [_PTR]),
                    name="py_class_mark_structseq")
            current_class = builder.load(class_body_root,
                name=self._fresh("structseq.class.current"))
            builder.call(seal, [current_class])
            self.parent._emit_post_call_err_check()
        self._emit_class_init_subclass(cd, info, class_body_root, class_abort_flag)
        self._emit_class_abc_init(cd, info, class_body_root)
        self._emit_class_metaclass_init(cd, info, class_body_root, class_abort_flag)
        if info.dynamic_layout:
            cls_ptr = self._emit_class_finish_native_bases(cd, cls_ptr, class_body_root)
        self.parent._leave_container_temp_root(class_body_root)
        self.parent._try_err_block = class_error_target
        if info.dataclass_frozen and not info.valueclass:
            fields = " "
            for field_name, flags in dataclass_spec_fields(info.dataclass_spec):
                if "v" not in flags and "x" not in flags:
                    fields += _mangle_private_name(cd.name, field_name) + " "
            status = builder.call(
                runtime["py_class_freeze_fields"],
                [cls_ptr, self.parent._pooled_cstr_ptr(fields, ".class.frozen.fields")],
                name=self._fresh("class.freeze"),
            )
            self.parent._emit_post_call_err_check(cd.span, error_status=status)

        # 7. Apply the decorators in reverse source order, matching Python's
        # ``C = dec_1(...dec_n(C))`` rebinding rule.
        if decorators is not None:
            cls_ptr = self._apply_class_decorators(cd, cls_ptr, decorators)

        # 8. Module classes publish into their global.  Synthetic local
        # classes return the fresh object to a rooted function-local binding.
        if publish_global:
            builder.store(cls_ptr, info.global_var)
        return cls_ptr

    def _emit_class_finish_native_bases(self, cd: ClassDef, cls_ptr, class_root):
        """The class a statement with run-time bases binds; a NEW owner.

        When a base turned out to be a C extension type, the body ran into a
        native class (py_class_new_runtime_layout) and CPython's
        ``type(name, bases, namespace)`` makes the class from that namespace
        (py_class_finish_native_bases); otherwise the class stays itself.
        The construction owner ``cls_ptr`` is consumed.
        """
        parent = self.parent
        builder = parent.builder
        current = builder.load(class_root, name=self._fresh("class.native.current"))
        finished = builder.call(
            parent.runtime["py_class_finish_native_bases"], [current],
            name=self._fresh("class.native.finished"),
        )
        parent._emit_post_call_err_check(cd.span)
        parent._gc_release(
            cls_ptr, parent._release_context_label("class-native-bases:" + cd.name),
        )
        return finished

    def _emit_class_method_publication(self, cd, info, class_root, mname, mfunc, method_def, namespace_methods, prepared_method_objects):
        """Publish a method while its class and managed values have owners.

        A returned slot owns the class-body lexical value until the caller's
        reverse-order cleanup. Native callback addresses remain suffix args;
        they never enter managed roots. Prepared values retain their existing
        external pinned-owner contract until copied into this local owner.
        """
        parent = self.parent
        builder = parent.builder
        mname_ptr = self._cname_ptr(mname)
        lookup_name_ptr = self._cname_ptr(self.mangle_private_attr_name(info, mname))
        method_kind = info.method_kinds.get(mname, "instance")
        mref = info.method_refs.get(mname)
        if mref is None:
            mref = mfunc
        raw_method = builder.bitcast(mref, _PTR)
        alias_name = method_def.name if method_def is not None else ""
        alias_accessor = ""
        if method_def is not None and mname != method_def.name:
            # Preserve the lexical alias source, even after the original
            # property has been replaced by a setter/deleter decorator.
            for statement in cd.body:
                if not _is_ast_node(statement, Assign):
                    continue
                if not any(_is_ast_node(target, Name) and target.ident == mname for target in statement.targets):
                    continue
                if _is_ast_node(statement.value, Name):
                    alias_name = statement.value.ident
                elif (_is_ast_node(statement.value, Attr)
                      and _is_ast_node(statement.value.obj, Name)
                      and statement.value.name == "fget"):
                    alias_name = statement.value.obj.ident
                    alias_accessor = "fget"
                break
        alias = method_def is not None and mname != method_def.name and alias_name in namespace_methods
        if not alias and method_kind == "property_getter" and method_def is not None:
            return self._emit_property_descriptor_class_attr(
                cd, info, class_root, mname, "getter", method_def, namespace_methods,
            )
        # A closure method's native entry takes its captures as trailing
        # parameters, so only its function object may enter the table.
        closure = self.method_is_closure(cd.name, method_def)
        if method_def is None or (not alias and method_kind not in ("instance", "static", "classmethod")):
            if closure:
                raise L1CodegenError(
                    "function-local class method " + cd.name + "." + mname
                    + " captures enclosing cells but has no function-object publication"
                )
            parent._slot_call_runtime_call(
                "py_class_add_method", (class_root,),
                suffix_args=(lookup_name_ptr, raw_method), argument_order=(0, 1, 2),
                span=cd.span,
            )
            return None
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        output = parent._new_slot_call_root("class.method.publication")
        output_cleanup = parent._slot_call_cleanup_block((output,), target)
        parent._try_err_block = output_cleanup
        parent._cpy_operand_cleanup_block = output_cleanup
        try:
            if method_kind != "instance" and not closure:
                # Preserve native table publication order for the legacy
                # static/class adapter ABI while the slot selector migrates.
                parent._slot_call_runtime_call(
                    "py_class_add_method", (class_root,),
                    suffix_args=(lookup_name_ptr, raw_method), argument_order=(0, 1, 2),
                    span=method_def.span,
                )
            if alias:
                source_root, prepared_value = namespace_methods[alias_name]
                if source_root is not None and alias_accessor:
                    parent._slot_call_runtime_call(
                        "py_obj_getattr", (source_root,), result_slot=output,
                        suffix_args=(self._cname_ptr(alias_accessor),), span=method_def.span,
                    )
                elif source_root is not None:
                    parent._slot_call_copy_source(output, source_root, span=method_def.span)
                else:
                    borrowed = parent._alloca_in_entry(_PTR, name=self._fresh("method.prepared.alias"), init_null=True)
                    builder.store(prepared_value, borrowed)
                    parent._slot_call_copy_source(output, borrowed, borrowed=True, span=method_def.span)
            elif method_kind == "instance":
                if mname != method_def.name:
                    parent._slot_call_runtime_call(
                        "py_class_getattr", (class_root,), result_slot=output,
                        suffix_args=(self._cname_ptr(self.mangle_private_attr_name(info, method_def.name)),),
                        span=method_def.span,
                    )
                elif mname in prepared_method_objects:
                    borrowed = parent._alloca_in_entry(_PTR, name=self._fresh("method.prepared"), init_null=True)
                    builder.store(prepared_method_objects[mname], borrowed)
                    parent._slot_call_copy_source(output, borrowed, borrowed=True, span=method_def.span)
                else:
                    value = self._emit_method_pyfunc_object(cd, mname, mfunc, method_def, mname_ptr, "method")
                    parent._publish_slot_call_owned(output, value, label="class method")
            else:
                descriptor_kind = "staticmethod" if method_kind == "static" else "classmethod"
                function = parent._new_slot_call_root("class.method.descriptor.function")
                parent._try_err_block = parent._slot_call_cleanup_block((function,), output_cleanup)
                parent._cpy_operand_cleanup_block = parent._try_err_block
                prepared_value = prepared_method_objects.get(mname)
                if prepared_value is not None:
                    borrowed = parent._alloca_in_entry(_PTR, name=self._fresh("method.prepared.function"), init_null=True)
                    builder.store(prepared_value, borrowed)
                    parent._slot_call_copy_source(function, borrowed, borrowed=True, span=method_def.span)
                else:
                    value = self._emit_method_pyfunc_object(cd, mname, mfunc, method_def, mname_ptr, descriptor_kind)
                    parent._publish_slot_call_owned(function, value, label="class descriptor function")
                if closure:
                    parent._slot_call_runtime_call(
                        "py_class_add_method", (class_root, function),
                        suffix_args=(lookup_name_ptr,), argument_order=(0, 2, 1), span=method_def.span,
                    )
                parent._slot_call_runtime_call(
                    "py_" + descriptor_kind + "_new", (function,), result_slot=output,
                    span=method_def.span,
                )
                parent._guard_cpy_value_not_null(builder.load(output))
                parent._release_slot_call_roots((function,))
                parent._try_err_block = output_cleanup
                parent._cpy_operand_cleanup_block = output_cleanup
            parent._guard_cpy_value_not_null(builder.load(output))
            if mname != public_method_name(mname):
                # The undecorated half of a split method is a class-body
                # temporary: its decorators' result is bound to the name by
                # the assignment that follows, and nothing else publishes it.
                return output
            if method_kind == "instance":
                parent._slot_call_runtime_call(
                    "py_class_add_method", (class_root, output),
                    suffix_args=(lookup_name_ptr,), argument_order=(0, 2, 1), span=method_def.span,
                )
            status = parent._slot_call_runtime_call(
                "py_class_setattr_raw", (class_root, output),
                suffix_args=(lookup_name_ptr,), argument_order=(0, 2, 1), span=method_def.span,
            )
            parent._slot_call_check_status(status, "class method namespace publication", method_def.span)
            return output
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy

    def _prepared_dataclass_defaults_cleanup(self, method_objects, target):
        owner = method_objects.get(_DATACLASS_PREPARED_DEFAULTS_OWNER)
        if owner is None:
            return target
        parent = self.parent
        saved = parent.builder._block
        cleanup = parent.current_function.append_basic_block(self._fresh("dataclass.prepared.owner.unwind"))
        parent.builder.position_at_end(cleanup)
        parent.builder.call(parent.runtime["py_func_release_default_snapshot"], [owner])
        parent.builder.branch(target)
        parent.builder.position_at_end(saved)
        return cleanup

    def _emit_dataclass_defaults_root(self, cd, info, initializer_root=None):
        """Own a fresh declaration tuple independently of callable metadata.

        This private native representation is not dataclasses.Field metadata.
        dataclasses.fields() reads the names and options that the class
        publishes as __pcc_dataclass_fields__. __dataclass_fields__ itself is
        not implemented and raises AttributeError.
        """
        parent = self.parent
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        output = parent._new_slot_call_root("dataclass.declaration.defaults")
        cleanup = parent._slot_call_cleanup_block((output,), target)
        parent._try_err_block = cleanup
        parent._cpy_operand_cleanup_block = cleanup
        try:
            if info.dataclass_generated_init and initializer_root is not None:
                # Snapshot the full signature vector through independent
                # child owners; no raw __defaults__ introspection helper.
                status = parent.builder.call(
                    parent.runtime["py_func_copy_signature_defaults_slots"],
                    [parent._as_gc_ptr(initializer_root), parent._as_gc_ptr(output)],
                )
                parent._slot_call_note_published(output)
                parent._slot_call_check_status(status, "dataclass signature snapshot", cd.span)
            else:
                # A user-written constructor is unrelated to field defaults.
                # Capture the normalized field expressions while class-local
                # names and factory captures still have lexical owners.
                signature = parent._new_slot_call_root("dataclass.declaration.signature")
                parent._try_err_block = parent._slot_call_cleanup_block((signature,), cleanup)
                parent._cpy_operand_cleanup_block = parent._try_err_block
                arguments = info.dataclass_init_args
                value = parent._emit_native_func_signature(arguments)
                parent._publish_slot_call_owned(signature, value, label="dataclass declaration signature")
                status = parent.builder.call(
                    parent.runtime["py_func_copy_default_slots"],
                    [parent._as_gc_ptr(signature), ir.Constant(_I64, 4), parent._as_gc_ptr(output)],
                )
                parent._slot_call_note_published(output)
                parent._slot_call_check_status(status, "dataclass declaration snapshot", cd.span)
                parent._release_slot_call_roots((signature,))
                parent._try_err_block = cleanup
                parent._cpy_operand_cleanup_block = cleanup
            parent._guard_cpy_value_not_null(parent.builder.load(output))
            return output
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy

    def _emit_dataclass_factory_capture(self, capture):
        factory_expr = capture.args[1]
        value = self.parent._emit_native_func_default_object(factory_expr)
        owns_value = self.parent._value_is_owned_object(value) or self.parent._container_store_temp_needs_release(
            factory_expr, factory_expr.ty, self.parent._expr_looks_cpython(factory_expr),
        )
        root = self.parent._enter_container_temp_root(value, self._fresh("class.factory.capture"))
        target = self.parent._current_try_err_block()
        if target is None:
            target = self.parent._ensure_fn_err_exit()
        self.parent._try_err_block = self.parent._make_cpy_operand_cleanup_block(
            (), (), target, "class.factory.capture.unwind",
            rooted_pcc_lifetimes=((root, owns_value),),
        )
        self.parent.env[capture.args[0].value] = (root, _PTR, DynType("dyn"))
        context = getattr(self.parent, "_class_namespace_context", None)
        if context is not None and context[0] is self.parent.current_function:
            context[2][capture.args[0].value] = (root, None)
        return root, owns_value

    def has_definition_defaults(self, info, method_name: str) -> bool:
        method_def = self._find_method_def(info.name, method_name)
        if method_def is None:
            return False
        for arg in method_def.args:
            if _is_ast_node(arg.default, UnaryOp) and arg.default.op in ("-", "+", "~") and _is_ast_node(arg.default.operand, (IntLit, FloatLit, BoolLit)):
                continue
            if arg.has_default and arg.default is not None and not _is_ast_node(
                arg.default, (IntLit, FloatLit, StrLit, BoolLit, NoneLit)
            ):
                return True
        return False

    def emit_definition_default_method_call(
        self, method_fn, self_val, info, method_name, arg_exprs, kwargs, *, static=False
    ):
        """Call the live callable the class statement published.

        Used when the native entry alone is not the method: an omitted
        definition default lives in the callable's captured signature, and a
        function-local class closure method's captures live in its function
        object. The ordinary attribute loader retains descriptor/override
        semantics; its owned runtime binder also handles positional-only and
        keyword-only defaults. __new__ is called with the class as an
        explicit argument.
        """
        parent = self.parent
        receiver = self._load_class_object(info, "default.static.cls") if static else self_val
        arguments = tuple(arg_exprs)
        receiver_name = None
        if method_name == "__new__" and not static:
            receiver_name = self._fresh("__pcc_new_default_receiver")
            receiver_slot = parent._alloca_in_entry(_PTR, name=receiver_name + ".addr", init_null=True)
            parent.builder.store(receiver, receiver_slot)
            parent.env[receiver_name] = (receiver_slot, _PTR, DynType(name="dyn"))
            method_def = self._find_method_def(info.name, method_name)
            arguments = (Name(span=method_def.span, ty=DynType(name="dyn"), ident=receiver_name),) + arguments
        try:
            result = parent._emit_callable_attribute_call_on_value(
                receiver, method_name, arguments, tuple(kwargs), None
            )
        finally:
            if receiver_name is not None:
                parent.env.pop(receiver_name, None)
        return_type = method_fn.function_type.return_type
        if isinstance(return_type, ir.PointerType):
            return result
        if isinstance(return_type, ir.VoidType):
            parent._gc_release(result)
            return parent._emit_none_literal()
        method_def = self._find_method_def(info.name, method_name)
        unboxed = marshal.marshal_from_object(
            parent.builder, parent.module, parent.runtime, result, method_def.return_ty
        )
        parent._gc_release(result)
        return unboxed

    def emit_live_method_value_call(self, method_fn, self_val, info, method_name, arg_values):
        """Call ``self_val.method_name`` through its live callable with evaluated arguments."""
        parent = self.parent
        builder = parent.builder
        name_ptr = parent._attr_name_ptr(method_name)
        self_slot = parent._alloca_in_entry(_PTR, self._fresh("live.method.self." + method_name), init_null=True)
        callable_obj = builder.call(
            parent.runtime["py_obj_load_method"],
            [self_val, name_ptr, self_slot],
            name=self._fresh("live.method." + method_name),
        )
        parent._emit_post_call_err_check(None)
        args_tuple = parent._emit_object_tuple_from_values(
            tuple(arg_values), name=info.name + "." + method_name + ".live.args",
        )
        bound_self = builder.load(self_slot, name=self._fresh("live.method.self.value"))
        result = builder.call(
            parent.runtime["py_obj_call_method"],
            [callable_obj, bound_self, args_tuple],
            name=self._fresh("live.method.call." + method_name),
        )
        parent._gc_release(args_tuple)
        parent._gc_release(callable_obj)
        parent._emit_post_call_err_check(None)
        return_type = method_fn.function_type.return_type
        if isinstance(return_type, ir.PointerType):
            return result
        if isinstance(return_type, ir.VoidType):
            parent._gc_release(result)
            return parent._emit_none_literal()
        method_def = self._find_method_def(info.name, method_name)
        unboxed = marshal.marshal_from_object(
            parent.builder, parent.module, parent.runtime, result, method_def.return_ty
        )
        parent._gc_release(result)
        return unboxed

    def _metaclass_hooks_stores(self, info) -> bool:
        """Whether the metaclass can change or refuse ``cls.name = value``,
        so that only the class itself knows the value of its attribute. The
        metaclass of a literal enum only refuses, before the store."""
        name = info.metaclass_name
        return name is not None and not name.startswith("_pcc_literal_enum_type") and (
            self._find_method_def(name, "__setattr__") is not None
            or self._find_method_def(name, "__delattr__") is not None
        )

    def uses_live_class_attribute(self, info, attr_name, value_ty=None) -> bool:
        """Ordinary object attributes live in the actual class namespace.

        Prepared/metaclass, valueclass and raw-runtime layouts retain their
        explicit existing routes. A declaration global is only a binding
        identity on this ordinary path; it never owns a cached value.
        """
        if info.valueclass:
            return False
        if getattr(self.parent, "_runtime_port_module", False) or getattr(self.parent, "_freestanding_module", False):
            return False
        if attr_name == "__doc__":
            # Documentation belongs to the returned class namespace, even
            # when a metaclass changed the source literal during creation.
            return True
        if _classgen_has_dynamic_field_layout(self, info):
            return False
        if (info.expanded_cd is not None and self._class_metaclass_expr(info.expanded_cd) is not None
                and not self._metaclass_hooks_stores(info)):
            return False
        if attr_name in info.enum_members or attr_name in info.enum_string_members:
            return False
        found = self.lookup_class_attr(info, attr_name)
        declared_ty = found[1] if found is not None else None
        for candidate_ty in (value_ty, declared_ty):
            if _is_ast_node(candidate_ty, (RawPointerType, ValueArrayType)):
                return False
            if candidate_ty is not None and self.parent._is_valueclass_payload_type(candidate_ty):
                return False
        return True

    def emit_live_class_attribute(self, expr):
        """Read from the real receiver and keep a NEW result through unboxing."""
        parent = self.parent
        attr_name = expr.name
        if parent.current_class is not None:
            attr_name = self.mangle_private_attr_name(parent.current_class, attr_name)
        lookup = Attr(span=expr.span, ty=expr.ty, obj=expr.obj, name=attr_name)
        output = parent._emit_slot_call_attribute(lookup, "class.attribute.value")
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        cleanup = parent._slot_call_cleanup_block((output,), target)
        parent._try_err_block = cleanup
        parent._cpy_operand_cleanup_block = cleanup
        try:
            parent._emit_attribute_error_if_null(parent.builder.load(output), attr_name, expr.span)
            if not _is_ast_node(expr.ty, (IntType, FloatType, BoolType)):
                return parent._take_slot_call_root(output)
            # One collector: an address lease is token 0 and its release answers 0.
            token = ir.Constant(_I64, 0)
            parent._slot_call_check_status(token, "class attribute unbox lease", expr.span)
            parent._try_err_block = parent._slot_call_cleanup_block((), cleanup, ((output, token),))
            parent._cpy_operand_cleanup_block = parent._try_err_block
            current = parent.builder.load(output, name=self._fresh("class.attribute.current"))
            result = marshal.marshal_from_object(
                parent.builder, parent.module, parent.runtime, current, expr.ty,
            )
            parent._emit_post_call_err_check(expr.span)
            # One collector: an address lease is token 0 and its release answers 0.
            released = ir.Constant(_I64, 0)
            parent._try_err_block = cleanup
            parent._cpy_operand_cleanup_block = cleanup
            parent._slot_call_check_status(released, "class attribute unbox release", expr.span)
            parent._release_slot_call_roots((output,))
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy
        return result

    def emit_live_class_attribute_store(self, target_expr, value_expr, info):
        """Evaluate assignment RHS before receiver, then publish with leases."""
        parent = self.parent
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        roots = []
        try:
            value = parent._emit_slot_call_operand(value_expr, "class.attribute.store.value")
            roots.append(value)
            parent._try_err_block = parent._slot_call_cleanup_block(tuple(roots), target)
            parent._cpy_operand_cleanup_block = parent._try_err_block
            receiver = parent._emit_slot_call_operand(target_expr.obj, "class.attribute.store.receiver")
            roots.append(receiver)
            parent._try_err_block = parent._slot_call_cleanup_block(tuple(roots), target)
            parent._cpy_operand_cleanup_block = parent._try_err_block
            attr_name = target_expr.name
            if parent.current_class is not None:
                attr_name = self.mangle_private_attr_name(parent.current_class, attr_name)
            status = parent._slot_call_runtime_call(
                "py_obj_setattr", (receiver, value),
                suffix_args=(parent._attr_name_ptr(attr_name),), argument_order=(0, 2, 1),
                span=target_expr.span,
            )
            parent._slot_call_check_status(status, "class attribute assignment", target_expr.span)
            parent._release_slot_call_roots(tuple(roots))
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy
        if not hasattr(parent, "_class_attr_runtime_state"):
            parent._class_attr_runtime_state = {}
        state = "unknown" if getattr(parent, "_class_attr_mutation_in_loop_depth", 0) else "live"
        parent._class_attr_runtime_state[(info.name, target_expr.name)] = state

    def _emit_live_class_attribute_initializer(self, info, class_root, attr_name, value_expr):
        parent = self.parent
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        value = parent._emit_slot_call_operand(value_expr, "class.attribute.initializer")
        cleanup = parent._slot_call_cleanup_block((value,), target)
        parent._try_err_block = cleanup
        parent._cpy_operand_cleanup_block = cleanup
        try:
            status = parent._slot_call_runtime_call(
                "py_class_bind_body_attr", (class_root, value),
                suffix_args=(self._cname_ptr(attr_name),), argument_order=(0, 2, 1),
                span=value_expr.span,
            )
            parent._slot_call_check_status(status, "class attribute initialization", value_expr.span)
            # Keep the declaration address for exact lexical binding identity,
            # without publishing any object into that module-lifetime slot.
            parent.env[attr_name] = (info.class_attrs[attr_name][0], _PTR, value_expr.ty)
            leases = []
            for source_root in (class_root, value):
                parent._try_err_block = parent._slot_call_cleanup_block((), cleanup, tuple(leases))
                parent._cpy_operand_cleanup_block = parent._try_err_block
                # One collector: an address lease is token 0 and its release answers 0.
                token = ir.Constant(_I64, 0)
                parent._slot_call_check_status(token, "class set-name argument lease", value_expr.span)
                leases.append((source_root, token))
            parent._try_err_block = parent._slot_call_cleanup_block((), cleanup, tuple(leases))
            parent._cpy_operand_cleanup_block = parent._try_err_block
            self._maybe_emit_set_name(
                info, attr_name, parent.builder.load(value), parent.builder.load(class_root),
            )
            while leases:
                source_root, token = leases.pop()
                # One collector: an address lease is token 0 and its release answers 0.
                released = ir.Constant(_I64, 0)
                parent._try_err_block = parent._slot_call_cleanup_block((), cleanup, tuple(leases))
                parent._cpy_operand_cleanup_block = parent._try_err_block
                parent._slot_call_check_status(released, "class set-name argument release", value_expr.span)
            parent._release_slot_call_roots((value,))
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy

    def _emit_class_body_run(self, span, run_name, hidden_names, namespace_bindings, class_root) -> None:
        """Call a compound statement's function with the class being created.

        class_body_statements made the statement a hidden static function
        that stores its bindings into the class; its hidden definitions are
        passed after the class. The call's result (None) is discarded.
        """
        parent = self.parent
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        function_root = namespace_bindings[run_name][0]
        arguments = [class_root]
        for hidden_name in hidden_names:
            arguments.append(namespace_bindings[hidden_name][0])
        result = parent._new_slot_call_root("class.block.result")
        try:
            parent._try_err_block = parent._slot_call_cleanup_block((result,), target)
            parent._cpy_operand_cleanup_block = parent._try_err_block
            parent._emit_slot_call_from_roots(
                function_root, tuple(arguments), (), result, (result,), target, span, "class.block",
            )
            parent._try_err_block = parent._slot_call_cleanup_block((result,), target)
            parent._cpy_operand_cleanup_block = parent._try_err_block
            parent._release_slot_call_roots((result,))
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy

    def _emit_class_attribute_initializer(self, info, cls_ptr, attr_name, value_expr, prepared_attr_objects, class_root):
        if attr_name not in prepared_attr_objects and self.uses_live_class_attribute(info, attr_name, value_expr.ty):
            self._emit_live_class_attribute_initializer(info, class_root, attr_name, value_expr)
            return
        builder = self.parent.builder
        runtime = self.parent.runtime
        gv, _attr_ty = info.class_attrs[attr_name]
        if attr_name in info.enum_members:
            # Enum members load as their int value so identity /
            # equality (``x == E.A``) behaves; a None placeholder
            # made every member compare equal. ``E.A.name`` /
            # ``E.A.value`` stay statically lowered in
            # _maybe_emit_enum_member_attr.
            obj = builder.call(
                runtime["py_int_from_i64"],
                [ir.Constant(_I64, int(info.enum_members[attr_name]))],
                name=self._fresh("enum." + attr_name),
            )
        elif attr_name in info.enum_string_members:
            obj = self.parent._emit_str_literal(
                info.enum_string_members[attr_name]
            )
        elif attr_name in prepared_attr_objects:
            obj = prepared_attr_objects[attr_name]
        else:
            raw = self.parent._emit_expr(value_expr)
            obj = marshal.marshal_to_object(
                builder,
                self.parent.module,
                runtime,
                raw,
                value_expr.ty,
            )
        builder.store(obj, gv)
        builder.call(
            runtime["py_class_bind_body_attr"],
            [cls_ptr, self._cname_ptr(attr_name), obj],
        )
        self.parent.env[attr_name] = (gv, _PTR, value_expr.ty)
        self._maybe_emit_set_name(info, attr_name, obj, cls_ptr)

    def _load_class_object(
        self,
        info: ClassInfo,
        name_hint: str,
    ) -> ir.Value:
        """Load a class object, preferring an active function-local binding."""
        parent = self.parent
        if parent.current_func_def is not None:
            slot = parent.env.get(info.name)
            if slot is not None:
                _alloca, ir_ty, declared_ty = slot
                if _classgen_ir_type_is_pointer(ir_ty):
                    # The Name owner checks lexical boundness and reloads
                    # registered moving-GC slots. Metadata cannot substitute
                    # an unpublished module global for the live local class.
                    return parent._emit_name(
                        Name(span=None, ty=declared_ty, ident=info.name),
                    )
        loaded = parent.builder.load(
            info.global_var,
            name=self._fresh(name_hint),
        )
        # A class object loaded from its module-level global can be pinned in
        # one block and unpinned in a cleanup block a park boundary made
        # unreachable from it; record the source so the cleanup can re-derive.
        parent._note_global_backed_value(loaded, info.global_var)
        return loaded

    def _maybe_emit_class_metaclass_slot(
        self,
        cd: ClassDef,
        info: ClassInfo,
        class_root: ir.Value,
    ) -> None:
        operand = self._runtime_metaclass_value(cd, info)
        if operand is None:
            metaclass_name = info.metaclass_name
            if not metaclass_name or metaclass_name == _METACLASS_CONFLICT:
                return
            meta_info = self.classes.get(metaclass_name)
            if meta_info is None or meta_info is info:
                return
            operand = Name(span=None, ty=DynType(name="dyn"), ident=metaclass_name)
        parent = self.parent
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        metaclass_root = parent._emit_slot_call_operand(operand, "class.metaclass.owner")
        cleanup = parent._slot_call_cleanup_block((metaclass_root,), target)
        parent._try_err_block = cleanup
        parent._cpy_operand_cleanup_block = cleanup
        try:
            parent._slot_call_runtime_call(
                "py_class_set_metaclass", (class_root, metaclass_root),
            )
            parent._release_slot_call_roots((metaclass_root,))
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy

    def _emit_property_descriptor_class_attr(
        self, cd, info, class_root, prop_name, accessor_kind, accessor_def,
        namespace_methods,
    ):
        """Publish one lexical property definition and retain its body owner.

        Accessor decorators create a fresh descriptor from the preceding
        property's exact callable fields. Earlier aliases retain that earlier
        descriptor; later body expressions observe the replacement.
        """
        parent = self.parent
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        roots = []
        named_roots = {}
        try:
            for role in ("descriptor", "getter", "setter", "deleter"):
                root = parent._new_slot_call_root("class.property." + role)
                roots.append(root)
                named_roots[role] = root
                parent._try_err_block = parent._slot_call_cleanup_block(tuple(roots), target)
                parent._cpy_operand_cleanup_block = parent._try_err_block
            if accessor_kind != "getter":
                source_name = prop_name
                for decorator in accessor_def.decorators:
                    if (_is_ast_node(decorator, Attr) and decorator.name == accessor_kind
                            and _is_ast_node(decorator.obj, Name)):
                        source_name = decorator.obj.ident
                        break
                source_root, prepared_value = namespace_methods[source_name]
                if source_root is None:
                    raise L1CodegenError("property accessor replacement requires a lexical property owner")
                for role, field in (("getter", "fget"), ("setter", "fset"), ("deleter", "fdel")):
                    if role != accessor_kind:
                        parent._slot_call_runtime_call(
                            "py_obj_getattr", (source_root,), result_slot=named_roots[role],
                            suffix_args=(self._cname_ptr(field),), span=accessor_def.span,
                        )
            if accessor_kind == "setter":
                accessor_fn = info.property_setters[prop_name]
            elif accessor_kind == "deleter":
                accessor_fn = info.property_deleters[prop_name]
            else:
                accessor_fn = info.properties[prop_name]
            accessor_obj = self._emit_property_accessor_func_obj(
                cd, info, prop_name, accessor_kind, accessor_fn,
                accessor_def.return_ty, accessor_def,
            )
            parent._publish_slot_call_owned(
                named_roots[accessor_kind], accessor_obj,
                label="property " + accessor_kind,
            )
            parent._slot_call_runtime_call(
                "py_property_new",
                (named_roots["getter"], named_roots["setter"], named_roots["deleter"]),
                result_slot=named_roots["descriptor"], span=accessor_def.span,
            )
            parent._guard_cpy_value_not_null(parent.builder.load(named_roots["descriptor"]))
            status = parent._slot_call_runtime_call(
                "py_class_setattr_raw", (class_root, named_roots["descriptor"]),
                suffix_args=(self._cname_ptr(prop_name),), argument_order=(0, 2, 1),
                span=accessor_def.span,
            )
            parent._slot_call_check_status(status, "property namespace publication", accessor_def.span)
            parent._release_slot_call_roots(tuple(roots[1:]))
            return named_roots["descriptor"]
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy

    def _find_property_accessor_def(
        self,
        cd: ClassDef,
        info: ClassInfo,
        prop_name: str,
        accessor_kind: str,
    ):
        body_cd = info.expanded_cd if info.expanded_cd is not None else cd
        for stmt in body_cd.body:
            if not _is_ast_node(stmt, FuncDef) or stmt.name != prop_name:
                continue
            if accessor_kind == "setter" and _funcdef_is_property_setter(stmt):
                return stmt
            if accessor_kind == "deleter" and _funcdef_is_property_deleter(stmt):
                return stmt
        return None

    def _emit_method_pyfunc_object(
        self,
        cd: ClassDef,
        method_name: str,
        method_fn: ir.Function,
        method_def: FuncDef,
        method_name_ptr: ir.Value,
        suffix: str,
    ) -> ir.Value:
        # The adapter belongs to this one definition: hidden definitions
        # (split methods, class-body blocks) can share a source name.
        adapter_name = f"{cd.name}_{method_name}_{suffix}"
        if method_name != public_method_name(method_name):
            # A split method's function object carries its source name.
            method_name = public_method_name(method_name)
            method_name_ptr = self._cname_ptr(method_name)
        display_name = method_name
        if method_def.source_name and public_method_name(method_def.name) == method_name:
            # A private method binds ``_C__f``; its ``__name__`` is ``__f``.
            display_name = method_def.source_name
            method_name_ptr = self._cname_ptr(display_name)
        captures, sources = self.local_method_captures(cd.name, method_def)
        runtime_args = tuple(
            a for a in method_def.args if a.name != "" and a.name not in captures
        )
        body_adapter = self.parent._emit_native_func_adapter(
            adapter_name,
            method_fn,
            runtime_args,
            captures,
            method_def.return_ty,
        )
        adapter = (
            self.parent._emit_async_native_func_value_adapter(
                f"{cd.name}_{method_name}_{suffix}",
                body_adapter,
            )
            if method_def.is_async
            else body_adapter
        )
        return self.parent._emit_rooted_native_callable(
            adapter, runtime_args, self._capture_source_exprs(method_def, sources),
            method_name_ptr, self._class_source_qualname(cd) + "." + display_name,
            method_def, "method", enclosing_capture_names=sources,
        )

    def local_method_captures(self, class_name: str, method_def) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """A function-local class method's capture parameters and sources.

        Each capture parameter of the declared method receives the value of
        the matching enclosing local when the class statement publishes the
        method: an enclosing cell, or the class's ``__class__`` cell.
        """
        if method_def is None:
            return (), ()
        from pcc.frontends.python.codegen.hoist_boxing import local_method_capture_key

        entry = self.parent._hoisted_method_capture_params.get(
            local_method_capture_key(class_name, method_def)
        )
        if entry is None:
            return (), ()
        return entry

    def method_is_closure(self, class_name: str, method_def) -> bool:
        captures, _sources = self.local_method_captures(class_name, method_def)
        return bool(captures)

    def class_has_closure_methods(self, class_name: str) -> bool:
        """Whether any method of this function-local class is a closure."""
        if class_name not in self.parent._hoisted_class_capture_params:
            return False
        for key in self.parent._hoisted_method_capture_params:
            if key[0] == class_name:
                return True
        return False

    def constructor_makes_instance(self, class_name: str) -> bool:
        """Whether calling the class can only return an instance of it.

        ``__new__`` or the ``__call__`` of a metaclass can return any object.
        The bases a class statement computes can supply either one.
        """
        info = self.classes.get(class_name)
        return (info is not None and not info.dynamic_layout
                and not _classgen_has_dynamic_field_layout(self, info)
                and self.parent._resolve_method_mro(class_name, "__new__") is None
                and not self.class_binds_constructor_attribute(class_name))

    def class_binds_constructor_attribute(self, class_name: str) -> bool:
        """Whether ``__init__`` or ``__new__`` of the class is a class-body binding.

        ``__init__ = _init`` in the class body, or a decorated
        ``def __init__`` that method_decorators splits into an undecorated
        function and ``__init__ = dec(...)``, makes the attribute whatever
        the class statement stored; no native method of that name exists.
        The first class along the bases this module knows that defines the
        name decides, as the MRO would.
        """
        for method_name in ("__init__", "__new__"):
            queue = [class_name]
            visited: set[str] = set()
            while queue:
                name = queue.pop(0)
                if name in visited:
                    continue
                visited.add(name)
                info = self.classes.get(name)
                if info is None:
                    continue
                if method_name in info.methods:
                    break
                bound = False
                for attr_name, _value in info.class_attr_initializers:
                    if attr_name == method_name:
                        bound = True
                if bound:
                    return True
                for base_name in self._class_declared_base_names(info):
                    if base_name != "object":
                        queue.append(base_name)
        return False

    def method_name_is_closure(self, info, method_name: str) -> bool:
        """Whether ``info.method_name`` must be called through its function object."""
        if info is None or info.name not in self.parent._hoisted_class_capture_params:
            return False
        method_def = self._find_method_def(info.name, method_name)
        return method_def is not None and self.method_is_closure(info.name, method_def)

    def _enter_capture_source_scope(self, sources):
        """Read capture sources in the enclosing function's scope.

        CPython builds a method's closure from the enclosing function's cells
        (LOAD_CLOSURE): a class-body binding of the same name is a class
        attribute, never a capture source. Suspend the class namespace and
        restore each source's enclosing binding while the captures load;
        defaults still evaluate in the class namespace.
        """
        parent = self.parent
        context = getattr(parent, "_class_namespace_context", None)
        shadowed = []
        if context is not None and context[0] is parent.current_function:
            outer_env = context[3]
            for source in sources:
                if source in outer_env and parent.env.get(source) is not outer_env[source]:
                    shadowed.append((source, parent.env.get(source)))
                    parent.env[source] = outer_env[source]
        parent._class_namespace_context = None
        return context, shadowed

    def _leave_capture_source_scope(self, saved) -> None:
        context, shadowed = saved
        parent = self.parent
        parent._class_namespace_context = context
        for source, binding in shadowed:
            if binding is None:
                parent.env.pop(source, None)
            else:
                parent.env[source] = binding

    def _capture_source_exprs(self, method_def, sources) -> tuple:
        span = getattr(method_def, "span", None)
        return tuple(
            Name(span=span, ty=DynType(name="dyn"), ident=source) for source in sources
        )

    def _emit_property_accessor_func_obj(
        self,
        cd: ClassDef,
        info: ClassInfo,
        prop_name: str,
        accessor_kind: str,
        fn: ir.Function,
        return_ty,
        accessor_def=None,
    ) -> ir.Value:
        if accessor_def is None and accessor_kind == "getter":
            accessor_def = self._find_method_def(info.name, prop_name)
        if accessor_def is None and accessor_kind != "getter":
            accessor_def = self._find_property_accessor_def(
                cd, info, prop_name, accessor_kind
            )
        if accessor_def is None:
            return ir.Constant(_PTR, None)
        captures, sources = self.local_method_captures(cd.name, accessor_def)
        runtime_args = tuple(
            a for a in accessor_def.args if a.name != "" and a.name not in captures
        )
        adapter_name = cd.name + "_" + prop_name + "_property"
        if accessor_kind != "getter":
            adapter_name = adapter_name + "_" + accessor_kind
        adapter = self.parent._emit_native_func_adapter(
            adapter_name,
            fn,
            runtime_args,
            captures,
            return_ty,
        )
        accessor_name = accessor_def.source_name or prop_name
        return self.parent._emit_rooted_native_callable(
            adapter, runtime_args, self._capture_source_exprs(accessor_def, sources),
            self.parent._attr_name_ptr(accessor_name),
            self._class_source_qualname(cd) + "." + accessor_name, accessor_def, "property",
            enclosing_capture_names=sources,
        )

    def _class_header_kwargs(
        self,
        cd: ClassDef,
    ) -> tuple[tuple[str, Expr], ...]:
        out: list[tuple[str, Expr]] = []
        for key, value in cd.keywords:
            if key == "metaclass":
                continue
            out.append((key, value))
        return tuple(out)

    def _class_source_qualname(self, cd: ClassDef) -> str:
        """CPython's __qualname__: a hoisted function-local class keeps its
        ``outer.<locals>.Name`` path, recorded when it was hoisted."""
        return getattr(self.parent, "_hoisted_qualnames", {}).get(cd.name) or _source_name(cd)

    def _class_source_name(self, cd: ClassDef) -> str:
        """CPython's __name__, without a hoisted symbol's ``_nestN`` suffix."""
        return self._class_source_qualname(cd).rsplit(".", 1)[-1]

    def _class_name_expr(self, cd: ClassDef) -> StrLit:
        return StrLit(span=cd.span, ty=StrType(name="str"), value=self._class_source_name(cd))

    def _class_bases_tuple_expr(self, cd: ClassDef) -> TupleExpr:
        return TupleExpr(
            span=cd.span,
            ty=TupleType(
                name="tuple",
                elems=tuple(DynType(name="dyn") for _base in cd.bases),
            ),
            elems=tuple(cd.bases),
        )

    def _class_namespace_expr(self, cd: ClassDef, info: ClassInfo) -> DictExpr:
        pairs: list[tuple[Expr, Expr]] = []
        for attr_name, value_expr in info.class_attr_values.items():
            pairs.append(
                (
                    StrLit(span=cd.span, ty=StrType(name="str"), value=attr_name),
                    value_expr,
                )
            )
        return DictExpr(
            span=cd.span,
            ty=DictType(
                name="dict",
                key=StrType(name="str"),
                value=DynType(name="dyn"),
            ),
            pairs=tuple(pairs),
        )

    def _class_metaclass_expr(self, cd: ClassDef) -> Optional[Expr]:
        for key, value in cd.keywords:
            if key == "metaclass":
                return value
        return None

    def _class_metaclass_expr_needs_runtime_eval(self, cd: ClassDef) -> bool:
        expr = self._class_metaclass_expr(cd)
        if expr is None:
            return False
        if _is_ast_node(expr, Name):
            return False
        return True

    def _prepare_namespace_class_name(
        self,
        meta_info: ClassInfo,
        before_cd: ClassDef,
    ) -> Optional[str]:
        fd = self._find_method_def(meta_info.name, "__prepare__")
        if fd is None:
            return None
        for stmt in fd.body:
            if not _is_ast_node(stmt, Return):
                continue
            value = stmt.value
            ns_name = self._resolve_namespace_class_from_call_expr(value, before_cd)
            if ns_name is not None:
                return ns_name
        return None

    def _resolve_namespace_class_from_call_expr(
        self,
        value: Optional[Expr],
        before_cd: ClassDef,
    ) -> Optional[str]:
        if not (_is_ast_node(value, Call) and _is_ast_node(value.func, Name)):
            return None
        ns_name = value.func.ident
        ns_info = self.classes.get(ns_name)
        if ns_info is not None and "__setitem__" in ns_info.methods:
            return ns_name
        alias_name = self._resolve_module_class_alias_before(ns_name, before_cd)
        if alias_name is not None:
            ns_info = self.classes.get(alias_name)
            if ns_info is not None and "__setitem__" in ns_info.methods:
                return alias_name
        return self._resolve_function_returning_namespace_class_name_before(
            ns_name,
            before_cd,
        )

    def _merge_namespace_return_names(
        self,
        lhs: Optional[str],
        rhs: Optional[str],
    ) -> Optional[str]:
        if lhs is None:
            return rhs
        if rhs is None:
            return lhs
        if lhs == rhs:
            return lhs
        return ""

    def _resolve_function_returning_namespace_class_name_before(
        self,
        func_name: str,
        before_cd: ClassDef,
    ) -> Optional[str]:
        for stmt in self.parent.ast_module.body:
            if stmt is before_cd:
                break
            if not _is_ast_node(stmt, FuncDef) or stmt.name != func_name:
                continue
            selected: Optional[str] = None
            local_names: dict[str, str] = {}
            for body_stmt in stmt.body:
                if _is_ast_node(body_stmt, Assign) and len(body_stmt.targets) == 1:
                    target = body_stmt.targets[0]
                    if _is_ast_node(target, Name):
                        ns_name = self._resolve_namespace_class_from_call_expr(
                            body_stmt.value,
                            before_cd,
                        )
                        if ns_name is None:
                            local_names.pop(target.ident, None)
                        else:
                            local_names[target.ident] = ns_name
                    continue
                if not _is_ast_node(body_stmt, Return):
                    continue
                if _is_ast_node(body_stmt.value, Name):
                    ns_name = local_names.get(body_stmt.value.ident)
                else:
                    ns_name = self._resolve_namespace_class_from_call_expr(
                        body_stmt.value,
                        before_cd,
                    )
                if ns_name is None:
                    return None
                selected = self._merge_namespace_return_names(selected, ns_name)
                if selected == "":
                    return None
            return selected
        return None

    def _emit_object_tuple_from_objects(
        self,
        values: tuple[ir.Value, ...],
        name: str,
    ) -> ir.Value:
        tup = self.parent.builder.call(
            self.parent.runtime["py_tuple_new"],
            [ir.Constant(_I64, len(values))],
            name=self._fresh(name),
        )
        i = 0
        while i < len(values):
            self.parent.builder.call(
                self.parent.runtime["py_tuple_set_item"],
                [tup, ir.Constant(_I64, i), values[i]],
            )
            i += 1
        return tup

    def _emit_namespace_setitem(
        self,
        ns_obj: ir.Value,
        ns_info: Optional[ClassInfo],
        key: str,
        value_obj: ir.Value,
    ) -> None:
        key_obj = self.parent._emit_str_literal(key)
        if ns_info is not None and "__setitem__" in ns_info.methods:
            self.parent._call_user(
                ns_info.methods["__setitem__"],
                [ns_obj, key_obj, value_obj],
                self._fresh(f"namespace.setitem.{key}.ret"),
                None,
            )
            return
        status = self.parent.builder.call(
            self.parent.runtime["py_obj_setitem"],
            [ns_obj, key_obj, value_obj],
            name=self._fresh(f"namespace.setitem.{key}"),
        )
        builder = self.parent.builder
        failed = builder.icmp_signed(
            "<",
            status,
            ir.Constant(_I64, 0),
            name=self._fresh(f"namespace.setitem.{key}.failed"),
        )
        fallback_bb = self.parent.current_function.append_basic_block(
            name=self._fresh(f"namespace.setitem.{key}.fallback"),
        )
        ok_bb = self.parent.current_function.append_basic_block(
            name=self._fresh(f"namespace.setitem.{key}.ok"),
        )
        builder.cbranch(failed, fallback_bb, ok_bb)

        builder.position_at_end(fallback_bb)
        err_flag = builder.call(
            self.parent.runtime["py_err_occurred"],
            [],
            name=self._fresh(f"namespace.setitem.{key}.err"),
        )
        has_err = builder.icmp_signed(
            "!=",
            err_flag,
            ir.Constant(_I64, 0),
            name=self._fresh(f"namespace.setitem.{key}.has_err"),
        )
        propagate_bb = self.parent.current_function.append_basic_block(
            name=self._fresh(f"namespace.setitem.{key}.propagate"),
        )
        call_bb = self.parent.current_function.append_basic_block(
            name=self._fresh(f"namespace.setitem.{key}.call_dunder"),
        )
        builder.cbranch(has_err, propagate_bb, call_bb)

        builder.position_at_end(propagate_bb)
        err_target = self.parent._current_try_err_block()
        if err_target is None:
            err_target = self.parent._ensure_fn_err_exit()
        builder.branch(err_target)

        builder.position_at_end(call_bb)
        setitem_name = _classgen_attr_name_ptr(self.parent, "__setitem__")
        method = builder.call(
            self.parent.runtime["py_obj_getattr"],
            [ns_obj, setitem_name],
            name=self._fresh(f"namespace.setitem.{key}.method"),
        )
        self.parent._emit_attribute_error_if_null(method, "__setitem__", None)
        args = self._emit_object_tuple_from_objects(
            (key_obj, value_obj),
            self._fresh(f"namespace.setitem.{key}.args"),
        )
        none_obj = self.parent._emit_none_literal()
        builder.call(
            self.parent.runtime["py_obj_call"],
            [method, args, none_obj],
            name=self._fresh(f"namespace.setitem.{key}.call"),
        )
        self.parent._emit_post_call_err_check(None)
        if not self.parent._builder_block_is_terminated():
            builder.branch(ok_bb)
        builder.position_at_end(ok_bb)

    def _emit_namespace_delitem(
        self,
        ns_obj: ir.Value,
        ns_info: Optional[ClassInfo],
        key: str,
        span,
    ) -> None:
        key_obj = self.parent._emit_str_literal(key)
        if ns_info is not None and "__delitem__" in ns_info.methods:
            self.parent._call_user(
                ns_info.methods["__delitem__"],
                [ns_obj, key_obj],
                self._fresh(f"namespace.delitem.{key}.ret"),
                None,
            )
            return
        status = self.parent.builder.call(
            self.parent.runtime["py_obj_delitem"],
            [ns_obj, key_obj],
            name=self._fresh(f"namespace.delitem.{key}"),
        )
        builder = self.parent.builder
        failed = builder.icmp_signed(
            "<",
            status,
            ir.Constant(_I64, 0),
            name=self._fresh(f"namespace.delitem.{key}.failed"),
        )
        err_bb = self.parent.current_function.append_basic_block(
            name=self._fresh(f"namespace.delitem.{key}.err"),
        )
        ok_bb = self.parent.current_function.append_basic_block(
            name=self._fresh(f"namespace.delitem.{key}.ok"),
        )
        builder.cbranch(failed, err_bb, ok_bb)
        builder.position_at_end(err_bb)
        cur_exc = builder.call(
            self.parent.runtime["py_current_exception"],
            [],
            name=self._fresh(f"namespace.delitem.{key}.exc"),
        )
        self.parent._emit_exception_frame(cur_exc, span)
        err_target = self.parent._current_try_err_block()
        if err_target is None:
            err_target = self.parent._ensure_fn_err_exit()
        builder.branch(err_target)
        builder.position_at_end(ok_bb)

    def _emit_namespace_load_name_probe(
        self,
        ns_obj: ir.Value,
        ns_info: Optional[ClassInfo],
        name: str,
        span,
    ) -> None:
        builder = self.parent.builder
        if ns_info is not None and "__getitem__" in ns_info.methods:
            key_obj = self.parent._emit_str_literal(name)
            builder.call(
                ns_info.methods["__getitem__"],
                [ns_obj, key_obj],
                name=self._fresh(f"namespace.loadname.{name}.ret"),
            )
        elif ns_info is None:
            key_obj = self.parent._emit_str_literal(name)
            builder.call(
                self.parent.runtime["py_obj_getitem"],
                [ns_obj, key_obj],
                name=self._fresh(f"namespace.loadname.{name}.ret"),
            )
        else:
            return
        fn = self.parent.current_function
        err_flag = builder.call(
            self.parent.runtime["py_err_occurred"],
            [],
            name=self._fresh(f"namespace.loadname.{name}.err"),
        )
        has_err = builder.icmp_signed(
            "!=",
            err_flag,
            ir.Constant(_I64, 0),
            name=self._fresh(f"namespace.loadname.{name}.has_err"),
        )
        err_bb = fn.append_basic_block(
            name=self._fresh(f"namespace.loadname.{name}.errbb"),
        )
        ok_bb = fn.append_basic_block(
            name=self._fresh(f"namespace.loadname.{name}.ok"),
        )
        builder.cbranch(has_err, err_bb, ok_bb)

        builder.position_at_end(err_bb)
        cur_exc = builder.call(
            self.parent.runtime["py_current_exception"],
            [],
            name=self._fresh(f"namespace.loadname.{name}.exc"),
        )
        key_cls = builder.call(
            self.parent.runtime["py_exc_builtin_class"],
            [ir.Constant(_I64, 4)],
            name=self._fresh(f"namespace.loadname.{name}.key_cls"),
        )
        matches = builder.call(
            self.parent.runtime["py_exc_matches"],
            [cur_exc, key_cls],
            name=self._fresh(f"namespace.loadname.{name}.is_key"),
        )
        is_key = builder.icmp_signed(
            "!=",
            matches,
            ir.Constant(_I64, 0),
            name=self._fresh(f"namespace.loadname.{name}.is_key_i1"),
        )
        clear_bb = fn.append_basic_block(
            name=self._fresh(f"namespace.loadname.{name}.clear"),
        )
        propagate_bb = fn.append_basic_block(
            name=self._fresh(f"namespace.loadname.{name}.propagate"),
        )
        builder.cbranch(is_key, clear_bb, propagate_bb)

        builder.position_at_end(clear_bb)
        builder.call(self.parent.runtime["py_clear_exception"], [])
        builder.branch(ok_bb)

        builder.position_at_end(propagate_bb)
        self.parent._emit_exception_frame(cur_exc, span)
        err_target = self.parent._current_try_err_block()
        if err_target is None:
            err_target = self.parent._ensure_fn_err_exit()
        builder.branch(err_target)

        builder.position_at_end(ok_bb)

    def _emit_namespace_expr_object(self, expr: Expr) -> ir.Value:
        raw = self.parent._emit_expr_with_native_callable_values(expr)
        return marshal.marshal_to_object(
            self.parent.builder,
            self.parent.module,
            self.parent.runtime,
            raw,
            expr.ty,
        )

    def _emit_namespace_method_object(
        self,
        cd: ClassDef,
        fd: FuncDef,
        info: ClassInfo,
    ) -> Optional[ir.Value]:
        method_fn = info.methods.get(fd.name)
        if method_fn is None:
            return None
        runtime_args = tuple(a for a in fd.args if a.name != "")
        body_adapter = self.parent._emit_native_func_adapter(
            cd.name + "_" + fd.name + "_namespace",
            method_fn,
            runtime_args,
            (),
            fd.return_ty,
        )
        adapter = (
            self.parent._emit_async_native_func_value_adapter(
                cd.name + "_" + fd.name + "_namespace",
                body_adapter,
            )
            if fd.is_async
            else body_adapter
        )
        return self.parent._emit_rooted_native_callable(
            adapter, runtime_args, (), self.parent._attr_name_ptr(_source_name(fd)),
            self._class_source_qualname(cd) + "." + _source_name(fd), fd, "namespace.method",
        )

    def _emit_prepared_namespace_body_writes(
        self,
        cd: ClassDef,
        info: ClassInfo,
        ns_obj: ir.Value,
        ns_info: Optional[ClassInfo],
        method_objects: dict[str, ir.Value],
        namespace_root,
    ) -> dict[str, ir.Value]:
        precomputed: dict[str, ir.Value] = {}
        self._emit_namespace_load_name_probe(
            ns_obj,
            ns_info,
            "__name__",
            cd.span,
        )
        module_name = "__main__"
        if self.parent._skip_program_main and self.parent.ast_module.name:
            module_name = self.parent.ast_module.name
        self._emit_namespace_setitem(
            ns_obj,
            ns_info,
            "__module__",
            self.parent._emit_str_literal(module_name),
        )
        self._emit_namespace_setitem(
            ns_obj,
            ns_info,
            "__qualname__",
            self.parent._emit_str_literal(self._class_source_qualname(cd)),
        )
        first_lineno = info.firstlineno
        first_lineno_expr = IntLit(
            span=cd.span,
            ty=IntType(name="int"),
            value=int(first_lineno),
        )
        self._emit_namespace_setitem(
            ns_obj,
            ns_info,
            "__firstlineno__",
            self._emit_namespace_expr_object(first_lineno_expr),
        )
        missing_env = object()
        saved_env = {}
        for name in tuple(info.class_attrs) + tuple(info.methods):
            saved_env[name] = self.parent.env.get(name, missing_env)
        for statement in cd.body:
            capture = _classgen_factory_capture_statement(statement)
            if capture is not None:
                name = capture.args[0].value
                saved_env[name] = self.parent.env.get(name, missing_env)
        factory_captures = []
        previous_error_target = self.parent._current_try_err_block()
        previous_namespace = getattr(self.parent, "_class_namespace_context", None)
        self.parent._class_namespace_context = (
            self.parent.current_function, namespace_root, {}, dict(self.parent.env), True,
        )
        try:
            factory_captures = self._emit_prepared_namespace_statements(cd, info, ns_obj, ns_info, precomputed, method_objects)
            if info.dataclass_init_args is not None and not info.dataclass_generated_init:
                # Prepared constructors already transport method owners
                # across __new__. Keep one explicit NEW tuple owner
                # beside them until the class can own its declarations. Never
                # expose this implementation value to the user namespace.
                defaults = self._emit_dataclass_defaults_root(cd, info)
                method_objects[_DATACLASS_PREPARED_DEFAULTS_OWNER] = self.parent._take_slot_call_root(defaults)
        finally:
            self.parent._class_namespace_context = previous_namespace
            for capture_root, owns_capture in reversed(factory_captures):
                value = self.parent.builder.call(self.parent.runtime["pcc_gc_load_ptr"], [ir.Constant(_PTR, None), capture_root], name=self._fresh("namespace.factory.current"))
                self.parent._leave_container_temp_root(capture_root)
                if owns_capture:
                    self.parent._gc_release(value)
            self.parent._try_err_block = previous_error_target
            for method_name, method_obj in method_objects.items():
                if method_name == _DATACLASS_PREPARED_DEFAULTS_OWNER:
                    continue
                target = self.parent._current_try_err_block()
                if target is None:
                    target = self.parent._ensure_fn_err_exit()
                self.parent._try_err_block = self.parent._make_cpy_operand_cleanup_block(
                    (), (), target, "namespace.method.after_factory.unwind",
                    pinned_pcc=((method_obj, False),),
                )
            self.parent._try_err_block = self._prepared_dataclass_defaults_cleanup(
                method_objects, self.parent._current_try_err_block(),
            )
            for name, old_env in saved_env.items():
                if old_env is missing_env:
                    self.parent.env.pop(name, None)
                else:
                    self.parent.env[name] = old_env
        if "__static_attributes__" not in precomputed:
            self._emit_namespace_setitem(
                ns_obj, ns_info, "__static_attributes__", self.parent._emit_empty_tuple("namespace.static.attrs"),
            )
        return precomputed

    def _emit_prepared_namespace_statements(self, cd, info, ns_obj, ns_info, precomputed, method_objects):
        factory_captures = []
        for statement_index, stmt in enumerate(cd.body):
            if (statement_index == 0 and _is_ast_node(stmt, ExprStmt)
                    and _is_ast_node(stmt.expr, StrLit)):
                value_obj = self._emit_namespace_expr_object(stmt.expr)
                self._emit_namespace_setitem(ns_obj, ns_info, "__doc__", value_obj)
                precomputed["__doc__"] = value_obj
                if "__doc__" in info.class_attrs:
                    global_var = info.class_attrs["__doc__"][0]
                    self.parent.builder.store(value_obj, global_var)
                    self.parent.env["__doc__"] = (global_var, _PTR, stmt.expr.ty)
                    self.parent._class_namespace_context[2]["__doc__"] = (global_var, "__doc__")
                continue
            capture = _classgen_factory_capture_statement(stmt)
            if capture is not None:
                factory_captures.append(self._emit_dataclass_factory_capture(capture))
                continue
            if _is_ast_node(stmt, Assign) and len(stmt.targets) == 1:
                if not stmt.has_value:
                    self.parent._emit_assign(stmt)
                    continue
                target = stmt.targets[0]
                if _is_ast_node(target, Name):
                    # LOAD_NAME consumes the actual mapping result. A probe
                    # followed by a cached value loses __getitem__/__missing__
                    # substitutions and can retain a value deleted by a hook.
                    value_obj = self._emit_namespace_expr_object(stmt.value)
                    self._emit_namespace_setitem(
                        ns_obj,
                        ns_info,
                        target.ident,
                        value_obj,
                    )
                    precomputed[target.ident] = value_obj
                    attr_name = self.mangle_private_attr_name(info, target.ident)
                    if attr_name in info.class_attrs:
                        global_var = info.class_attrs[attr_name][0]
                        self.parent.builder.store(value_obj, global_var)
                        self.parent.env[target.ident] = (global_var, _PTR, stmt.value.ty)
                        self.parent._class_namespace_context[2][target.ident] = (global_var, target.ident)
                    continue
            if _is_ast_node(stmt, Delete):
                for target in stmt.targets:
                    if _is_ast_node(target, Name):
                        self._emit_namespace_delitem(
                            ns_obj,
                            ns_info,
                            target.ident,
                            stmt.span,
                        )
                        precomputed.pop(target.ident, None)
                continue
            if _is_ast_node(stmt, FuncDef):
                method_obj = self._emit_namespace_method_object(cd, stmt, info)
                if method_obj is not None:
                    method_error_target = self.parent._current_try_err_block()
                    if method_error_target is None:
                        method_error_target = self.parent._ensure_fn_err_exit()
                    self.parent._try_err_block = self.parent._make_cpy_operand_cleanup_block(
                        (), (), method_error_target, "namespace.method.pin.unwind",
                        pinned_pcc=((method_obj, False),),
                    )
                    method_objects[stmt.name] = method_obj
                    slot = self.parent._alloca_in_entry(_PTR, name=self._fresh("namespace.method.local"), init_null=True)
                    self.parent.builder.store(method_obj, slot)
                    self.parent.env[stmt.name] = (slot, _PTR, DynType(name="dyn"))
                    self.parent._class_namespace_context[2][stmt.name] = (slot, stmt.name)
                    self._emit_namespace_setitem(
                        ns_obj,
                        ns_info,
                        stmt.name,
                        method_obj,
                    )
        return factory_captures

    def _maybe_emit_metaclass_prepared_namespace_constructor(
        self,
        cd: ClassDef,
        info: ClassInfo,
        method_objects: dict[str, ir.Value],
    ) -> Optional[tuple[ir.Value, dict[str, ir.Value]]]:
        if self._class_header_kwargs(cd):
            return None
        metaclass_name = info.metaclass_name
        if metaclass_name is None:
            return None
        meta_info = self.classes.get(metaclass_name)
        if meta_info is None:
            return None
        if "__prepare__" not in meta_info.methods or "__new__" not in meta_info.methods:
            return None
        ns_class_name = self._prepare_namespace_class_name(meta_info, cd)
        if ns_class_name is None:
            return None
        ns_info = self.classes.get(ns_class_name)
        if ns_info is None:
            return None
        return self._emit_prepared_namespace_constructor(cd, info, meta_info, ns_info, method_objects)

    def _maybe_emit_metaclass_generic_prepared_namespace_constructor(
        self,
        cd: ClassDef,
        info: ClassInfo,
        method_objects: dict[str, ir.Value],
    ) -> Optional[tuple[ir.Value, dict[str, ir.Value]]]:
        if self._class_header_kwargs(cd):
            return None
        if self._class_metaclass_expr_needs_runtime_eval(cd):
            return None
        metaclass_name = info.metaclass_name
        if metaclass_name is None:
            return None
        meta_info = self.classes.get(metaclass_name)
        if meta_info is None:
            return None
        if "__prepare__" not in meta_info.methods or "__new__" not in meta_info.methods:
            return None
        return self._emit_prepared_namespace_constructor(cd, info, meta_info, None, method_objects)

    def _emit_prepared_namespace_constructor(self, cd, info, meta_info, ns_info, method_objects):
        parent = self.parent
        previous = parent._current_try_err_block()
        target = previous if previous is not None else parent._ensure_fn_err_exit()
        saved_cpy = parent._cpy_operand_cleanup_block
        # Register outputs before the hook runs; __prepare__ publishes its
        # NEW owner at the return instruction, before argument cleanup.
        result_root = parent._new_slot_call_root("namespace.class.result")
        namespace_root = parent._new_slot_call_root("class.definition.namespace.prepared")
        cleanup = parent._slot_call_cleanup_block((result_root, namespace_root), target)
        parent._try_err_block = cleanup
        parent._cpy_operand_cleanup_block = cleanup
        meta_cls_ptr = self._load_class_object(meta_info, f".meta.{meta_info.name}")
        name_expr = self._class_name_expr(cd)
        bases_expr = self._class_bases_tuple_expr(cd)
        try:
            parent._emit_direct_method_call(
                meta_info.methods["__prepare__"], meta_cls_ptr, meta_info,
                "__prepare__", (name_expr, bases_expr), kwargs=(),
                result_slot=namespace_root,
            )
            parent._guard_cpy_value_not_null(parent.builder.load(namespace_root))
            # Existing mapping hook ABIs accept raw operands. One counted
            # lease keeps the namespace address stable for the entire body;
            # default readers independently acquire values from this owner.
            # One collector: an address lease is token 0 and its release answers 0.
            token = ir.Constant(_I64, 0)
            parent._slot_call_check_status(token, "prepared namespace lease", cd.span)
            leased_cleanup = parent._slot_call_cleanup_block(
                (result_root, namespace_root), target, ((namespace_root, token),),
            )
            parent._try_err_block = leased_cleanup
            parent._cpy_operand_cleanup_block = leased_cleanup
            ns_obj = parent.builder.load(namespace_root, name=self._fresh("namespace.body.current"))
            precomputed = self._emit_prepared_namespace_body_writes(
                cd, info, ns_obj, ns_info, method_objects, namespace_root,
            )
            parent._cpy_operand_cleanup_block = parent._current_try_err_block()
            name_obj = parent._emit_str_literal(cd.name)
            bases_obj = parent._emit_as_object(bases_expr)
            parent._call_user(
                meta_info.methods["__new__"], [meta_cls_ptr, name_obj, bases_obj, ns_obj],
                self._fresh(f"{meta_info.name}.__new__.ret"), cd.span,
                result_slot=result_root,
            )
            # The class result stays owned while retiring the mapping lease
            # and namespace root can dispose user objects.
            # One collector: an address lease is token 0 and its release answers 0.
            released = ir.Constant(_I64, 0)
            parent._try_err_block = cleanup
            parent._try_err_block = self._prepared_dataclass_defaults_cleanup(method_objects, cleanup)
            parent._cpy_operand_cleanup_block = parent._try_err_block
            parent._slot_call_check_status(released, "prepared namespace release", cd.span)
            parent._release_slot_call_roots((namespace_root,))
            result = parent._take_slot_call_root(result_root)
        finally:
            parent._try_err_block = previous
            parent._cpy_operand_cleanup_block = saved_cpy
        # Published methods remain pinned until the outer class-body
        # transaction copies them. Its error edge no longer owns these roots.
        for method_name, method_obj in method_objects.items():
            if method_name == _DATACLASS_PREPARED_DEFAULTS_OWNER:
                continue
            method_target = parent._current_try_err_block()
            if method_target is None:
                method_target = parent._ensure_fn_err_exit()
            parent._try_err_block = parent._make_cpy_operand_cleanup_block(
                (), (), method_target, "namespace.method.after_namespace.unwind",
                pinned_pcc=((method_obj, False),),
            )
        parent._try_err_block = self._prepared_dataclass_defaults_cleanup(
            method_objects, parent._current_try_err_block(),
        )
        return result, precomputed

    def _maybe_emit_metaclass_dynamic_constructor(
        self,
        cd: ClassDef,
        info: ClassInfo,
    ) -> Optional[ir.Value]:
        if self._class_header_kwargs(cd):
            return None
        if not self._class_metaclass_expr_needs_runtime_eval(cd):
            return None
        metaclass_name = info.metaclass_name
        if metaclass_name is None:
            return None
        meta_info = self.classes.get(metaclass_name)
        if meta_info is None:
            return None
        if "__new__" not in meta_info.methods:
            return None
        metaclass_expr = self._class_metaclass_expr(cd)
        if metaclass_expr is None:
            return None
        meta_cls_ptr = self.parent._emit_as_object(metaclass_expr)
        name_expr = self._class_name_expr(cd)
        bases_expr = self._class_bases_tuple_expr(cd)
        if "__prepare__" in meta_info.methods:
            self.parent._emit_direct_method_call(
                meta_info.methods["__prepare__"],
                meta_cls_ptr,
                meta_info,
                "__prepare__",
                (name_expr, bases_expr),
                kwargs=(),
            )
        ns_expr = self._class_namespace_expr(cd, info)
        result = self.parent._emit_direct_method_call(
            meta_info.methods["__new__"],
            meta_cls_ptr,
            meta_info,
            "__new__",
            (name_expr, bases_expr, ns_expr),
            kwargs=(),
        )
        result_ty = _classgen_value_type_or_none(result)
        if result_ty is not None and _classgen_ir_type_is_pointer(result_ty):
            return result
        return None

    def _maybe_emit_metaclass_static_constructor(
        self,
        cd: ClassDef,
        info: ClassInfo,
    ) -> Optional[ir.Value]:
        if self._class_header_kwargs(cd):
            return None
        if self._class_metaclass_expr(cd) is None:
            return None
        if self._class_metaclass_expr_needs_runtime_eval(cd):
            return None
        metaclass_name = info.metaclass_name
        if metaclass_name is None:
            return None
        meta_info = self.classes.get(metaclass_name)
        if meta_info is None:
            return None
        if "__new__" not in meta_info.methods:
            return None
        meta_cls_ptr = self._load_class_object(
            meta_info,
            f".meta.{metaclass_name}",
        )
        name_expr = self._class_name_expr(cd)
        bases_expr = self._class_bases_tuple_expr(cd)
        if "__prepare__" in meta_info.methods:
            self.parent._emit_direct_method_call(
                meta_info.methods["__prepare__"],
                meta_cls_ptr,
                meta_info,
                "__prepare__",
                (name_expr, bases_expr),
                kwargs=(),
            )
        ns_expr = self._class_namespace_expr(cd, info)
        result = self.parent._emit_direct_method_call(
            meta_info.methods["__new__"],
            meta_cls_ptr,
            meta_info,
            "__new__",
            (name_expr, bases_expr, ns_expr),
            kwargs=(),
        )
        result_ty = _classgen_value_type_or_none(result)
        if result_ty is not None and _classgen_ir_type_is_pointer(result_ty):
            return result
        return None

    def _maybe_emit_metaclass_inherited_constructor(
        self,
        cd: ClassDef,
        info: ClassInfo,
    ) -> Optional[ir.Value]:
        if self._class_header_kwargs(cd):
            return None
        if self._class_metaclass_expr(cd) is not None:
            return None
        metaclass_name = info.metaclass_name
        if metaclass_name is None:
            return None
        meta_info = self.classes.get(metaclass_name)
        if meta_info is None:
            return None
        if "__new__" not in meta_info.methods:
            return None
        meta_cls_ptr = self._load_class_object(
            meta_info,
            f".meta.{metaclass_name}",
        )
        name_expr = self._class_name_expr(cd)
        bases_expr = self._class_bases_tuple_expr(cd)
        if "__prepare__" in meta_info.methods:
            self.parent._emit_direct_method_call(
                meta_info.methods["__prepare__"],
                meta_cls_ptr,
                meta_info,
                "__prepare__",
                (name_expr, bases_expr),
                kwargs=(),
            )
        ns_expr = self._class_namespace_expr(cd, info)
        result = self.parent._emit_direct_method_call(
            meta_info.methods["__new__"],
            meta_cls_ptr,
            meta_info,
            "__new__",
            (name_expr, bases_expr, ns_expr),
            kwargs=(),
        )
        result_ty = _classgen_value_type_or_none(result)
        if result_ty is not None and _classgen_ir_type_is_pointer(result_ty):
            return result
        return None

    def _maybe_emit_metaclass_keyword_constructor(
        self,
        cd: ClassDef,
        info: ClassInfo,
    ) -> Optional[ir.Value]:
        header_kwargs = self._class_header_kwargs(cd)
        if not header_kwargs:
            return None
        metaclass_name = info.metaclass_name
        if metaclass_name is None:
            return None
        meta_info = self.classes.get(metaclass_name)
        if meta_info is None:
            return None
        builder = self.parent.builder
        meta_cls_ptr = self._load_class_object(
            meta_info,
            f".meta.{metaclass_name}",
        )
        name_expr = self._class_name_expr(cd)
        bases_expr = self._class_bases_tuple_expr(cd)
        if "__prepare__" in meta_info.methods:
            self.parent._emit_direct_method_call(
                meta_info.methods["__prepare__"],
                meta_cls_ptr,
                meta_info,
                "__prepare__",
                (name_expr, bases_expr),
                kwargs=header_kwargs,
            )
        if "__new__" not in meta_info.methods:
            return None
        ns_expr = self._class_namespace_expr(cd, info)
        result = self.parent._emit_direct_method_call(
            meta_info.methods["__new__"],
            meta_cls_ptr,
            meta_info,
            "__new__",
            (name_expr, bases_expr, ns_expr),
            kwargs=header_kwargs,
        )
        result_ty = _classgen_value_type_or_none(result)
        if result_ty is not None and _classgen_ir_type_is_pointer(result_ty):
            return result
        return None

    def _maybe_emit_set_name(
        self,
        owner_info: ClassInfo,
        attr_name: str,
        attr_obj: ir.Value,
        cls_ptr: ir.Value,
    ) -> None:
        value_expr = owner_info.class_attr_values.get(attr_name)
        if not (_is_ast_node(value_expr, Call) and _is_ast_node(value_expr.func, Name)):
            return
        desc_info = self.classes.get(value_expr.func.ident)
        if desc_info is None:
            return
        set_name = desc_info.methods.get("__set_name__")
        if set_name is None:
            return
        context = getattr(self.parent, "_class_definition_abort_context", None)
        if context is not None and context[0] is owner_info and context[1] is not None:
            # __set_name__ can retain its class argument. Once exposed, the
            # definition error edge must not dismantle that live class.
            self.parent.builder.store(ir.Constant(ir.IntType(1), 0), context[1])
        name_obj = self.parent._emit_str_literal(attr_name)
        self.parent._call_user(
            set_name,
            [attr_obj, cls_ptr, name_obj],
            "",
            None,
        )

    # -- small-object globals ------------------------------------------

    def _cname_ptr(self, s: str) -> ir.Value:
        """Return an i8* pointing at a NUL-terminated UTF-8 C string.

        Interned in ``_cname_pool``.
        """
        existing = self._cname_pool.get(s)
        if existing is None:
            data = self.parent._utf8_byte_values(s) + [0]
            arr_ty = ir.ArrayType(_I8, len(data))
            base = self._fresh(f".class_name.{s}")
            # Make sure we don't collide.
            if base in self.parent.module.globals:
                base = self._fresh(".class_name")
            gv = ir.GlobalVariable(self.parent.module, arr_ty, name=base)
            gv.linkage = "internal"
            gv.global_constant = True
            gv.initializer = ir.Constant(arr_ty, data)
            self._cname_pool[s] = gv
            existing = gv
        zero = ir.Constant(_I32, 0)
        return self.parent.builder.gep(existing, [zero, zero], inbounds=True)

    def _field_names_global(self, names: tuple[str, ...]) -> ir.Value:
        """Return an i8** pointing at field-name C string pointers.

        ``py_class_new`` copies this pointer array immediately, so a
        module-init local array is enough. Building it with regular
        builder operations also avoids the non-scaffolded
        ``GlobalVariable.gep`` constant helper in the self-host path.
        """
        if not names:
            return ir.Constant(_PTR, None)
        arr_ty = ir.ArrayType(_PTR, len(names))
        slot = self.parent.builder.alloca(
            arr_ty,
            name=self._fresh(".field_names.local"),
        )
        zero = ir.Constant(_I32, 0)
        for i, s in enumerate(names):
            ptr = self.parent.builder.gep(
                slot,
                [zero, ir.Constant(_I32, i)],
                inbounds=True,
                name=self._fresh(".fname.slot"),
            )
            self.parent.builder.store(self._cname_ptr(s), ptr)
        return self.parent.builder.gep(
            slot,
            [zero, zero],
            inbounds=True,
            name=self._fresh(".fnames"),
        )

    def _global_cstring(self, s: str) -> ir.GlobalVariable:
        """Intern a ``const char[N]`` global (not just a pointer).

        Distinct from :meth:`_cname_ptr` in that it returns the *GV*
        rather than an i8* — suitable for building constant initializer
        arrays of pointers.
        """
        # Reuse the _cname_pool storage (they hold the same shape).
        existing = self._cname_pool.get(s)
        if existing is None:
            data = self.parent._utf8_byte_values(s) + [0]
            arr_ty = ir.ArrayType(_I8, len(data))
            base = self._fresh(f".cstr.{s}")
            if base in self.parent.module.globals:
                base = self._fresh(".cstr")
            gv = ir.GlobalVariable(self.parent.module, arr_ty, name=base)
            gv.linkage = "internal"
            gv.global_constant = True
            gv.initializer = ir.Constant(arr_ty, data)
            self._cname_pool[s] = gv
            existing = gv
        return existing

    def _load_bases_array(
        self, class_name: str, base_values: list[ir.Value]
    ) -> ir.Value:
        """Emit code that builds a transient ``i8**`` pointing at the
        base-class pointer values.
        """
        builder = self.parent.builder
        # Allocate a stack array of PyObject* pointers. We allocate on
        # stack because the array is only needed for the duration of
        # the py_class_new call.
        arr_ty = ir.ArrayType(_PTR, len(base_values))
        slot = builder.alloca(arr_ty, name=self._fresh(f".bases.{class_name}"))
        for i, base_val in enumerate(base_values):
            zero = ir.Constant(_I32, 0)
            idx = ir.Constant(_I32, i)
            elem_ptr = builder.gep(
                slot, [zero, idx], inbounds=True, name=self._fresh(f".baseslot.{i}")
            )
            stored = base_val
            if stored.type != _PTR:
                stored = builder.bitcast(
                    stored, _PTR, name=self._fresh(f".base.i8p.{i}")
                )
            builder.store(stored, elem_ptr)
        zero = ir.Constant(_I32, 0)
        return builder.gep(
            slot,
            [zero, zero],
            inbounds=True,
            name=self._fresh(f".baseptr.{class_name}"),
        )

    # ------------------------------------------------------ call/attr helpers

    def private_field_key(self, name: str) -> str:
        """Spell attribute ``name`` the way the code being lowered sees it.

        Python mangles a private ``__name`` with the class whose body contains
        the access, whatever the receiver's class; outside a class body it is
        not mangled.  Field layouts, field types and runtime attribute names
        all use that lexical spelling.
        """
        lexical = getattr(self.parent, "current_class", None)
        if lexical is None:
            return name
        return _mangle_private_name(lexical.name, name)

    def lookup_field_index(self, info: ClassInfo, name: str) -> Optional[int]:
        """Return the fixed slot index for ``name`` on the class, or None.

        Private names are mangled lexically (see ``private_field_key``): in a
        method of ``Base`` the access ``other.__x`` reads ``_Base__x`` even when
        ``other`` is a ``Child``, whose layout also holds ``_Child__x``.
        Mangling with the receiver's class read and wrote the subclass field.

        A declared field that some subclass stores at another slot has no
        fixed index (see ``field_slot_is_stable``); ``declared_field_index``
        still answers whether the name is an instance field.
        """
        idx = self.declared_field_index(info, name)
        if idx is None:
            return None
        if not self.field_slot_is_stable(info, self.private_field_key(name), idx):
            return None
        return idx

    def field_slot_is_stable(self, info: ClassInfo, name: str, idx: int) -> bool:
        """True when every closed-world subclass keeps ``name`` in slot ``idx``
        and lets it answer.

        Python Language Reference 3.3.2.4 (``__slots__``) shows why one index
        cannot serve several bases with storage: a subclass lays out its
        first base's fields, then the next base's. Each layout is still a
        class's own, and the runtime resolves a field by name against the
        instance's actual class, so a moved field is accessed by name.
        """
        owner = info.owning_module or self.parent.ast_module.name or ""
        class_key = owner + "." + (info.export_class_name or info.name)
        cache_key = (class_key, name)
        cached = self._field_slot_stability.get(cache_key)
        if cached is not None:
            return cached
        stable = True
        native_exports = self.parent._native_module_exports
        if native_exports is not None:
            if self._external_moved_fields is None:
                self._external_moved_fields = build_export_moved_fields(native_exports)
            if name in self._external_moved_fields.get(class_key, ()):
                stable = False
        if stable:
            facts = self.own_class_facts(info)
            if facts is not None:
                recorded = tuple(facts.get("field_names", ()))
                if (name in facts.get(DESCENDANT_MOVED_FIELDS, ())
                        or idx >= len(recorded) or recorded[idx] != name):
                    stable = False
        if stable:
            for other in self.classes.values():
                if other is info or not self._derives_from(other, info.name):
                    continue
                layout = _classgen_effective_field_names(other)
                if idx >= len(layout) or not _classgen_str_eq(layout[idx], name):
                    stable = False
                    break
                if self._class_hides_field(other, name):
                    stable = False
                    break
        self._field_slot_stability[cache_key] = stable
        return stable

    def _class_hides_field(self, info: ClassInfo, name: str) -> bool:
        """Whether ``info`` itself binds ``name`` to a data descriptor, which
        answers before the field a base class stores (Data model 3.3.2.3)."""
        if name in info.properties:
            return True
        for attr_name, value_expr in info.class_attr_initializers:
            if (_classgen_str_eq(attr_name, name)
                    and self.parent._class_value_expr_may_be_data_descriptor(value_expr)):
                return True
        return False

    def own_class_facts(self, info: ClassInfo) -> Optional[dict]:
        """The complete-graph descendant facts of one of this module's classes.

        The export view a module compiles against omits the module itself, so
        subclasses defined in modules it does not import reach it only here.
        """
        module_name = self.parent.ast_module.name
        if info.owning_module is not None and info.owning_module != module_name:
            return None
        return self.parent._own_class_descendant_facts.get(
            info.export_class_name or info.name
        )

    def declared_field_index(self, info: ClassInfo, name: str) -> Optional[int]:
        """The slot of ``name`` in the class's own layout, or None."""
        if name in _EXCEPTION_STATE_MEMBERS and self._class_subclasses_exception(info):
            return None
        if _classgen_has_dynamic_field_layout(self, info):
            return None
        name = self.private_field_key(name)
        # The layout check above already covers every reachable local
        # base. Search a shared base once, keeping the existing depth-first
        # order and trying each export immediately after its local subtree.
        current = info
        pending = None
        visited = None
        while True:
            field_names = _classgen_effective_field_names(current)
            i = 0
            while i < len(field_names):
                if _classgen_str_eq(field_names[i], name):
                    return i
                i += 1
            if current.bases_ast:
                if pending is None:
                    pending = []
                    visited = {id(info)}
                owner = current.owning_module
                exports = None
                if owner is not None and self.parent._native_module_exports:
                    exports = self.parent._native_module_exports.get(owner)
                pos = len(current.bases_ast)
                while pos:
                    pos -= 1
                    base = current.bases_ast[pos]
                    if _is_ast_node(base, Name):
                        if exports:
                            pending.append((None, exports.get(base.ident)))
                        parent = self.classes.get(base.ident)
                        if parent is not None:
                            pending.append((parent, None))
            while pending:
                current, export = pending.pop()
                if current is None:
                    if isinstance(export, dict) and export.get("kind") == "class":
                        fields = export.get("field_names", ())
                        if name in fields:
                            return fields.index(name)
                else:
                    key = id(current)
                    if key not in visited:
                        visited.add(key)
                        break
            else:
                return None

    def _derives_from(self, info: ClassInfo, base_name: str) -> bool:
        """Visit each reachable class once even for shared base subgraphs."""
        if not info.bases_ast:
            return False
        pending = [info]
        seen = {id(info)}
        while pending:
            current = pending.pop()
            for base in current.bases_ast:
                if not _is_ast_node(base, Name):
                    continue
                if base.ident == base_name:
                    return True
                parent = self.classes.get(base.ident)
                if parent is not None and parent.bases_ast:
                    key = id(parent)
                    if key not in seen:
                        seen.add(key)
                        pending.append(parent)
        return False

    def class_attr_overridden_by_subclass(
        self, info: ClassInfo, attr_name: str
    ) -> bool:
        """True if any subclass of ``info`` declares its own ``attr_name``.

        When a subclass overrides the class attribute, a *static* load from
        ``info``'s per-class global is unsound for an instance receiver: the
        instance may actually be that subclass, whose override must win
        (CPython resolves ``self.<attr>`` / ``inst.<attr>`` for a class
        attribute via ``type(inst).__mro__``). The caller must then fall
        through to the runtime ``py_obj_getattr`` MRO lookup rather than the
        static fast path. The common no-override case keeps the fast path,
        so emitted IR is unchanged there.
        """
        if self._reassignment_fields and info.name in self._reassignment_fields:
            return True
        attr_name = self.mangle_private_attr_name(info, attr_name)
        for other in self.classes.values():
            if other is info:
                continue
            if attr_name not in other.class_attrs:
                continue
            if self._derives_from(other, info.name):
                return True
        return False

    def has_subclass(self, class_name: str) -> bool:
        """True if any class in the closed world derives from ``class_name``.

        ``self.__class__`` is the receiver's *runtime* class, and a method
        body is shared with every subclass that inherits it, so folding
        ``self.__class__(...)`` to the lexically-resolved class builds the
        wrong type whenever a subclass can reach the body.
        """
        info = self.classes.get(class_name)
        if info is None:
            return False
        for other in self.classes.values():
            if other is info:
                continue
            if self._derives_from(other, class_name):
                return True
        return False

    def subclass_possible(self, class_name: str) -> bool:
        """False only if the closed world proves ``class_name`` has no subclass.

        Then a classmethod's ``cls`` can only be the lexical class itself.
        """
        info = self.classes.get(class_name)
        native_exports = self.parent._native_module_exports
        if info is None or native_exports is None:
            return True
        if self._external_subclassed is None:
            self._external_subclassed = build_export_subclassed_classes(native_exports)
        known, subclassed = self._external_subclassed
        owner = info.owning_module or self.parent.ast_module.name
        key = owner + "." + (info.export_class_name or info.name)
        if key not in known or key in subclassed:
            return True
        facts = self.own_class_facts(info)
        if facts is not None and facts.get(HAS_DESCENDANT, False):
            return True
        return self.has_subclass(class_name)

    def method_overridden_by_subclass(
        self, info: ClassInfo, method_name: str
    ) -> bool:
        """True if a possible runtime subclass overrides ``method_name``.

        A type hint identifies a compatible base class, not the receiver's
        exact runtime class.  Direct instance-method dispatch is therefore
        sound only when the closed-world class graph has no subclass override
        below the hinted receiver class, and when nothing in the module
        rebinds, deletes or shadows the name (method_name_assigned_in_module).
        """
        if self._reassignment_fields and info.name in self._reassignment_fields:
            return True
        if self.method_name_assigned_in_module(method_name):
            return True
        native_exports = self.parent._native_module_exports
        if native_exports is not None:
            if self._external_method_overrides is None:
                self._external_method_overrides = build_export_method_overrides(
                    native_exports
                )
            owner = info.owning_module or self.parent.ast_module.name
            name = info.export_class_name or info.name
            if method_name in self._external_method_overrides.get(
                owner + "." + name, ()
            ):
                return True
        facts = self.own_class_facts(info)
        if facts is not None and method_name in facts.get(DESCENDANT_METHODS, ()):
            return True
        # A frozen worker can ask about the same receiver at every call site.
        # Cache only ancestry. Methods and inherited hooks are still read live.
        cache = None
        if getattr(self.parent, "_owned_frozen_scope_input", False):
            cache = self._dispatch_descendants
            if cache is None:
                cache = {}
                self._dispatch_descendants = cache
            candidates = cache.get(info.name)
            if candidates is None:
                candidates = []
                for other in self.classes.values():
                    if other.bases_ast and self._derives_from(other, info.name):
                        candidates.append(other)
                cache[info.name] = candidates
        else:
            candidates = self.classes.values()
        for other in candidates:
            if other is info:
                continue
            if method_name not in other.methods and not other.binds_attribute(method_name):
                # A sibling base can supply the hook of a derived class.
                if (method_name != "__getattribute__" or not other.bases_ast
                        or self.parent._resolve_method_mro(other.name, method_name) is None):
                    continue
            if self._derives_from(other, info.name):
                return True
        # Resolving an inherited hook can declare an external class or finish
        # its bases. Include that graph before returning a negative result.
        if cache is not None and self._dispatch_descendants is not cache:
            return self.method_overridden_by_subclass(info, method_name)
        return False

    def method_name_assigned_in_module(self, method_name: str) -> bool:
        """Whether this module assigns or deletes an attribute ``method_name``.

        ``A.f = g`` in any function, ``del A.f``, ``obj.f = h`` (an instance
        attribute shadows the method) and ``setattr``/``delattr`` with a
        literal name each make ``x.f()`` call something other than the
        compiled ``f``. Each is a statement anywhere in the module, not just
        earlier in the function that calls, so direct dispatch of a method
        so named is unsound throughout. Closed world: a computed setattr
        name or another module's assignment is not seen.
        """
        if self._assigned_attribute_names is None:
            self._assigned_attribute_names = module_assigned_attribute_names(
                self.parent.ast_module
            )
        return method_name in self._assigned_attribute_names

    # Dict-inherited methods the runtime serves for classes that subclass the
    # builtin ``dict`` (PY_CLASS_FLAG_DICT_SUBCLASS): py_dict_subclass_getattr
    # binds dict's native namespace members (py_class.py) to the instance's
    # item storage when the user class does not define an override. Keep
    # this set in sync with that namespace's ordinary method names.
    _DICT_SUBCLASS_RUNTIME_METHODS = frozenset(
        ("get", "keys", "values", "items", "pop", "popitem", "setdefault",
         "update", "clear", "copy")
    )

    def lookup_class_attr(
        self,
        info: ClassInfo,
        name: str,
        visited=None,
    ) -> Optional[tuple[ir.GlobalVariable, Type]]:
        name = self.mangle_private_attr_name(info, name)
        if name in info.class_attrs:
            return info.class_attrs[name]
        dict_member = name in self._DICT_SUBCLASS_RUNTIME_METHODS
        container_member = (name in _CONTAINER_SUBCLASS_RUNTIME_MEMBERS["list"]
                            or name in _CONTAINER_SUBCLASS_RUNTIME_MEMBERS["set"])
        for b in info.bases_ast:
            if _is_ast_node(b, Name):
                base_info = self.classes.get(b.ident)
                if base_info is not None:
                    # Imported leaves may still inherit runtime members via
                    # exports. Other names require a declaration or a base.
                    if (not dict_member and not container_member
                            and not base_info.class_attrs and not base_info.bases_ast):
                        continue
                    # Keep visits local to this lookup. Two branches may
                    # reach the same class with different private spellings.
                    if visited is None:
                        visited = set()
                    key = (id(base_info), name)
                    if key in visited:
                        continue
                    visited.add(key)
                    found = self.lookup_class_attr(base_info, name, visited)
                    if found is not None:
                        return found
        # Dict-subclass inherited methods (collections.Counter.get, ...) are
        # not statically declared anywhere — the ``dict`` base is dropped from
        # the native MRO — but the runtime resolves them per-instance via
        # py_dict_subclass_getattr. Report them as known-with-no-static-global
        # (``(None, DynType)``) so ``_class_attr_needs_runtime_lookup`` routes
        # ``obj.get(...)`` through py_obj_getattr + py_obj_call instead of
        # (a) statically mis-dispatching to an unrelated same-named method via
        # the closed-world any-class scan, or (b) falling into the CPython
        # py_cpy_* dispatch, which is a compile error under
        # ``--python-libpython=off``. emit_class_attr_load below checks the
        # None global and refuses to emit a static load for this sentinel.
        if dict_member and self._class_subclasses_dict(info):
            return (None, DynType(name="dyn"))
        # list's and set's members likewise come from the runtime, through the
        # builtin's MRO entry (py_class_mark_builtin_container_subclass).
        if container_member:
            container = self._class_builtin_container_base(info)
            if container is not None and name in _CONTAINER_SUBCLASS_RUNTIME_MEMBERS[container]:
                return (None, DynType(name="dyn"))
        return None

    def emit_class_attr_load(
        self,
        info: ClassInfo,
        attr_name: str,
    ) -> Optional[ir.Value]:
        if _classgen_has_dynamic_field_layout(self, info):
            return None
        found = self.lookup_class_attr(info, attr_name)
        if found is None:
            return None
        if self.uses_live_class_attribute(info, attr_name):
            return None
        gv, _ty = found
        if gv is None:
            # dict-subclass runtime-served method sentinel — there is no
            # static class-attr global to load; let the caller fall through
            # to its runtime-lookup path.
            return None
        return self.parent.builder.load(
            gv,
            name=self._fresh(f"classattr.{info.name}.{attr_name}"),
        )

    def emit_class_attr_store(
        self,
        info: ClassInfo,
        attr_name: str,
        value: ir.Value,
        value_ty: Type,
        span: Optional[SourceSpan] = None,
    ) -> bool:
        attr_name = self.mangle_private_attr_name(info, attr_name)
        found = info.class_attrs.get(attr_name)
        if found is None:
            g_name = self._class_attr_global_name(info.name, attr_name)
            existing = self.parent.module.globals.get(g_name)
            if isinstance(existing, ir.GlobalVariable):
                gv = existing
            else:
                gv = ir.GlobalVariable(self.parent.module, _PTR, name=g_name)
                gv.linkage = "internal"
                gv.initializer = ir.Constant(_PTR, None)
            info.class_attrs[attr_name] = (gv, value_ty)
        else:
            gv, _ty = found
        obj = marshal.marshal_to_object(
            self.parent.builder,
            self.parent.module,
            self.parent.runtime,
            value,
            value_ty,
        )
        live_namespace = self.uses_live_class_attribute(info, attr_name, value_ty)
        cls_ptr = self._load_class_object(
            info,
            f".cls.{info.name}.setattr",
        )
        status = self.parent.builder.call(
            self.parent.runtime["py_obj_setattr"],
            [cls_ptr, self._cname_ptr(attr_name), obj],
            name=self._fresh(f"classattr.{info.name}.{attr_name}.setattr.rc"),
        )
        self.parent._emit_attribute_error_if_status_failed(status, attr_name, span)
        if not live_namespace:
            self.parent.builder.store(obj, gv)
        if live_namespace and not _classgen_ir_type_is_pointer(value.type):
            self.parent._gc_release(obj, "class.attribute.box")
        return True

    def class_global(self, class_name: str) -> Optional[ir.GlobalVariable]:
        info = self.classes.get(class_name)
        if info is None:
            return None
        return info.global_var

    # ------------------------------------------------------ self.attr emit

    def emit_declared_field_load(
        self, attr_name: str, idx: int, receiver: ir.Value, proven: bool, name: str,
    ) -> ir.Value:
        """Read the declared field ``attr_name``, which the receiver's class
        keeps in slot ``idx``: a new reference, or NULL when the read failed.

        The index only holds for an instance of that class. Where the class
        is an annotation or an inferred type, any object can be there, so the
        runtime resolves the name on the object it gets.
        """
        builder = self.parent.builder
        runtime = self.parent.runtime
        if proven:
            return builder.call(
                runtime["py_instance_get_field"],
                [receiver, ir.Constant(_I32, idx)],
                name=self._fresh(name),
            )
        return builder.call(
            runtime["py_obj_get_declared_field"],
            [receiver, self.parent._attr_name_ptr(self.private_field_key(attr_name))],
            name=self._fresh(name),
        )

    def emit_self_attr_load(
        self, info: ClassInfo, attr_name: str, self_val: ir.Value, span: Optional[SourceSpan],
        proven: bool,
    ) -> ir.Value:
        """Emit an attribute load on a receiver whose class is ``info``, or
        only expected to be ``info`` when ``proven`` is false.

        If the attribute name matches a declared field we go through
        ``emit_declared_field_load``. Otherwise fall back to
        ``py_obj_getattr``.
        """
        builder = self.parent.builder
        runtime = self.parent.runtime
        idx = self.declared_field_index(info, attr_name)
        if idx is not None and self.field_slot_is_stable(info, self.private_field_key(attr_name), idx):
            result = self.emit_declared_field_load(
                attr_name, idx, self_val, proven, f"self.{attr_name}",
            )
            self.parent._emit_attribute_error_if_null(result, attr_name, span)
            # The runtime getter returns a new reference even when the field
            # has a dynamic type. Record the emitted owner's provenance.
            self.parent._note_owned_object_value(result)
            return result
        # A subclass override must win: ``self`` may be a subclass instance
        # even inside a base-class method. Only take the static class-attr
        # load when no subclass redeclares the attribute; otherwise fall
        # through to the runtime MRO lookup. An instance field without a
        # fixed slot shadows any class attribute of that name: read it by name.
        if idx is None and not self.class_attr_overridden_by_subclass(info, attr_name):
            class_attr = self.emit_class_attr_load(info, attr_name)
            if class_attr is not None:
                return class_attr
        runtime_attr_name = self.private_field_key(attr_name)
        name_ptr = self._cname_ptr(runtime_attr_name)
        result = builder.call(
            runtime["py_obj_getattr"],
            [self_val, name_ptr],
            name=self._fresh(f"self.attr.{attr_name}"),
        )
        self.parent._note_owned_object_value(result)
        return result

    def emit_self_attr_store(
        self,
        info: ClassInfo,
        attr_name: str,
        self_val: ir.Value,
        value: ir.Value,
    ) -> tuple[Optional[ir.Value], bool]:
        """Emit ``self.<attr> = value``.

        Return the store's status, None when it cannot raise, and whether it
        was made by name.
        """
        builder = self.parent.builder
        runtime = self.parent.runtime
        idx = self.lookup_field_index(info, attr_name)
        if idx is None:
            runtime_attr_name = self.private_field_key(attr_name)
            name_ptr = self._cname_ptr(runtime_attr_name)
            return builder.call(
                runtime["py_obj_setattr"],
                [self_val, name_ptr, value],
                name=self._fresh(f"self.setattr.{attr_name}"),
            ), True
        if self._self_store_skips_setattr(info, attr_name):
            builder.call(
                runtime["py_instance_set_field"],
                [self_val, ir.Constant(_I32, idx), value],
            )
            return None, False
        return builder.call(
            runtime["py_instance_assign_field"],
            [self_val, ir.Constant(_I32, idx), value],
            name=self._fresh(f"self.assign.{attr_name}"),
        ), False

    def _self_store_skips_setattr(self, info: ClassInfo, attr_name: str) -> bool:
        """Whether ``self.<attr_name> = value`` here never asks a ``__setattr__``.

        A value class and the runtime's own modules have no such hook.
        """
        parent = self.parent
        if info.valueclass or parent._freestanding_module or parent._runtime_port_module:
            return True
        return self.is_generated_init_store(info, attr_name)

    def is_generated_init_store(self, info: ClassInfo, attr_name: str) -> bool:
        """Whether a generated ``__init__`` stores this field through object.

        That of a frozen dataclass does, past the ``__setattr__`` that refuses
        its fields. The default of an init=False field stays on the class in
        CPython; the copy the generated ``__init__`` makes is not a store of
        the program.
        """
        parent = self.parent
        if not (
            info.dataclass_generated_init
            and parent.current_class is info
            and parent.current_func_def is not None
            and parent.current_func_def.name == "__init__"
        ):
            return False
        if info.dataclass_frozen:
            return True
        for field_name, flags in dataclass_spec_fields(info.dataclass_spec):
            if field_name == attr_name:
                return "i" in flags and "d" in flags
        return False

    # ------------------------------------------------------ isinstance

    def emit_isinstance(self, obj_val: ir.Value, class_name: str) -> ir.Value:
        """Emit ``isinstance(obj, class_global)`` returning i1.

        py_isinstance looks at the object's MRO only. A class whose metaclass
        may answer (abc.ABCMeta does) goes through the full check, which can
        run Python code and raise.
        """
        builder = self.parent.builder
        runtime = self.parent.runtime
        info = self.classes.get(class_name)
        if info is None:
            raise NotImplementedError(
                f"isinstance: class {class_name!r} not found in module"
            )
        cls_ptr = self._load_class_object(info, f".cls.{class_name}")
        asks_metaclass = self.class_asks_metaclass(info)
        res_i64 = builder.call(
            runtime["py_obj_isinstance" if asks_metaclass else "py_isinstance"],
            [obj_val, cls_ptr],
            name=self._fresh(f"isinstance.{class_name}"),
        )
        if asks_metaclass:
            self.parent._emit_post_call_err_check(None)
        return builder.icmp_signed(
            "!=", res_i64, ir.Constant(_I64, 0), name=self._fresh("isinstance.i1")
        )

    # ------------------------------------------------------ super()

    def emit_super_start_class(
        self,
        self_val: ir.Value,
        receiver_is_class: bool = False,
    ) -> ir.Value:
        """Return the runtime start class for zero-argument ``super()``.

        In an instance method the first argument is an instance, so the
        start class is ``self.__class__``. In a classmethod the first
        argument is already the current class object, so using
        ``cls.__class__`` would incorrectly start lookup from the
        metaclass.
        """
        if receiver_is_class:
            return self_val
        builder = self.parent.builder
        runtime = self.parent.runtime
        cls_name_ptr = self._cname_ptr("__class__")
        return builder.call(
            runtime["py_obj_getattr"],
            [self_val, cls_name_ptr],
            name=self._fresh(".super.start"),
        )

    def defining_class_expr(self, span):
        """The expression that reads what emit_defining_class emits."""
        name = Name(span=span, ty=DynType(name="dyn"), ident="__class__")
        if "__class__" not in self.parent.env:
            return name
        from pcc.frontends.python.codegen.hoist_boxing import CELL_READ

        return Call(
            span=span, ty=DynType(name="dyn"),
            func=Name(span=span, ty=DynType(name="dyn"), ident=CELL_READ),
            args=(
                name,
                StrLit(span=span, ty=StrType(name="str"), value="__class__"),
                BoolLit(span=span, ty=BoolType(name="bool"), value=True),
            ),
        )

    def emit_defining_class(self, enclosing: ClassInfo, span=None) -> tuple[ir.Value, bool]:
        """The class zero-argument ``super()`` and ``__class__`` name.

        Returns ``(class, owned)``. A method of a function-local class, or a
        def nested in one, reads the ``__class__`` cell it captured from its
        class statement's execution. A module-scope class reads its module
        cell. Either cell is empty until the class body has run; reading it
        then raises CPython's free-variable NameError.
        """
        parent = self.parent
        if "__class__" in parent.env:
            from pcc.frontends.python.codegen.closure_cell_lowering import emit_closure_cell_expr

            return emit_closure_cell_expr(parent, self.defining_class_expr(span)), True
        if enclosing.name in parent._hoisted_class_capture_params:
            raise L1CodegenError(
                "zero-argument super()/__class__ in function-local class "
                + enclosing.name + " has no captured __class__ cell"
            )
        cell_var = enclosing.class_cell_var
        if cell_var is None:
            # A class declared from another module's exports: its single
            # module-scope execution published the global.
            return parent.builder.load(enclosing.global_var, name=self._fresh(".super.from")), False
        builder = parent.builder
        value = builder.load(cell_var, name=self._fresh(".class.cell"))
        filled = builder.icmp_unsigned(
            "!=", value, ir.Constant(value.type, None), name=self._fresh("class.cell.filled"),
        )
        ready = parent.current_function.append_basic_block(name=self._fresh("class.cell.ok"))
        missing = parent.current_function.append_basic_block(name=self._fresh("class.cell.empty"))
        builder.cbranch(filled, ready, missing)
        builder.position_at_end(missing)
        parent._emit_builtin_exception_and_branch(
            "NameError",
            "cannot access free variable '__class__' where it is not associated"
            " with a value in enclosing scope",
            span,
        )
        builder.position_at_end(ready)
        parent._note_global_backed_value(value, cell_var)
        return value, False

    def emit_super_lookup_from_start(
        self,
        enclosing: ClassInfo,
        start_cls: ir.Value,
        method_name: str,
        span=None,
    ) -> ir.Value:
        """Emit ``py_super_lookup(start_cls, __class__, method_name)``."""
        builder = self.parent.builder
        runtime = self.parent.runtime
        from_cls, owned = self.emit_defining_class(enclosing, span)
        name_ptr = self._cname_ptr(method_name)
        method = builder.call(
            runtime["py_super_lookup"],
            [start_cls, from_cls, name_ptr],
            name=self._fresh(f"super.{method_name}"),
        )
        if owned:
            self.parent._gc_release(from_cls, self.parent._release_context_label("super.__class__"))
        return method

    def emit_super_lookup(
        self,
        enclosing: ClassInfo,
        self_val: ir.Value,
        method_name: str,
        receiver_is_class: bool = False,
    ) -> ir.Value:
        """Emit ``py_super_lookup(start_cls, from_cls, method_name)``.

        ``from_cls`` is the enclosing class at codegen time.
        ``start_cls`` is the instance's actual class — we read it off
        the instance's header, which is at offset 0 of the instance's
        memory area, but for Phase 3 simplicity we take the slow path
        and use the enclosing class's global as start_cls too. This is
        only correct when ``self`` is actually an instance of the
        enclosing class (and not a subclass that overrides); a future
        phase should emit a load of ``inst->cls``.
        """
        start_cls = self.emit_super_start_class(
            self_val,
            receiver_is_class,
        )
        return self.emit_super_lookup_from_start(enclosing, start_cls, method_name)

    # ------------------------------------------------------ instantiation

    def _class_constructs_as_plain_object(self, info, seen: set) -> bool:
        """Whether ``info`` and every base are classes of this module that
        define neither ``__new__`` nor ``__init__``, rooted at object: calling
        the class runs object's own constructor."""
        if info.name in seen:
            return True
        seen.add(info.name)
        owner = getattr(info, "owning_module", None)
        if owner and owner != (self.parent.ast_module.name or ""):
            return False
        if info.extern_method_defs or "__new__" in info.methods or "__init__" in info.methods:
            return False
        if self._find_method_def(info.name, "__init__") is not None:
            return False
        if self._find_method_def(info.name, "__new__") is not None:
            return False
        if info.metaclass_name is not None or info.runtime_decorators:
            return False
        for name in self._class_declared_base_names(info):
            if name == "object":
                continue
            base_info = self.classes.get(name)
            if base_info is None or not self._class_constructs_as_plain_object(base_info, seen):
                return False
        return True

    def _class_bases_include_exception(self, info) -> bool:
        """True if any direct base of ``info`` is a builtin exception class
        (Exception, ValueError, ...). Used to give a no-``__init__`` exception
        subclass BaseException's constructor-args storage semantics."""
        # Cross-module classes declared from the native export table can have
        # an empty ``bases_ast``.  Use the shared base-name lookup so imported
        # ``class Error(Exception): pass`` definitions retain BaseException's
        # constructor-args semantics too.
        for name in self._class_declared_base_names(info):
            if _builtin_exception_tag_for_base_name(name) is not None:
                return True
        return False

    def class_derives_builtin_type(self, info, seen=None) -> bool:
        """Whether builtin ``type`` is among ``info``'s bases, directly or
        through user classes: the class is a metaclass, and calling it
        makes a class."""
        if seen is None:
            seen = set()
        if info.name in seen:
            return False
        seen.add(info.name)
        for name in self._class_declared_base_names(info):
            base_info = self.classes.get(name)
            if base_info is not None:
                if self.class_derives_builtin_type(base_info, seen):
                    return True
            elif name == "type" and not self.parent._iterator_builtin_is_shadowed(name):
                return True
        return False

    def _class_declared_base_names(self, info) -> tuple:
        """Base-class names of ``info``: AST bases when present, else the
        cross-module native-exports entry for an extern class.

        Extern classes declared through ``declare_extern_class`` may carry an
        empty ``bases_ast`` (only the ``_ensure_class_type_registered`` path
        materializes Name stubs from the export's ``base_names``), so fall
        back to the exports registry keyed by ``owning_module`` — mirrors the
        cross-module lookup in :meth:`lookup_field_index`."""
        bases = getattr(info, "bases_ast", None)
        if bases:
            names: list[str] = []
            for base_expr in bases:
                name = getattr(base_expr, "ident", None)
                if name is not None:
                    names.append(name)
            if names:
                return tuple(names)
        owning_mod = getattr(info, "owning_module", None)
        if owning_mod is None:
            return ()
        native_table = getattr(self.parent, "_native_module_exports", None)
        exports = native_table.get(owning_mod) if native_table else None
        if not exports:
            return ()
        export_name = getattr(info, "export_class_name", None) or info.name
        rem_info = exports.get(export_name)
        if isinstance(rem_info, dict) and rem_info.get("kind") == "class":
            return tuple(rem_info.get("base_names", ()))
        return ()

    def _class_subclasses_dict(self, info) -> bool:
        """True if ``info`` (transitively) subclasses the builtin ``dict``.

        The frontend drops the ``dict`` base from the native MRO (dict is not a
        user PyClassObject), so a class such as collections.Counter/OrderedDict/
        defaultdict is created as a plain instance with no dict item storage or
        methods. We mark such classes with ``py_class_mark_dict_subclass`` so
        the runtime routes dict-inherited operations (__setitem__/__getitem__/
        get/__missing__/__len__/__contains__) to a backing dict. Detection is
        transitive over user bases: a user class whose base is another
        dict-subclass user class is also a dict-subclass. Works for both local
        classes (AST bases) and extern/cross-module classes (exports registry
        ``base_names``) via :meth:`_class_declared_base_names`."""
        return "dict" in self._class_ancestor_names(info)

    def _class_builtin_container_base(self, info) -> Optional[str]:
        """``"list"`` or ``"set"`` when ``info`` (transitively) derives from
        that builtin, else None. A local class of the same name is an ordinary
        base, not the builtin."""
        for name in self._class_ancestor_names(info):
            if name in ("list", "set") and name not in self.classes:
                return name
        return None

    def class_holds_builtin_value(self, info) -> bool:
        """Whether ``info`` (transitively) derives from int, float, str,
        tuple or bytes. The builtin's ``__new__`` gives such an instance its
        value, also when the call has no arguments."""
        for name in self._class_ancestor_names(info):
            if name in ("int", "float", "str", "tuple", "bytes") and name not in self.classes:
                return True
        return False

    def _class_subclasses_exception(self, info) -> bool:
        """True if ``info`` (transitively) subclasses a builtin exception
        class. Such a class is marked with ``py_class_mark_exception_subclass``
        so a runtime class call keeps its constructor arguments as ``args``,
        as BaseException.__new__ does."""
        for name in self._class_ancestor_names(info):
            if _builtin_exception_tag_for_base_name(name) is not None:
                return True
        return False

    def _class_ancestor_names(self, info) -> list:
        """Every base-class name reachable from ``info``: local classes through
        their declared bases, other modules' classes through the exports
        registry's ``base_names``."""
        bases = self._class_declared_base_names(info)
        if not bases:
            return []
        names: list[str] = []
        visited: set[str] = set()
        queue: list[str] = list(bases)
        native_table = getattr(self.parent, "_native_module_exports", None)
        cursor = 0
        while cursor < len(queue):
            name = queue[cursor]
            cursor += 1
            if name in visited:
                continue
            visited.add(name)
            names.append(name)
            base_info = self.classes.get(name)
            if base_info is not None:
                for pname in self._class_declared_base_names(base_info):
                    queue.append(pname)
                continue
            # Base class not registered locally: consult the cross-module
            # exports registry directly (first module exporting that name).
            if not native_table:
                continue
            for mod_exports in native_table.values():
                rem_info = mod_exports.get(name)
                if isinstance(rem_info, dict) and rem_info.get("kind") == "class":
                    for pname in rem_info.get("base_names", ()):
                        queue.append(pname)
                    break
        return names

    def emit_instantiate(self, class_name: str, arg_exprs, parent, *, kwargs=()) -> ir.Value:
        """Emit ``MyClass(args)``.

        Allocates an instance via ``py_instance_new`` and invokes
        ``__init__`` if declared.
        """
        builder = parent.builder
        runtime = parent.runtime
        info = self.classes.get(class_name)
        if info is None:
            raise NotImplementedError(
                "instantiation: class " + class_name + " not found in module"
            )
        cls_ptr = self._load_class_object(info, ".cls." + class_name)
        # CPython constructs with ``cls.__new__(cls, *args)``.  Allocating
        # straight from ``py_instance_new`` skipped every user ``__new__``,
        # so an interning or singleton class handed back a fresh object each
        # call.  A class reached through an imported module object -- e.g.
        # ``ir.IntType(1)`` rather than ``from ... import IntType`` -- is
        # constructed here, which is why pcc1 died at
        # pcc/frontends/c/codegen/c_types.py:22 with ``'object' object has no attribute
        # '_cache'``: the cache lookup ran on a class ``__new__`` never saw.
        new_fn = info.methods.get("__new__")
        if new_fn is not None:
            constructed = parent._emit_direct_method_call(
                new_fn, cls_ptr, info, "__new__", arg_exprs, kwargs=kwargs,
            )
            return constructed
        inst = builder.call(
            runtime["py_instance_new"],
            [cls_ptr],
            name=self._fresh("inst." + class_name),
        )
        # object.__new__ refuses an abstract class with NULL and a pending
        # TypeError; without __init__ nothing else would take that edge, so
        # the statement's handler never saw the exception.
        parent._emit_post_call_err_check(None, error_value=inst)
        # ``py_instance_new`` returns an owned object; the one collector
        # never moves it while argument lowering and ``__init__`` run.
        init_info = info
        init_fn = info.init_fn
        if init_fn is None:
            init_fn = info.methods.get("__init__")
        if init_fn is None:
            direct_sym = self._method_symbol(info.name, "__init__")
            direct_fn = parent.module.globals.get(direct_sym)
            if direct_fn is not None:
                init_fn = direct_fn
        if init_fn is None:
            visited: set[str] = set()
            queue: list[str] = []
            for base_expr in info.bases_ast:
                if _is_ast_node(base_expr, Name) and base_expr.ident != "object":
                    queue.append(base_expr.ident)
            while queue and init_fn is None:
                base_name = queue.pop(0)
                if base_name in visited:
                    continue
                visited.add(base_name)
                base_info = self.classes.get(base_name)
                if base_info is None:
                    continue
                candidate = base_info.init_fn
                if candidate is None:
                    candidate = base_info.methods.get("__init__")
                if candidate is None:
                    direct_sym = self._method_symbol(base_info.name, "__init__")
                    direct_fn = parent.module.globals.get(direct_sym)
                    if direct_fn is not None:
                        candidate = direct_fn
                if candidate is not None:
                    init_info = base_info
                    init_fn = candidate
                    break
                for parent_expr in base_info.bases_ast:
                    if (
                        _is_ast_node(parent_expr, Name)
                        and parent_expr.ident != "object"
                    ):
                        queue.append(parent_expr.ident)
        init_ast_fd = self._find_method_def(init_info.name, "__init__")
        if (init_fn is None and init_ast_fd is None and (arg_exprs or kwargs)
                and self._class_constructs_as_plain_object(info, set())):
            # object.__new__ and object.__init__ take no arguments when the
            # class overrides neither: CPython evaluates the arguments, then
            # raises "Box() takes no arguments".
            for arg_expr in arg_exprs:
                parent._emit_expr(arg_expr)
            for _keyword, keyword_value in kwargs:
                parent._emit_expr(keyword_value)
            message = parent._pooled_cstr_ptr(class_name + "() takes no arguments", ".exc.msg")
            exc = builder.call(
                runtime["py_exc_new"],
                [ir.Constant(_I64, 3), message],
                name=self._fresh("exc.TypeError"),
            )
            builder.call(runtime["py_raise"], [exc])
            parent._emit_post_call_err_check(None, release_on_error=(inst,))
            return inst
        should_call_init = init_fn is not None
        init_called = False
        if not should_call_init and init_ast_fd is not None:
            should_call_init = True
        if not should_call_init and len(arg_exprs) > 0:
            should_call_init = True
        if should_call_init and init_fn is not None and self.has_definition_defaults(init_info, "__init__"):
            parent._emit_direct_method_call(init_fn, inst, init_info, "__init__", tuple(arg_exprs), kwargs=kwargs)
            init_called = True
            should_call_init = False
        if should_call_init:
            # Marshal args to expected param types.
            init_args: list[ir.Value] = [inst]
            init_arg_type_texts: list[str] = ["ptr"]
            init_arg_ref_texts: list[str] = [_classgen_value_ref_text(inst)]
            # Skip `self` and the bare ``*`` kw-only separator when
            # walking declared params.
            declared = [
                a for a in (init_ast_fd.args[1:] if init_ast_fd else ()) if a.name != ""
            ]
            init_fn_args = getattr(init_fn, "args", ()) if init_fn is not None else ()
            init_param_types = init_info.init_param_types
            for i, arg_expr in enumerate(arg_exprs):
                declared_annotation = None
                if i < len(declared):
                    declared_annotation = declared[i].annotation
                arg_start_index = IRBuilder_current_instruction_count(builder)
                # Resolve the parameter's IR type BEFORE emitting the argument.
                # When the constructor takes the object projection for an `int`
                # field, the argument has to be emitted as an object too --
                # emitting it first yields an i64, and an i64 cannot carry a
                # value above 2**63-1, so `IntLit(span, ty, int(text, 0))` stored
                # 0.  Boxing that truncated i64 afterwards recovers nothing.
                expected_ir_ty = None
                param_index = i + 1
                if param_index < len(init_param_types):
                    expected_ir_ty = init_param_types[param_index]
                elif param_index < len(init_fn_args):
                    expected_ir_ty = _classgen_arg_type_or_none(
                        init_fn_args,
                        param_index,
                    )
                v = None
                if expected_ir_ty is not None and isinstance(
                    expected_ir_ty, ir.PointerType
                ):
                    arg_ty = getattr(arg_expr, "ty", None)
                    if isinstance(arg_ty, IntType):
                        v = parent._emit_as_object(arg_expr)
                if v is None:
                    v = _classgen_emit_arg_expr(
                        parent, arg_expr, declared_annotation
                    )
                if _classgen_value_is_null(v):
                    recovered_v = None
                    arg_ident = (
                        getattr(arg_expr, "ident", None)
                        if _is_ast_node(arg_expr, Name)
                        else None
                    )
                    if arg_ident is not None:
                        recovered_v = _classgen_current_name_load(
                            parent,
                            arg_ident,
                            expected_ir_ty,
                            declared_annotation,
                        )
                    elif getattr(arg_expr, "obj", None) is not None and getattr(
                        arg_expr,
                        "name",
                        None,
                    ):
                        recovered_v = _classgen_recover_attr_value(
                            self,
                            parent,
                            arg_expr,
                            expected_ir_ty,
                            declared_annotation,
                        )
                    if recovered_v is None:
                        recovered_v = _classgen_recover_call_value(
                            self,
                            parent,
                            arg_expr,
                            expected_ir_ty,
                            declared_annotation,
                        )
                    if recovered_v is not None:
                        v = recovered_v
                # The callee's ABI slot type is authoritative when it is
                # known: a sibling module that keeps ints raw exports
                # ``fd: int`` as ``i64`` even though THIS module boxes ints,
                # and the caller-side annotation heuristic below would
                # otherwise pass it a PyObject*.
                expected_is_object = (
                    expected_ir_ty is not None
                    and _classgen_ir_type_is_pointer(expected_ir_ty)
                )
                if (
                    not expected_is_object
                    and expected_ir_ty is None
                    and i < len(declared)
                ):
                    expected_is_object = _classgen_annotation_is_object_param(
                        parent,
                        declared[i].annotation,
                    )
                if expected_is_object:
                    v_ir_ty = _classgen_value_type_or_none(v)
                    if v_ir_ty is not None and not _classgen_ir_type_is_pointer(
                        v_ir_ty
                    ):
                        v = marshal.marshal_to_object(
                            builder, parent.module, runtime, v, arg_expr.ty
                        )
                elif declared_annotation is not None:
                    v_ir_ty = _classgen_value_type_or_none(v)
                    if (
                        expected_ir_ty is not None
                        and not _classgen_ir_type_is_pointer(expected_ir_ty)
                        and _classgen_ir_type_is_pointer(v_ir_ty)
                    ):
                        v = _classgen_unbox_into_scalar_slot(
                            parent, v, expected_ir_ty, declared_annotation
                        )
                    elif not _classgen_ir_types_match(v_ir_ty, expected_ir_ty):
                        v = parent._coerce(v, arg_expr.ty, declared_annotation)
                else:
                    v_ir_ty = _classgen_value_type_or_none(v)
                    if (
                        expected_ir_ty is not None
                        and not _classgen_ir_type_is_pointer(expected_ir_ty)
                    ):
                        # A sibling module's synthesized ``__init__`` carries the
                        # scalar ABI slot type but no source annotation; a boxed
                        # int/float/bool from this module must be unboxed into it
                        # (a negative literal is emitted as a boxed object in
                        # modules that keep ints as objects).
                        if _classgen_ir_type_is_pointer(v_ir_ty):
                            v = _classgen_unbox_into_scalar_slot(
                                parent, v, expected_ir_ty, arg_expr.ty
                            )
                    else:
                        # Untyped init param -> marshal to PyObject*.
                        v = marshal.marshal_to_object(
                            builder, parent.module, runtime, v, arg_expr.ty
                        )
                init_args.append(v)
                if expected_ir_ty is None:
                    expected_ir_ty = _PTR
                init_arg_type_texts.append(
                    _classgen_ir_type_text_or_ptr(expected_ir_ty)
                )
                arg_ref_text = _classgen_value_ref_text(v)
                bool_ref_text = _classgen_bool_literal_ref_text(
                    arg_expr,
                    expected_ir_ty,
                )
                if bool_ref_text:
                    arg_ref_text = bool_ref_text
                if (
                    _classgen_ref_text_is_null(arg_ref_text)
                    and _classgen_ir_type_text_or_ptr(expected_ir_ty) == "i1"
                ):
                    try:
                        arg_bool_value = arg_expr.value
                    except AttributeError:
                        arg_ref_text = "false"
                    else:
                        arg_ref_text = "true" if bool(arg_bool_value) else "false"
                arg_ident = getattr(arg_expr, "ident", None)
                if _classgen_ref_text_is_null(arg_ref_text) and arg_ident is not None:
                    param_ref_text = _classgen_current_param_ref_text(
                        parent,
                        arg_ident,
                    )
                    if param_ref_text:
                        arg_ref_text = param_ref_text
                if _classgen_ref_text_is_null(arg_ref_text):
                    recent_ref_text = _classgen_recent_value_ref_text(
                        builder,
                        arg_start_index,
                    )
                    if recent_ref_text:
                        arg_ref_text = recent_ref_text
                init_arg_ref_texts.append(arg_ref_text)
            # Fill in declared defaults for any positional parameters
            # the caller omitted (e.g. ``Config()`` with
            # ``__init__(self, x: int = 10, y: int = 20)``).
            for j in range(len(arg_exprs), len(declared)):
                arg = declared[j]
                arg_kind = getattr(arg, "kind", "pos")
                if arg_kind in ("*args", "**kwargs"):
                    # An unfilled ``*args`` / ``**kwargs`` is the empty
                    # case — pcc currently has no callee-side vararg
                    # bind in ``__init__`` lowering, so omit the extras
                    # entirely. The body of ``__init__`` runs without
                    # them, which matches the path ``PurePath('/x')``
                    # takes (no extra parts to join).
                    continue
                if not getattr(arg, "has_default", False):
                    raise NotImplementedError(
                        "instantiation: "
                        + class_name
                        + ".__init__ missing argument "
                        + arg.name
                        + " and has no default"
                    )
                arg_start_index = IRBuilder_current_instruction_count(builder)
                v = _classgen_emit_arg_expr(parent, arg.default, arg.annotation)
                expected_ir_ty = None
                param_index = j + 1
                if param_index < len(init_param_types):
                    expected_ir_ty = init_param_types[param_index]
                elif param_index < len(init_fn_args):
                    expected_ir_ty = _classgen_arg_type_or_none(
                        init_fn_args,
                        param_index,
                    )
                default_expr = arg.default
                if _classgen_value_is_null(v):
                    recovered_v = None
                    default_ident = (
                        getattr(default_expr, "ident", None)
                        if _is_ast_node(default_expr, Name)
                        else None
                    )
                    if default_ident is not None:
                        recovered_v = _classgen_current_name_load(
                            parent,
                            default_ident,
                            expected_ir_ty,
                            arg.annotation,
                        )
                    elif getattr(default_expr, "obj", None) is not None and getattr(
                        default_expr,
                        "name",
                        None,
                    ):
                        recovered_v = _classgen_recover_attr_value(
                            self,
                            parent,
                            default_expr,
                            expected_ir_ty,
                            arg.annotation,
                        )
                    if recovered_v is None:
                        recovered_v = _classgen_recover_call_value(
                            self,
                            parent,
                            default_expr,
                            expected_ir_ty,
                            arg.annotation,
                        )
                    if recovered_v is not None:
                        v = recovered_v
                # The callee's ABI slot type is authoritative when it is
                # known: a sibling module that keeps ints raw exports
                # ``fd: int`` as ``i64`` even though THIS module boxes ints,
                # and the caller-side annotation heuristic below would
                # otherwise pass it a PyObject*.
                expected_is_object = (
                    expected_ir_ty is not None
                    and _classgen_ir_type_is_pointer(expected_ir_ty)
                )
                if not expected_is_object and expected_ir_ty is None:
                    expected_is_object = _classgen_annotation_is_object_param(
                        parent,
                        arg.annotation,
                    )
                if expected_is_object:
                    v_ir_ty = _classgen_value_type_or_none(v)
                    if v_ir_ty is not None and not _classgen_ir_type_is_pointer(
                        v_ir_ty
                    ):
                        v = marshal.marshal_to_object(
                            builder, parent.module, runtime, v, arg.default.ty
                        )
                elif arg.annotation is not None:
                    v_ir_ty = _classgen_value_type_or_none(v)
                    if not _classgen_ir_types_match(v_ir_ty, expected_ir_ty):
                        v = parent._coerce(v, arg.default.ty, arg.annotation)
                else:
                    v = marshal.marshal_to_object(
                        builder, parent.module, runtime, v, arg.default.ty
                    )
                init_args.append(v)
                if expected_ir_ty is None:
                    expected_ir_ty = _PTR
                init_arg_type_texts.append(
                    _classgen_ir_type_text_or_ptr(expected_ir_ty)
                )
                arg_ref_text = _classgen_value_ref_text(v)
                bool_ref_text = _classgen_bool_literal_ref_text(
                    default_expr,
                    expected_ir_ty,
                )
                if bool_ref_text:
                    arg_ref_text = bool_ref_text
                if (
                    _classgen_ref_text_is_null(arg_ref_text)
                    and _classgen_ir_type_text_or_ptr(expected_ir_ty) == "i1"
                ):
                    try:
                        default_bool_value = default_expr.value
                    except AttributeError:
                        arg_ref_text = "false"
                    else:
                        arg_ref_text = "true" if bool(default_bool_value) else "false"
                if _classgen_ref_text_is_null(arg_ref_text):
                    recent_ref_text = _classgen_recent_value_ref_text(
                        builder,
                        arg_start_index,
                    )
                    if recent_ref_text:
                        arg_ref_text = recent_ref_text
                init_arg_ref_texts.append(arg_ref_text)
            if init_fn is None:
                # No __init__ was found in this class, in any pcc-known base
                # via the MRO walk above, or by direct symbol lookup. The
                # remaining bases are presumably builtins (Exception, etc.)
                # or extern classes whose init semantics live in the runtime
                # — synthesising a phantom call to
                # ``@user_<current_module>_<class>___init__`` produced an
                # undefined-symbol link error (the symbol is mangled with
                # the CURRENT module via ``_method_symbol`` and is never
                # emitted, since no body __init__ exists to lower).  This
                # capped the numpy auto-mode compile right after the
                # owned-flag cap closed (numpy.ma.mrecords.MAError /
                # numpy.testing._private.utils._Dummy). Skip the call: the
                # args' values were emitted from already-owned slots whose
                # lifecycle is managed by their slot ownership, so this is
                # safe.
                #
                # For an exception subclass with no user __init__ (e.g.
                # ``class PlainErr(Exception): pass``), the implicit
                # BaseException.__init__ stores the constructor args on the
                # instance — ``str(e)`` and ``e.args`` read them. Persist them
                # here so ``raise PlainErr("msg")`` keeps its message (without
                # this, str(e) -> "" since the raise path now instantiates
                # rather than calling py_exc_new_with_class with args[0]).
                # Investigation:
                # docs/investigations/python-class-init-phantom-symbol-link-fail.md
                if arg_exprs and self._class_bases_include_exception(info):
                    n_args = len(arg_exprs)
                    args_tuple = builder.call(
                        runtime["py_tuple_new"],
                        [ir.Constant(_I64, n_args)],
                        name=self._fresh("exc.args.tuple"),
                    )
                    arg_i = 0
                    for a_expr in arg_exprs:
                        a_obj = parent._emit_as_object(a_expr)
                        builder.call(
                            runtime["py_tuple_set_item"],
                            [args_tuple, ir.Constant(_I64, arg_i), a_obj],
                        )
                        arg_i += 1
                    args_name = parent._pooled_cstr_ptr("args", ".exc.args.name")
                    builder.call(
                        runtime["py_instance_setattr"],
                        [inst, args_name, args_tuple],
                    )
            else:
                _classgen_emit_discarded_call(
                    builder,
                    init_fn,
                    init_args,
                    init_arg_type_texts,
                    init_arg_ref_texts,
                    init_info.init_returns_void,
                )
                init_called = True
        if init_called:
            # A user ``__init__`` reports Python exceptions through TLS even
            # when its native return value is discarded.  Check only after
            # removing the construction pin, and release the owned, failed
            # instance on the error edge before entering the surrounding
            # try/except or function error epilogue.
            parent._emit_post_call_err_check(
                None,
                release_on_error=(inst,),
            )
        # Producer-side proof for the immediately enclosing expression only.
        # Consumers clear the slot before emitting a candidate and compare by
        # SSA identity, so aliases, factories, phi nodes, and imported/native
        # construction paths cannot inherit this provenance accidentally.
        parent._last_fresh_direct_native_ctor_value = inst
        return inst

    def _find_method_def(self, class_name: str, method_name: str):
        # Prefer the expanded ClassDef when we synthesized extras via
        # @dataclass etc., so callers see the synthetic methods.
        # ``in`` + subscript instead of ``dict.get`` throughout this
        # method: under the self-hosted compiler ``.get`` has returned
        # None for present keys (probe-proven 2026-08-01).
        info = None
        if class_name in self.classes:
            info = self.classes[class_name]
        if info is not None:
            for candidate_name, candidate_def in info.method_defs:
                if candidate_name == method_name:
                    return candidate_def
        if info is not None and info.expanded_cd is not None:
            for s in info.expanded_cd.body:
                if getattr(s, "name", None) == method_name:
                    return s
        # Cross-module extern class: consult the synthetic FuncDef
        # stubs registered by ``declare_extern_class`` when the class
        # isn't part of this module's AST.
        if info is not None and info.extern_method_defs:
            # ``in`` + subscript instead of ``dict.get``: under the
            # self-hosted compiler ``.get`` has returned None for present
            # keys (probe-proven 2026-08-01; same class as the recorded
            # dict.get mis-lowering pitfall).
            if method_name in info.extern_method_defs:
                synth = info.extern_method_defs[method_name]
                if synth is not None:
                    return synth
        for stmt in self.parent.ast_module.body:
            if (
                getattr(stmt, "body", None) is not None
                and getattr(stmt, "name", None) == class_name
            ):
                for s in stmt.body:
                    if getattr(s, "name", None) == method_name:
                        return s
        return None


def _classgen_unbox_into_scalar_slot(parent, value, expected_ir_ty, ty):
    """Unbox an object-shaped value into a sibling method's scalar ABI slot.

    ``marshal_from_object`` respects the *calling* module's int policy, so in a
    module that keeps ints as objects it returns the object unchanged; the
    callee's slot type is authoritative here (a raw-int module exports
    ``fd: int`` as ``i64``), so integer slots are unboxed explicitly.
    """
    if isinstance(expected_ir_ty, ir.IntType):
        if expected_ir_ty.width == 1:
            # A boxed bool is a Python object, not an integer-address bit
            # pattern. Integer unboxing followed by truncation turned True
            # read through a dynamic attribute into False at constructor calls.
            return parent._truthy(value, ty)
        as_i64 = parent._to_int64(value, ty)
        if expected_ir_ty.width == 64:
            return as_i64
        if expected_ir_ty.width < 64:
            return parent.builder.trunc(as_i64, expected_ir_ty, name=parent._fresh("init.arg.trunc"))
        return parent.builder.sext(as_i64, expected_ir_ty, name=parent._fresh("init.arg.sext"))
    return marshal.marshal_from_object(
        parent.builder, parent.module, parent.runtime, value, ty
    )


def _class_has_dataclass_decorator(cd: ClassDef) -> bool:
    for dec in cd.decorators:
        name = _simple_decorator_name(dec)
        if _is_dataclass_decorator_name(name):
            return True
        # ``@dataclass(...)`` with args: decorator is a Call whose
        # func is Name("dataclass") or Attr(Name("dataclasses"),"dataclass").
        if _is_call_node(dec):
            inner = _simple_decorator_name(dec.func)
            if _is_dataclass_decorator_name(inner):
                return True
    return False


def _class_has_valueclass_decorator(cd: ClassDef) -> bool:
    for dec in cd.decorators:
        name = _simple_decorator_name(dec)
        if _is_valueclass_decorator_name(name):
            return True
        if _is_call_node(dec):
            inner = _simple_decorator_name(dec.func)
            if _is_valueclass_decorator_name(inner):
                return True
    return False


def _dataclass_options(cd: ClassDef) -> dict:
    opts = {"frozen": False, "order": False, "eq": True, "repr": True, "unsafe_hash": False}
    for dec in cd.decorators:
        if not _is_call_node(dec):
            continue
        inner = _simple_decorator_name(dec.func)
        if not _is_dataclass_decorator_name(inner):
            continue
        for name, value in dec.kwargs:
            if _classgen_str_eq(name, "frozen") and _is_ast_node(value, BoolLit):
                opts["frozen"] = bool(value.value)
            elif _classgen_str_eq(name, "order") and _is_ast_node(value, BoolLit):
                opts[name] = bool(value.value)
            elif _classgen_str_eq(name, "match_args") and _is_ast_node(value, BoolLit):
                opts["match_args"] = bool(value.value)
            elif _classgen_str_eq(name, "eq") and _is_ast_node(value, BoolLit):
                opts["eq"] = bool(value.value)
            elif _classgen_str_eq(name, "repr") and _is_ast_node(value, BoolLit):
                opts["repr"] = bool(value.value)
            elif _classgen_str_eq(name, "unsafe_hash") and _is_ast_node(value, BoolLit):
                opts["unsafe_hash"] = bool(value.value)
    return opts


def _simple_decorator_name(dec) -> Optional[str]:
    """Return a bare decorator name (``"staticmethod"``, ``"property"``,
    ``"<name>.setter"``) or ``None`` if the decorator shape is out of
    the narrow Phase-3 subset."""
    if _is_name_node(dec):
        return dec.ident
    if _is_attr_node(dec) and _is_name_node(dec.obj):
        return f"{dec.obj.ident}.{dec.name}"
    if _is_call_node(dec):
        return _simple_decorator_name(dec.func)
    return None


def _node_kind_name(node) -> str:
    if node is None:
        return ""
    return type(node).__name__


def _classgen_annotation_or_none(node):
    try:
        return node.annotation
    except AttributeError:
        return None


def _is_ast_node(node, expected_types) -> bool:
    if node is None:
        return False
    if isinstance(expected_types, tuple):
        return any(_is_ast_node(node, et) for et in expected_types)
    if isinstance(node, expected_types):
        return True
    try:
        return _classgen_str_eq(type(node).__name__, expected_types.__name__)
    except AttributeError:
        return False


def _is_name_node(node) -> bool:
    return isinstance(node, Name) or _classgen_str_eq(_node_kind_name(node), "Name")


def _is_attr_node(node) -> bool:
    return isinstance(node, Attr) or _classgen_str_eq(_node_kind_name(node), "Attr")


def _is_call_node(node) -> bool:
    return isinstance(node, Call) or _classgen_str_eq(_node_kind_name(node), "Call")


def _is_dataclass_decorator_name(name: Optional[str]) -> bool:
    return _classgen_name_eq(name, "dataclass") or _classgen_name_eq(
        name, "dataclasses.dataclass"
    )


def _is_valueclass_decorator_name(name: Optional[str]) -> bool:
    return _classgen_name_eq(name, "valueclass") or _classgen_name_eq(
        name, "pcc.valueclass"
    )


def _slot_names_from_expr(expr: Expr) -> Optional[list[str]]:
    if _is_ast_node(expr, StrLit):
        return [expr.value]
    if _is_ast_node(expr, (TupleExpr, ListExpr)):
        out: list[str] = []
        for elem in expr.elems:
            if not _is_ast_node(elem, StrLit):
                return None
            out.append(elem.value)
        return out
    return None


def _rebound_class_names(body):
    """Names more than one statement of a class body binds. The accessors of
    a property extend its binding."""
    bound = set()
    rebound = set()
    for stmt in body:
        if not _is_ast_node(stmt, FuncDef):
            names = value_binding_names(stmt)
        elif _funcdef_is_property_setter(stmt) or _funcdef_is_property_deleter(stmt):
            continue
        else:
            names = [stmt.name]
        for name in names:
            if name in bound:
                rebound.add(name)
            bound.add(name)
    return rebound


def _funcdef_is_property_setter(fd: FuncDef) -> bool:
    for dec in fd.decorators:
        dname = _simple_decorator_name(dec)
        if _classgen_name_endswith(dname, ".setter"):
            return True
    return False


def _funcdef_is_property_deleter(fd: FuncDef) -> bool:
    for dec in fd.decorators:
        dname = _simple_decorator_name(dec)
        if _classgen_name_endswith(dname, ".deleter"):
            return True
    return False


__all__ = ["ClassLowering", "ClassLoweringError", "ClassInfo"]
