import math
import re
import struct
from collections import ChainMap
from contextlib import nullcontext
from dataclasses import dataclass
# Route C frontend codegen through compat.ir_c. pcc.ir is the default;
# Both frontends use the owned IR builder.
from pcc.ir.compat import ir_c as ir
from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.support.recursion import nested_frames
from pcc.backend.self_backend_target_match import (
    is_aarch64_linux_triple, is_x86_64_linux_triple, is_x86_64_windows_triple, target_os_name,
)
from pcc.ir.compat import add_raw_function_attribute
from pcc.frontends.c.c_abi_layout import (
    AARCH64_RESULT_ADDRESS_TAG,
    builtin_integer_is_unsigned,
    builtin_scalar_layout,
    c_target_predefines,
    c_target_triple,
    integer_literal_type_name,
    integer_literal_value,
    pointer_scalar_layout,
)
from pcc.frontends.c.c_character_literals import c_string_units, decode_c_character_constant
from pcc.frontends.c.codegen.c_declaration_state import (
    BitFieldAddressError,
    CodegenError,
    ExternGlobalRef,
    FileScopeFunctionState,
    FileScopeObjectState,
    is_thread_local_storage,
)
from pcc.frontends.c.codegen.c_layout import (
    BitFieldRef,
    complex_element_type,
    floating_ir_width,
    floating_union_body,
    StructFieldLayout,
    StructStorageSegment,
    ir_body_align,
    ir_type_align as _ir_type_align_static,
    ir_type_size as _ir_type_size_static,
    is_complex_ir_type as _is_complex_ir_type,
    is_floating_ir_type as _is_floating_ir_type_static,
    is_struct_ir_type as _is_struct_ir_type,
)
from pcc.frontends.c.codegen.c_scope_context import (
    NewFunctionContext as _NewFunctionCtx,
    NewScopeContext as _NewScopeCtx,
)
from pcc.frontends.c.codegen.c_types import (
    bool_t,
    cstring,
    double_t as _double,
    false_bit,
    float_t as _float,
    get_ir_type,
    get_ir_type_from_names,
    get_ir_type_from_node,
    int8_t,
    int16_t,
    int32_t,
    int64_t,
    resolve_node_type as _resolve_node_type,
    true_bit,
    voidptr_t,
)
from pcc.frontends.c.codegen.c_libc_declarations import (
    BUILTIN_LIBRARY_FUNCTIONS,
    CHECKED_BUILTIN_SIZE_ARGUMENTS,
    LIBC_FUNCTIONS,
    libc_signature,
    _LEGACY_LIBC_FUNCTIONS,
    libc_registry_shadow_names,
    refresh_libc_registry_from_declarative,
)
from pcc.frontends.c.codegen.c_complex_lowering import CComplexLoweringMixin
from pcc.frontends.c.codegen.c_float_constants import convert_number, negate_number
from pcc.frontends.c.codegen.c_vector_lowering import CVectorLoweringMixin, is_vector_ir_type
from pcc.frontends.c.codegen.c_expression_flow import CExpressionFlowMixin
from pcc.frontends.c.codegen.c_unevaluated_types import CUnevaluatedTypeMixin, UnevaluatedVLAType
from pcc.frontends.c.codegen.c_control_flow import CControlFlowMixin
from pcc.frontends.c.codegen.c_declaration_lowering import CDeclarationLoweringMixin
from pcc.frontends.c.codegen.c_initializer_lowering import CInitializerLoweringMixin
from pcc.frontends.c.codegen.c_integer_fold_contract import (
    FOLD_CONSTANT as _C_FOLD_CONSTANT,
    FOLD_POISON as _C_FOLD_POISON,
    fold_c_integer_binary as _fold_c_integer_binary,
    fold_c_integer_unary as _fold_c_integer_unary,
)
from pcc.frontends.c.codegen.c_switch_flow import CSwitchFlowMixin
from pcc.frontends.c.codegen.c_ssa_lowering import CSSALoweringMixin
from pcc.frontends.c.codegen.c_unwind import UnwindLowering
from pcc.frontends.c.codegen.c_volatile import LVALUE_NODES, CVolatileAccessMixin
IRBuilder = ir.IRBuilder
from pcc.frontends.c.codegen.c_varargs import (
    build_report as _build_varargs_report,
    postprocess_varargs_ir as _postprocess_varargs_ir,
)
from pcc.frontends.c.ast import c_ast as c_ast


_LARGE_AGGREGATE_COPY_BYTES = 128
# The bit-count builtins: the intrinsic and the C type of the operand.
_BIT_COUNTS = {
    "__builtin_" + name + suffix: (intrinsic, operand)
    for name, intrinsic in (("clz", "ctlz"), ("ctz", "cttz"), ("popcount", "ctpop"),
                            ("parity", "parity"), ("clrsb", "clrsb"), ("ffs", "ffs"))
    for suffix, operand in (("", ("int",)), ("l", ("long",)), ("ll", ("long", "long")))
}


# The operand of each builtin that returns an absolute value as unsigned.
_UNSIGNED_ABS = {
    "__builtin_uabs": ("int",), "__builtin_ulabs": ("long",),
    "__builtin_ullabs": ("long", "long"), "__builtin_umaxabs": ("long", "long"),
}

# GNU `__sync` names: the operation, whether the call returns the new value, and the ordering.
_SYNC_FETCH_OPERATIONS = {"__sync_lock_test_and_set": ("xchg", False, "acquire")}
for _operation in ("add", "sub", "or", "and", "xor"):
    _SYNC_FETCH_OPERATIONS["__sync_fetch_and_" + _operation] = (_operation, False, "seq_cst")
    _SYNC_FETCH_OPERATIONS["__sync_" + _operation + "_and_fetch"] = (_operation, True, "seq_cst")
# The builtins whose result has the type of the object that the first argument points to.
_ATOMIC_VALUE_BUILTINS = frozenset(
    ("__atomic_load_n", "__atomic_exchange_n", "__sync_val_compare_and_swap", *_SYNC_FETCH_OPERATIONS,
     *["__atomic_" + first + "_" + second for operation in ("add", "sub", "or", "and", "xor")
       for first, second in ((operation, "fetch"), ("fetch", operation))]))


class SemanticError(ValueError):
    pass


@dataclass(frozen=True)
class IntegerConversionDecision:
    """Shared winner for an already-promoted integer operand pair.

    ``target_order`` is a semantic integer rank for AST type keys and a bit
    width for lowered/constant values. ``source`` preserves the concrete type
    object or key selected by the decision.
    """

    target_order: int
    is_unsigned: bool
    source: str


def _decide_usual_integer_conversion(
    lhs_order: int,
    lhs_unsigned: bool,
    rhs_order: int,
    rhs_unsigned: bool,
) -> IntegerConversionDecision:
    """Choose the common integer rank/width and signedness after promotion."""
    if lhs_unsigned == rhs_unsigned:
        source = "lhs" if lhs_order >= rhs_order else "rhs"
        target_order = lhs_order if source == "lhs" else rhs_order
        return IntegerConversionDecision(target_order, lhs_unsigned, source)

    if lhs_unsigned:
        if lhs_order >= rhs_order:
            return IntegerConversionDecision(lhs_order, True, "lhs")
        return IntegerConversionDecision(rhs_order, False, "rhs")

    if rhs_order >= lhs_order:
        return IntegerConversionDecision(rhs_order, True, "rhs")
    return IntegerConversionDecision(lhs_order, False, "lhs")


def _validate_call_arity(function_type, arg_count: int) -> None:
    fixed_count = len(function_type.args)
    if arg_count < fixed_count or (
        not function_type.var_arg and arg_count != fixed_count
    ):
        raise SemanticError("call argument count does not match the function type")


class ConstIntValue:
    """An owned C integer value with its arithmetic type."""

    __slots__ = ("value", "width", "is_unsigned")

    def __init__(self, value, width, is_unsigned):
        self.value = value
        self.width = width
        self.is_unsigned = is_unsigned


# Known unsigned type names (after typedef resolution)
_UNSIGNED_TYPE_NAMES = frozenset(
    {
        "char unsigned",
        "int unsigned",
        "unsigned",
        "int short unsigned",
        "short unsigned",
        "int long unsigned",
        "long unsigned",
        "long long unsigned",
        "size_t",
        "uint8_t",
        "uint16_t",
        "uint32_t",
        "uint64_t",
    }
)


def postprocess_ir_text_with_report(text):
    """Apply textual lowering and return a structured rewrite report.

    Delegates to :mod:`pcc.frontends.c.codegen.c_varargs` so the varargs lowering is no
    longer buried in the 10k-line C codegen module (roadmap C1 split).
    Returns ``(new_text, VarargsRewriteReport)``.
    """
    rewrites = []
    new_text = _postprocess_varargs_ir(text, report=rewrites)
    return new_text, _build_varargs_report(rewrites)


def postprocess_ir_text(text):
    """Apply the minimal textual lowering that llvmlite cannot express directly."""
    return _postprocess_varargs_ir(text)


def _no_builtin_enabled() -> bool:
    """True when libc-builtin recognition must be disabled for this unit."""
    import os

    return str(os.environ.get("PCC_NO_BUILTIN", "") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


_AARCH64_BRANCH_PROTECTION_ATTRS = (
    '"branch-target-enforcement"',
    '"sign-return-address"="non-leaf"',
    '"sign-return-address-key"="a_key"',
)


_GENERATORS: dict = {}


class CCodeGenerator(
    CVolatileAccessMixin,
    CUnevaluatedTypeMixin,
    CComplexLoweringMixin,
    CVectorLoweringMixin,
    CExpressionFlowMixin,
    CControlFlowMixin,
    CDeclarationLoweringMixin,
    CInitializerLoweringMixin,
    CSwitchFlowMixin,
    CSSALoweringMixin,
    UnwindLowering,
    object,
):

    def __init__(self, translation_unit_name=None, emit_debug=False, pass_ctx=None):
        self.module = ir.Module()
        # The C evaluator consumes postprocessed text, including for native
        # objects. A Python worker's direct-only route must not discard the
        # instructions that str(codegen.module) supplies to that pipeline.
        self.module._direct_indexed_retain_text = True
        # A C translation unit owns its named types. The generic IR Module
        # default context is shared; retaining it leaks earlier targets' type
        # declarations into later modules even when their source is unrelated.
        self.module.context = ir.Context()
        # Frontend layout is owned by CLayout. An explicit reference backend
        # may supply TargetData later; installed libraries never select it.
        self.module.triple = pass_ctx.target_triple if pass_ctx is not None else host_target_triple()
        self.module.data_layout = ""
        self._target_data = None
        self.emit_debug = emit_debug
        self._di_file = None
        self._di_compile_unit = None
        self._di_scope = None
        self._di_basic_types = {}

        #
        self.builder = None
        self.global_builder: IRBuilder = ir.IRBuilder()
        self.env = ChainMap()
        self.nlabels = 0
        self.function = None
        self._function_display_name = None
        self._frame_address_marker = None
        self.in_global = True
        self._declared_libc = set()
        self._unsigned_bindings = set()  # alloca/global ids with unsigned type
        # Set by the driver before code generation; see c_volatile.
        self.volatile_functions = set()
        self.record_members = {}
        self._enter_volatile_function(None)
        self._unsigned_pointee_bindings = set()
        self._unsigned_return_bindings = set()
        self._vla_bindings = set()
        self._vla_element_counts = {}
        # The function definition being lowered, how it bounds its arrays, the
        # stack pointer with the arrays in scope, and the one before any array.
        self._vla_definition = self._vla_plan = self._vla_stack_base = self._vla_entry_stack = None
        self._constant_objects = {}
        self._initializer_depth = 0
        self._expr_ir_types = {}
        self._integer_precisions = {}
        self._decl_ast_types = ChainMap()
        self._typedef_ast_types = ChainMap()
        self._labels = {}
        self._label_value_tags = {}
        self._vaarg_counter = 0
        self._anon_type_counter = 0
        # The type of each struct or union without a tag, by the list of its members.
        self._unnamed_aggregates = {}
        self._file_scope_object_states = {}
        self._file_scope_function_states = {}
        # C name -> IR symbol of a file-scope extern object with an asm label.
        self._asm_labeled_objects = {}
        self._asm_labeled_functions = {}
        self._future_file_scope_object_ir_types = {}
        self._defined_file_scope_object_names = set()
        self._future_file_scope_function_ir_types = {}
        self.translation_unit_name = self._sanitize_translation_unit_name(
            translation_unit_name
        )
        self._global_compound_literal_cache = {}
        self._static_local_owners = {}
        self._switch_contexts = []
        # Each translation unit already has its own IR Context. A process-wide
        # serial here cannot add isolation, but makes identical compilations
        # produce different named-type IR. Local scope/anonymous counters still
        # distinguish tags within this module. Encode the original spelling,
        # not the lossy symbol-name sanitization: a-b.c and a_b.c must remain
        # distinct in the public multi-TU IR dump. Code-point delimiters make
        # this stable identity injective even for non-ASCII input names.
        self._aggregate_namespace = (
            "tu_" + "_".join(str(ord(char)) for char in translation_unit_name)
            if translation_unit_name is not None else "pcc"
        )
        self._scope_id_counter = 0
        self._current_scope_id = 0

        # Pass framework context (HighTier analysis results)
        self._pass_ctx = pass_ctx

        # SEC-P1-UBSAN: opt-in `-fsanitize=undefined`-style UB trapping.
        # OFF by default -> `_maybe_ubsan_guard_*` helpers return immediately
        # and lowering is byte-for-byte identical to the un-instrumented path
        # (the property pinned by tests/security/test_c_ubsan_characterization.py).
        # `_ubsan_checks` is the enabled subset of the Clang-style check names;
        # `_ubsan_mode` selects trap vs handler (only "trap" is implemented, it
        # needs no runtime and is the only self-backend-safe mode — §4.2 of
        # docs/design/pcc-ubsan.md).
        self._ubsan_checks: set = set()
        self._ubsan_mode = "trap"

    # --- SEC-P1-UBSAN: opt-in UB-trap instrumentation --------------------
    #
    # The check set follows Clang's `-fsanitize=<group>` naming. `undefined`
    # expands to the individual arithmetic groups in scope for this slice; a
    # caller can also request a single group. See docs/design/pcc-ubsan.md §5.
    _UBSAN_GROUP_EXPANSION = {
        "undefined": (
            "signed-integer-overflow",
            "integer-divide-by-zero",
            "shift",
            "shift-base",
            "shift-exponent",
        ),
        "shift": ("shift", "shift-base", "shift-exponent"),
    }

    def configure_ubsan(self, checks, *, mode="trap"):
        """Enable opt-in UB trapping for the named Clang-style ``checks``.

        ``checks`` is an iterable of Clang ``-fsanitize`` names (or the
        ``undefined`` umbrella). ``mode`` selects ``trap`` (self-contained,
        self-backend-safe) — the only implemented fail-block mode. Passing an
        empty ``checks`` leaves the instrumentation OFF (the default), so the
        un-instrumented lowering is unchanged.
        """
        resolved: set = set()
        for name in checks or ():
            name = str(name).strip()
            if not name:
                continue
            resolved.update(self._UBSAN_GROUP_EXPANSION.get(name, (name,)))
        self._ubsan_checks = resolved
        if mode not in ("trap",):
            raise ValueError(
                f"unsupported UBSan mode {mode!r}; only 'trap' is implemented "
                f"(handler mode pulls in libubsan and is not self-backend-safe "
                f"— see docs/design/pcc-ubsan.md §4.2)"
            )
        self._ubsan_mode = mode

    def _ubsan_enabled(self, check):
        return bool(self._ubsan_checks) and check in self._ubsan_checks

    def _emit_ubsan_trap_branch(self, cond, *, kind):
        """Split the current block: on ``cond`` true, trap; else continue.

        Mirrors Clang's ``-fsanitize-trap=undefined`` fail block. The trap leg
        reuses the exact ``llvm.trap`` + ``unreachable`` idiom of
        ``_codegen_builtin_trap`` so it is self-contained (no ``libubsan``) and
        the self backend can lower it (``brk #1`` / ``ud2``). ``cond`` is the
        "UB detected" predicate (i1); lowering of the real op continues in the
        fall-through ``cont`` block.
        """
        fail_bb = self.function.append_basic_block(name=f"ubsan_{kind}_fail")
        cont_bb = self.function.append_basic_block(name=f"ubsan_{kind}_cont")
        self.builder.cbranch(cond, fail_bb, cont_bb)
        self.builder.position_at_end(fail_bb)
        trap = self._get_or_declare_intrinsic("llvm.trap", ir.VoidType(), [])
        self.builder.call(trap, [])
        self.builder.unreachable()
        self.builder.position_at_end(cont_bb)

    def _maybe_ubsan_guard_div(self, lhs, rhs, *, signed):
        """Guard a ``/`` or ``%`` against divide-by-zero and ``INT_MIN / -1``.

        No-op unless the flag is on. ``signed`` controls whether the
        overflow leg (``lhs == INT_MIN && rhs == -1``) is added — unsigned
        division cannot overflow, only its zero-divisor case is UB.
        """
        want_zero = self._ubsan_enabled("integer-divide-by-zero")
        want_ovf = signed and self._ubsan_enabled("signed-integer-overflow")
        if not (want_zero or want_ovf):
            return
        ty = rhs.type
        if not isinstance(ty, ir.IntType):
            return
        b = self.builder
        cond = None
        if want_zero:
            cond = b.icmp_signed("==", rhs, ir.Constant(ty, 0), "ubsan.divz")
        if want_ovf:
            int_min = -(1 << (ty.width - 1))
            is_min = b.icmp_signed("==", lhs, ir.Constant(ty, int_min), "ubsan.dmin")
            is_neg1 = b.icmp_signed("==", rhs, ir.Constant(ty, -1), "ubsan.dm1")
            ovf = b.and_(is_min, is_neg1, "ubsan.dovf")
            cond = ovf if cond is None else b.or_(cond, ovf, "ubsan.divchk")
        if cond is None:
            return
        self._emit_ubsan_trap_branch(cond, kind="divrem")

    def _maybe_ubsan_guard_shift(self, lhs, rhs):
        """Guard a ``<<`` / ``>>`` against out-of-range / negative amounts.

        UB when the shift amount is negative or ``>=`` the bit width of the
        promoted left operand. This is keyed on width, not signedness (an
        unsigned shift by ``>= width`` is still UB). No-op unless enabled.
        """
        if not self._ubsan_enabled("shift-exponent"):
            return
        ty = rhs.type
        if not isinstance(ty, ir.IntType):
            return
        width = lhs.type.width if isinstance(lhs.type, ir.IntType) else ty.width
        b = self.builder
        # Unsigned compare of the amount against the width catches both the
        # negative case (wraps to a huge unsigned value) and the too-large
        # case in one predicate — this is exactly Clang's check.
        cond = b.icmp_unsigned(
            ">=", rhs, ir.Constant(ty, width), "ubsan.shamt"
        )
        self._emit_ubsan_trap_branch(cond, kind="shift")

    def _maybe_ubsan_guard_arith(self, lhs, rhs, op, *, signed):
        """Guard signed ``+ - *`` against overflow via the checked intrinsic.

        Reuses ``llvm.sadd/ssub/smul.with.overflow`` — the same detection the
        ``__builtin_*_overflow`` path already declares — and branches on the
        overflow flag. Unsigned arithmetic is well-defined modular wrap and is
        never guarded by the ``undefined`` set. No-op unless enabled.
        """
        if not signed or not self._ubsan_enabled("signed-integer-overflow"):
            return
        ty = lhs.type
        if not isinstance(ty, ir.IntType) or not isinstance(rhs.type, ir.IntType):
            return
        prefix = {"+": "sadd", "-": "ssub", "*": "smul"}.get(op)
        if prefix is None:
            return
        struct_ty = ir.LiteralStructType([ty, ir.IntType(1)])
        intrinsic = self._get_or_declare_intrinsic(
            f"llvm.{prefix}.with.overflow.i{ty.width}", struct_ty, [ty, ty]
        )
        agg = self.builder.call(intrinsic, [lhs, rhs], "ubsan.ovf")
        flag = self.builder.extract_value(agg, 1, "ubsan.ovfflag")
        self._emit_ubsan_trap_branch(flag, kind="arith")

    def set_target_text(self, triple, data_layout_text):
        """Set the module header from strings, with no LLVM handle.

        This is the self-backend path: the triple and the layout are only ever
        written back into the emitted IR text, and the one consumer of a real
        ``TargetData`` (the SSA pointer-difference lowering) already falls back
        when it is absent.
        """
        triple = c_target_triple(triple)
        if self._pass_ctx is not None and self._pass_ctx.target_triple != triple:
            self._pass_ctx.clear_ssa_artifacts(reason="C target ABI changed")
            self._pass_ctx.target_triple = triple
        self.module.triple = triple
        self.module.data_layout = data_layout_text
        self._target_data = None

    def set_target_machine(self, triple, target_machine):
        self.set_target_text(triple, str(target_machine.target_data))
        self._target_data = target_machine.target_data

    def _apply_aarch64_branch_protection_attributes(self) -> None:
        triple = str(self.module.triple or "")
        if not (triple.startswith("arm64-") or triple.startswith("aarch64-")):
            return
        for function in self.module.functions:
            if not getattr(function, "blocks", None):
                continue
            for attribute in _AARCH64_BRANCH_PROTECTION_ATTRS:
                add_raw_function_attribute(function, attribute)

    def define(self, name, val):
        self.env[name] = val

    def _record_decl_ast_type(self, name, node_type):
        if name:
            self._decl_ast_types[name] = node_type

    def _lookup_decl_ast_type(self, name):
        return self._decl_ast_types.get(name)

    def _record_typedef_ast_type(self, name, node_type):
        if name:
            self._typedef_ast_types[name] = node_type

    def _lookup_typedef_ast_type(self, name):
        return self._typedef_ast_types.get(name)

    @staticmethod
    def _sanitize_translation_unit_name(name):
        if not name:
            return None
        return re.sub(r"\W+", "_", name)

    @staticmethod
    def _tag_type_key(name):
        return f"__struct_{name}"

    @staticmethod
    def _enum_tag_key(name):
        return f"__enum_{name}"

    def _next_anon_struct_name(self, kind):
        self._anon_type_counter += 1
        return (
            f"__pcc_{self._aggregate_namespace}_{kind}_{self._anon_type_counter}"
        )

    def _aggregate_type_name(self, kind, name=None, scope_id=None):
        if name == AARCH64_RESULT_ADDRESS_TAG:
            return "pcc.c.aarch64.result_address"  # The backend passes it in x8.
        if name:
            active_scope_id = (
                self._current_scope_id if scope_id is None else scope_id
            )
            return (
                f"__pcc_{self._aggregate_namespace}_{kind}_{active_scope_id}_{name}"
            )
        return self._next_anon_struct_name(kind)

    def _identified_aggregate_type(self, kind, name, body):
        aggregate_type = self.module.context.get_identified_type(
            self._aggregate_type_name(kind, name)
        )
        if aggregate_type.is_opaque:
            from pcc.ir.compat import set_struct_body
            set_struct_body(aggregate_type, body)
        return aggregate_type

    def _is_file_scope_static(self, storage=None):
        return (
            self.translation_unit_name
            and self.in_global
            and storage
            and "static" in storage
        )

    def _has_internal_inline_linkage(self, storage=None, funcspec=None):
        return (
            self.translation_unit_name
            and self.in_global
            and funcspec
            and "inline" in funcspec
            and not storage
        )

    def _file_scope_symbol_name(self, name, storage=None, funcspec=None, linkage=None):
        if linkage == "internal" or self._is_file_scope_static(storage) or self._has_internal_inline_linkage(storage, funcspec):
            return f"__pcc_internal_{self.translation_unit_name}_{name}"
        return name

    def _static_local_symbol_name(self, decl):
        """One symbol per declaration: sibling scopes may reuse the name."""
        base = f"__static_{self.function.name}_{decl.name}"
        if self.translation_unit_name:
            base = f"__static_{self.translation_unit_name}_{self.function.name}_{decl.name}"
        candidate = base
        ordinal = 1
        while self._static_local_owners.setdefault(candidate, decl) is not decl:
            ordinal += 1
            candidate = f"{base}__scope{ordinal}"
        return candidate

    def _create_bound_global(
        self, bind_name, ir_type, symbol_name=None, external=False, storage=None
    ):
        actual_name = symbol_name or bind_name
        gv = self.module.globals.get(actual_name)
        if gv is None:
            gv = ir.GlobalVariable(self.module, ir_type, actual_name)
        if is_thread_local_storage(storage):
            gv.storage_class = "thread_local"
        if self._is_file_scope_static(storage):
            gv.linkage = "internal"
        elif not external and getattr(gv, "initializer", None) is None:
            gv.initializer = ir.Constant(ir_type, None)
        self.define(bind_name, (ir_type, gv))
        return gv

    def _decl_linkage(self, storage=None, funcspec=None, existing_state=None):
        if storage and "static" in storage:
            return "internal"
        if self._has_internal_inline_linkage(storage, funcspec):
            return "internal"
        if existing_state is not None:
            return existing_state.linkage
        return "external"

    def _effective_file_scope_symbol_name(
        self, name, storage=None, funcspec=None, existing_state=None, linkage=None
    ):
        if linkage is None:
            linkage = self._decl_linkage(
                storage, funcspec=funcspec, existing_state=existing_state
            )
        if linkage == "internal":
            if existing_state is not None and existing_state.linkage == "internal":
                return existing_state.symbol_name
            if (
                isinstance(existing_state, FileScopeFunctionState)
                and existing_state.implicit
                and not existing_state.defined
            ):
                # The prior record is a fabricated use, not a declaration, and
                # its call sites already spell this name. Settling the real
                # definition under that same name keeps them bound; mangling
                # here left them referencing an undefined external symbol
                # (py_obj.c's pcc_gc_store_plan_commit_locked_impl).
                return existing_state.symbol_name
            return self._file_scope_symbol_name(
                name, storage=storage, funcspec=funcspec, linkage=linkage
            )
        if existing_state is not None and existing_state.linkage == "internal":
            return existing_state.symbol_name
        return name

    def _file_scope_object_definition_kind(self, storage=None, has_initializer=False):
        if storage and "extern" in storage and not has_initializer:
            return "extern"
        if has_initializer:
            return "definition"
        return "tentative"

    def _is_incomplete_array_ir_type(self, ir_type):
        return isinstance(ir_type, ir.ArrayType) and ir_type.count == 0

    def _are_compatible_object_ir_types(self, existing_ir_type, new_ir_type):
        if str(existing_ir_type) == str(new_ir_type):
            return True
        if not (
            isinstance(existing_ir_type, ir.ArrayType)
            and isinstance(new_ir_type, ir.ArrayType)
        ):
            return False
        if str(existing_ir_type.element) != str(new_ir_type.element):
            return False
        return (
            existing_ir_type.count == 0
            or new_ir_type.count == 0
            or existing_ir_type.count == new_ir_type.count
        )

    def _merge_object_ir_types(self, existing_ir_type, new_ir_type):
        if self._is_incomplete_array_ir_type(existing_ir_type) and not self._is_incomplete_array_ir_type(new_ir_type):
            return new_ir_type
        return existing_ir_type

    def _preferred_file_scope_object_ir_type(self, name, ir_type):
        future_ir_type = self._future_file_scope_object_ir_types.get(name)
        if future_ir_type is None:
            return ir_type
        if not self._are_compatible_object_ir_types(ir_type, future_ir_type):
            return ir_type
        return self._merge_object_ir_types(ir_type, future_ir_type)

    def _preferred_file_scope_function_ir_type(self, name, function_type, has_prototype):
        if has_prototype:
            return function_type
        future_type = self._future_file_scope_function_ir_types.get(name)
        if future_type is None:
            return function_type
        if str(function_type.return_type) != str(future_type.return_type):
            return function_type
        return future_type

    def _prepare_file_scope_object(self, name, ir_type, storage=None, has_initializer=False):
        if not self.in_global or name is None:
            return None, True
        if name in self._file_scope_function_states:
            raise SemanticError(f"'{name}' redeclared as object after function declaration")
        ir_type = self._preferred_file_scope_object_ir_type(name, ir_type)

        type_key = str(ir_type)
        definition_kind = self._file_scope_object_definition_kind(
            storage, has_initializer
        )
        if name in self._asm_labeled_objects and definition_kind != "extern":
            raise CodegenError(f"'{name}' has an asm label; defining it in the same translation unit "
                               "is not implemented")
        thread_local = is_thread_local_storage(storage)
        state = self._file_scope_object_states.get(name)
        linkage = self._decl_linkage(storage, existing_state=state)
        symbol_name = self._effective_file_scope_symbol_name(
            name, storage=storage, existing_state=state
        )

        if state is None:
            state = FileScopeObjectState(
                type_key=type_key,
                linkage=linkage,
                definition_kind=definition_kind,
                symbol_name=symbol_name,
                ir_type=ir_type,
                thread_local=thread_local,
            )
            self._file_scope_object_states[name] = state
            if definition_kind == "extern":
                self._record_extern_global(name, ir_type, storage=storage)
                return None, False
            gv = self._create_bound_global(
                name, ir_type, symbol_name=symbol_name, storage=storage
            )
            return gv, True

        if state.thread_local != thread_local:
            raise SemanticError(f"conflicting thread-local storage for global '{name}'")
        if not self._are_compatible_object_ir_types(state.ir_type, ir_type):
            raise SemanticError(f"conflicting types for global '{name}'")
        merged_ir_type = self._merge_object_ir_types(state.ir_type, ir_type)
        state.ir_type = merged_ir_type
        state.type_key = str(merged_ir_type)
        if state.linkage != linkage:
            raise SemanticError(f"conflicting linkage for global '{name}'")
        if state.symbol_name != symbol_name:
            raise SemanticError(f"conflicting symbol binding for global '{name}'")

        existing = self.module.globals.get(self._asm_labeled_objects.get(name, symbol_name))
        if definition_kind == "extern":
            if existing is not None:
                self.define(name, (merged_ir_type, existing))
            else:
                self._record_extern_global(name, merged_ir_type, storage=storage)
            return None, False

        if existing is None:
            gv = self._create_bound_global(
                name, ir_type, symbol_name=symbol_name, storage=storage
            )
        else:
            gv = existing
            if definition_kind != "extern":
                try:
                    if self._is_file_scope_static(storage):
                        gv.linkage = "internal"
                    elif getattr(gv, "linkage", "") == "external":
                        gv.linkage = ""
                except Exception:
                    pass
            self.define(name, (ir_type, gv))

        if state.definition_kind == "definition":
            if definition_kind == "definition":
                raise SemanticError(f"redefinition of global '{name}'")
            return gv, False

        if state.definition_kind == "tentative":
            if definition_kind == "definition":
                state.definition_kind = "definition"
                return gv, True
            return gv, False

        state.definition_kind = definition_kind
        return gv, True

    def _register_file_scope_function(
        self, name, function_type, storage=None, funcspec=None, is_definition=False
    ):
        if not self.in_global or name is None:
            return
        if name in self._file_scope_object_states:
            raise SemanticError(f"'{name}' redeclared as function after object declaration")

        type_key = str(function_type)
        state = self._file_scope_function_states.get(name)
        linkage = self._decl_linkage(storage, funcspec=funcspec, existing_state=state)
        symbol_name = self._effective_file_scope_symbol_name(
            name,
            storage=storage,
            funcspec=funcspec,
            existing_state=state,
            linkage=linkage,
        )
        if name in self._asm_labeled_functions:
            if is_definition or linkage != "external":
                raise CodegenError(f"'{name}' has an asm label; defining it in this translation unit "
                                   "is not implemented")
            symbol_name = self._asm_labeled_functions[name]
            existing = self.module.globals.get(symbol_name)
            if existing is not None and (
                not isinstance(existing, ir.Function)
                or not self._are_compatible_function_ir_types(existing.function_type, function_type)
            ):
                raise CodegenError(f"conflicting function types for asm label on '{name}'")

        if state is None:
            self._file_scope_function_states[name] = FileScopeFunctionState(
                type_key=type_key,
                function_type=function_type,
                linkage=linkage,
                defined=is_definition,
                symbol_name=symbol_name,
            )
            return symbol_name

        if (
            is_definition
            and self._is_no_prototype_function_ir_type(function_type)
            and isinstance(state.function_type, ir.FunctionType)
            and len(getattr(state.function_type, "args", ())) > 0
        ):
            raise SemanticError(f"conflicting types for function '{name}'")

        if not self._are_compatible_function_ir_types(
            state.function_type, function_type
        ):
            raise SemanticError(f"conflicting types for function '{name}'")
        merged_function_type = self._merge_function_ir_types(
            state.function_type, function_type
        )
        state.function_type = merged_function_type
        state.type_key = str(merged_function_type)
        if state.linkage != linkage:
            # An implicit record is a *use* with no linkage intent -- the
            # ``extern`` above is what C forces an implicit declaration to
            # assume, not something the source said. pcc's own C inliner
            # lowers a wrapper body at an earlier call site, so a `static`
            # helper defined further down the file can be used before its
            # declaration is reached; treating the fabricated `extern` as
            # binding rejected translation units that cc compiles cleanly
            # (py_obj.c's pcc_gc_store_plan_commit_locked_impl, which broke
            # every pcc-C runtime archive build). Only the fabricated record
            # is settled: the symbol name is kept so references already
            # emitted stay bound, and a real declaration that preceded the
            # definition still conflicts because it clears ``implicit``
            # below before the definition is seen.
            if state.implicit and not state.defined:
                state.linkage = linkage
                state.symbol_name = symbol_name
            else:
                raise SemanticError(f"conflicting linkage for function '{name}'")
        # The source has now spoken about this name; any later linkage change
        # is a real conflict, not a fabricated use to settle.
        state.implicit = False
        if state.symbol_name != symbol_name:
            raise SemanticError(f"conflicting symbol binding for function '{name}'")
        if is_definition:
            if state.defined:
                raise SemanticError(f"redefinition of function '{name}'")
            state.defined = True
        return state.symbol_name

    @staticmethod
    def _function_arg_types_match(lhs_args, rhs_args):
        if len(lhs_args) != len(rhs_args):
            return False
        return all(str(lhs) == str(rhs) for lhs, rhs in zip(lhs_args, rhs_args))

    @staticmethod
    def _is_no_prototype_function_ir_type(function_type):
        return (
            isinstance(function_type, ir.FunctionType)
            and bool(getattr(function_type, "var_arg", False))
            and len(getattr(function_type, "args", ())) == 0
        )

    @classmethod
    def _are_compatible_function_ir_types(cls, existing_type, new_type):
        if str(existing_type.return_type) != str(new_type.return_type):
            return False

        existing_no_proto = cls._is_no_prototype_function_ir_type(existing_type)
        new_no_proto = cls._is_no_prototype_function_ir_type(new_type)
        if existing_no_proto and new_no_proto:
            return True
        if existing_no_proto or new_no_proto:
            concrete = new_type if existing_no_proto else existing_type
            return not bool(getattr(concrete, "var_arg", False))

        if bool(getattr(existing_type, "var_arg", False)) != bool(
            getattr(new_type, "var_arg", False)
        ):
            return False
        return cls._function_arg_types_match(existing_type.args, new_type.args)

    @classmethod
    def _merge_function_ir_types(cls, existing_type, new_type):
        if cls._is_no_prototype_function_ir_type(
            existing_type
        ) and not cls._is_no_prototype_function_ir_type(new_type):
            return new_type
        return existing_type

    def external_definitions(self):
        defs = []
        for name, state in self._file_scope_function_states.items():
            if state.linkage == "external" and state.defined:
                function = self.module.globals.get(state.symbol_name)
                # Match definition_linkage_from_ir for both GNU weak and
                # C++ external ODR functions before the cross-unit check.
                weak = isinstance(function, ir.Function) and function.linkage in ("weak", "weak_odr")
                defs.append(("weak function" if weak else "function", state.symbol_name, name))
        for name, state in self._file_scope_object_states.items():
            if (
                state.linkage == "external"
                and state.definition_kind in ("tentative", "definition")
            ):
                obj = self.module.globals.get(state.symbol_name)
                weak = isinstance(obj, ir.GlobalVariable) and obj.linkage in ("weak", "weak_odr")
                defs.append(("weak object" if weak else "object", state.symbol_name, name))
        return defs

    def _is_global_extern_decl(self, node):
        return (
            self.in_global
            and node.init is None
            and node.storage
            and "extern" in node.storage
            and not isinstance(node.type, c_ast.FuncDecl)
            and node.name is not None
        )

    def _extern_decl_ir_type(self, name, node_type):
        if isinstance(node_type, c_ast.ArrayDecl):
            ir_type = self._build_array_ir_type(node_type)
        else:
            ir_type = self._resolve_ast_type(node_type)
        return self._preferred_file_scope_object_ir_type(name, ir_type)

    def _static_local_ir_type(self, node_type, init_node=None):
        if isinstance(node_type, c_ast.ArrayDecl):
            return self._build_array_ir_type(node_type, init_node=init_node)
        return self._resolve_ast_type(node_type)

    def _collect_file_scope_object_ir_types(self, ext_nodes):
        merged_types = {}
        defined_names = set()
        for ext in ext_nodes:
            if not (
                isinstance(ext, c_ast.Decl)
                and ext.name is not None
                and not isinstance(ext.type, c_ast.FuncDecl)
            ):
                continue
            if ext.init is not None or "extern" not in (ext.storage or []):
                defined_names.add(ext.name)
            try:
                if isinstance(ext.type, c_ast.ArrayDecl):
                    ir_type = self._build_array_ir_type(ext.type, init_node=ext.init)
                else:
                    ir_type = self._resolve_ast_type(ext.type)
            except Exception:
                # A type this pass cannot resolve is reported where it is used.
                continue
            existing_ir_type = merged_types.get(ext.name)
            if existing_ir_type is None:
                merged_types[ext.name] = ir_type
                continue
            if self._are_compatible_object_ir_types(existing_ir_type, ir_type):
                merged_types[ext.name] = self._merge_object_ir_types(
                    existing_ir_type, ir_type
                )
        self._future_file_scope_object_ir_types = merged_types
        self._defined_file_scope_object_names = defined_names

    def _collect_file_scope_function_ir_types(self, ext_nodes):
        future_types = {}
        for ext in ext_nodes:
            decl = None
            if isinstance(ext, c_ast.FuncDef):
                decl = ext.decl
            elif isinstance(ext, c_ast.Decl) and isinstance(ext.type, c_ast.FuncDecl):
                decl = ext
            if decl is None or decl.name is None:
                continue
            if getattr(decl.type, "args", None) is None:
                continue
            try:
                if isinstance(ext, c_ast.FuncDef):
                    function_type, _ = self._build_future_funcdef_ir_type(ext)
                else:
                    function_type, _ = self._build_function_ir_type(decl.type)
            except Exception:
                # Likewise.
                continue
            future_types[decl.name] = function_type
        self._future_file_scope_function_ir_types = future_types

    def _record_extern_global(self, name, ir_type, storage=None):
        ir_type = self._preferred_file_scope_object_ir_type(name, ir_type)
        symbol = self._asm_labeled_objects.get(name) if self.in_global else None
        if symbol is None:
            symbol = self._external_object_symbol_name(
                self._file_scope_symbol_name(name, storage), ir_type, storage
            )
        self.define(
            name,
            (
                ir_type,
                ExternGlobalRef(symbol, ir_type, is_thread_local_storage(storage)),
            ),
        )

    def _asm_label_symbol(self, label):
        """The IR global name whose assembler symbol is exactly ``label``.

        Always the backends' raw marker, never a C-level name: a label that
        spells a C object's symbol ("_x" on Mach-O) then names the same
        assembler symbol as that object, as with clang, instead of rebinding
        its IR global.
        """
        if not re.fullmatch(r"[A-Za-z_.$][A-Za-z0-9_.$]*", label):
            raise CodegenError(f"asm label {label!r} is not a simple assembler symbol")
        from pcc.backend.self_backend_parse import RAW_SYMBOL_PREFIX
        return RAW_SYMBOL_PREFIX + label

    def _bind_asm_label(self, node, label):
        """Bind a direct file-scope extern object or external function declaration.

        Later declarations must retain the assembler symbol. Definitions and
        labels after an unlabeled declaration remain explicit gaps.
        """
        name = node.name
        if not self.in_global or name is None:
            raise CodegenError("asm labels are implemented only on file-scope extern object or external function declarations")
        symbol = self._asm_label_symbol(label)
        function = isinstance(node.type, c_ast.FuncDecl)
        if function and ("static" in (node.storage or ()) or node.funcspec):
            raise CodegenError("asm labels require an external function declaration")
        labels = self._asm_labeled_functions if function else self._asm_labeled_objects
        states = self._file_scope_function_states if function else self._file_scope_object_states
        previous = labels.get(name)
        if previous is not None and previous != symbol:
            raise CodegenError(f"conflicting asm labels for '{name}'")
        if previous is None and name in states:
            raise CodegenError(f"asm label on '{name}' after a declaration without it is not implemented")
        labels[name] = symbol

    def _mark_unsigned(self, binding):
        """Mark a concrete IR binding as having unsigned type."""
        if binding is not None:
            try:
                binding._pcc_unsigned_binding = True
            except (AttributeError, TypeError):
                self._unsigned_bindings.add(binding)

    def _mark_unsigned_pointee(self, binding):
        """Mark a pointer/array binding that leads to an unsigned scalar."""
        if binding is not None:
            try:
                binding._pcc_unsigned_pointee_binding = True
            except (AttributeError, TypeError):
                self._unsigned_pointee_bindings.add(binding)

    def _mark_unsigned_return(self, binding):
        """Mark a function or function-pointer binding with unsigned return.

        For a pointer result this describes the scalar that the pointer leads to.
        """
        if binding is not None:
            if isinstance(binding, ir.Function) and isinstance(binding.return_value.type, ir.IntType):
                # Integer IR widths do not encode the source's signedness.
                # Keep it at the producer for typed native evaluation too.
                binding.attributes.add('"pcc-c-unsigned-return"')
            try:
                binding._pcc_unsigned_return_binding = True
            except (AttributeError, TypeError):
                self._unsigned_return_bindings.add(binding)

    def _mark_declared_signedness(self, binding, decl_type):
        """Record how the declared C type reads what ``binding`` stores."""
        if self._is_unsigned_scalar_decl_type(decl_type):
            self._mark_unsigned(binding)
        if self._has_unsigned_scalar_pointee(decl_type):
            self._mark_unsigned_pointee(binding)
        if isinstance(decl_type, c_ast.PtrDecl) and self._func_decl_returns_unsigned(decl_type.type):
            self._mark_unsigned_return(binding)

    def _is_unsigned_val(self, val):
        """Check if a value should use unsigned operations."""
        # C _Bool values are always 0 or 1, including after loads, calls and
        # explicit casts whose declaration tags clear unsigned metadata. A
        # signed i1 extension/conversion would turn true into -1 instead.
        return (
            isinstance(getattr(val, "type", None), ir.IntType)
            and val.type.width == 1
        ) or getattr(val, "_is_unsigned", False)

    def _is_unsigned_binding(self, binding):
        return binding is not None and (
            getattr(binding, "_pcc_unsigned_binding", False)
            or binding in self._unsigned_bindings
        )

    def _is_unsigned_pointee_binding(self, binding):
        return binding is not None and (
            getattr(binding, "_pcc_unsigned_pointee_binding", False)
            or binding in self._unsigned_pointee_bindings
        )

    def _is_unsigned_return_binding(self, binding):
        return binding is not None and (
            getattr(binding, "_pcc_unsigned_return_binding", False)
            or binding in self._unsigned_return_bindings
        )

    def _propagate_binding_tags(self, value, binding):
        """Copy signedness-related metadata from a binding to a produced value."""
        if self._is_unsigned_binding(binding):
            self._tag_unsigned(value)
        if self._is_unsigned_pointee_binding(binding):
            self._tag_unsigned_pointee(value)
        if self._is_unsigned_return_binding(binding):
            self._tag_unsigned_return(value)
        return value

    def _mark_vla_binding(self, binding, element_count=None):
        if binding is not None:
            try:
                binding._pcc_vla_binding = True
            except (AttributeError, TypeError):
                self._vla_bindings.add(binding)
            if element_count is not None:
                try:
                    binding._pcc_vla_element_count = element_count
                except (AttributeError, TypeError):
                    self._vla_element_counts[binding] = element_count

    def _vla_byte_size(self, binding):
        """``sizeof`` of a VLA binding, evaluated at run time (C99 6.5.3.4p2)."""
        element_count = getattr(binding, "_pcc_vla_element_count", None)
        if element_count is None:
            element_count = self._vla_element_counts.get(binding)
        if element_count is None:
            return None
        element_size = self._ir_type_size(binding.type.pointee)
        return self.builder.mul(
            element_count, ir.Constant(int64_t, element_size), name="vlasizeof"
        )

    def _is_vla_binding(self, binding):
        return binding is not None and (
            getattr(binding, "_pcc_vla_binding", False)
            or binding in self._vla_bindings
        )

    def _collect_function_label_names(self, node):
        labels = []

        def visit(current):
            if current is None:
                return
            if isinstance(current, c_ast.Switch):
                visit(current.cond)
                return
            if isinstance(current, c_ast.Label):
                labels.append(current.name)
                visit(current.stmt)
                return
            for _child_name, child in current.children():
                if isinstance(child, list):
                    for item in child:
                        visit(item)
                else:
                    visit(child)

        visit(node)
        ordered = []
        seen = set()
        for name in labels:
            if name in seen:
                continue
            seen.add(name)
            ordered.append(name)
        return ordered

    def _label_address_constant(self, label_name, ptr_type=voidptr_t):
        tag = self._label_value_tags.get(label_name)
        if tag is None:
            raise SemanticError(f"unknown label '{label_name}'")
        return ir.Constant(int64_t, tag).inttoptr(ptr_type)

    def _ensure_label_block(self, label_name):
        block_name = f"label_{label_name}"
        if block_name in self._labels:
            return self._labels[block_name]
        block = self.builder.function.append_basic_block(block_name)
        self._labels[block_name] = block
        return block

    def _tag_unsigned(self, val):
        """Tag an IR value as unsigned."""
        try:
            val._is_unsigned = True
        except (AttributeError, TypeError):
            pass
        return val

    def _clear_unsigned(self, val):
        """Clear unsigned metadata from an IR value."""
        try:
            val._is_unsigned = False
        except (AttributeError, TypeError):
            pass
        return val

    def _tag_unsigned_pointee(self, val):
        try:
            val._pcc_unsigned_pointee = True
        except (AttributeError, TypeError):
            pass
        return val

    def _is_unsigned_pointee(self, val):
        return getattr(val, "_pcc_unsigned_pointee", False)

    def _tag_unsigned_loaded_value(self, val):
        # Loading through a pointer chain preserves the base C pointee's
        # unsignedness until a scalar is actually read. Pointer signedness
        # itself is not that promise.
        if isinstance(val.type, ir.PointerType):
            return self._tag_unsigned_pointee(val)
        return self._tag_unsigned(val)

    def _view_as_type_of(self, target, value):
        """`value` with the C type of `target`, which has the same IR type.

        The result is a new value when the signedness differs, so that the
        operand keeps its own type.
        """
        if value.type != target.type:
            return value
        if isinstance(value.type, ir.IntType) and value.type.width > 1:
            unsigned = self._is_unsigned_val(target)
            if (unsigned == self._is_unsigned_val(value)
                    and self._integer_precision(target) == self._integer_precision(value)):
                return value
            view = self.builder.add(value, ir.Constant(value.type, 0), "assigned")
            return self._tag_unsigned(view) if unsigned else self._clear_unsigned(view)
        if isinstance(value.type, ir.PointerType):
            unsigned = self._is_unsigned_pointee(target)
            if unsigned == self._is_unsigned_pointee(value):
                return value
            view = self.builder.gep(value, [ir.Constant(int64_t, 0)], name="assigned")
            view._pcc_unsigned_pointee = unsigned
            return view
        return value

    def _offset_pointer(self, pointer, index, name):
        """`pointer + index`, which leads to the same C type as `pointer`."""
        result = self.builder.gep(pointer, [index], name=name)
        if self._is_unsigned_pointee(pointer):
            self._tag_unsigned_pointee(result)
        if self._is_unsigned_return(pointer):
            self._tag_unsigned_return(result)
        return result

    def _tag_unsigned_return(self, val):
        try:
            val._pcc_unsigned_return = True
        except (AttributeError, TypeError):
            pass
        return val

    def _is_unsigned_return(self, val):
        return getattr(val, "_pcc_unsigned_return", False)

    def _set_expr_ir_type(self, node, ir_type):
        if node is not None:
            self._expr_ir_types[id(node)] = ir_type

    def _get_expr_ir_type(self, node, default=None):
        if node is None:
            return default
        return self._expr_ir_types.get(id(node), getattr(node, "ir_type", default))

    def _int_to_float(self, val, target_type):
        folded = convert_number(val, target_type, self._is_unsigned_val(val))
        if folded is not None:
            return folded
        if self._is_unsigned_val(val):
            return self.builder.uitofp(val, target_type)
        return self.builder.sitofp(val, target_type)

    def _apply_integer_target_signedness(self, val, target_unsigned):
        if not isinstance(getattr(val, "type", None), ir.IntType):
            return val
        if target_unsigned is True:
            return self._tag_unsigned(val)
        if target_unsigned is False:
            return self._clear_unsigned(val)
        return val

    def _convert_int_value(self, val, target_type, result_unsigned=None):
        if isinstance(target_type, ir.IntType) and target_type.width == 1:
            return self._tag_unsigned(self._to_bool(val))
        if not (
            isinstance(getattr(val, "type", None), ir.IntType)
            and isinstance(target_type, ir.IntType)
        ):
            return self._implicit_convert(val, target_type)

        source_unsigned = self._is_unsigned_val(val)
        if val.type.width < target_type.width:
            if source_unsigned:
                result = self.builder.zext(val, target_type)
            else:
                result = self.builder.sext(val, target_type)
        elif val.type.width > target_type.width:
            result = self.builder.trunc(val, target_type)
        else:
            result = val

        if result_unsigned is None:
            result_unsigned = source_unsigned
        elif result_unsigned != source_unsigned and result is val:
            # Signedness is semantic metadata on an otherwise identical LLVM
            # integer type. Do not retag the original SSA value: it may be
            # reused by a later expression under its declared signedness.
            result = self.builder.or_(
                val,
                ir.Constant(target_type, 0),
                name="int.signcast",
            )
        if result_unsigned:
            return self._tag_unsigned(result)
        return self._clear_unsigned(result)

    def _integer_promotion(self, val):
        if not isinstance(getattr(val, "type", None), ir.IntType):
            return val
        if val.type.width == 1:
            return self._clear_unsigned(self.builder.zext(val, int32_t))
        if val.type.width < int32_t.width:
            return self._convert_int_value(val, int32_t, result_unsigned=False)
        return val

    def _integer_promotion_ir_type(self, ir_type):
        if not isinstance(ir_type, ir.IntType):
            return ir_type
        if ir_type.width < int32_t.width:
            return int32_t
        return ir_type

    def _usual_arithmetic_conversion_ir_type(self, lhs_type, rhs_type):
        lhs_type = self._integer_promotion_ir_type(lhs_type)
        rhs_type = self._integer_promotion_ir_type(rhs_type)

        if is_vector_ir_type(lhs_type) or is_vector_ir_type(rhs_type):
            return self._vector_result_type("+", lhs_type, rhs_type)
        if _is_complex_ir_type(lhs_type) or _is_complex_ir_type(rhs_type):
            return self._complex_common_type(lhs_type, rhs_type)
        if self._is_floating_ir_type(lhs_type) or self._is_floating_ir_type(rhs_type):
            if self._is_floating_ir_type(lhs_type) and self._is_floating_ir_type(
                rhs_type
            ):
                return self._common_float_type(lhs_type, rhs_type)
            return lhs_type if self._is_floating_ir_type(lhs_type) else rhs_type

        if isinstance(lhs_type, ir.IntType) and isinstance(rhs_type, ir.IntType):
            decision = _decide_usual_integer_conversion(
                lhs_type.width,
                False,
                rhs_type.width,
                False,
            )
            return lhs_type if decision.source == "lhs" else rhs_type

        return lhs_type

    def _decay_ir_type(self, ir_type):
        if isinstance(ir_type, (ir.ArrayType, UnevaluatedVLAType)):
            return ir.PointerType(ir_type.element)
        return ir_type

    def _integer_precision(self, value):
        return self._integer_precisions.get(value, value.type.width)

    def _integer_precision_result(self, value, precision, unsigned):
        """Keep GNU wide bit-field expression precision in a native carrier.

        The register/storage type remains a supported machine integer. Every
        arithmetic result is reduced before a subsequent conversion can widen
        it. Signed values are sign-extended; unsigned values are zero-extended.
        """
        if precision < value.type.width:
            if unsigned:
                value = self.builder.and_(value, ir.Constant(value.type,
                    (1 << precision) - 1), "bitfield.precision")
            else:
                shift = ir.Constant(value.type, value.type.width - precision)
                value = self.builder.ashr(self.builder.shl(value, shift), shift,
                    "bitfield.precision")
            self._integer_precisions[value] = precision
        elif self._integer_precision(value) != value.type.width:
            # A full-width conversion does not change the normalized bits,
            # but must not change the type of a reused operand.
            value = self.builder.or_(value, ir.Constant(value.type, 0), "bitfield.widen")
        return self._tag_unsigned(value) if unsigned else self._clear_unsigned(value)

    def _usual_arithmetic_conversion(self, lhs, rhs):
        lhs = self._integer_promotion(lhs)
        rhs = self._integer_promotion(rhs)

        lhs_unsigned = self._is_unsigned_val(lhs)
        rhs_unsigned = self._is_unsigned_val(rhs)
        lhs_width = self._integer_precision(lhs)
        rhs_width = self._integer_precision(rhs)

        decision = _decide_usual_integer_conversion(
            lhs_width,
            lhs_unsigned,
            rhs_width,
            rhs_unsigned,
        )
        target_type = lhs.type if decision.source == "lhs" else rhs.type
        result_unsigned = decision.is_unsigned

        lhs = self._convert_int_value(lhs, target_type, result_unsigned)
        rhs = self._convert_int_value(rhs, target_type, result_unsigned)
        if lhs_width != target_type.width or rhs_width != target_type.width:
            # Only the logical nonstandard width changes the arithmetic;
            # normalize a signed-to-unsigned conversion as well.
            if self._integer_precision(lhs) != decision.target_order:
                lhs = self._integer_precision_result(lhs, decision.target_order, result_unsigned)
            if self._integer_precision(rhs) != decision.target_order:
                rhs = self._integer_precision_result(rhs, decision.target_order, result_unsigned)
        return lhs, rhs, result_unsigned

    def _shift_operand_conversion(self, lhs, rhs):
        lhs = self._integer_promotion(lhs)
        rhs = self._integer_promotion(rhs)
        if lhs.type != rhs.type:
            rhs = self._convert_int_value(
                rhs, lhs.type, result_unsigned=self._is_unsigned_val(rhs)
            )
        return lhs, rhs, self._is_unsigned_val(lhs)

    def _is_floating_ir_type(self, ir_type):
        if isinstance(ir_type, (ir.HalfType, ir.FloatType, ir.DoubleType)):
            return True
        return isinstance(ir_type, ir.X86FP80Type) and is_x86_64_linux_triple(str(self.module.triple))

    def _common_float_type(self, lhs_type, rhs_type):
        if isinstance(lhs_type, ir.X86FP80Type):
            return lhs_type
        if isinstance(rhs_type, ir.X86FP80Type):
            return rhs_type
        if isinstance(lhs_type, ir.DoubleType) or isinstance(rhs_type, ir.DoubleType):
            return _double
        if isinstance(lhs_type, ir.FloatType) or isinstance(rhs_type, ir.FloatType):
            return _float
        return ir.HalfType()

    def _parse_float_constant(self, raw):
        is_float32 = raw.endswith(("f", "F"))
        value = raw.rstrip("fFlL")
        if value.lower().startswith("0x") and "p" in value.lower():
            parsed = float.fromhex(value)
        else:
            parsed = float(value)
        if is_float32:
            try:
                return struct.unpack("!f", struct.pack("!f", parsed))[0]
            except OverflowError:
                return math.copysign(float("inf"), parsed)
        return parsed

    def _float_literal_ir_type(self, raw):
        if raw.endswith(("f", "F")):
            return _float
        if raw.endswith(("l", "L")):
            return self._get_ir_type(["long", "double"])
        return _double

    def _float_compare(self, op, lhs, rhs, name):
        if op == "!=":
            lhs_nan = self.builder.fcmp_unordered(
                "!=", lhs, lhs, name=f"{name}.lhsnan"
            )
            rhs_nan = self.builder.fcmp_unordered(
                "!=", rhs, rhs, name=f"{name}.rhsnan"
            )
            ordered_neq = self.builder.fcmp_ordered(
                "!=", lhs, rhs, name=f"{name}.orderedneq"
            )
            return self.builder.or_(
                self.builder.or_(lhs_nan, rhs_nan, name=f"{name}.unordered"),
                ordered_neq,
                name=name,
            )
        return self.builder.fcmp_ordered(op, lhs, rhs, name)

    def _build_fp_op(self, opname, lhs, rhs, name=""):
        """Emit floating-point arithmetic with FP contraction enabled.

        Clang enables contraction by default for local fused multiply-add
        opportunities. Preserving that hint lets LLVM form FMADD/FMLA where it
        is legal without switching the whole compiler to unsafe fast-math.
        """
        # Explicit dispatch — closed set. Avoids dynamic getattr for
        # self-host (see scripts/audit_selfhost.py).
        b = self.builder
        if opname == "fadd":   inst = b.fadd(lhs, rhs, name)
        elif opname == "fsub": inst = b.fsub(lhs, rhs, name)
        elif opname == "fmul": inst = b.fmul(lhs, rhs, name)
        elif opname == "fdiv": inst = b.fdiv(lhs, rhs, name)
        elif opname == "frem": inst = b.frem(lhs, rhs, name)
        else:
            raise ValueError(f"unknown fp op {opname!r}")
        if hasattr(inst, "flags") and "contract" not in inst.flags:
            inst.flags = list(inst.flags) + ["contract"]
        return inst

    def _fadd(self, lhs, rhs, name=""):
        return self._build_fp_op("fadd", lhs, rhs, name)

    def _fsub(self, lhs, rhs, name=""):
        return self._build_fp_op("fsub", lhs, rhs, name)

    def _fmul(self, lhs, rhs, name=""):
        return self._build_fp_op("fmul", lhs, rhs, name)

    def _fdiv(self, lhs, rhs, name=""):
        return self._build_fp_op("fdiv", lhs, rhs, name)

    def _frem(self, lhs, rhs, name=""):
        return self._build_fp_op("frem", lhs, rhs, name)

    def _ir_constant_from_value(self, ir_type, value):
        if isinstance(ir_type, ir.IntType):
            return ir.Constant(ir_type, int(value != 0 if ir_type.width == 1 else value))
        if self._is_floating_ir_type(ir_type):
            value = float(value)
            if isinstance(ir_type, ir.FloatType) and (
                math.isnan(value) or math.isinf(value)
            ):
                bits = struct.unpack(">I", struct.pack(">f", value))[0]
                return ir.Constant(ir.IntType(32), bits).bitcast(ir_type)
            if isinstance(ir_type, ir.DoubleType) and (
                math.isnan(value) or math.isinf(value)
            ):
                bits = struct.unpack(">Q", struct.pack(">d", value))[0]
                return ir.Constant(ir.IntType(64), bits).bitcast(ir_type)
            return ir.Constant(ir_type, value)
        return ir.Constant(ir_type, value)

    def _safe_global_var(self, ir_type, name, external=False):
        """Create or reuse a global variable, avoiding DuplicatedNameError."""
        existing = self.module.globals.get(name)
        if existing:
            if external:
                try:
                    existing.linkage = "external"
                except Exception:
                    pass
                try:
                    existing.initializer = None
                except Exception:
                    pass
            return existing
        try:
            gv = ir.GlobalVariable(self.module, ir_type, name)
            if external:
                try:
                    gv.linkage = "external"
                except Exception:
                    pass
            else:
                gv.initializer = ir.Constant(ir_type, None)
            return gv
        except Exception:
            gv = self.module.globals.get(name) or ir.GlobalVariable(
                self.module, ir_type, self.module.get_unique_name(name)
            )
            if external:
                try:
                    gv.linkage = "external"
                except Exception:
                    pass
                try:
                    gv.initializer = None
                except Exception:
                    pass
            elif getattr(gv, "initializer", None) is None:
                gv.initializer = ir.Constant(ir_type, None)
            return gv

    def _bind_local_extern_object(self, name, ir_type, storage=None):
        """Bind a block-scope extern object name without mutating file-scope storage.

        A local `extern int x;` inside a function should resolve to the visible
        file-scope object `x`, not retroactively turn a defined global into an
        undefined external declaration (gcc_torture scope-1.c).
        """
        state = self._file_scope_object_states.get(name)
        thread_local = is_thread_local_storage(storage)
        if state is not None:
            if state.thread_local != thread_local:
                raise SemanticError(f"conflicting thread-local storage for global '{name}'")
            bind_type = self._merge_object_ir_types(state.ir_type, ir_type)
            state.ir_type = bind_type
            state.type_key = str(bind_type)
            symbol_name = state.symbol_name
            if state.definition_kind == "extern":
                symbol_name = self._external_object_symbol_name(
                    symbol_name, bind_type, storage
                )
            existing = self.module.globals.get(symbol_name)
            if existing is None:
                existing = self._safe_global_var(
                    bind_type,
                    symbol_name,
                    external=(state.definition_kind == "extern"),
                )
                if thread_local:
                    existing.storage_class = "thread_local"
            self.define(name, (bind_type, existing))
            return

        symbol_name = self._external_object_symbol_name(name, ir_type, storage)
        existing = self.module.globals.get(symbol_name)
        if existing is None:
            existing = self._safe_global_var(ir_type, symbol_name, external=True)
            if thread_local:
                existing.storage_class = "thread_local"
        elif (getattr(existing, "storage_class", "") == "thread_local") != thread_local:
            raise SemanticError(f"conflicting thread-local storage for global '{name}'")
        self.define(name, (ir_type, existing))

    # External C globals lazily declared on first use.
    _EXTERN_GLOBAL_VARS = {
        "stdout": voidptr_t,
        "stderr": voidptr_t,
        "stdin": voidptr_t,
        "__stdoutp": voidptr_t,
        "__stderrp": voidptr_t,
        "__stdinp": voidptr_t,
        "errno": int32_t,
    }

    _DARWIN_STDIO_GLOBAL_SYMBOLS = {
        "stdin": "__stdinp", "stdout": "__stdoutp", "stderr": "__stderrp",
    }

    def _external_object_symbol_name(self, name, ir_type, storage=None):
        """Select the platform ABI for external standard-stream references.

        Explicit declarations and implicit libc bindings share this route.
        Translation-unit definitions and local storage keep their C identity;
        an extern declaration before a later definition must bind that object.
        The owned stdio header performs the usual Apple macro expansion first.
        """
        if (
            target_os_name(str(self.module.triple)) in ("darwin", "ios")
            and isinstance(ir_type, ir.PointerType)
            and not is_thread_local_storage(storage)
            and name not in self._defined_file_scope_object_names
        ):
            return self._DARWIN_STDIO_GLOBAL_SYMBOLS.get(name, name)
        return name

    def lookup(self, name):
        if not isinstance(name, str):
            name = name.name if hasattr(name, "name") else str(name)
        if name not in self.env:
            if name in LIBC_FUNCTIONS:
                self._declare_libc(name)
            elif name in self._EXTERN_GLOBAL_VARS:
                gv_type = self._EXTERN_GLOBAL_VARS[name]
                # These are C ABI names. Mach-O adds its underscore later.
                symbol = self._external_object_symbol_name(name, gv_type)
                gv = self._safe_global_var(gv_type, symbol, external=True)
                self.define(name, (gv_type, gv))
        try:
            stored = self.env[name]
        except KeyError:
            # Support implicit function declarations (C89/C99):
            # if the name is called as a function, auto-declare it as
            # int name(...) to match traditional C behavior.
            raise SemanticError(f"use of undeclared identifier '{name}'")
        if not (isinstance(stored, tuple) and len(stored) == 2):
            return stored
        valtype, binding = stored
        if isinstance(binding, ExternGlobalRef):
            gv = self._safe_global_var(
                binding.ir_type, binding.symbol_name, external=True
            )
            if binding.thread_local:
                gv.storage_class = "thread_local"
            self.define(name, (binding.ir_type, gv))
            return self.env[name]
        return valtype, binding

    def _library_builtin_call(self, node, callee):
        """Resolve ``__builtin_NAME`` to the library function NAME.

        GCC gives both the same meaning. Return the call and its callee; the
        checked form ``__builtin___NAME_chk`` loses its object size.
        """
        name = callee.removeprefix("__builtin_")
        checked = name.startswith("__") and name.endswith("_chk")
        if checked:
            name = name[2:-4]
        if (name not in LIBC_FUNCTIONS and name not in BUILTIN_LIBRARY_FUNCTIONS
                or checked and name not in CHECKED_BUILTIN_SIZE_ARGUMENTS):
            return node, callee
        if name not in self.env and name not in LIBC_FUNCTIONS:
            self._declare_libc(name, BUILTIN_LIBRARY_FUNCTIONS[name])
        if not isinstance(self.lookup(name)[1], ir.Function):
            raise CodegenError(f"{node.coord}: {callee} is hidden by an object named {name}")
        if checked:
            sizes = CHECKED_BUILTIN_SIZE_ARGUMENTS[name]
            arguments = node.args.exprs if node.args else []
            if len(arguments) <= max(sizes):
                raise SemanticError(f"{node.coord}: too few arguments to {callee}")
            node = c_ast.FuncCall(
                c_ast.ID(name, node.name.coord),
                c_ast.ExprList([argument for index, argument in enumerate(arguments)
                                if index not in sizes], node.args.coord),
                node.coord,
            )
        return node, name

    def _declare_libc(self, name, signature=None):
        """Lazily declare a libc function on first use."""
        existing = self.module.globals.get(name)
        if existing:
            self.define(name, (None, existing))
            self._declared_libc.add(name)
            return
        ret_type, param_types, var_arg = signature or libc_signature(name, str(self.module.triple))
        fnty = ir.FunctionType(ret_type, param_types, var_arg=var_arg)
        try:
            func = ir.Function(self.module, fnty, name=name)
        except Exception:
            func = self.module.globals.get(name)
        self._mark_nonlocal_jump_contract(func, name)
        self.define(name, (fnty, func))
        self._declared_libc.add(name)

    def _mark_nonlocal_jump_contract(self, function, symbol_name):
        """Preserve the external C ABI contract on both declaration routes.

        A private homonym or mismatched prototype is not a standard jump
        function. A saved context must return directly to its caller.
        """
        if symbol_name not in ("setjmp", "_setjmp", "sigsetjmp", "__sigsetjmp",
                               "longjmp", "_longjmp", "siglongjmp"):
            return
        if not isinstance(function, ir.Function):
            return
        fnty = function.ftype
        args = fnty.args
        if fnty.var_arg or not args or not isinstance(args[0], ir.PointerType):
            return
        if symbol_name in ("setjmp", "_setjmp"):
            if len(args) == 1 and fnty.return_type == int32_t:
                function.attributes.add("returns_twice")
        elif symbol_name in ("sigsetjmp", "__sigsetjmp"):
            if len(args) == 2 and args[1] == int32_t and fnty.return_type == int32_t:
                function.attributes.add("returns_twice")
        elif len(args) == 2 and args[1] == int32_t and isinstance(fnty.return_type, ir.VoidType):
            function.attributes.add("noreturn")

    def _implicit_function_ir_type(self, name, call_arg_count=0):
        future_type = self._future_file_scope_function_ir_types.get(name)
        if future_type is not None:
            return future_type, future_type.return_type
        return ir.FunctionType(int32_t, [], var_arg=call_arg_count > 0), int32_t

    def _direct_call_callee(self, callee_func, call_args):
        """Materialize a concrete call ABI for old-style no-prototype calls.

        On arm64 Darwin, calling a declared-but-unprototyped function through an
        ``...``-only IR signature can misplace fixed arguments in registers. A
        call like ``strlen(format)`` inside ``f(int, char*, ...)`` then leaves
        the pointer in ``x1`` instead of the callee-expected ``x0`` and crashes
        in ``strlen``. Bitcasting the callee to a concrete fixed-parameter
        function type derived from the promoted call operands matches clang's
        old-style call ABI lowering.
        """
        if not isinstance(callee_func, ir.Function):
            return callee_func
        return self._concrete_no_prototype_callee(
            callee_func,
            getattr(callee_func, "function_type", None),
            call_args,
            f"{callee_func.name}.callabi",
        )

    def _concrete_no_prototype_callee(self, callee, function_type, call_args, name):
        """Call an old-style ``T ()`` target with its promoted fixed arguments.

        The same rule applies to calls through pointers to such functions
        (``int (*fp)(); fp(i)``): an ``...``-only signature would pass ``i``
        as a variadic argument, which arm64 Darwin puts on the stack while the
        callee reads ``w0``.
        """
        if not call_args or not self._is_no_prototype_function_ir_type(function_type):
            return callee
        call_type = ir.FunctionType(
            function_type.return_type,
            [arg.type for arg in call_args],
            var_arg=False,
        )
        return self.builder.bitcast(callee, call_type.as_pointer(), name=name)

    # GCC/clang builtins that are plain libm/libc entry points at the ABI
    # level. musl's pow() calls __builtin_fma; emitting that name verbatim
    # left an undefined ___builtin_fma symbol at link time.
    _BUILTIN_SYMBOL_ALIASES = {
        "__builtin_fma": "fma",
        "__builtin_fmaf": "fmaf",
        "__builtin_fabs": "fabs",
        "__builtin_fabsf": "fabsf",
        "__builtin_copysign": "copysign",
        "__builtin_copysignf": "copysignf",
        "__builtin_sqrt": "sqrt",
        "__builtin_sqrtf": "sqrtf",
    }

    def _declare_implicit_function(self, name, call_arg_count=0):
        alias = self._BUILTIN_SYMBOL_ALIASES.get(name)
        if alias is not None:
            name = alias
        # Diagnose the C89 implicit declaration before the call can be
        # mistaken for a checked ABI. Known libc signatures are typed.
        if name not in LIBC_FUNCTIONS:
            import sys
            print("warning: implicit declaration of function " + name, file=sys.stderr)
        function_type, ret_ir = self._implicit_function_ir_type(
            name, call_arg_count=call_arg_count
        )
        state = self._file_scope_function_states.get(name)
        if state is None:
            self._file_scope_function_states[name] = FileScopeFunctionState(
                type_key=str(function_type),
                function_type=function_type,
                linkage="external",
                defined=False,
                symbol_name=name,
                implicit=True,
            )
        existing = self.module.globals.get(name)
        if existing is None:
            func = ir.Function(self.module, function_type, name=name)
        else:
            func = existing
        self.define(name, (ret_ir, func))
        return ret_ir, func

    def new_label(self, name):
        self.nlabels += 1
        return f"label_{name}_{self.nlabels}"

    def new_scope(self):
        return _NewScopeCtx(self)

    def new_function(self):
        return _NewFunctionCtx(self)

    def _init_debug_info(self):
        """Initialize DWARF debug info metadata."""
        if not self.emit_debug:
            return
        filename = self.translation_unit_name or "unknown.c"
        import os
        dirname = os.getcwd()
        self._di_file = self.module.add_debug_info("DIFile", {
            "filename": filename,
            "directory": dirname,
        })
        self._di_compile_unit = self.module.add_debug_info("DICompileUnit", {
            "language": ir.DIToken("DW_LANG_C99"),
            "file": self._di_file,
            "producer": "pcc 0.0.8",
            "isOptimized": False,
            "runtimeVersion": 0,
            "emissionKind": ir.DIToken("FullDebug"),
        }, is_distinct=True)
        self._di_scope = self._di_file
        # Named metadata owns the compile-unit node directly.  Passing a list
        # asks both llvmlite and the native builder to manufacture an extra
        # ``!{!cu}`` tuple; LLVM then rejects the named operand as an invalid
        # compile unit and silently drops all DWARF during object emission.
        self.module.add_named_metadata("llvm.dbg.cu", self._di_compile_unit)
        di_flags = self.module.add_named_metadata("llvm.module.flags")
        i32 = ir.IntType(32)
        # Dwarf Version = 4
        di_flags.add(self.module.add_metadata([
            ir.Constant(i32, 7), ir.MetaDataString(self.module, "Dwarf Version"), ir.Constant(i32, 4),
        ]))
        # Debug Info Version = 3
        di_flags.add(self.module.add_metadata([
            ir.Constant(i32, 1), ir.MetaDataString(self.module, "Debug Info Version"), ir.Constant(i32, 3),
        ]))

    def _di_get_basic_type(self, ir_type):
        """Get or create a DIBasicType for the given IR type."""
        key = str(ir_type)
        if key in self._di_basic_types:
            return self._di_basic_types[key]
        if isinstance(ir_type, ir.IntType):
            name = f"int{ir_type.width}_t"
            size = ir_type.width
            encoding = ir.DIToken("DW_ATE_signed")
        elif isinstance(ir_type, ir.DoubleType):
            name, size, encoding = "double", 64, ir.DIToken("DW_ATE_float")
        elif isinstance(ir_type, ir.HalfType):
            name, size, encoding = "_Float16", 16, ir.DIToken("DW_ATE_float")
        elif isinstance(ir_type, ir.FloatType):
            name, size, encoding = "float", 32, ir.DIToken("DW_ATE_float")
        else:
            name, size, encoding = "void", 0, ir.DIToken("DW_ATE_signed")
        dt = self.module.add_debug_info("DIBasicType", {
            "name": name, "size": size, "encoding": encoding,
        })
        self._di_basic_types[key] = dt
        return dt

    def _di_create_function(self, func, funcname, ret_ir_type, line):
        """Attach DISubprogram metadata to a function."""
        if not self.emit_debug or self._di_file is None:
            return
        di_ret = self._di_get_basic_type(ret_ir_type)
        di_sub_type = self.module.add_debug_info("DISubroutineType", {
            "types": self.module.add_metadata([di_ret]),
        })
        di_sp = self.module.add_debug_info("DISubprogram", {
            "name": funcname,
            "file": self._di_file,
            "line": max(line, 1),
            "type": di_sub_type,
            "isLocal": func.linkage == "internal",
            "unit": self._di_compile_unit,
            "scope": self._di_file,
        }, is_distinct=True)
        func.set_metadata("dbg", di_sp)
        self._di_scope = di_sp

    def _di_set_location(self, inst, node):
        """Set debug location on an instruction from an AST node's coord."""
        if not self.emit_debug or self._di_scope is None:
            return
        coord = getattr(node, "coord", None)
        if coord is None:
            return
        line = getattr(coord, "line", 0) or 0
        col = getattr(coord, "column", 0) or 0
        di_loc = self.module.add_debug_info("DILocation", {
            "line": max(line, 1),
            "column": max(col, 0),
            "scope": self._di_scope,
        })
        if hasattr(inst, "set_metadata"):
            inst.set_metadata("dbg", di_loc)

    def _di_attach_function_call_locations(self, func, node):
        """Give every call in a debug function a valid source location.

        LLVM requires calls in a function carrying ``DISubprogram`` metadata
        to have ``!dbg`` locations.  The C lowerer does not yet retain a source
        node on every emitted IR instruction, so use the enclosing function's
        coordinate as the honest finite fallback instead of letting clang
        discard the entire compile unit.
        """
        if not self.emit_debug or self._di_scope is None:
            return
        for block in func.blocks:
            for inst in block.instructions:
                if getattr(inst, "opname", "") == "call":
                    self._di_set_location(inst, node)

    def generate_code(self, node):
        # A member, an initializer and a layout ask each enclosed record in turn.
        with nested_frames(16):
            try:
                return self._generate_unit(node)
            except (SemanticError, CodegenError) as error:
                message = str(error)
                if self._last_coord is None or message.startswith(f"{self._last_coord.file}:"):
                    raise
                raise type(error)(f"{self._last_coord}: {message}") from error

    def _generate_unit(self, node):
        self._init_debug_info()
        self.unwinding = getattr(node, "unwinding", None)
        normal = self.codegen(node)

        # for else end have no instruction
        if self.builder:
            if not self.builder.block.is_terminated:
                self.builder.ret(ir.Constant(ir.IntType(64), int(0)))

        self._apply_aarch64_branch_protection_attributes()

        pass  # empty block fixes done in IR post-processing

        return normal

    def create_entry_block_alloca(
        self,
        name,
        type_str,
        size,
        array_list=None,
        point_level=0,
        storage=None,
        symbol_name=None,
    ):

        ir_type = self._get_ir_type(type_str)

        if array_list is not None:
            reversed_list = reversed(array_list)
            for dim in reversed_list:
                ir_type = self._checked_array_ir_type(ir_type, dim)
            ir_type.dim_array = array_list

        if point_level != 0:
            if isinstance(ir_type, ir.VoidType):
                ir_type = int8_t  # void* -> i8*
            for level in range(point_level):
                ir_type = ir.PointerType(ir_type)

        if not self.in_global:
            ret = self._alloca_in_entry(ir_type, name)
            self.define(name, (ir_type, ret))
        else:
            ret = self._create_bound_global(
                name,
                ir_type,
                symbol_name=symbol_name or self._file_scope_symbol_name(name, storage),
                storage=storage,
            )

        return ret, ir_type

    def _alloca_in_entry(self, ir_type, name):
        if self.function is None:
            return self.builder.alloca(ir_type, size=None, name=name)
        entry_block = self.function.entry_basic_block
        current_block = self.builder.block if self.builder is not None else None
        entry_builder = ir.IRBuilder(entry_block)
        insert_before = None
        for inst in entry_block.instructions:
            if inst.opname not in ("phi", "alloca"):
                insert_before = inst
                break
        if insert_before is not None:
            entry_builder.position_before(insert_before)
        else:
            entry_builder.position_at_end(entry_block)
        pending = getattr(self, "_pending_local_alignment", None)
        alignment = max((pending.get(name) if pending else None) or 0, self._ir_type_align(ir_type))
        if alignment > self._backend_frame_alignment(ir_type):
            # C17 6.7.5 / GNU aligned beyond what a frame slot provides: carve
            # an aligned address out of an oversized byte slot, so the object
            # needs no frame realignment.
            raw = entry_builder.alloca(ir.ArrayType(int8_t, self._ir_type_size(ir_type) + alignment - 1),
                                       size=None, name=f"{name}.raw")
            address = entry_builder.ptrtoint(raw, int64_t, name=f"{name}.rawaddr")
            address = entry_builder.add(address, ir.Constant(int64_t, alignment - 1), name=f"{name}.bump")
            address = entry_builder.and_(address, ir.Constant(int64_t, -alignment), name=f"{name}.aligned")
            ret = entry_builder.inttoptr(address, ir_type.as_pointer(), name=name)
            if pending:
                pending.pop(name, None)
            self._aligned_local_slots = getattr(self, "_aligned_local_slots", set()) | {id(ret)}
        else:
            ret = entry_builder.alloca(ir_type, size=None, name=name)
        if name is not None and name == self._pending_volatile_local:
            self._mark_volatile_slot(ret)
        if (
            self.builder is not None
            and current_block is entry_block
        ):
            # A second builder inserted the allocation, invalidating the
            # active builder's numeric insertion position. Forward-label
            # declarations also visit an already terminated entry block;
            # their stores must follow the allocation and precede its branch.
            if current_block.is_terminated:
                terminator = current_block.instructions[-1]
                self.builder.position_before(terminator)
            else:
                self.builder.position_at_end(current_block)
        return ret

    # Where the node is that code was generated for last: the place of an error.
    _last_coord = None

    def codegen(self, node):
        if node is None:
            return None, None
        if node.coord is not None:
            self._last_coord = node.coord
        fn = c_ast.methods_by_node_name(type(self), "codegen_", _GENERATORS).get(type(node).__name__)
        if fn is None:
            return None, None
        if self._volatile_function and isinstance(node, LVALUE_NODES):
            return self._codegen_lvalue(fn, node)
        return fn(self, node)

    @staticmethod
    def _asm_text(literal):
        """The characters of a (concatenated) asm string literal, escapes undone loosely."""
        value = literal.value
        if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
            value = value[1:-1]
        return value.replace('\\n', '\n').replace('\\t', '\t')

    def _codegen_asm_instruction(self, node):
        from pcc.frontends.c.codegen.c_asm import (
            aarch64_counter_read, aarch64_prefetch, aarch64_scalar_minmax, x86_64_cpuid,
        )

        prefetch = aarch64_prefetch(node, str(self.module.triple))
        if prefetch is not None:
            operand, write, locality = prefetch
            # A Q operand names memory. Evaluate the address exactly once,
            # even with postincrement, without dereferencing the pointer.
            self._emit_data_prefetch(self._codegen_lvalue_address(operand), write, locality)
            return None, None

        cpuid = x86_64_cpuid(node, str(self.module.triple))
        if cpuid is not None:
            self._codegen_x86_64_cpuid(node, *cpuid)
            return None, None

        counter = aarch64_counter_read(node, str(self.module.triple))
        if counter is not None:
            address = self._codegen_lvalue_address(counter)
            dtype = address.type.pointee
            if not isinstance(dtype, ir.IntType) or dtype.width != 64:
                raise CodegenError(f"{node.coord}: a system register is read into a 64-bit integer")
            if self._volatile_function and self._is_volatile_lvalue(counter):
                self._mark_volatile_slot(address)
            self._safe_store(self.builder.call(self._get_or_declare_intrinsic("llvm.pcc.aarch64.cntvct", dtype, []), []),
                             address)
            return None, None

        decoded = aarch64_scalar_minmax(node, str(self.module.triple))
        if decoded is None:
            if str(self.module.triple).startswith(("aarch64-", "arm64-")):
                return self._codegen_aarch64_asm_block(node)
            raise CodegenError(f"{node.coord}: inline assembly templates are not implemented for this form")
        operation, single, reverse = decoded
        dtype = _float if single else _double
        output = node.outputs[0][1]
        address = self._codegen_lvalue_address(output)
        values = [self.codegen(expr)[0] for _, expr, _ in node.inputs]
        if address.type.pointee != dtype or any(value.type != dtype for value in values):
            raise CodegenError(f"{node.coord}: AArch64 asm requires matching {dtype} operands")
        if reverse:
            values.reverse()
        # minimum/maximum propagate NaNs and order -0 below +0, unlike
        # minnum/maxnum or an ordinary comparison followed by a select.
        name = "llvm." + operation + (".f32" if single else ".f64")
        intrinsic = self._get_or_declare_intrinsic(name, dtype, [dtype, dtype])
        if self._volatile_function and self._is_volatile_lvalue(output):
            self._mark_volatile_slot(address)
        self._safe_store(self.builder.call(intrinsic, values), address)
        return None, None

    def _codegen_aarch64_asm_block(self, node):
        """Call the function that c_asm_blocks.py assembles from the template."""
        from hashlib import sha256
        from pcc.frontends.c.codegen.c_asm_blocks import UnsupportedBlock, assemble, operands

        def refuse(message):
            raise CodegenError(f"{node.coord}: inline assembly templates are not implemented for this form: {message}")
        try:
            found, sources = operands([(self._asm_text(text), name) for text, _, name in node.outputs],
                                      [(self._asm_text(text), name) for text, _, name in node.inputs])
        except UnsupportedBlock as error:
            refuse(error)
        area = self._alloca_in_entry(ir.ArrayType(int64_t, 2 * max(len(found), 1)), "asm.operands")

        def place(index, dtype):
            pointer = self.builder.gep(area, [ir.Constant(int64_t, 0), ir.Constant(int64_t, 2 * index)], inbounds=True)
            return self.builder.bitcast(pointer, ir.PointerType(dtype))

        def put(index, value):
            operand, dtype = found[index], value.type
            if operand.kind == "vector":
                size = self._ir_type_size(dtype)
                if isinstance(dtype, (ir.IntType, ir.PointerType)) or size not in (4, 8, 16):
                    refuse("a vector register needs a floating-point or vector operand")
                operand.size = size
            elif isinstance(dtype, ir.PointerType):
                value = self.builder.ptrtoint(value, int64_t)
            elif isinstance(dtype, ir.IntType) and dtype.width <= 64:
                value = self._implicit_convert(value, int64_t)
            else:
                refuse("a general register needs an integer or pointer operand")
            self.builder.store(value, place(index, value.type))
        addresses = [self._codegen_lvalue_address(expression) for _, expression, _ in node.outputs]
        for index, (address, (_, expression, _)) in enumerate(zip(addresses, node.outputs)):
            operand, dtype = found[index], address.type.pointee
            if operand.kind == "memory":
                self.builder.store(self.builder.ptrtoint(address, int64_t), place(index, int64_t))
                continue
            if operand.kind == "vector":
                operand.size = self._ir_type_size(dtype)
            if (operand.size not in (4, 8, 16) if operand.kind == "vector" else not (
                    isinstance(dtype, ir.PointerType) or isinstance(dtype, ir.IntType) and dtype.width <= 64)):
                refuse("this type of an output operand is not implemented")
            if self._asm_text(node.outputs[index][0]).startswith("+"):
                put(index, self.codegen(expression)[0] if isinstance(expression, c_ast.ID) else self._safe_load(address))
        names = {name: index for index, (_, _, name) in enumerate(node.outputs) if name}
        names.update(enumerate([*range(len(node.outputs)), *sources]))
        for index, (_, expression, name) in zip(sources, node.inputs):
            if found[index].kind == "memory":
                address = self._codegen_lvalue_address(expression)
                self.builder.store(self.builder.ptrtoint(address, int64_t), place(index, int64_t))
            else:
                put(index, self._decay_array_value_to_pointer(self.codegen(expression)[0]))
            if name:
                names[name] = index
        try:
            words, alignment = assemble(self._asm_text(node.template), found, names,
                                        [self._asm_text(text) for text in node.clobbers],
                                        target_os_name(str(self.module.triple)) in ("darwin", "ios"))
        except UnsupportedBlock as error:
            refuse(error)
        symbol = "__pcc_asm_" + sha256(repr((words, alignment)).encode()).hexdigest()[:24]
        code = self.module.globals.get(symbol)
        if code is None:
            code = ir.GlobalVariable(self.module, ir.ArrayType(int32_t, len(words)), symbol)
            code.initializer = ir.Constant(code.value_type, [ir.Constant(int32_t, word) for word in words])
            code.global_constant, code.linkage, code.align = True, "internal", 1 << alignment
            from pcc.backend.macho_spec import ASM_BLOCK_SECTION
            code.section = ",".join(ASM_BLOCK_SECTION)
        function = ir.PointerType(ir.FunctionType(ir.VoidType(), [voidptr_t]))
        self.builder.call(self.builder.bitcast(code, function), [self.builder.bitcast(area, voidptr_t)])
        for index, (address, (_, expression, _)) in enumerate(zip(addresses, node.outputs)):
            if found[index].kind == "memory":
                continue
            if self._volatile_function and self._is_volatile_lvalue(expression):
                self._mark_volatile_slot(address)
            self._safe_store(self.builder.load(place(index, address.type.pointee)), address)
        return None, None

    def _codegen_x86_64_cpuid(self, node, leaf, subleaf, results):
        """CPUID of a leaf: the backend writes EAX, EBX, ECX, EDX to a slot."""
        addresses = [self._codegen_lvalue_address(expression) for _, expression, _ in node.outputs]
        operands = [
            ir.Constant(int32_t, 0) if expression is None
            else self._implicit_convert(self.codegen(expression)[0], int32_t)
            for expression in (leaf, subleaf)
        ]
        if any(not isinstance(address.type.pointee, ir.IntType) for address in addresses):
            raise CodegenError(f"{node.coord}: cpuid outputs must be integers")
        slot = self._alloca_in_entry(ir.ArrayType(int32_t, 4), "cpuid")
        intrinsic = self._get_or_declare_intrinsic(
            "llvm.pcc.x86.cpuid", ir.VoidType(), [int32_t, int32_t, voidptr_t])
        self.builder.call(intrinsic, operands + [self.builder.bitcast(slot, voidptr_t)])
        zero = ir.Constant(int32_t, 0)
        for (_, expression, _), address, register in zip(node.outputs, addresses, results):
            word = self._tag_unsigned(self.builder.load(
                self.builder.gep(slot, [zero, ir.Constant(int32_t, register)], inbounds=True)))
            if self._volatile_function and self._is_volatile_lvalue(expression):
                self._mark_volatile_slot(address)
            self._safe_store(self._implicit_convert(word, address.type.pointee), address)

    def codegen_AsmStatement(self, node):
        """Lower a modeled instruction or the operands of an empty template.

        An empty template executes no instruction. A "+" operand keeps its
        value, an "=" operand tied to an input ("0", "[name]") receives that
        input, an untied "=" operand keeps an unspecified (here: its old)
        value, and every operand expression is evaluated once.
        """
        text = self._asm_text(node.template)
        if node.file_scope:
            if text.strip():
                raise CodegenError(f"{node.coord}: file-scope asm is not implemented")
            return None, None
        if node.labels or "goto" in node.qualifiers:
            raise CodegenError(f"{node.coord}: asm goto is not implemented")
        if text.strip():
            return self._codegen_asm_instruction(node)
        names = {name: index for index, (_c, _e, name) in enumerate(node.outputs) if name}

        def constraint(literal):
            return self._asm_text(literal).lstrip("=+&%")

        tied = {}
        for constraint_literal, expression, _name in node.inputs:
            body = constraint(constraint_literal)
            target = None
            if body.isdigit():
                target = int(body)
            elif body.startswith("[") and body.endswith("]") and body[1:-1] in names:
                target = names[body[1:-1]]
            if target is not None and target < len(node.outputs):
                tied[target] = expression
            else:
                self.codegen(expression)
        for index, (constraint_literal, expression, _name) in enumerate(node.outputs):
            if index in tied:
                self.codegen(c_ast.Assignment("=", expression, tied[index], node.coord))
            else:
                self._codegen_lvalue_address(expression)
        return None, None

    def codegen_FileAST(self, node):
        # Every GNU attribute is honored, inert or an explicit gap before IR.
        from pcc.frontends.c.codegen.c_gnu_attributes import check_translation_unit
        check_translation_unit(node, str(self.module.triple))
        # Collect names of functions that have definitions (FuncDef)
        funcdef_names = set()
        for ext in node.ext:
            if isinstance(ext, c_ast.FuncDef) and ext.decl:
                funcdef_names.add(ext.decl.name)
        self._funcdef_names = funcdef_names

        # Two-pass: first types/typedefs, then everything else
        pass1 = set()
        # A later typedef may use sizeof on an earlier file-scope object.
        # Resolve these types lazily, including bounds inferred from initializers.
        self._preceding_objects = {}
        for i, ext in enumerate(node.ext):
            is_type_def = False
            if isinstance(ext, c_ast.Decl):
                if ext.name is None and isinstance(
                    ext.type, (c_ast.Struct, c_ast.Union, c_ast.Enum)
                ):
                    is_type_def = True
                elif ext.name is None and isinstance(ext.type, c_ast.TypeDecl) and isinstance(
                    ext.type.type, (c_ast.Struct, c_ast.Union)
                ):
                    is_type_def = True
            elif isinstance(ext, c_ast.Typedef):
                is_type_def = True
            if is_type_def:
                self.codegen(ext)
                pass1.add(i)
                continue
            self._define_declared_tag(ext)
            if (isinstance(ext, c_ast.Decl) and ext.name is not None
                    and not isinstance(ext.type, c_ast.FuncDecl)):
                self._preceding_objects[ext.name] = ext
        self._preceding_objects = {}
        remaining_exts = [ext for i, ext in enumerate(node.ext) if i not in pass1]
        self._collect_file_scope_function_ir_types(remaining_exts)
        self._collect_file_scope_object_ir_types(remaining_exts)
        for i, ext in enumerate(node.ext):
            if i not in pass1:
                self.codegen(ext)
        self._emit_gnu_initializers()
        self._close_empty_parameter_lists(node)

    def _close_empty_parameter_lists(self, node):
        """Define ``T f() {}`` without parameters.

        Its callers may pass any arguments, so it keeps the open type while
        this unit is lowered. The function itself reads none of them, and an
        open type would make it save the variadic argument registers.
        """
        for ext in node.ext:
            if isinstance(ext, c_ast.FuncDef) and getattr(ext.decl.type, "args", None) is None:
                state = self._file_scope_function_states.get(ext.decl.name)
                function = None if state is None else self.module.globals.get(state.symbol_name)
                if isinstance(function, ir.Function) and self._is_no_prototype_function_ir_type(function.ftype):
                    function.ftype = ir.FunctionType(function.ftype.return_type, [], var_arg=False)

    def _define_declared_tag(self, ext):
        """Define the tag in ``struct S {...} object;`` before later types use it."""
        node = ext.decl.type if isinstance(ext, c_ast.FuncDef) else getattr(ext, "type", None)
        while isinstance(node, (c_ast.PtrDecl, c_ast.ArrayDecl, c_ast.FuncDecl, c_ast.TypeDecl)):
            node = node.type
        if isinstance(node, c_ast.Enum) and node.values is not None:
            self.codegen_Enum(node)
        elif isinstance(node, (c_ast.Struct, c_ast.Union)) and node.name and node.decls is not None:
            self._resolve_ast_type(node)

    def _record_gnu_initializer(self, decl, function):
        """Note a constructor/destructor definition with its GCC priority."""
        from pcc.frontends.c.codegen.c_gnu_attributes import attributes_named
        for kind in ("constructor", "destructor"):
            for attribute in attributes_named(decl.attributes, kind)[:1]:
                priority = 65535
                if attribute.args:
                    if len(attribute.args) != 1:
                        raise CodegenError(f"GNU {kind} takes at most one priority")
                    priority = self._eval_const_numeric(attribute.args[0])
                    if not 0 <= priority <= 65535:
                        raise CodegenError(f"GNU {kind} priority {priority} is outside 0..65535")
                entries = self.__dict__.setdefault("_gnu_initializers", {"constructor": [], "destructor": []})
                entries[kind].append((priority, len(entries[kind]), function))

    def _emit_gnu_initializers(self):
        """Lower GNU constructors to llvm.global_ctors; register destructors with atexit.

        A smaller constructor priority runs earlier. Destructors are registered
        by an internal priority-0 constructor in ascending priority, so atexit
        runs them after main's handlers, the smaller priority last.
        """
        entries = self.__dict__.get("_gnu_initializers")
        if not entries or not (entries["constructor"] or entries["destructor"]):
            return
        constructors = sorted(entries["constructor"], key=lambda entry: entry[:2])
        if entries["destructor"]:
            import zlib
            atexit = self.module.globals.get("atexit")
            if not isinstance(atexit, ir.Function):
                atexit = ir.Function(self.module, ir.FunctionType(int32_t, [voidptr_t]), name="atexit")
            unit = (self.translation_unit_name or "unit").encode("utf-8")
            register = ir.Function(self.module, ir.FunctionType(ir.VoidType(), []),
                                   name=f"__pcc_gnu_destructors.{zlib.crc32(unit):08x}")
            register.linkage = "internal"
            builder = ir.IRBuilder(register.append_basic_block("entry"))
            parameter = atexit.function_type.args[0] if atexit.function_type.args else voidptr_t
            for _priority, _ordinal, function in sorted(entries["destructor"], key=lambda entry: entry[:2]):
                handler = function if function.type == parameter else builder.bitcast(function, parameter)
                builder.call(atexit, [handler])
            builder.ret_void()
            constructors.insert(0, (0, -1, register))
        record = ir.LiteralStructType([int32_t, voidptr_t, voidptr_t])
        table_type = ir.ArrayType(record, len(constructors))
        table = ir.GlobalVariable(self.module, table_type, name="llvm.global_ctors")
        table.linkage = "appending"
        table.initializer = ir.Constant(table_type, [
            ir.Constant(record, [ir.Constant(int32_t, priority), function, ir.Constant(voidptr_t, None)])
            for priority, _ordinal, function in constructors
        ])

    @staticmethod
    def _is_string_constant(node):
        return isinstance(node, c_ast.Constant) and getattr(node, "type", None) in (
            "string",
            "wstring",
        )

    @staticmethod
    def _is_wide_string_constant(node):
        return isinstance(node, c_ast.Constant) and (
            getattr(node, "type", None) == "wstring"
            or (
                getattr(node, "type", None) == "string"
                and str(getattr(node, "value", "")).startswith('L"')
            )
        )

    def _string_literal_data(self, node):
        raw = node.value
        if self._is_wide_string_constant(node):
            return c_string_units(raw[2:-1], self._wide_string_element_type().width) + [0]
        return c_string_units(raw[1:-1]) + [0]

    def _wide_string_element_type(self):
        """The target's ``wchar_t``: 16 bits on Windows, 32 elsewhere."""
        return ir.IntType(builtin_scalar_layout(["wchar_t"], str(self.module.triple)).size * 8)

    def _char_constant_type_name(self, raw):
        return decode_c_character_constant(raw, str(self.module.triple))[1]

    def codegen_Constant(self, node):

        if node.type == "int":
            type_name = integer_literal_type_name(node.value, str(self.module.triple))
            ir_type = self._get_ir_type(type_name)
            result = ir.values.Constant(ir_type, integer_literal_value(node.value))
            if type_name.startswith("unsigned"):
                self._tag_unsigned(result)
            return result, None
        elif node.type == "char":
            value, type_name = decode_c_character_constant(node.value, str(self.module.triple))
            result = ir.values.Constant(self._get_ir_type(type_name), value)
            if type_name.startswith("unsigned"):
                self._tag_unsigned(result)
            return result, None
        elif node.type in ("string", "wstring"):
            data = self._string_literal_data(node)
            if self._is_wide_string_constant(node):
                element = self._wide_string_element_type()
                array = ir.ArrayType(element, len(data))
                tmp = ir.values.Constant(
                    array, [ir.Constant(element, cp) for cp in data]
                )
                if builtin_integer_is_unsigned(["wchar_t"], str(self.module.triple)):
                    self._tag_unsigned_pointee(tmp)
                return tmp, None
            array = ir.ArrayType(ir.IntType(8), len(data))
            tmp = ir.values.Constant(array, data)
            return tmp, None
        elif node.type == "nullptr_t":
            return ir.Constant(ir.PointerType(ir.IntType(8)), None), None
        else:
            ir_type = self._float_literal_ir_type(node.value)
            # The IR's wide literal encoder rounds directly to x87.
            if isinstance(ir_type, ir.X86FP80Type):
                return ir.values.Constant(ir_type, node.value), None
            return (
                ir.values.Constant(ir_type, self._parse_float_constant(node.value)),
                None,
            )

    def codegen_StaticAssert(self, node):
        # Assertions are unevaluated at runtime, including at block scope.
        # Use the same typed constant evaluator as enum values and initializers;
        # runtime codegen may need a builder even to promote two constants.
        try:
            self._validate_integer_constant_operands(node.cond)
            val = self._eval_const_expr(node.cond, integer_constant=True)
            if not isinstance(val, ConstIntValue):
                raise SemanticError(
                    "_Static_assert condition is not an integer constant expression"
                )
            if val.value == 0:
                msg = node.message
                if hasattr(msg, 'value'):
                    msg = msg.value.strip('"')
                msg = msg or "static assertion failed"
                raise SemanticError(
                    f"_Static_assert failed: {msg}"
                )
        except SemanticError:
            raise
        except Exception as exc:
            raise SemanticError(
                "unable to evaluate _Static_assert condition: " + str(exc)
            ) from exc
        return None, None

    def codegen_Alignas(self, node):
        # Alignment specifier is handled at declaration level; as a standalone
        # expression it's a no-op in codegen.
        return None, None

    def codegen_Assignment(self, node):

        aggregate_copy = self._try_codegen_large_aggregate_assignment(node)
        if aggregate_copy is not None:
            return aggregate_copy

        if self._volatile_function and node.op == "=":
            # A plain assignment does not read its left operand. The ordinary
            # load that comes with the address is dead and is removed later.
            self._unread_lvalue = node.lvalue
        if node.op == "=":
            if isinstance(node.lvalue, c_ast.UnaryOp) and node.lvalue.op in ("__real__", "__imag__"):
                lv_addr = self._codegen_lvalue_address(node.lvalue)
                lv = self._zero_initializer(lv_addr.type.pointee)
                if self._is_unsigned_pointee(lv_addr):
                    self._tag_unsigned(lv)
            else:
                lv, lv_addr = self.codegen(node.lvalue)
            rv, _ = self.codegen(node.rvalue)
        else:
            # E1 op= E2 must see what a call in E2 stores to E1 (C17 6.5.16.2p3).
            rv, _ = self.codegen(node.rvalue)
            lv, lv_addr = self.codegen(node.lvalue)
        if isinstance(node.lvalue, c_ast.UnaryOp) and node.lvalue.op in ("__real__", "__imag__") and lv_addr is None:
            raise CodegenError("complex component assignment requires an lvalue")
        if lv is None or rv is None:
            return ir.Constant(int64_t, 0), None
        if lv_addr is None:
            raise SemanticError("the left operand of '" + node.op + "' is not an lvalue (C11 6.5.16p2)")
        result = None
        is_bitfield = isinstance(lv_addr, BitFieldRef)

        dispatch_type_double = 1
        dispatch_type_int = 0
        dispatch_dict = {
            ("+=", dispatch_type_double): self._fadd,
            ("+=", dispatch_type_int): self.builder.add,
            ("-=", dispatch_type_double): self._fsub,
            ("-=", dispatch_type_int): self.builder.sub,
            ("*=", dispatch_type_double): self._fmul,
            ("*=", dispatch_type_int): self.builder.mul,
            ("/=", dispatch_type_double): self._fdiv,
            ("/=", dispatch_type_int): self.builder.sdiv,
            ("%=", dispatch_type_int): self.builder.srem,
            ("%=", dispatch_type_double): self._frem,
            ("<<=", dispatch_type_int): self.builder.shl,
            (">>=", dispatch_type_int): self.builder.ashr,
            ("&=", dispatch_type_int): self.builder.and_,
            ("|=", dispatch_type_int): self.builder.or_,
            ("^=", dispatch_type_int): self.builder.xor,
        }
        is_unsigned = False
        left = lv
        if node.op != "=" and is_vector_ir_type(lv.type):
            result = self._vector_binary(node.op[:-1], lv, rv)
            self._safe_store(result, lv_addr)
            return result, lv_addr
        if node.op != "=" and (_is_complex_ir_type(lv.type) or _is_complex_ir_type(rv.type)):
            if is_bitfield:
                raise CodegenError("C complex types are not implemented in a bit-field assignment")
            result = self._implicit_convert(
                self._complex_binary(node.op[:-1], lv, rv), lv.type,
                target_unsigned=True if self._is_unsigned_binding(lv_addr) else None)
            self._safe_store(result, lv_addr)
            return result, lv_addr
        # Promote mismatched types before compound assignment
        if isinstance(lv.type, ir.IntType) and isinstance(rv.type, ir.IntType):
            if node.op in ("<<=", ">>="):
                lv, rv, is_unsigned = self._shift_operand_conversion(lv, rv)
            else:
                lv, rv, is_unsigned = self._usual_arithmetic_conversion(lv, rv)
            dispatch_type = dispatch_type_int
        elif isinstance(lv.type, ir.IntType) and self._is_floating_ir_type(rv.type):
            lv = self._implicit_convert(lv, rv.type)
            dispatch_type = dispatch_type_double
        elif self._is_floating_ir_type(lv.type) and isinstance(rv.type, ir.IntType):
            rv = self._implicit_convert(rv, lv.type)
            dispatch_type = dispatch_type_double
        elif self._is_floating_ir_type(lv.type) and self._is_floating_ir_type(rv.type):
            if lv.type != rv.type:
                target = self._common_float_type(lv.type, rv.type)
                lv = self._implicit_convert(lv, target)
                rv = self._implicit_convert(rv, target)
            dispatch_type = dispatch_type_double
        else:
            dispatch_type = dispatch_type_double
        dispatch = (node.op, dispatch_type)
        handle = dispatch_dict.get(dispatch)
        # Override to unsigned for /= %= >>= when operands are unsigned
        if dispatch_type == dispatch_type_int and is_unsigned:
            if node.op == "/=":
                handle = self.builder.udiv
            elif node.op == "%=":
                handle = self.builder.urem
            elif node.op == ">>=":
                handle = self.builder.lshr

        if node.op == "=":
            # Type coercion: match rv to the target's pointee type
            if is_bitfield:
                target_type = lv_addr.semantic_ir_type
            elif lv_addr and hasattr(lv_addr.type, "pointee"):
                target_type = lv_addr.type.pointee
            else:
                target_type = lv.type
            if rv.type != target_type:
                target_unsigned = None
                if is_bitfield:
                    target_unsigned = bool(getattr(lv_addr, "is_unsigned", False))
                elif self._is_unsigned_binding(lv_addr):
                    target_unsigned = True
                rv = self._implicit_convert(
                    rv,
                    target_type,
                    target_unsigned=target_unsigned,
                )
            if is_bitfield:
                self._store_bitfield(rv, lv_addr)
                rv = self._load_bitfield(lv_addr)
            else:
                self._safe_store(rv, lv_addr)
                rv = self._view_as_type_of(left, rv)
            return rv, lv_addr  # return value for chained assignment
        else:
            # Pointer compound assignment: p += n, p -= n
            if isinstance(lv.type, ir.PointerType) and isinstance(rv.type, ir.IntType):
                rv = self._integer_promotion(rv)
                rv = self._convert_int_value(rv, int64_t, result_unsigned=False)
                if node.op == "+=":
                    addresult = self._offset_pointer(lv, rv, "ptradd")
                elif node.op == "-=":
                    neg = self.builder.neg(rv, "neg")
                    addresult = self._offset_pointer(lv, neg, "ptrsub")
                else:
                    addresult = handle(lv, rv, "addtmp")
            else:
                # SEC-P1-UBSAN guards for compound assignment (no-op if off).
                # Only the integer-typed forms carry arithmetic UB in scope.
                if dispatch_type == dispatch_type_int:
                    if node.op in ("/=", "%="):
                        self._maybe_ubsan_guard_div(lv, rv, signed=not is_unsigned)
                    elif node.op in ("<<=", ">>="):
                        self._maybe_ubsan_guard_shift(lv, rv)
                    elif node.op in ("+=", "-=", "*="):
                        self._maybe_ubsan_guard_arith(
                            lv, rv, node.op[0], signed=not is_unsigned
                        )
                addresult = handle(lv, rv, "addtmp")
            if dispatch_type == dispatch_type_int and is_unsigned:
                self._tag_unsigned(addresult)
            if is_bitfield:
                self._store_bitfield(addresult, lv_addr)
                return self._load_bitfield(lv_addr), lv_addr
            # C17 6.5.16p3: the value has the type of the left operand.
            if addresult.type != left.type:
                addresult = self._implicit_convert(
                    addresult, left.type, target_unsigned=self._is_unsigned_val(left))
            self._safe_store(addresult, lv_addr)
            return self._view_as_type_of(left, addresult), lv_addr

    @staticmethod
    def _is_direct_addressable_aggregate_expr(node):
        """Whether *node* can yield an aggregate address without side effects.

        Keep this deliberately narrow.  Falling back after evaluating a more
        general pointer expression could evaluate calls/increments twice.
        Direct aggregate objects and ``*pointer_name`` cover the common C
        struct-copy forms while preserving the existing path for everything
        else.
        """
        return isinstance(node, c_ast.ID) or (
            isinstance(node, c_ast.UnaryOp)
            and node.op == "*"
            and isinstance(node.expr, c_ast.ID)
        )

    def _direct_aggregate_address(self, node):
        if isinstance(node, c_ast.ID):
            aggregate_type, binding = self.lookup(node.name)
            if (
                self._is_aggregate_ir_type(aggregate_type)
                and isinstance(getattr(binding, "type", None), ir.PointerType)
                and self._same_ir_type_semantics(
                    binding.type.pointee, aggregate_type
                )
            ):
                return binding, aggregate_type
            return None

        pointer_value, _ = self.codegen(node.expr)
        pointer_type = getattr(pointer_value, "type", None)
        if (
            isinstance(pointer_type, ir.PointerType)
            and self._is_aggregate_ir_type(pointer_type.pointee)
        ):
            return pointer_value, pointer_type.pointee
        return None

    def _try_codegen_large_aggregate_assignment(self, node):
        """Lower large addressable struct/union assignment as one memmove.

        Materializing a value such as ``struct { int x[4096]; }`` turns a
        source-level assignment into thousands of aggregate SSA operations.
        LLVM's SelectionDAG then spends minutes combining MERGE_VALUES nodes.
        A memory copy is the natural C representation and also preserves the
        exact object representation (including padding).  ``memmove`` keeps
        exact-source/destination aliasing and overlapping subobjects safe.
        """
        if node.op != "=":
            return None
        if not self._is_direct_addressable_aggregate_expr(
            node.lvalue
        ) or not self._is_direct_addressable_aggregate_expr(node.rvalue):
            return None

        dest = self._direct_aggregate_address(node.lvalue)
        source = self._direct_aggregate_address(node.rvalue)
        if dest is None or source is None:
            return None
        dest_addr, dest_type = dest
        source_addr, source_type = source
        if not self._same_ir_type_semantics(dest_type, source_type):
            return None

        copy_size = self._ir_type_size(dest_type)
        if copy_size < _LARGE_AGGREGATE_COPY_BYTES:
            return None

        dest_ptr = (
            dest_addr
            if dest_addr.type == voidptr_t
            else self.builder.bitcast(dest_addr, voidptr_t, name="aggcopy.dst")
        )
        source_ptr = (
            source_addr
            if source_addr.type == voidptr_t
            else self.builder.bitcast(source_addr, voidptr_t, name="aggcopy.src")
        )
        memmove = self._get_or_declare_intrinsic(
            "llvm.memmove.p0.p0.i64",
            ir.VoidType(),
            [voidptr_t, voidptr_t, int64_t, bool_t],
        )
        self.builder.call(
            memmove,
            [
                dest_ptr,
                source_ptr,
                ir.Constant(int64_t, copy_size),
                false_bit,
            ],
            name="aggcopy",
        )

        # C assignment expressions yield the assigned value.  In the common
        # statement form this load is dead and LLVM removes it; chained/used
        # assignments still receive the required value semantics.
        return self._safe_load(dest_addr, name="aggcopy.value"), dest_addr

    def _tag_address_from_decl_type(self, address, decl_type):
        # An address carries the unsignedness of the future loaded value,
        # not the signedness of the pointer itself. Preserve pointer chains.
        if decl_type is not None:
            if (self._is_unsigned_scalar_decl_type(decl_type)
                    or self._has_unsigned_scalar_pointee(decl_type)):
                self._tag_unsigned_pointee(address)
            if (isinstance(decl_type, c_ast.PtrDecl)
                    and self._func_decl_returns_unsigned(decl_type.type)):
                self._tag_unsigned_return(address)
        return address

    @staticmethod
    def _slot_value_operands(node):
        """A header may expose a converted read and the address of its backing slot.

        Select before evaluation. A read must not compute an additional address,
        and taking the address must not fetch the item (even for a one-past slot).
        """
        if (isinstance(node, c_ast.FuncCall) and isinstance(node.name, c_ast.ID)
                and node.name.name == "__builtin_pcc_slot_value"):
            if node.args is None or len(node.args.exprs) != 2:
                raise CodegenError("slot value requires a read and a stored slot")
            return node.args.exprs
        return None

    @staticmethod
    def _is_va_arg(node):
        """Whether this is `*(type *)__builtin_va_arg(list)`, as the headers write va_arg."""
        return (isinstance(node, c_ast.UnaryOp) and node.op == "*" and isinstance(node.expr, c_ast.Cast)
                and isinstance(node.expr.expr, c_ast.FuncCall) and isinstance(node.expr.expr.name, c_ast.ID)
                and node.expr.expr.name.name == "__builtin_va_arg")

    def _is_bound_to_value(self, name):
        """Whether a name has no storage: an enumerator, or a local that is set once and never addressed."""
        stored = self.env.get(name)
        binding = stored[1] if isinstance(stored, tuple) and len(stored) == 2 else None
        return isinstance(binding, ir.Value) and not isinstance(binding.type, ir.PointerType)

    def _is_stored_lvalue_shape(self, node):
        """Select the address path without evaluating or probing a value path.

        Aggregate call/cast rvalues retain their existing materialization owner.
        This predicate does not claim that every legal C lvalue is modeled.
        """
        operands = self._slot_value_operands(node)
        if operands is not None:
            return self._is_stored_lvalue_shape(operands[1])
        if isinstance(node, c_ast.ID):
            return not self._is_bound_to_value(node.name)
        if isinstance(node, (c_ast.ArrayRef, c_ast.CompoundLiteral)):
            return True
        if isinstance(node, c_ast.Constant):
            return node.type in ('string', 'wstring')
        if isinstance(node, c_ast.UnaryOp):
            if node.op in ("__real__", "__imag__"):
                return self._is_stored_lvalue_shape(node.expr)
            return node.op == '*' and not self._is_va_arg(node)
        if isinstance(node, c_ast.StructRef):
            return node.type == '->' or (node.type == '.' and self._is_stored_lvalue_shape(node.name))
        if isinstance(node, c_ast.Cast):
            return isinstance(node.expr, c_ast.InitList)
        if isinstance(node, c_ast.StmtExpr):
            # Its declarations are not in scope here. The scoped statement-
            # expression owner can preserve its actual final lvalue instead.
            return False
        if isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            return selected is not None and self._is_stored_lvalue_shape(selected)
        return False

    def _validate_address_shape(self, node, defer_generic=False):
        """Reject unsupported syntax before emitting an operand's effects.

        Type/layout checks occur in the existing semantic owners. This is not
        an attempted value lowering followed by an address fallback.
        """
        if isinstance(node, (c_ast.ID, c_ast.CompoundLiteral)):
            return
        operands = self._slot_value_operands(node)
        if operands is not None:
            self._validate_address_shape(operands[1], defer_generic=defer_generic)
            return
        if isinstance(node, c_ast.Constant) and node.type in ('string', 'wstring'):
            return
        if isinstance(node, c_ast.UnaryOp) and node.op == '*':
            return
        if isinstance(node, c_ast.UnaryOp) and node.op in ("__real__", "__imag__"):
            self._validate_address_shape(node.expr, defer_generic=defer_generic)
            if not defer_generic and node.op == "__imag__" and not _is_complex_ir_type(self._infer_sizeof_operand_ir_type(node.expr)):
                raise CodegenError("imaginary component of a real value is not an lvalue")
            return
        if isinstance(node, c_ast.Cast) and isinstance(node.expr, c_ast.InitList):
            return
        if isinstance(node, c_ast.StructRef):
            if node.type == '.':
                self._validate_address_shape(node.name, defer_generic=defer_generic)
            elif node.type != '->':
                raise CodegenError('unsupported address-only member operator')
            return
        if isinstance(node, c_ast.ArrayRef):
            return
        if isinstance(node, c_ast.GenericSelection):
            if defer_generic:
                return
            selected = self._select_generic_association(node)
            if selected is None:
                raise SemanticError('no matching association in _Generic selection')
            self._validate_address_shape(selected)
            return
        if isinstance(node, c_ast.StmtExpr):
            items = list(getattr(node.stmt, 'block_items', None) or [])
            if not items or not self._is_expression_node(items[-1]):
                raise CodegenError('address-only statement expression requires a final lvalue')
            # The block's declarations are not bound yet. Select any final
            # generic arm only inside codegen_StmtExpr's actual scope, after
            # its earlier statements have been emitted once; no fallback.
            self._validate_address_shape(items[-1], defer_generic=True)
            return
        raise CodegenError('unsupported address-only lvalue shape: ' + type(node).__name__)

    @staticmethod
    def _address_base_contains_statement_expression(node):
        pending = [node]
        while pending:
            part = pending.pop()
            if isinstance(part, c_ast.StmtExpr):
                return True
            pending.extend(child for _name, child in part.children())
        return False

    def _codegen_scoped_address_operand(self, node, allow_no_value=False):
        """Evaluate a scoped base once, distinguishing array storage and value.

        The statement-expression owner binds its declarations before deciding
        the final lvalue. Only a required scalar/pointer value is then fetched;
        an array keeps its whole-array address and an invalid aggregate is not
        fetched merely to discover that it cannot be a subscript operand.
        """
        if isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            if selected is None:
                raise SemanticError('no matching association in _Generic selection')
            result = self._codegen_scoped_address_operand(selected, allow_no_value=allow_no_value)
            self._set_expr_ir_type(node, result[2])
            return result
        if isinstance(node, c_ast.StmtExpr):
            value, address = self.codegen_StmtExpr(node, preserve_final_lvalue=True)
        else:
            literal_shape = (isinstance(node, c_ast.CompoundLiteral)
                             or (isinstance(node, c_ast.Cast) and isinstance(node.expr, c_ast.InitList)))
            if ((literal_shape or not self._address_base_contains_statement_expression(node))
                    and self._is_stored_lvalue_shape(node)):
                try:
                    known_type = self._infer_sizeof_operand_ir_type(node)
                except BitFieldAddressError:
                    # A bit-field member is never an array operand; its value
                    # is fetched by the ordinary member path below.
                    known_type = None
                if isinstance(known_type, ir.ArrayType):
                    address = self._codegen_lvalue_address(node)
                    return address, address, known_type
            value, address = self.codegen(node)
        if value is None:
            if allow_no_value:
                return value, address, ir.VoidType()
            raise CodegenError('scoped address operand has no value')
        dtype = self._get_expr_ir_type(node) or value.type
        if isinstance(node, (c_ast.ExprList, c_ast.TernaryOp)) and isinstance(dtype, ir.ArrayType):
            value = self._decay_array_expr_to_pointer(node, value)
            dtype = self._decay_ir_type(dtype)
            self._set_expr_ir_type(node, dtype)
        if (value is address and isinstance(getattr(address, 'type', None), ir.PointerType)
                and address.type.pointee == dtype
                and isinstance(dtype, (ir.PointerType, ir.IntType))):
            value = self._safe_load(address)
            self._propagate_binding_tags(value, address)
            if self._is_unsigned_pointee(address):
                self._tag_unsigned_loaded_value(value)
            if self._is_unsigned_return(address):
                self._tag_unsigned_return(value)
        return value, address, dtype

    def _codegen_value_context_operand(self, node):
        """Apply value-context array decay without copying array storage."""
        value, address, dtype = self._codegen_scoped_address_operand(node, allow_no_value=True)
        if isinstance(dtype, ir.ArrayType):
            value = self._decay_array_expr_to_pointer(node, address if address is not None else value)
        elif (value is not None and value is address
              and isinstance(getattr(address, 'type', None), ir.PointerType)
              and address.type.pointee == dtype and not isinstance(dtype, ir.FunctionType)):
            # A scoped float/aggregate lvalue still needs its ordinary value
            # here; only array conversion is storage-only in this context.
            value = self._safe_load(address)
            self._propagate_binding_tags(value, address)
        return value, address

    def _is_whole_vla_designator(self, node):
        if isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            return selected is not None and self._is_whole_vla_designator(selected)
        if isinstance(node, c_ast.ID):
            if node.name not in {"__func__", "__FUNCTION__", "__PRETTY_FUNCTION__"}:
                _dtype, binding = self.lookup(node.name)
                return self._is_vla_binding(binding)
        return False

    def _reject_unmodeled_whole_vla_address(self, node):
        if self._is_whole_vla_designator(node):
            raise CodegenError('whole VLA object address requires variably modified pointer semantics')

    def _codegen_lvalue_address(self, node):
        """C 6.5.3.2: compute an object's address without fetching that object.

        Pointer bases and indices still evaluate once. Nested aggregate layout
        remains owned by the ordinary field helpers; no offsets are duplicated.
        The result retains the full pointee, including arrays rather than their
        ordinary value-context decay. Unknown forms never fall back to a read.
        """
        operands = self._slot_value_operands(node)
        if operands is not None:
            return self._codegen_lvalue_address(operands[1])
        self._validate_address_shape(node)
        if isinstance(node, c_ast.ID):
            if node.name in {'__func__', '__FUNCTION__', '__PRETTY_FUNCTION__'}:
                _value, address = self.codegen_ID(node)
                return address
            self._reject_unmodeled_whole_vla_address(node)
            dtype, address = self.lookup(node.name)
            self._set_expr_ir_type(node, dtype)
            if isinstance(address, ir.Function):
                return self._propagate_binding_tags(address, address)
            if not isinstance(getattr(address, 'type', None), ir.PointerType):
                raise CodegenError('address operand does not designate stored object')
            if self._is_unsigned_binding(address) or self._is_unsigned_pointee_binding(address):
                self._tag_unsigned_pointee(address)
            if self._is_unsigned_return_binding(address):
                self._tag_unsigned_return(address)
            return address
        if isinstance(node, c_ast.UnaryOp):
            if node.op in ("__real__", "__imag__"):
                operand_type = self._infer_sizeof_operand_ir_type(node.expr)
                element = self._complex_component_type(operand_type)
                if not _is_complex_ir_type(operand_type) and node.op == "__imag__":
                    raise CodegenError("imaginary component of a real value is not an lvalue")
                address = self._codegen_lvalue_address(node.expr)
                if _is_complex_ir_type(operand_type):
                    address = self._complex_component_address(address, 0 if node.op == "__real__" else 1)
                self._set_expr_ir_type(node, element)
                return address
            # &*p cancels the dereference, but not evaluation of p.
            pointer, _binding = self.codegen(node.expr)
            if not isinstance(getattr(pointer, 'type', None), ir.PointerType):
                raise CodegenError('address-of dereference requires a pointer')
            self._set_expr_ir_type(node, pointer.type.pointee)
            return pointer
        if isinstance(node, c_ast.StructRef):
            address = None
            if node.type == '.' and self._address_base_contains_statement_expression(node.name):
                # A final generic arm can depend on declarations inside this
                # base. Let its existing scoped owner bind them exactly once.
                address = self._codegen_lvalue_address(node.name)
                base_type = self._get_expr_ir_type(node.name) or address.type.pointee
            elif node.type == '->' and self._address_base_contains_statement_expression(node.name):
                address, _binding, base_type = self._codegen_scoped_address_operand(node.name)
            else:
                base_type = self._infer_sizeof_operand_ir_type(node.name)
            aggregate_type = base_type
            if node.type == '->':
                if isinstance(base_type, (ir.ArrayType, UnevaluatedVLAType)):
                    aggregate_type = base_type.element
                elif isinstance(base_type, ir.PointerType):
                    aggregate_type = base_type.pointee
                else:
                    raise CodegenError('address-only arrow requires an aggregate pointer')
            # Resolve every field/bit-field boundary before evaluating the base.
            self._validate_addressable_field(aggregate_type, node.field.name)
            if node.type == '.':
                if address is None:
                    address = self._codegen_lvalue_address(node.name)
            elif address is None:
                address, _binding = self.codegen(node.name)
            target = ir.PointerType(aggregate_type)
            if address.type != target:
                address = self.builder.bitcast(address, target)
            _value, address = self._codegen_aggregate_field_access(
                node, address, aggregate_type, node.field.name, address_only=True)
            return address
        if isinstance(node, c_ast.ArrayRef):
            _value, address = self.codegen_ArrayRef(node, address_only=True)
            return address
        if isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            address = self._codegen_lvalue_address(selected)
            self._set_expr_ir_type(node, self._get_expr_ir_type(selected))
            return address
        if isinstance(node, c_ast.StmtExpr):
            _value, address = self.codegen_StmtExpr(node, address_only=True)
            return address
        if isinstance(node, c_ast.CompoundLiteral):
            _value, address = self._materialize_compound_literal(node.type.type, node.init, address_only=True)
            self._set_expr_ir_type(node, address.type.pointee)
            return address
        if isinstance(node, c_ast.Cast):
            _value, address = self._materialize_compound_literal(node.to_type.type, node.expr, address_only=True)
            self._set_expr_ir_type(node, address.type.pointee)
            return address
        # Constant lowering returns an array *value*, not stored bytes. Use
        # the initializer owner's literal storage, retaining the full array
        # pointee instead of its ordinary value-context element decay.
        address = self._make_global_string_literal_constant(node)
        self._set_expr_ir_type(node, address.type.pointee)
        return address

    def _complex_component_type(self, operand_type):
        if _is_complex_ir_type(operand_type):
            self._require_complex_arithmetic(operand_type)
            return complex_element_type(operand_type)
        if isinstance(operand_type, ir.IntType) or self._is_floating_ir_type(operand_type):
            return operand_type
        raise CodegenError("GNU complex component requires an arithmetic operand")

    def codegen_UnaryOp(self, node):

        result = None
        result_ptr = None

        if node.op in ("p++", "p--", "++", "--"):
            lv, lv_addr = self.codegen(node.expr)
            if isinstance(node.expr, c_ast.UnaryOp) and node.expr.op in ("__real__", "__imag__") and lv_addr is None:
                raise CodegenError("complex component increment requires an lvalue")
            if lv is None:
                return ir.Constant(int64_t, 0), None
            if _is_complex_ir_type(lv.type):
                raise CodegenError("C complex types are not implemented for increment and decrement")
            is_post = node.op.startswith("p")
            is_inc = "+" in node.op
            if is_vector_ir_type(lv.type):
                new_val = self._vector_unary("++" if is_inc else "--", lv)
            elif isinstance(lv.type, ir.PointerType):
                delta = ir.Constant(int64_t, 1 if is_inc else -1)
                new_val = self._offset_pointer(lv, delta, "ptrincdec")
            elif self._is_floating_ir_type(lv.type):
                one = ir.Constant(lv.type, 1.0)
                new_val = (
                    self._fadd(lv, one, "inc")
                    if is_inc
                    else self._fsub(lv, one, "dec")
                )
            elif lv.type.width == 1:
                # C17 6.5.3.1p2: E += 1, and the sum is an int converted to _Bool.
                new_val = self._to_bool(self.builder.add(
                    self.builder.zext(lv, int32_t), ir.Constant(int32_t, 1 if is_inc else -1), "inc"))
            else:
                one = ir.Constant(lv.type, 1)
                new_val = (
                    self.builder.add(lv, one, "inc")
                    if is_inc
                    else self.builder.sub(lv, one, "dec")
                )
                if self._is_unsigned_val(lv):
                    self._tag_unsigned(new_val)
            if isinstance(lv_addr, BitFieldRef):
                self._store_bitfield(new_val, lv_addr)
                result = lv if is_post else self._load_bitfield(lv_addr)
            else:
                self._safe_store(new_val, lv_addr)
                result = lv if is_post else new_val

        elif node.op in ("__real__", "__imag__"):
            operand_type = self._infer_sizeof_operand_ir_type(node.expr)
            element = self._complex_component_type(operand_type)
            self._set_expr_ir_type(node, element)
            if _is_complex_ir_type(operand_type) and self._is_stored_lvalue_shape(node.expr):
                address = self._codegen_lvalue_address(node)
                value = self._safe_load(address)
                if self._is_unsigned_pointee(address):
                    self._tag_unsigned(value)
                return value, address
            operand, address = self.codegen(node.expr)
            if _is_complex_ir_type(operand_type):
                return self._complex_parts(operand)[0 if node.op == "__real__" else 1], None
            if node.op == "__real__":
                return operand, address
            zero = self._zero_initializer(element)
            if self._is_unsigned_val(operand):
                self._tag_unsigned(zero)
            return zero, None

        elif node.op == "*":
            if self._is_va_arg(node):
                target_ptr_type = self._resolve_ast_type(node.expr.to_type.type)
                va_args = (
                    node.expr.expr.args.exprs if node.expr.expr.args is not None else []
                )
                if isinstance(target_ptr_type, ir.PointerType) and va_args:
                    ap_addr = self._builtin_va_list_storage(va_args[0])
                    if ap_addr is not None:
                        aggregate_type = target_ptr_type.pointee
                        if _is_complex_ir_type(aggregate_type):
                            raise CodegenError("C complex types are not implemented for va_arg")
                        self._vaarg_counter += 1
                        if self._is_aggregate_ir_type(aggregate_type):
                            result, result_ptr = self._codegen_aggregate_va_arg(
                                ap_addr, aggregate_type
                            )
                            if result is not None:
                                return result, result_ptr
                        name = f"__pcc_va_arg_{self._vaarg_counter}"
                        placeholder = self.module.globals.get(name)
                        if placeholder is None:
                            placeholder = ir.Function(
                                self.module,
                                ir.FunctionType(
                                    aggregate_type, [ap_addr.type]
                                ),
                                name=name,
                            )
                        result = self.builder.call(
                            placeholder,
                            [ap_addr],
                            name=f"vaargtmp.{self._vaarg_counter}",
                        )
                        pointer_decl = node.expr.to_type.type
                        if isinstance(pointer_decl, c_ast.PtrDecl):
                            self._tag_value_from_decl_type(result, pointer_decl.type)
                        return result, None
            name_ir, name_ptr = self.codegen(node.expr)
            if name_ptr is None and isinstance(name_ir.type, ir.ArrayType):
                result_ptr = self._decay_array_value_to_pointer(name_ir, "derefarray")
            elif (isinstance(name_ir.type, ir.PointerType) and isinstance(name_ir.type.pointee, ir.ArrayType)
                    and self._get_expr_ir_type(node.expr) == name_ir.type.pointee):
                # The operand is an array, represented by its address: `*p[1]`
                # reads the first element of the row and not the row itself.
                result_ptr = self._decay_array_expr_to_pointer(node.expr, name_ir, "derefarray")
            else:
                result_ptr = name_ir
            if isinstance(getattr(result_ptr, "type", None), ir.PointerType) and isinstance(
                result_ptr.type.pointee, ir.ArrayType
            ):
                self._set_expr_ir_type(node, result_ptr.type.pointee)
                return result_ptr, result_ptr
            result = self._safe_load(result_ptr)
            if self._is_unsigned_pointee(name_ir) or self._is_unsigned_pointee(
                result_ptr
            ):
                self._tag_unsigned_loaded_value(result)
            if self._is_unsigned_return(name_ir) and isinstance(result.type, ir.PointerType):
                self._tag_unsigned_return(result)

        elif node.op == "&":
            if isinstance(node.expr, c_ast.StructRef) and self._is_offsetof_like_structref(
                node.expr
            ):
                try:
                    offset, field_type = self._eval_offsetof_structref(node.expr)
                except CodegenError:
                    pass
                else:
                    result = self.builder.inttoptr(
                        ir.Constant(int64_t, offset),
                        ir.PointerType(field_type),
                        name="offsetofptr",
                    )
                    self._set_expr_ir_type(node, result.type)
                    return result, None
            result = self._codegen_lvalue_address(node.expr)
            self._set_expr_ir_type(node, result.type)
            result_ptr = None

        elif node.op == "+":
            operand, _ = self.codegen(node.expr)
            if isinstance(operand.type, ir.IntType):
                operand = self._integer_promotion(operand)
            result = operand  # unary plus is a no-op

        elif node.op == "-":
            operand, _ = self.codegen(node.expr)
            if isinstance(operand.type, ir.IntType):
                operand = self._integer_promotion(operand)
                result = self.builder.neg(operand, "negtmp")
                result = self._integer_precision_result(result, self._integer_precision(operand),
                    self._is_unsigned_val(operand))
            elif _is_complex_ir_type(operand.type):
                result = self._complex_negate(operand)
            elif is_vector_ir_type(operand.type):
                result = self._vector_unary("-", operand)
            else:
                result = negate_number(operand) or self.builder.fneg(operand, "negtmp")

        elif node.op == "!":
            operand, _ = self.codegen(node.expr)
            if isinstance(operand.type, ir.PointerType):
                null = ir.Constant(operand.type, None)
                cmp = self.builder.icmp_unsigned("==", operand, null, "nottmp")
                result = self.builder.zext(cmp, int64_t, "notres")
            elif isinstance(operand.type, ir.IntType):
                cmp = self.builder.icmp_signed(
                    "==", operand, ir.Constant(operand.type, 0), "nottmp"
                )
                result = self.builder.zext(cmp, int64_t, "notres")
            elif _is_complex_ir_type(operand.type):
                cmp = self.builder.not_(self._to_bool(operand), "nottmp")
                result = self.builder.zext(cmp, int64_t, "notres")
            else:
                cmp = self.builder.fcmp_ordered(
                    "==", operand, ir.Constant(operand.type, 0.0), "nottmp"
                )
                result = self.builder.zext(cmp, int64_t, "notres")

        elif node.op == "~":
            operand, _ = self.codegen(node.expr)
            if _is_complex_ir_type(operand.type):
                raise CodegenError("C complex types are not implemented for '~'")
            if is_vector_ir_type(operand.type):
                return self._vector_unary("~", operand), None
            if isinstance(operand.type, ir.IntType):
                operand = self._integer_promotion(operand)
            result = self.builder.not_(operand, "invtmp")
            if isinstance(operand.type, ir.IntType):
                result = self._integer_precision_result(result, self._integer_precision(operand),
                    self._is_unsigned_val(operand))

        elif node.op == "sizeof":
            result = self._codegen_sizeof(node.expr)

        elif node.op in ("_Alignof", "__alignof", "__alignof__"):
            result = self._codegen_alignof(node.expr)

        elif node.op == "&&" and isinstance(node.expr, c_ast.ID):
            result = self._label_address_constant(node.expr.name, voidptr_t)
            self._set_expr_ir_type(node, voidptr_t)

        return result, result_ptr

    def _unbound_sizeof_type(self, name):
        decl = getattr(self, "_preceding_objects", {}).get(name)
        if decl is not None:
            return self._static_local_ir_type(decl.type, decl.init)
        decl_type = self._lookup_decl_ast_type(name)
        if decl_type is None:
            raise SemanticError(f"use of undeclared identifier '{name}'")
        return self._resolve_ast_type(decl_type)

    def _codegen_sizeof(self, expr):
        """Return sizeof as an i64 constant (always unsigned in C)."""
        from pcc.frontends.c.codegen.c_types import direct_complex_query_names
        complex_names = direct_complex_query_names(expr)
        if complex_names is not None:
            size = builtin_scalar_layout(complex_names, str(self.module.triple)).size
        elif isinstance(expr, c_ast.Typename):
            ir_t = self._resolve_ast_type(expr.type)
            size = self._ir_type_size(ir_t)
        elif self._is_string_constant(expr):
            size = len(self._string_literal_data(expr))
            if self._is_wide_string_constant(expr):
                size *= self._wide_string_element_type().width // 8
        elif isinstance(expr, c_ast.ID):
            binding = None
            try:
                ir_type, binding = self.lookup(expr.name)
            except SemanticError:
                ir_type = self._unbound_sizeof_type(expr.name)
            if self._is_vla_binding(binding):
                runtime_size = self._vla_byte_size(binding)
                if runtime_size is not None:
                    return self._tag_unsigned(runtime_size)
            size = self._ir_type_size(ir_type)
        else:
            semantic_type = self._infer_sizeof_operand_ir_type(expr)
            if isinstance(semantic_type, UnevaluatedVLAType):
                if semantic_type.binding is None:
                    raise CodegenError('variable array query requires an existing runtime extent')
                runtime_size = self._vla_byte_size(semantic_type.binding)
                if runtime_size is None:
                    raise CodegenError('variable array query has no captured runtime extent')
                return self._tag_unsigned(runtime_size)
            size = self._ir_type_size(semantic_type)
        result = ir.Constant(int64_t, size)
        return self._tag_unsigned(result)

    def _codegen_alignof(self, expr):
        """Return alignment as an i64 constant (always unsigned in C)."""
        from pcc.frontends.c.codegen.c_types import direct_complex_query_names
        complex_names = direct_complex_query_names(expr)
        if complex_names is not None:
            alignment = builtin_scalar_layout(complex_names, str(self.module.triple)).alignment
            return self._tag_unsigned(ir.Constant(int64_t, alignment))
        if isinstance(expr, c_ast.Typename):
            ir_t = self._resolve_ast_type(expr.type)
        elif self._is_string_constant(expr):
            ir_t = self._get_ir_type("int")
        elif isinstance(expr, c_ast.ID):
            try:
                ir_type, binding = self.lookup(expr.name)
                if isinstance(binding, ir.Function):
                    return self._tag_unsigned(ir.Constant(int64_t, self._function_code_alignment()))
            except SemanticError:
                decl_type = self._lookup_decl_ast_type(expr.name)
                if decl_type is None:
                    raise
                ir_type = self._resolve_ast_type(decl_type)
            ir_t = ir_type
        else:
            ir_t = self._infer_sizeof_operand_ir_type(expr)
        alignment = self._ir_type_align(ir_t)
        if isinstance(expr, c_ast.StructRef):
            alignment = max(alignment, self._member_declared_alignment(expr))
        result = ir.Constant(int64_t, alignment)
        return self._tag_unsigned(result)

    def _member_declared_alignment(self, node):
        """What an attribute or specifier on the selected member itself asks for."""
        current = self._infer_member_aggregate_type(node)
        layout = None
        for index in self._aggregate_field_path(current, node.field.name):
            if getattr(current, "has_custom_layout", False):
                layout = self._aggregate_layout_by_index(current, index)
                current = layout.semantic_ir_type
            else:
                layout = None
                current = self._refine_member_ir_type(
                    current, index, self._aggregate_member_ir_type(current, index))
        return layout.alignment if layout is not None else 1

    def _resolve_type_str(self, type_str, depth=0):
        """Resolve typedef'd type names to their base type string."""
        if depth > 10:
            return type_str  # prevent infinite recursion
        if isinstance(type_str, list):
            type_str = type_str[0] if len(type_str) == 1 else type_str
        if isinstance(type_str, list):
            return type_str  # multi-word type, not a typedef
        key = f"__typedef_{type_str}"
        if key in self.env:
            resolved = self.env[key]
            if isinstance(resolved, str):
                # Could be a __struct_ reference or a base type name
                if resolved.startswith("__struct_"):
                    if resolved in self.env:
                        return self.env[resolved][0]
                    return int8_t  # opaque
                # Recursively resolve further typedefs
                return self._resolve_type_str(resolved, depth + 1)
            if isinstance(resolved, ir.Type):
                return resolved
            # resolved is a list — recursively resolve single-element lists
            if isinstance(resolved, list) and len(resolved) == 1:
                return self._resolve_type_str(resolved[0], depth + 1)
            return resolved
        return type_str

    def _get_ir_type(self, type_str):
        """Get IR type, resolving typedefs."""
        resolved = self._resolve_type_str(type_str)
        if isinstance(resolved, ir.Type):
            return resolved
        return self._owned_complex_abi_type(get_ir_type(resolved, str(self.module.triple)))

    def _is_unsigned_type_names(self, type_str):
        """Check if a type name list resolves to an unsigned type."""
        if isinstance(type_str, list):
            # Single-element list: check typedef chain
            if len(type_str) == 1:
                return self._is_unsigned_type_names(type_str[0])
            if builtin_integer_is_unsigned(type_str, str(self.module.triple)):
                return True
            s = " ".join(sorted(type_str))
            return s in _UNSIGNED_TYPE_NAMES
        # String: check typedef chain
        key = f"__typedef_{type_str}"
        if key in self.env:
            resolved = self.env[key]
            if isinstance(resolved, list):
                return self._is_unsigned_type_names(resolved)
            if isinstance(resolved, str):
                return self._is_unsigned_type_names(resolved)
        return type_str in _UNSIGNED_TYPE_NAMES or builtin_integer_is_unsigned(type_str.split(), str(self.module.triple))

    def _is_unsigned_scalar_decl_type(self, node_type):
        if not isinstance(node_type, c_ast.TypeDecl):
            return False
        inner = node_type.type
        if isinstance(inner, c_ast.Enum):
            return self._is_unsigned_type_names(self._enum_integer_names(inner))
        if not isinstance(inner, c_ast.IdentifierType):
            return False
        return self._is_unsigned_type_names(inner.names)

    def _has_unsigned_scalar_pointee(self, node_type):
        """Whether pointers and arrays at any depth lead to an unsigned scalar."""
        if isinstance(node_type, (c_ast.ArrayDecl, c_ast.PtrDecl)):
            child = node_type.type
            if self._is_unsigned_scalar_decl_type(child):
                return True
            return self._has_unsigned_scalar_pointee(child)
        if (isinstance(node_type, c_ast.TypeDecl) and isinstance(node_type.type, c_ast.IdentifierType)
                and len(node_type.type.names) == 1):
            # The typedef recorded this where its own names were in scope.
            return self.env.get(f"__typedef_unsigned_pointee_{node_type.type.names[0]}", False)
        return False

    def _func_decl_returns_unsigned(self, node_type):
        """Whether a result, or the scalar a pointer result leads to, is unsigned."""
        return isinstance(node_type, c_ast.FuncDecl) and (
            self._is_unsigned_scalar_decl_type(node_type.type)
            or self._has_unsigned_scalar_pointee(node_type.type))

    def _tag_value_from_decl_type(self, value, decl_type):
        if value is None:
            return value
        if isinstance(getattr(value, "type", None), ir.IntType):
            if self._is_unsigned_scalar_decl_type(decl_type):
                self._tag_unsigned(value)
            elif isinstance(decl_type, c_ast.TypeDecl):
                self._clear_unsigned(value)
        if self._has_unsigned_scalar_pointee(decl_type) and isinstance(
            getattr(value, "type", None), ir.PointerType
        ):
            self._tag_unsigned_pointee(value)
        if (
            isinstance(decl_type, c_ast.PtrDecl)
            and self._func_decl_returns_unsigned(decl_type.type)
            and isinstance(getattr(value, "type", None), ir.PointerType)
        ):
            self._tag_unsigned_return(value)
        return value

    def _checked_array_ir_type(self, element_ir_type, dim):
        """Build an array type while matching clang's oversized-object rejection."""
        if dim < 0:
            raise SemanticError("array size is negative")
        element_size = self._ir_type_size(element_ir_type)
        total_size = element_size * int(dim)
        if total_size >= (1 << 61):
            raise SemanticError(f"array is too large ({int(dim)} elements)")
        return ir.ArrayType(element_ir_type, dim)

    def _resolve_param_type(self, param):
        """Resolve a function parameter type, handling typedefs and pointers."""
        node_type = param.type if hasattr(param, "type") else param
        if isinstance(node_type, c_ast.ArrayDecl):
            inner = node_type.type
            if isinstance(inner, c_ast.ArrayDecl):
                return ir.PointerType(self._build_array_ir_type(inner))
            elem_ir_type = self._resolve_ast_type(inner)
            if isinstance(elem_ir_type, ir.VoidType):
                elem_ir_type = int8_t
            return ir.PointerType(elem_ir_type)
        if isinstance(node_type, c_ast.TypeDecl) and isinstance(
            node_type.type, c_ast.FuncDecl
        ):
            return self._build_func_ptr_type(node_type.type)
        t = self._resolve_ast_type(node_type)
        if isinstance(t, ir.ArrayType):
            return ir.PointerType(t.element)
        if isinstance(t, ir.FunctionType):
            return t.as_pointer()
        if isinstance(t, ir.VoidType):
            return None  # void params mean "no params" in C
        return t

    def _emit_vla_param_bound_side_effects(self, node_type):
        current = node_type
        while isinstance(current, c_ast.ArrayDecl):
            dim = current.dim
            if dim is not None and not isinstance(dim, c_ast.Constant):
                self.codegen(dim)
            current = current.type

    def _resolve_ast_type(self, node_type):
        """Recursively resolve an AST type to IR type, with typedef support."""
        if getattr(self, '_unevaluated_binding_depth', 0):
            return self._resolve_query_declarator(node_type)
        if isinstance(node_type, c_ast.Struct):
            return self.codegen_Struct(node_type)
        elif isinstance(node_type, c_ast.Union):
            return self.codegen_Union(node_type)
        elif isinstance(node_type, c_ast.Enum):
            return self._get_ir_type(self._enum_integer_names(node_type))
        if isinstance(node_type, c_ast.PtrDecl):
            inner = node_type.type
            if isinstance(inner, c_ast.FuncDecl):
                return self._build_func_ptr_type(inner)
            if isinstance(inner, c_ast.ArrayDecl):
                return ir.PointerType(self._build_array_ir_type(inner))
            pointee = self._resolve_ast_type(inner)
            if isinstance(pointee, ir.VoidType):
                return voidptr_t
            return ir.PointerType(pointee)
        elif isinstance(node_type, c_ast.TypeDecl):
            if isinstance(node_type.type, c_ast.IdentifierType):
                return self._get_ir_type(node_type.type.names)
            elif isinstance(node_type.type, c_ast.FuncDecl):
                return self._build_function_ir_type(node_type.type)[0]
            elif isinstance(node_type.type, c_ast.Struct):
                return self.codegen_Struct(node_type.type)
            elif isinstance(node_type.type, c_ast.Union):
                return self.codegen_Union(node_type.type)
            elif isinstance(node_type.type, c_ast.Enum):
                return self._resolve_ast_type(node_type.type)
            return int64_t
        elif isinstance(node_type, c_ast.ArrayDecl):
            return voidptr_t
        elif isinstance(node_type, c_ast.FuncDecl):
            func_type, _ = self._build_function_ir_type(node_type)
            return func_type
        return int64_t

    def _eval_dim(self, dim_node):
        """Evaluate array dimension (may be a constant or expression)."""
        if dim_node is None:
            return 0
        if isinstance(dim_node, c_ast.Constant):
            v = dim_node.value.rstrip("uUlL")
            if len(v) > 1 and v.isdigit() and v[0] == "0":
                return int(v, 8)
            return int(v, 0)
        return self._eval_const_numeric(dim_node)

    def _infer_array_count_from_initializer(self, init_node, elem_ir_type=None):
        if init_node is None:
            return None
        if isinstance(init_node, c_ast.InitList):
            exprs = list(getattr(init_node, "exprs", None) or [])
            if elem_ir_type is None and any(isinstance(expr, c_ast.NamedInitializer) for expr in exprs):
                cursor = 0
                max_index = 0
                for expr in exprs:
                    if isinstance(expr, c_ast.NamedInitializer):
                        designators = getattr(expr, "name", None) or []
                        if designators:
                            bounds = self._designator_index_bounds(designators[0])
                            if bounds is not None:
                                start, end = bounds
                                if start >= 0:
                                    cursor = start
                                    max_index = max(max_index, end + 1)
                                    cursor = end + 1
                                    continue
                    max_index = max(max_index, cursor + 1)
                    cursor += 1
                return max_index
            if elem_ir_type is not None:
                init_node = self._normalize_initializer_for_type(
                    init_node, ir.ArrayType(elem_ir_type, 0)
                )
            # A single string in braces normalizes to the literal itself.
            # Infer its bound from the decoded elements, including the NUL.
            if isinstance(init_node, c_ast.InitList):
                return len(init_node.exprs)
        if self._is_string_constant(init_node):
            return len(self._string_literal_data(init_node))
        return None

    def _build_func_ptr_type(self, func_decl_node):
        """Build an IR function pointer type from a FuncDecl AST node."""
        func_type, _ = self._build_function_ir_type(func_decl_node)
        return func_type.as_pointer()

    def _build_function_ir_type(self, func_decl_node):
        """Build an IR function type from a FuncDecl AST node."""
        ret_ir, _ = self.codegen(func_decl_node)
        param_types = []
        is_var_arg = func_decl_node.args is None
        if func_decl_node.args:
            for param in func_decl_node.args.params:
                if isinstance(param, c_ast.EllipsisParam):
                    is_var_arg = True
                    continue
                if isinstance(param, (c_ast.Typename, c_ast.Decl)):
                    t = self._resolve_param_type(param)
                    if t is not None:
                        param_types.append(t)
        if isinstance(ret_ir, ir.VoidType):
            ret_ir = ir.VoidType()
        function_type = ir.FunctionType(ret_ir, param_types, var_arg=is_var_arg)
        # Typedefs, members, elements and casts all reuse this type object.
        function_type.returns_unsigned = self._func_decl_returns_unsigned(func_decl_node)
        return function_type, ret_ir

    def _build_future_funcdef_ir_type(self, func_def_node):
        """Build the most specific callable type we can infer for a FuncDef."""
        ret_ir, _ = self.codegen(func_def_node.decl.type)
        param_infos, is_var_arg = self._funcdef_param_infos(func_def_node)
        if getattr(func_def_node.decl.type, "args", None) is None:
            is_var_arg = True
        arg_types = [param_type for _name, param_type, _decl in param_infos]
        if isinstance(ret_ir, ir.VoidType):
            ret_ir = ir.VoidType()
        function_type = ir.FunctionType(ret_ir, arg_types, var_arg=is_var_arg)
        function_type.returns_unsigned = self._func_decl_returns_unsigned(func_def_node.decl.type)
        return function_type, ret_ir

    def _funcdef_param_infos(self, node):
        infos = []
        is_var_arg = False
        if not node.decl.type.args:
            return infos, is_var_arg

        knr_param_decls = {
            decl.name: decl for decl in (getattr(node, "param_decls", None) or [])
        }

        for index, param in enumerate(node.decl.type.args.params):
            if isinstance(param, c_ast.EllipsisParam):
                is_var_arg = True
                continue

            decl = param
            if isinstance(param, c_ast.ID):
                decl = knr_param_decls.get(param.name)
                if decl is None:
                    infos.append((param.name, int32_t, None))
                    continue

            t = self._resolve_param_type(decl)
            if t is None:
                continue

            pname = getattr(decl, "name", None)
            if not isinstance(pname, str):
                pname = f"arg{index}"
            infos.append((pname, t, decl))

        return infos, is_var_arg

    def _safe_load(self, ptr, name=""):
        """Load from ptr, guard against non-pointer types."""
        if not isinstance(ptr.type, ir.PointerType):
            return ptr
        if isinstance(ptr.type.pointee, ir.FunctionType):
            return ptr  # function pointers are first-class as pointers
        if self._volatile_access and self._is_volatile_load(ptr):
            return self.builder.load_volatile(ptr, name=name)
        try:
            return self.builder.load(ptr, name=name)
        except Exception:
            return ptr

    @staticmethod
    def _constant_raw_value(value):
        raw_value = getattr(value, "value", None)
        if raw_value is None:
            raw_value = getattr(value, "constant", None)
        return raw_value

    def _decay_array_value_to_pointer(self, value, name="arraydecay"):
        """Convert an array value (including string literals) to &value[0]."""
        if not isinstance(value.type, ir.ArrayType):
            return value
        base = value
        if isinstance(value, ir.values.Constant):
            gv = ir.GlobalVariable(
                self.module, value.type, self.module.get_unique_name("strlit")
            )
            gv.initializer = value
            gv.global_constant = True
            gv.linkage = "internal"
            base = gv
        elif not isinstance(getattr(value, "type", None), ir.PointerType):
            base = self._alloca_in_entry(value.type, f"{name}.tmp")
            self._safe_store(value, base)
        idx0 = ir.Constant(int64_t, 0)
        result = self.builder.gep(base, [idx0, idx0], name=name)
        if self._is_unsigned_pointee(value) or self._is_unsigned_pointee(base):
            self._tag_unsigned_pointee(result)
        if self._is_unsigned_return(value) or self._is_unsigned_return(base):
            self._tag_unsigned_return(result)
        return result

    def _decay_array_expr_to_pointer(self, expr_node, value, name="arrayexprdecay"):
        """Apply array-to-pointer decay using the expression's semantic type."""
        semantic_type = self._get_expr_ir_type(expr_node)
        if isinstance(semantic_type, ir.ArrayType):
            if isinstance(getattr(value, "type", None), ir.ArrayType):
                return self._decay_array_value_to_pointer(value, name)
            if (
                isinstance(getattr(value, "type", None), ir.PointerType)
                and value.type.pointee == semantic_type
            ):
                idx0 = ir.Constant(int64_t, 0)
                result = self.builder.gep(value, [idx0, idx0], name=name)
                if self._is_unsigned_pointee(value):
                    self._tag_unsigned_pointee(result)
                if self._is_unsigned_return(value):
                    self._tag_unsigned_return(result)
                return result
        return self._decay_array_value_to_pointer(value, name)

    def _safe_store(self, value, ptr):
        """Store value to ptr, auto-converting types if needed."""
        if value is None or ptr is None:
            return
        if isinstance(value.type, ir.VoidType):
            return  # Can't store void
        if not isinstance(ptr.type, ir.PointerType):
            return
        if hasattr(ptr.type, "pointee") and value.type != ptr.type.pointee:
            value = self._implicit_convert(
                value,
                ptr.type.pointee,
                target_unsigned=(
                    True if self._is_unsigned_binding(ptr) else None
                ),
            )
        if self._volatile_slots and self._is_volatile_store(ptr):
            self.builder.store_volatile(value, ptr)
            return
        self.builder.store(value, ptr)

    def _implicit_convert(self, val, target_type, *, target_unsigned=None):
        """Convert val to target_type if needed (implicit C promotion/truncation)."""
        if val is None or isinstance(val.type, ir.VoidType):
            # Can't convert void — return a zero of target type
            if isinstance(target_type, ir.VoidType):
                return val
            return self._zero_initializer(target_type)
        if self._same_ir_type_semantics(val.type, target_type):
            return self._apply_integer_target_signedness(val, target_unsigned)
        if (is_vector_ir_type(val.type) or is_vector_ir_type(target_type)) and not isinstance(
                target_type, ir.VoidType):
            return self._convert_vector(val, target_type)
        if _is_complex_ir_type(val.type) or _is_complex_ir_type(target_type):
            return self._convert_complex(val, target_type, target_unsigned)
        if isinstance(target_type, ir.IntType) and target_type.width == 1:
            return self._tag_unsigned(self._to_bool(val))
        if isinstance(val.type, ir.IntType) and self._is_floating_ir_type(target_type):
            return self._int_to_float(val, target_type)
        if self._is_floating_ir_type(val.type) and isinstance(target_type, ir.IntType):
            folded = convert_number(val, target_type, target_unsigned is True)
            if folded is not None:
                return self._apply_integer_target_signedness(folded, target_unsigned)
            if target_unsigned is True:
                return self._tag_unsigned(self.builder.fptoui(val, target_type))
            return self._apply_integer_target_signedness(
                self.builder.fptosi(val, target_type), target_unsigned
            )
        if self._is_floating_ir_type(val.type) and self._is_floating_ir_type(
            target_type
        ):
            float_width = floating_ir_width(val.type)
            target_width = floating_ir_width(target_type)
            if float_width < target_width:
                return self.builder.fpext(val, target_type)
            if float_width > target_width:
                return self.builder.fptrunc(val, target_type)
            return val
        # int -> int (wider or narrower)
        if isinstance(val.type, ir.IntType) and isinstance(target_type, ir.IntType):
            if val.type.width < target_type.width:
                if self._is_unsigned_val(val):
                    result = self.builder.zext(val, target_type)
                    return self._apply_integer_target_signedness(
                        result,
                        True if target_unsigned is None else target_unsigned,
                    )
                return self._apply_integer_target_signedness(
                    self.builder.sext(val, target_type), target_unsigned
                )
            elif val.type.width > target_type.width:
                result = self.builder.trunc(val, target_type)
                if target_unsigned is None:
                    target_unsigned = self._is_unsigned_val(val)
                return self._apply_integer_target_signedness(result, target_unsigned)
            return self._apply_integer_target_signedness(val, target_unsigned)
        # int -> pointer (e.g., NULL assignment, p = 0)
        if isinstance(val.type, ir.IntType) and isinstance(target_type, ir.PointerType):
            # `inttoptr` zero-extends. A narrower signed value keeps its sign
            # first, so that `(void *)-1` is the address with every bit set.
            if val.type.width < int64_t.width and not self._is_unsigned_val(val):
                constant = getattr(val, "constant", None) if isinstance(val, ir.Constant) else None
                if constant is None:
                    val = self.builder.sext(val, int64_t)
                elif isinstance(constant, int) and constant < 0:
                    val = ir.Constant(int64_t, constant)
            # inttoptr only works for simple pointer types, not function pointers
            raw_ptr = self.builder.inttoptr(val, voidptr_t)
            if target_type == voidptr_t:
                return raw_ptr
            return self.builder.bitcast(raw_ptr, target_type)
        # pointer -> int
        if isinstance(val.type, ir.PointerType) and isinstance(target_type, ir.IntType):
            return self.builder.ptrtoint(val, target_type)
        # pointer -> different pointer
        if isinstance(val.type, ir.PointerType) and isinstance(
            target_type, ir.PointerType
        ):
            result = self.builder.bitcast(val, target_type)
            if self._is_unsigned_pointee(val):
                self._tag_unsigned_pointee(result)
            if self._is_unsigned_return(val):
                self._tag_unsigned_return(result)
            return result
        # array -> pointer (string literal to char*)
        if isinstance(val.type, ir.ArrayType) and isinstance(
            target_type, ir.PointerType
        ):
            ptr = self._decay_array_value_to_pointer(val)
            if self._same_ir_type_semantics(ptr.type, target_type):
                return ptr
            return self.builder.bitcast(ptr, target_type)
        return val

    def _is_scalar_ir_type(self, ir_type):
        return (
            isinstance(ir_type, (ir.IntType, ir.PointerType))
            or self._is_floating_ir_type(ir_type)
        )

    def _is_aggregate_ir_type(self, ir_type):
        return _is_struct_ir_type(ir_type) or getattr(ir_type, "is_union", False)

    def _same_ir_type_semantics(self, lhs, rhs):
        if lhs is rhs:
            return True
        if type(lhs) is not type(rhs):
            return False
        if isinstance(lhs, ir.PointerType):
            return (
                getattr(lhs, "addrspace", 0) == getattr(rhs, "addrspace", 0)
                and self._same_ir_type_semantics(lhs.pointee, rhs.pointee)
            )
        if isinstance(lhs, ir.ArrayType):
            return lhs.count == rhs.count and self._same_ir_type_semantics(
                lhs.element, rhs.element
            )
        return str(lhs) == str(rhs) and _is_complex_ir_type(lhs) == _is_complex_ir_type(rhs)

    def _validate_explicit_cast(self, source_type, target_type):
        if isinstance(target_type, ir.VoidType):
            return

        if _is_complex_ir_type(source_type) or _is_complex_ir_type(target_type):
            self._require_complex_arithmetic(source_type, target_type)
            return

        if self._is_aggregate_ir_type(target_type) or isinstance(
            target_type, ir.ArrayType
        ):
            raise SemanticError("invalid cast to non-scalar type")

        if self._is_aggregate_ir_type(source_type):
            raise SemanticError("invalid cast from non-scalar type")

        if isinstance(source_type, ir.ArrayType):
            if not isinstance(target_type, ir.PointerType):
                raise SemanticError("invalid cast from array type")
            return

        if self._is_floating_ir_type(source_type) and isinstance(
            target_type, ir.PointerType
        ):
            raise SemanticError("invalid cast from floating type to pointer type")

        if isinstance(source_type, ir.PointerType) and self._is_floating_ir_type(
            target_type
        ):
            raise SemanticError("invalid cast from pointer type to floating type")

        if self._is_scalar_ir_type(source_type) and self._is_scalar_ir_type(
            target_type
        ):
            return

        raise SemanticError("invalid cast expression")

    def _extend_call_result(self, result, returns_unsigned=False):
        self._require_complex_call_abi(result.type)
        if isinstance(result.type, ir.PointerType) and returns_unsigned:
            return self._tag_unsigned_pointee(result)
        if not isinstance(result.type, ir.IntType):
            return result
        if returns_unsigned:
            self._tag_unsigned(result)
        else:
            self._clear_unsigned(result)
        return result

    def _to_bool(self, val, name="cond"):
        """Convert any value to an i1 boolean (!=0)."""
        if isinstance(val.type, ir.IntType):
            if val.type.width == 1:
                return val
            return self.builder.icmp_signed("!=", val, ir.Constant(val.type, 0), name)
        elif isinstance(val.type, ir.PointerType):
            null = ir.Constant(val.type, None)
            return self.builder.icmp_unsigned("!=", val, null, name)
        elif _is_complex_ir_type(val.type):
            return self._complex_to_bool(val, name)
        elif is_vector_ir_type(val.type):
            raise SemanticError("a vector is used where a scalar is required")
        elif isinstance(val.type, ir.ArrayType):
            return ir.Constant(ir.IntType(1), 1)  # it decays to a pointer to an object, never null
        else:
            return self.builder.fcmp_unordered(
                "!=", val, ir.Constant(val.type, 0.0), name
            )

    def _ir_type_align(self, ir_type):
        """Return natural alignment of an IR type in bytes."""
        if isinstance(ir_type, (UnevaluatedVLAType, ir.ArrayType)):
            return self._ir_type_align(ir_type.element)
        if not _is_struct_ir_type(ir_type) or getattr(ir_type, "custom_align", None) is not None:
            return _ir_type_align_static(ir_type)
        # Each access path asks for every record on it, and a record for those inside of it.
        elements, alignment = getattr(ir_type, "known_alignment", None) or (None, 0)
        if elements is not ir_type.elements or not elements:
            elements, alignment = ir_type.elements, _ir_type_align_static(ir_type)
            if not self._awaits_body(ir_type):
                ir_type.known_alignment = elements, alignment
        return alignment

    def _awaits_body(self, ir_type):
        """Whether the type is a record without members, which can get them later, or contains one."""
        while isinstance(ir_type, ir.ArrayType):
            ir_type = ir_type.element
        return (_is_struct_ir_type(ir_type) and getattr(ir_type, "known_alignment", None) is None
                and (not ir_type.elements or any([self._awaits_body(element) for element in ir_type.elements])))

    def _ir_type_size(self, ir_type):
        """Compute byte size of an IR type with proper alignment/padding."""
        if isinstance(ir_type, UnevaluatedVLAType):
            raise CodegenError('variable array query requires an existing runtime extent')
        if isinstance(ir_type, ir.ArrayType):
            return ir_type.count * self._ir_type_size(ir_type.element)
        if getattr(ir_type, "is_opaque", False):
            raise CodegenError("a structure or union with an incomplete type has no size")
        return _ir_type_size_static(ir_type)

    @staticmethod
    def _align_up(value, align):
        if align <= 1:
            return value
        return (value + align - 1) & ~(align - 1)

    def _c11_alignment(self, decl):
        """Only the C17 _Alignas part of a declaration's alignment, or None."""
        return self._declared_alignment(decl, gnu=False)

    def _declared_alignment(self, decl, gnu=True):
        """C17 6.7.5: the strictest alignment specifier of a declaration, or None.

        A zero alignment has no effect (6.7.5p6); any other value must be a
        power of two. The type form denotes that type's alignment.
        """
        values = []
        for specifier in getattr(decl, "align", ()) or ():
            value = specifier.alignment
            if isinstance(value, c_ast.Typename):
                values.append(self._ir_type_align(self._resolve_ast_type(value.type)))
                continue
            alignment = self._eval_const_numeric(value)
            if alignment == 0:
                continue
            if alignment < 0 or alignment & (alignment - 1):
                raise SemanticError(f"alignment {alignment} is not a positive power of two")
            values.append(alignment)
        if gnu:
            from pcc.frontends.c.codegen.c_gnu_attributes import TypedefAlignment, gnu_alignment
            attributes = getattr(decl, "attributes", ()) or ()
            gnu_value = gnu_alignment(attributes, self._eval_const_numeric)
            if gnu_value is not None:
                inherited = [attribute for attribute in attributes if isinstance(attribute, TypedefAlignment)]
                if inherited:
                    natural = self._ir_type_align(self._resolve_ast_type(decl.type))
                    for attribute in inherited:
                        value = gnu_alignment([attribute], self._eval_const_numeric)
                        if value < natural:
                            raise CodegenError(
                                f"GNU attribute 'aligned({value})' on typedef '{attribute.typedef}' "
                                "lowers its type's alignment, which is not implemented")
                values.append(gnu_value)
        return max(values) if values else None

    def _function_code_alignment(self):
        """The alignment every target gives a function: one instruction, or a byte on x86."""
        return 1 if "x86_64" in str(self.module.triple) else 4

    def _function_code_placement(self):
        """The alignment at which the owned emitters place every function."""
        return 16 if "x86_64" in str(self.module.triple) else 4

    def _check_function_alignment(self, decl):
        requested = self._declared_alignment(decl)
        if requested is not None and requested > self._function_code_placement():
            raise CodegenError(f"GNU aligned({requested}) on function '{decl.name}' is not implemented")

    @staticmethod
    def _backend_frame_alignment(ir_type):
        """Alignment the self backend gives a frame slot: its IR body's natural alignment.

        Layout-backed records whose recorded alignment exceeds eight bytes use
        a byte-array body, so the backend cannot see their alignment.
        """
        from pcc.frontends.c.codegen.c_layout import ir_type_align
        custom = getattr(ir_type, "custom_align", None)
        if custom is not None and custom > 8:
            return 1
        if isinstance(ir_type, ir.ArrayType):
            return CCodeGenerator._backend_frame_alignment(ir_type.element)
        return ir_type_align(ir_type)

    def _pack_limit(self, node):
        """The largest alignment that `#pragma pack` lets the members of a record have, or 0."""
        from pcc.frontends.c.parse.pragma_pack import pack_limit
        return pack_limit(getattr(node, "attributes", ()))

    def _member_needs_explicit_layout(self, decl):
        """A member whose alignment the natural IR record cannot express."""
        if getattr(decl, "align", ()):
            return True
        from pcc.frontends.c.codegen.c_gnu_attributes import attributes_named
        attributes = getattr(decl, "attributes", ())
        if attributes_named(attributes, "aligned") or attributes_named(attributes, "packed"):
            return True
        if decl.bitsize is not None:
            return False
        member_type = self._resolve_struct_member_ir_type(decl)
        while isinstance(member_type, ir.ArrayType):
            member_type = member_type.element
        custom = getattr(member_type, "custom_align", None)
        return custom is not None and custom != ir_body_align(member_type)

    def _resolve_struct_member_ir_type(self, decl):
        if isinstance(decl.type, c_ast.Struct):
            return self.codegen_Struct(decl.type)
        if isinstance(decl.type, c_ast.Union):
            return self.codegen_Union(decl.type)
        if isinstance(decl.type, c_ast.TypeDecl) and isinstance(
            decl.type.type, c_ast.Struct
        ):
            return self.codegen_Struct(decl.type.type)
        if isinstance(decl.type, c_ast.TypeDecl) and isinstance(
            decl.type.type, c_ast.Union
        ):
            return self.codegen_Union(decl.type.type)
        if isinstance(decl.type, c_ast.ArrayDecl):
            def _build_array_type(arr_node):
                dim = self._eval_dim(arr_node.dim) if arr_node.dim else 0
                if isinstance(arr_node.type, c_ast.ArrayDecl):
                    inner = _build_array_type(arr_node.type)
                else:
                    inner = self._resolve_ast_type(arr_node.type)
                return self._checked_array_ir_type(inner, dim)

            return _build_array_type(decl.type)
        if isinstance(decl.type, c_ast.PtrDecl):
            return self._resolve_ast_type(decl.type)
        if isinstance(decl.type, c_ast.TypeDecl):
            return self._resolve_ast_type(decl.type)
        return int64_t

    def _aggregate_member_names(self, aggregate_type):
        return list(getattr(aggregate_type, "members", ()) or [])

    def _aggregate_member_ir_type(self, aggregate_type, field_index):
        if getattr(aggregate_type, "is_union", False):
            member_types_by_index = getattr(
                aggregate_type, "member_types_by_index", None
            )
            if member_types_by_index is not None:
                return member_types_by_index[field_index]
            member_names = self._aggregate_member_names(aggregate_type)
            return aggregate_type.member_types[member_names[field_index]]
        return aggregate_type.elements[field_index]

    def _aggregate_member_decl_type(self, aggregate_type, field_index):
        member_decl_types_by_index = getattr(
            aggregate_type, "member_decl_types_by_index", None
        )
        if member_decl_types_by_index is not None:
            if field_index < len(member_decl_types_by_index):
                return member_decl_types_by_index[field_index]
            return None

        member_decl_types = getattr(aggregate_type, "member_decl_types", None)
        if isinstance(member_decl_types, dict):
            member_names = self._aggregate_member_names(aggregate_type)
            if field_index < len(member_names):
                return member_decl_types.get(member_names[field_index])
            return None
        if member_decl_types is not None and field_index < len(member_decl_types):
            return member_decl_types[field_index]
        return None

    def _aggregate_visible_field_paths(self, aggregate_type):
        visible_paths = getattr(aggregate_type, "visible_field_paths", None)
        if isinstance(visible_paths, dict):
            return visible_paths

        visible_paths = {}
        member_names = self._aggregate_member_names(aggregate_type)
        for field_index, member_name in enumerate(member_names):
            if member_name is not None:
                visible_paths.setdefault(member_name, (field_index,))
        return visible_paths

    def _compute_visible_field_paths(self, member_names, member_types):
        visible_paths = {}
        for field_index, (member_name, member_type) in enumerate(
            zip(member_names, member_types)
        ):
            if member_name is not None:
                visible_paths.setdefault(member_name, (field_index,))
                continue
            if not self._is_aggregate_ir_type(member_type):
                continue
            nested_paths = self._aggregate_visible_field_paths(member_type)
            for nested_name, nested_path in nested_paths.items():
                visible_paths.setdefault(
                    nested_name, (field_index,) + tuple(nested_path)
                )
        return visible_paths

    def _aggregate_field_path(self, aggregate_type, field_name):
        return self._aggregate_visible_field_paths(aggregate_type).get(field_name)

    def _aggregate_direct_member_index(self, aggregate_type, field_name):
        member_names = self._aggregate_member_names(aggregate_type)
        for field_index, member_name in enumerate(member_names):
            if member_name == field_name:
                return field_index
        named_member_indices = getattr(aggregate_type, "named_member_indices", None)
        if isinstance(named_member_indices, dict):
            return named_member_indices.get(field_name)
        return None

    def _aggregate_layout_by_index(self, aggregate_type, field_index):
        field_layouts_by_index = getattr(aggregate_type, "field_layouts_by_index", None)
        if field_layouts_by_index is None or field_index >= len(field_layouts_by_index):
            return None
        return field_layouts_by_index[field_index]

    def _bitfield_storage_ir_type(self, decl):
        """The integer type whose units hold the field: its declared type, or a byte for ``_Bool``."""
        declared = self._bitfield_declared_ir_type(decl)
        return int8_t if declared.width == 1 else declared

    def _bitfield_declared_ir_type(self, decl):
        declared = self._resolve_ast_type(decl.type)
        return declared if isinstance(declared, ir.IntType) else int32_t

    def _raw_layout_struct_type(
        self, size_bytes, align_bytes, type_name=None, existing_type=None, body=None
    ):
        align_map = {8: int64_t, 4: int32_t, 2: int16_t, 1: int8_t}
        identified_name = type_name or self._aggregate_type_name("layout")
        if body is None:
            if size_bytes <= 0:
                body = []
            elif align_bytes <= 1:
                body = [ir.ArrayType(int8_t, size_bytes)]
            else:
                align_type = align_map.get(align_bytes)
                if align_type is None or size_bytes < align_bytes:
                    body = [ir.ArrayType(int8_t, size_bytes)]
                else:
                    pad_size = size_bytes - align_bytes
                    if pad_size > 0:
                        body = [align_type, ir.ArrayType(int8_t, pad_size)]
                    else:
                        body = [align_type]
        if existing_type is not None:
            storage_type = existing_type
        else:
            storage_type = self.module.context.get_identified_type(identified_name)
        if storage_type.is_opaque:
            from pcc.ir.compat import set_struct_body
            set_struct_body(storage_type, body)
        storage_type.custom_size = size_bytes
        storage_type.custom_align = align_bytes
        storage_type.has_custom_layout = True
        return storage_type

    def _unnamed_bitfield_aligns_record(self):
        """AAPCS64 counts an unnamed bit-field's type; Apple and SysV x86-64 do not."""
        return is_aarch64_linux_triple(str(self.module.triple))

    def _packed_bitfield_layout(self, decl, current_bit):
        """GCC packed bit-field: placed at the next bit, read through its exact byte window.

        The window starts at the field's first byte and covers span bytes; a
        span of 3, 5, 6 or 7 bytes is accessed byte by byte, so no access
        reaches past the field's bytes. Returns None for a zero-width field.
        """
        declared = self._bitfield_declared_ir_type(decl)
        bit_width = self._eval_const_numeric(decl.bitsize)
        if bit_width == 0:
            return None
        start = current_bit // 8
        bit_offset = current_bit - start * 8
        span = (bit_offset + bit_width + 7) // 8
        if span > 8:
            raise CodegenError(f"packed bit-field '{decl.name}' spanning {span} bytes is not implemented")
        window = 1 << (span - 1).bit_length()
        return StructFieldLayout(
            name=decl.name,
            byte_offset=start,
            semantic_ir_type=declared,
            decl_type=decl.type,
            is_bitfield=True,
            storage_byte_offset=start,
            storage_ir_type=ir.IntType(window * 8),
            bit_offset=bit_offset,
            bit_width=bit_width,
            is_unsigned=self._is_unsigned_scalar_decl_type(decl.type),
            storage_span=span if span != window else 0,
            storage_align=1,
        )

    def _custom_layout_storage_segments(self, field_layouts_by_index, size_bytes, align_bytes):
        segments = self._unchecked_storage_segments(field_layouts_by_index, size_bytes)
        if segments is None:
            return None
        # The segments become an IR struct body whose elements sit at their
        # natural offsets; a body that would move a member (packed records),
        # outgrow the record or be less aligned than it is replaced by raw bytes.
        cursor = 0
        body_align = 1
        for segment in segments:
            align = ir_body_align(segment.ir_type)
            body_align = max(body_align, align)
            cursor = self._align_up(cursor, align)
            if cursor != segment.byte_offset:
                return None
            cursor += self._ir_type_size(segment.ir_type)
        if self._align_up(cursor, body_align) > size_bytes or body_align < min(align_bytes, 8):
            return None
        return segments

    def _unchecked_storage_segments(self, field_layouts_by_index, size_bytes):
        segments = []
        cursor = 0

        for field_index, layout in enumerate(field_layouts_by_index):
            if layout.is_bitfield:
                start = layout.storage_byte_offset
                storage_size = self._ir_type_size(layout.storage_ir_type)
                segment = segments[-1] if segments and segments[-1].kind == "bitfield_storage" else None
                if segment is not None and start == segment.byte_offset and start + storage_size > cursor:
                    # A wider unit starts at the same byte as the narrower one before it.
                    segment.ir_type = layout.storage_ir_type
                    cursor = start + storage_size
                if segment is None or not (segment.byte_offset <= start and start + storage_size <= cursor):
                    if start < cursor:
                        return None
                    if start > cursor:
                        segments.append(
                            StructStorageSegment(
                                kind="padding",
                                byte_offset=cursor,
                                ir_type=ir.ArrayType(int8_t, start - cursor),
                            )
                        )
                    segment = StructStorageSegment(
                        kind="bitfield_storage",
                        byte_offset=start,
                        ir_type=layout.storage_ir_type,
                        bitfield_indices=(field_index,),
                    )
                    segments.append(segment)
                    cursor = max(cursor, start + storage_size)
                else:
                    segment.bitfield_indices = segment.bitfield_indices + (field_index,)
                continue

            start = layout.byte_offset
            if start < cursor:
                return None
            if start > cursor:
                segments.append(
                    StructStorageSegment(
                        kind="padding",
                        byte_offset=cursor,
                        ir_type=ir.ArrayType(int8_t, start - cursor),
                    )
                )
            segments.append(
                StructStorageSegment(
                    kind="field",
                    byte_offset=start,
                    ir_type=layout.semantic_ir_type,
                    field_index=field_index,
                )
            )
            cursor = start + self._ir_type_size(layout.semantic_ir_type)

        if cursor < size_bytes:
            segments.append(
                StructStorageSegment(
                    kind="padding",
                    byte_offset=cursor,
                    ir_type=ir.ArrayType(int8_t, size_bytes - cursor),
                )
            )

        return segments

    def _build_layout_backed_struct(self, node):
        from pcc.frontends.c.codegen.c_gnu_attributes import attributes_named, gnu_alignment
        record_packed = bool(attributes_named(getattr(node, "attributes", ()), "packed"))
        # `#pragma pack` limits the alignment of each member, also what `aligned` or
        # `packed` says of it. A bit-field then follows the one before it, as in a
        # packed record, but its limited alignment still counts for the record.
        pack_limit = self._pack_limit(node)
        any_packed_bitfield = False
        current_bit = 0
        max_align = 1
        zero_width_align = 1  # of packed zero-width bit-fields, where the ABI counts them
        limited_align = 1  # of the bit-fields under `#pragma pack`
        member_names = []
        member_decl_types = []
        member_types = []
        field_layouts = {}
        field_layouts_by_index = []

        for decl in node.decls:
            if decl.bitsize is not None and getattr(decl, "align", ()):
                raise SemanticError("an alignment specifier cannot apply to a bit-field")
            if decl.bitsize is not None and (
                    record_packed or pack_limit or attributes_named(getattr(decl, "attributes", ()), "packed")):
                any_packed_bitfield = True
                layout = self._packed_bitfield_layout(decl, current_bit)
                if layout is None:
                    # A zero-width bit-field still aligns the next member to
                    # its type, and in AAPCS64 the packed record as well.
                    unit_align = self._ir_type_align(self._bitfield_storage_ir_type(decl))
                    current_bit = self._align_up(current_bit, unit_align * 8)
                    if self._unnamed_bitfield_aligns_record():
                        zero_width_align = max(zero_width_align, unit_align)
                    continue
                if pack_limit and (decl.name is not None or self._unnamed_bitfield_aligns_record()):
                    limited_align = max(limited_align, min(
                        pack_limit, self._ir_type_align(self._bitfield_storage_ir_type(decl))))
                if decl.name is not None:
                    field_layouts[decl.name] = layout
                field_layouts_by_index.append(layout)
                member_names.append(decl.name)
                member_decl_types.append(decl.type)
                member_types.append(layout.semantic_ir_type)
                current_bit += layout.bit_width
                continue
            if decl.bitsize is not None:
                semantic_ir_type = self._bitfield_declared_ir_type(decl)
                storage_ir_type = self._bitfield_storage_ir_type(decl)
                storage_bits = storage_ir_type.width
                bit_width = self._eval_const_numeric(decl.bitsize)
                if decl.name is not None or self._unnamed_bitfield_aligns_record():
                    max_align = max(max_align, self._ir_type_align(storage_ir_type))
                if bit_width == 0:
                    current_bit = self._align_up(current_bit, storage_bits)
                    continue
                unit_start = (current_bit // storage_bits) * storage_bits
                if current_bit + bit_width > unit_start + storage_bits:
                    current_bit = self._align_up(current_bit, storage_bits)
                    unit_start = current_bit
                layout = StructFieldLayout(
                    name=decl.name,
                    byte_offset=current_bit // 8,
                    semantic_ir_type=semantic_ir_type,
                    decl_type=decl.type,
                    is_bitfield=True,
                    storage_byte_offset=unit_start // 8,
                    storage_ir_type=storage_ir_type,
                    bit_offset=current_bit - unit_start,
                    bit_width=bit_width,
                    is_unsigned=self._is_unsigned_scalar_decl_type(decl.type),
                )
                if decl.name is not None:
                    field_layouts[decl.name] = layout
                field_layouts_by_index.append(layout)
                member_names.append(decl.name)
                member_decl_types.append(decl.type)
                member_types.append(semantic_ir_type)
                current_bit += bit_width
                continue

            semantic_ir_type = self._resolve_struct_member_ir_type(decl)
            member_align = self._ir_type_align(semantic_ir_type)
            if record_packed or attributes_named(getattr(decl, "attributes", ()), "packed"):
                # GCC packed: no padding before the member; aligned may raise it.
                member_align = 1
            requested = self._declared_alignment(decl)
            if requested is not None:
                if getattr(decl, "align", ()) and requested < member_align:
                    raise SemanticError(f"alignment {requested} of member '{decl.name}' is less strict "
                                        f"than its type's {member_align}")
                member_align = max(member_align, requested)
            if pack_limit:
                member_align = min(member_align, pack_limit)
                requested = min(requested or 0, pack_limit)
            align_bits = member_align * 8
            current_bit = self._align_up(current_bit, align_bits)
            max_align = max(max_align, member_align)
            layout = StructFieldLayout(
                name=decl.name,
                byte_offset=current_bit // 8,
                semantic_ir_type=semantic_ir_type,
                decl_type=decl.type,
                alignment=requested or 0,
            )
            if decl.name is not None:
                field_layouts[decl.name] = layout
            field_layouts_by_index.append(layout)
            member_names.append(decl.name)
            member_decl_types.append(decl.type)
            member_types.append(semantic_ir_type)
            current_bit += self._ir_type_size(semantic_ir_type) * 8

        max_align = max(max_align, zero_width_align, limited_align)
        if record_packed:
            max_align = max(zero_width_align, limited_align)
            for decl in node.decls:
                requested = self._declared_alignment(decl)
                if requested is not None:
                    max_align = max(max_align, min(requested, pack_limit or requested))
        record_alignment = gnu_alignment(getattr(node, "attributes", ()), self._eval_const_numeric)
        if record_alignment is not None:
            max_align = max(max_align, record_alignment)
        size_bits = self._align_up(current_bit, max_align * 8)
        size_bytes = max(1, size_bits // 8)
        type_name = None
        existing_type = None
        if node.name:
            tag_key = self._tag_type_key(node.name)
            if tag_key in self.env:
                existing_type = self.env[tag_key][0]
            type_name = self._aggregate_type_name("struct", node.name)
        storage_segments = None if any_packed_bitfield else self._custom_layout_storage_segments(
            field_layouts_by_index, size_bytes, max_align
        )
        struct_type = self._raw_layout_struct_type(
            size_bytes,
            max_align,
            type_name,
            existing_type=existing_type,
            body=(
                [segment.ir_type for segment in storage_segments]
                if storage_segments is not None
                else None
            ),
        )
        struct_type.members = member_names
        struct_type.member_decl_types = member_decl_types
        struct_type.field_layouts = field_layouts
        struct_type.field_layouts_by_index = field_layouts_by_index
        if storage_segments is not None:
            struct_type.storage_segments = storage_segments
        struct_type.named_member_indices = {
            name: index
            for index, name in enumerate(member_names)
            if name is not None
        }
        struct_type.visible_field_paths = self._compute_visible_field_paths(
            member_names, member_types
        )
        if node.name:
            self.define(self._tag_type_key(node.name), (struct_type, None))
        return struct_type

    def _byte_offset_ptr(self, base_ptr, byte_offset, target_ptr_type, name="fieldptr"):
        byte_ptr = self.builder.bitcast(base_ptr, voidptr_t, name=f"{name}.base")
        if byte_offset:
            byte_ptr = self.builder.gep(
                byte_ptr,
                [ir.Constant(int64_t, byte_offset)],
                name=f"{name}.offs",
            )
        byte_pointee = getattr(byte_ptr.type, "pointee", None)
        target_pointee = getattr(target_ptr_type, "pointee", None)
        if byte_pointee != target_pointee:
            return self.builder.bitcast(byte_ptr, target_ptr_type, name=name)
        return byte_ptr

    @staticmethod
    def _bitfield_mask(bit_width):
        if bit_width <= 0:
            return 0
        return (1 << bit_width) - 1

    def _bitfield_window_bytes(self, ref):
        byte_ptr = self.builder.bitcast(ref.container_ptr, voidptr_t, "bitfieldptr.bytes")
        return [
            self.builder.gep(byte_ptr, [ir.Constant(int64_t, index)], name="bitfieldptr.byte")
            if index else byte_ptr
            for index in range(ref.storage_span)
        ]

    def _load_bitfield_window(self, ref, container_ptr, align):
        if not ref.storage_span:
            return self.builder.load(container_ptr, align=align)
        # Little-endian assembly of a 3/5/6/7-byte window; the bytes above it are zero.
        value = None
        for index, byte_ptr in enumerate(self._bitfield_window_bytes(ref)):
            byte = self.builder.zext(self.builder.load(byte_ptr, align=1), ref.storage_ir_type, "bitfield.byte")
            if index:
                byte = self.builder.shl(byte, ir.Constant(ref.storage_ir_type, 8 * index), "bitfield.byteshift")
                value = self.builder.or_(value, byte, "bitfield.bytes")
            else:
                value = byte
        return value

    def _store_bitfield_window(self, ref, value, container_ptr, align):
        if not ref.storage_span:
            self.builder.store(value, container_ptr, align=align)
            return
        for index, byte_ptr in enumerate(self._bitfield_window_bytes(ref)):
            part = value
            if index:
                part = self.builder.lshr(value, ir.Constant(ref.storage_ir_type, 8 * index), "bitfield.byteshift")
            self.builder.store(self.builder.trunc(part, int8_t, "bitfield.byte"), byte_ptr, align=1)

    @staticmethod
    def _bitfield_value_type(bit_width, semantic_ir_type, is_unsigned):
        """The type and signedness of a bit-field's value after C17 6.3.1.1p2.

        An ``int`` that holds every value of the field is its promoted type,
        whatever the declared type is; GCC and Clang extend this to fields of
        the types wider than ``int``. Only a wider field keeps its own type.
        """
        if semantic_ir_type.width == 1 or bit_width > int32_t.width:
            return semantic_ir_type, is_unsigned
        return int32_t, is_unsigned and bit_width == int32_t.width

    def _load_bitfield(self, ref):
        value = self._load_bitfield_field(ref)
        value_type, unsigned = self._bitfield_value_type(ref.bit_width, ref.semantic_ir_type, ref.is_unsigned)
        if value.type != value_type:
            value = self._convert_int_value(value, value_type, result_unsigned=unsigned)
        if int32_t.width < ref.bit_width < value.type.width:
            # The load already extended exactly these bits to the carrier.
            self._integer_precisions[value] = ref.bit_width
        return self._tag_unsigned(value) if unsigned else self._clear_unsigned(value)

    def _load_bitfield_field(self, ref):
        """The field's bits extended to its declared type."""
        align = ref.storage_align or max(1, self._ir_type_align(ref.storage_ir_type))
        container_ptr = ref.container_ptr
        storage_ptr_ty = ref.storage_ir_type.as_pointer()
        pointee = getattr(container_ptr.type, "pointee", None)
        if pointee != ref.storage_ir_type:
            container_ptr = self.builder.bitcast(
                container_ptr, storage_ptr_ty, "bitfieldptr.base"
            )
        raw = self._load_bitfield_window(ref, container_ptr, align)
        if ref.bit_offset:
            raw = self.builder.lshr(
                raw, ir.Constant(ref.storage_ir_type, ref.bit_offset), "bitshift"
            )

        semantic_width = ref.semantic_ir_type.width
        if ref.is_unsigned:
            if ref.bit_width < ref.storage_ir_type.width:
                raw = self.builder.and_(
                    raw,
                    ir.Constant(ref.storage_ir_type, self._bitfield_mask(ref.bit_width)),
                    "bitmask",
                )
            if raw.type.width > semantic_width:
                raw = self.builder.trunc(raw, ref.semantic_ir_type, "bittrunc")
            elif raw.type.width < semantic_width:
                raw = self.builder.zext(raw, ref.semantic_ir_type, "bitzext")
            self._tag_unsigned(raw)
            return raw

        if ref.bit_width < ref.storage_ir_type.width:
            narrow_type = ir.IntType(ref.bit_width)
            raw = self.builder.trunc(raw, narrow_type, "bitsigned.trunc")
            return self.builder.sext(raw, ref.semantic_ir_type, "bitsigned.sext")
        if raw.type.width > semantic_width:
            return self.builder.trunc(raw, ref.semantic_ir_type, "bittrunc")
        if raw.type.width < semantic_width:
            return self.builder.sext(raw, ref.semantic_ir_type, "bitsext")
        return raw

    def _store_bitfield(self, value, ref):
        if value is None:
            return
        align = ref.storage_align or max(1, self._ir_type_align(ref.storage_ir_type))
        container_ptr = ref.container_ptr
        storage_ptr_ty = ref.storage_ir_type.as_pointer()
        pointee = getattr(container_ptr.type, "pointee", None)
        if pointee != ref.storage_ir_type:
            container_ptr = self.builder.bitcast(
                container_ptr, storage_ptr_ty, "bitfieldptr.base"
            )
        storage_value = self._load_bitfield_window(ref, container_ptr, align)
        if value.type != ref.semantic_ir_type:
            value = self._implicit_convert(value, ref.semantic_ir_type)
        value = self._convert_int_value(
            value, ref.storage_ir_type, result_unsigned=ref.is_unsigned
        )
        if value.type != ref.storage_ir_type:
            if isinstance(value.type, ir.IntType) and isinstance(
                ref.storage_ir_type, ir.IntType
            ):
                if value.type.width > ref.storage_ir_type.width:
                    value = self.builder.trunc(
                        value, ref.storage_ir_type, "bitstore.cast"
                    )
                elif value.type.width < ref.storage_ir_type.width:
                    ext = self.builder.zext if ref.is_unsigned else self.builder.sext
                    value = ext(value, ref.storage_ir_type, "bitstore.cast")
            else:
                value = self._implicit_convert(value, ref.storage_ir_type)
        field_mask = self._bitfield_mask(ref.bit_width)
        field_mask_const = ir.Constant(ref.storage_ir_type, field_mask)
        if ref.bit_width < ref.storage_ir_type.width:
            value = self.builder.and_(value, field_mask_const, "bitstore.mask")
            if ref.bit_offset:
                value = self.builder.shl(
                    value,
                    ir.Constant(ref.storage_ir_type, ref.bit_offset),
                    "bitstore.shift",
                )
            clear_mask = ((1 << ref.storage_ir_type.width) - 1) ^ (
                field_mask << ref.bit_offset
            )
            storage_value = self.builder.and_(
                storage_value,
                ir.Constant(ref.storage_ir_type, clear_mask),
                "bitstore.clear",
            )
            value = self.builder.or_(storage_value, value, "bitstore.merge")
        self._store_bitfield_window(ref, value, container_ptr, align)

    def _refine_member_ir_type(self, aggregate_type, member_key, field_type):
        """Prefer semantic member types over storage types when available."""
        semantic_field_type = field_type
        member_decl_types = getattr(aggregate_type, "member_decl_types", None)
        decl_type = None

        if isinstance(member_decl_types, dict):
            decl_type = member_decl_types.get(member_key)
        elif (
            isinstance(member_key, int)
            and member_decl_types is not None
            and member_key < len(member_decl_types)
        ):
            decl_type = member_decl_types[member_key]

        if decl_type is None:
            return semantic_field_type

        if self._is_aggregate_ir_type(field_type):
            return semantic_field_type

        try:
            resolved = self._resolve_ast_type(decl_type)
            if isinstance(field_type, ir.ArrayType) and isinstance(
                resolved, ir.PointerType
            ):
                return semantic_field_type
            if isinstance(resolved, (ir.ArrayType, ir.PointerType)) or _is_struct_ir_type(
                resolved
            ):
                return resolved
        except Exception:
            pass

        return semantic_field_type

    def _get_aggregate_field_info_by_path(self, aggregate_type, field_path):
        field_index = field_path[0]
        if field_index in getattr(aggregate_type, 'bitfield_member_indices', ()):
            raise BitFieldAddressError("offsetof on bit-field is not supported")

        if getattr(aggregate_type, "is_union", False):
            field_type = self._aggregate_member_ir_type(aggregate_type, field_index)
            semantic_field_type = self._refine_member_ir_type(
                aggregate_type, field_index, field_type
            )
            if len(field_path) == 1:
                return 0, semantic_field_type
            if not self._is_aggregate_ir_type(semantic_field_type):
                raise CodegenError("field path descends into non-aggregate union member")
            nested_offset, nested_type = self._get_aggregate_field_info_by_path(
                semantic_field_type, field_path[1:]
            )
            return nested_offset, nested_type

        if getattr(aggregate_type, "has_custom_layout", False):
            layout = self._aggregate_layout_by_index(aggregate_type, field_index)
            if layout is None:
                raise CodegenError(f"Field index {field_index} not found in aggregate")
            if len(field_path) == 1:
                if layout.is_bitfield:
                    raise BitFieldAddressError("offsetof on bit-field is not supported")
                return layout.byte_offset, layout.semantic_ir_type
            if layout.is_bitfield or not self._is_aggregate_ir_type(
                layout.semantic_ir_type
            ):
                raise CodegenError("field path descends into non-aggregate member")
            nested_offset, nested_type = self._get_aggregate_field_info_by_path(
                layout.semantic_ir_type, field_path[1:]
            )
            return layout.byte_offset + nested_offset, nested_type

        if not hasattr(aggregate_type, "members"):
            raise CodegenError(f"Aggregate has no named fields: {aggregate_type}")

        offset = 0
        field_type = None
        for i, member_type in enumerate(aggregate_type.elements):
            align = self._ir_type_align(member_type)
            offset = self._align_up(offset, align)
            if i == field_index:
                field_type = member_type
                break
            offset += self._ir_type_size(member_type)

        if field_type is None:
            raise CodegenError(f"Field index {field_index} not found in aggregate")

        semantic_field_type = self._refine_member_ir_type(
            aggregate_type, field_index, field_type
        )
        if len(field_path) == 1:
            return offset, semantic_field_type
        if not self._is_aggregate_ir_type(semantic_field_type):
            raise CodegenError("field path descends into non-aggregate member")
        nested_offset, nested_type = self._get_aggregate_field_info_by_path(
            semantic_field_type, field_path[1:]
        )
        return offset + nested_offset, nested_type

    def _validate_addressable_field(self, aggregate_type, field_name):
        """Reject bit-fields along the resolved field path before base effects.

        Union layout has no custom storage layout record. Keep its declaration
        bit-field identity separately; neither offsets nor value access change.
        Anonymous-member paths use the same member/layout owners as access.
        """
        path = self._aggregate_field_path(aggregate_type, field_name)
        if path is None:
            raise CodegenError(f"Field '{field_name}' not found in aggregate")
        current = aggregate_type
        for index in path:
            if index in getattr(current, 'bitfield_member_indices', ()):
                raise CodegenError("cannot take the address of a bit-field")
            if getattr(current, 'has_custom_layout', False):
                layout = self._aggregate_layout_by_index(current, index)
                if layout is None:
                    raise CodegenError(f"Field index {index} not found in aggregate")
                if layout.is_bitfield:
                    raise CodegenError("cannot take the address of a bit-field")
                current = layout.semantic_ir_type
            else:
                field_type = self._aggregate_member_ir_type(current, index)
                current = self._refine_member_ir_type(current, index, field_type)
        # Retain the ordinary semantic layout/path validation as well.
        self._get_aggregate_field_info_by_path(aggregate_type, path)

    def _get_aggregate_field_info(self, aggregate_type, field_name):
        """Return byte offset and semantic IR type for a struct/union field."""
        field_path = self._aggregate_field_path(aggregate_type, field_name)
        if field_path is None:
            raise CodegenError(f"Field '{field_name}' not found in aggregate")
        return self._get_aggregate_field_info_by_path(aggregate_type, field_path)

    def _is_offsetof_callee(self, name):
        # The reserved builtin cannot be shadowed by an ordinary declaration.
        return name == "__builtin_offsetof" or (
            name == "offsetof" and "offsetof" not in self.env
        )

    def _offsetof_keyword_value(self, node):
        """``offsetof(type, member)`` or its reserved builtin spelling.

        The parser turns ``offsetof`` (a keyword token) into
        ``FuncCall(ID("offsetof"), ExprList([Typename, ID]))``; only the
        macro expansion ``&((T*)0)->m`` was handled, so the keyword form
        evaluated ``member`` as an undeclared identifier.
        """
        args = node.args.exprs if node.args is not None else []
        if (
            len(args) != 2
            or not isinstance(args[0], c_ast.Typename)
            or not isinstance(args[1], c_ast.ID)
        ):
            raise CodegenError("offsetof expects (type, member)")
        aggregate_type = self._resolve_ast_type(args[0].type)
        offset, _field_type = self._get_aggregate_field_info(
            aggregate_type, args[1].name
        )
        return offset

    def _eval_offsetof_structref(self, node):
        """Evaluate offsetof-like expressions expanded as &((T*)0)->field."""
        if isinstance(node, c_ast.StructRef):
            base_offset, base_type = self._eval_offsetof_structref(node.name)
            aggregate_type = base_type
            if node.type == "->" and isinstance(aggregate_type, ir.PointerType):
                aggregate_type = aggregate_type.pointee
            field_offset, field_type = self._get_aggregate_field_info(
                aggregate_type, node.field.name
            )
            return base_offset + field_offset, field_type

        if isinstance(node, c_ast.Cast):
            target_type = self._resolve_ast_type(node.to_type.type)
            return 0, target_type

        raise CodegenError(f"Not an offsetof base: {type(node).__name__}")

    def _is_offsetof_like_structref(self, node):
        if isinstance(node, c_ast.StructRef):
            return self._is_offsetof_like_structref(node.name)
        if not isinstance(node, c_ast.Cast):
            return False
        try:
            return int(self._eval_const_numeric(node.expr)) == 0
        except Exception:
            return False

    def _infer_operand_ir_type(self, node):
        """The type of an operand's value; a bit-field is promoted (C17 6.3.1.1p2).

        A bit-field has no type for ``sizeof`` itself, which stays an error.
        """
        try:
            return self._infer_sizeof_operand_ir_type(node)
        except BitFieldAddressError:
            if not isinstance(node, c_ast.StructRef):
                raise
        current = self._infer_member_aggregate_type(node)
        for index in self._aggregate_field_path(current, node.field.name):
            layout, current = self._member_layout_and_type(current, index)
        if layout is not None and layout.is_bitfield:
            current = self._bitfield_value_type(layout.bit_width, current, layout.is_unsigned)[0]
        return self._integer_promotion_ir_type(current)

    def _member_layout_and_type(self, aggregate, index):
        """The explicit layout of a direct member, if it has one, and its declared IR type."""
        layout = getattr(aggregate, "bitfield_layouts", {}).get(index)
        if layout is None and getattr(aggregate, "has_custom_layout", False):
            layout = self._aggregate_layout_by_index(aggregate, index)
        if layout is not None:
            return layout, layout.semantic_ir_type
        return None, self._refine_member_ir_type(aggregate, index, self._aggregate_member_ir_type(aggregate, index))

    def _infer_member_aggregate_type(self, node):
        """The structure or union that a member access selects from."""
        base_type = self._infer_sizeof_operand_ir_type(node.name)
        if node.type != "->":
            return base_type
        if isinstance(base_type, (ir.ArrayType, UnevaluatedVLAType)):
            return base_type.element
        if not isinstance(base_type, ir.PointerType):
            raise CodegenError(f"sizeof operand is not a pointer for '->': {base_type}")
        return base_type.pointee

    def _infer_sizeof_operand_ir_type(self, node):
        """Infer the operand type for sizeof without emitting runtime IR."""
        cached = self._get_expr_ir_type(node)
        if cached is not None:
            return cached

        if isinstance(node, c_ast.Constant):
            if node.type == "int":
                return self._get_ir_type(integer_literal_type_name(node.value, str(self.module.triple)))
            if node.type == "char":
                return self._get_ir_type(self._char_constant_type_name(node.value))
            if node.type in ("string", "wstring"):
                data = self._string_literal_data(node)
                elem_type = self._wide_string_element_type() if self._is_wide_string_constant(node) else int8_t
                return ir.ArrayType(elem_type, len(data))
            return self._float_literal_ir_type(node.value)

        if isinstance(node, c_ast.ID):
            if node.name in {"__func__", "__FUNCTION__", "__PRETTY_FUNCTION__"}:
                _name, array_type = self._implicit_function_name_literal(node)
                return array_type
            try:
                ir_type, binding = self.lookup(node.name)
                if isinstance(binding, ir.Function):
                    return binding.function_type
                if self._is_vla_binding(binding):
                    return UnevaluatedVLAType(binding.type.pointee,
                                              self._lookup_decl_ast_type(node.name), binding)
            except SemanticError:
                ir_type = self._unbound_sizeof_type(node.name)
            return ir_type

        if isinstance(node, c_ast.CompoundLiteral):
            if getattr(self, '_unevaluated_binding_depth', 0):
                return self._resolve_query_declarator(node.type.type)
            return self._compound_literal_ir_type(node.type.type, init_node=node.init)

        if isinstance(node, c_ast.StructRef):
            _, field_type = self._get_aggregate_field_info(
                self._infer_member_aggregate_type(node), node.field.name
            )
            return field_type

        if isinstance(node, c_ast.ArrayRef):
            base_type = self._infer_sizeof_operand_ir_type(node.name)
            if isinstance(base_type, ir.IntType):
                # E1[E2] is *((E1)+(E2)) (C11 6.5.2.1p2), so the pointer may be
                # the subscript: upb's array-size macro takes sizeof(0[x]).
                base_type = self._infer_sizeof_operand_ir_type(node.subscript)
            if isinstance(base_type, (ir.ArrayType, UnevaluatedVLAType)):
                return base_type.element
            if isinstance(base_type, ir.PointerType):
                return base_type.pointee
            if is_vector_ir_type(base_type):
                return base_type.vector_element
            raise CodegenError(
                f"sizeof operand is not indexable: {type(base_type).__name__}"
            )

        if isinstance(node, c_ast.Cast):
            return self._resolve_ast_type(node.to_type.type)

        if isinstance(node, c_ast.UnaryOp):
            if node.op in ("__real__", "__imag__"):
                return self._complex_component_type(self._infer_sizeof_operand_ir_type(node.expr))
            if node.op == "&":
                return ir.PointerType(self._infer_unevaluated_address_pointee(node.expr))
            if node.op == "*":
                base_type = self._infer_sizeof_operand_ir_type(node.expr)
                if isinstance(base_type, (ir.ArrayType, UnevaluatedVLAType)):
                    return base_type.element
                if not isinstance(base_type, ir.PointerType):
                    raise CodegenError(
                        f"sizeof operand is not a pointer for '*': {base_type}"
                    )
                return base_type.pointee
            if node.op in ("+", "-", "~"):
                base_type = self._infer_operand_ir_type(node.expr)
                if isinstance(base_type, ir.IntType):
                    return self._integer_promotion_ir_type(base_type)
                return base_type
            if node.op == "!":
                return int32_t
            if node.op in ("p++", "p--", "++", "--"):
                return self._infer_sizeof_operand_ir_type(node.expr)
            if node.op == "sizeof":
                return int64_t

        if isinstance(node, c_ast.BinaryOp):
            lhs_type = self._decay_ir_type(self._infer_operand_ir_type(node.left))
            rhs_type = self._decay_ir_type(self._infer_operand_ir_type(node.right))

            if node.op not in ("&&", "||") and (is_vector_ir_type(lhs_type) or is_vector_ir_type(rhs_type)):
                return self._vector_result_type(node.op, lhs_type, rhs_type)
            if node.op in ("&&", "||", "==", "!=", "<", "<=", ">", ">="):
                return int32_t

            if (
                node.op in ("+", "-")
                and isinstance(lhs_type, ir.PointerType)
                and isinstance(rhs_type, ir.IntType)
            ):
                return lhs_type
            if (
                node.op == "+"
                and isinstance(rhs_type, ir.PointerType)
                and isinstance(lhs_type, ir.IntType)
            ):
                return rhs_type
            if (
                node.op == "-"
                and isinstance(lhs_type, ir.PointerType)
                and isinstance(rhs_type, ir.PointerType)
            ):
                return int64_t

            if node.op in ("<<", ">>") and isinstance(lhs_type, ir.IntType):
                return self._integer_promotion_ir_type(lhs_type)

            return self._usual_arithmetic_conversion_ir_type(lhs_type, rhs_type)

        if isinstance(node, c_ast.TernaryOp):
            true_type = self._infer_operand_ir_type(
                node.iftrue if node.iftrue is not None else node.cond)
            false_type = self._infer_operand_ir_type(node.iffalse)
            true_type = self._decay_ir_type(true_type)
            false_type = self._decay_ir_type(false_type)
            if true_type == false_type:
                return true_type
            if _is_complex_ir_type(true_type) or _is_complex_ir_type(false_type):
                return self._complex_common_type(true_type, false_type)
            if (
                isinstance(
                    true_type,
                    (ir.IntType, ir.HalfType, ir.FloatType, ir.DoubleType),
                )
                and isinstance(
                    false_type,
                    (ir.IntType, ir.HalfType, ir.FloatType, ir.DoubleType),
                )
            ):
                return self._usual_arithmetic_conversion_ir_type(
                    true_type, false_type
                )
            if isinstance(true_type, ir.PointerType) and isinstance(
                false_type, ir.PointerType
            ):
                return true_type
            return true_type

        if isinstance(node, c_ast.Assignment):
            # The converted result has the left operand's type, but is not
            # an addressable C lvalue. Runtime assignment still occurs once.
            return self._infer_operand_ir_type(node.lvalue)

        if isinstance(node, c_ast.ExprList) and node.exprs:
            return self._decay_ir_type(self._infer_operand_ir_type(node.exprs[-1]))

        if isinstance(node, c_ast.StmtExpr):
            return self._infer_unevaluated_statement_expression(node)

        if isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            if selected is not None:
                return self._infer_sizeof_operand_ir_type(selected)

        if isinstance(node, c_ast.FuncCall):
            # A prototype is enough: do not depend on a previously emitted
            # definition or evaluate a callee to discover its result type.
            operands = self._slot_value_operands(node)
            if operands is not None:
                return self._infer_sizeof_operand_ir_type(operands[0])
            atomic = self._atomic_value_object(node)
            if atomic is not None:
                return self._infer_sizeof_operand_ir_type(atomic)
            if isinstance(node.name, c_ast.ID):
                if node.name.name == "__builtin_types_compatible_p":
                    return int32_t
                if node.name.name == "__builtin_complex":
                    return self._complex_constructor_type(node)
                if node.name.name == "__builtin_shuffle":
                    return self._vector_shuffle_type(node)
                _declared_type, binding = self.lookup(node.name.name)
                if isinstance(binding, ir.Function):
                    return binding.function_type.return_type
            callee_type = self._infer_sizeof_operand_ir_type(node.name)
            if isinstance(callee_type, ir.PointerType):
                callee_type = callee_type.pointee
            if isinstance(callee_type, ir.FunctionType):
                return callee_type.return_type

        raise CodegenError(f"Cannot infer sizeof operand type: {type(node).__name__}")

    @staticmethod
    def _atomic_value_object(node):
        """The object whose value an atomic builtin returns, as an expression that is not evaluated."""
        if (isinstance(node.name, c_ast.ID) and node.name.name in _ATOMIC_VALUE_BUILTINS
                and node.args is not None and node.args.exprs):
            return c_ast.UnaryOp("*", node.args.exprs[0], node.coord)
        return None

    @staticmethod
    def _make_identifier_type(names, quals=None, declname=None):
        return c_ast.TypeDecl(
            declname,
            list(quals or []),
            c_ast.IdentifierType(list(names)),
        )

    @staticmethod
    def _is_expression_node(node):
        return isinstance(
            node,
            (
                c_ast.ArrayRef,
                c_ast.Assignment,
                c_ast.BinaryOp,
                c_ast.Cast,
                c_ast.CompoundLiteral,
                c_ast.Constant,
                c_ast.ExprList,
                c_ast.FuncCall,
                c_ast.GenericSelection,
                c_ast.ID,
                c_ast.InitList,
                c_ast.StmtExpr,
                c_ast.StructRef,
                c_ast.TernaryOp,
                c_ast.UnaryOp,
            ),
        )

    @staticmethod
    def _canonical_identifier_names(names):
        canonical = list(names)
        if canonical in (["unsigned"], ["signed"]):
            canonical.append("int")
        if "signed" in canonical and "char" not in canonical:
            canonical = [name for name in canonical if name != "signed"]
        if "int" in canonical and any(name in canonical for name in ("short", "long")):
            canonical = [name for name in canonical if name != "int"]
        return tuple(sorted(canonical))

    def _generic_type_key_from_type(
        self,
        node_type,
        *,
        inherited_quals=(),
        top_level=True,
        strip_top_level_quals=False,
        decay_top_level=False,
    ):
        if node_type is None:
            return None

        if isinstance(node_type, c_ast.Typename):
            return self._generic_type_key_from_type(
                node_type.type,
                inherited_quals=inherited_quals,
                top_level=top_level,
                strip_top_level_quals=strip_top_level_quals,
                decay_top_level=decay_top_level,
            )

        if isinstance(node_type, c_ast.TypeDecl):
            merged_quals = tuple(sorted(inherited_quals + tuple(node_type.quals or ())))
            inner = node_type.type
            if isinstance(inner, c_ast.IdentifierType) and len(inner.names) == 1:
                resolved = self._lookup_typedef_ast_type(inner.names[0])
                if resolved is not None:
                    with self._query_typedef_definition_scope(inner.names[0]):
                        return self._generic_type_key_from_type(
                            resolved,
                            inherited_quals=merged_quals,
                            top_level=top_level,
                            strip_top_level_quals=strip_top_level_quals,
                            decay_top_level=decay_top_level,
                        )
            effective_quals = (
                ()
                if top_level and strip_top_level_quals
                else merged_quals
            )
            if isinstance(inner, c_ast.IdentifierType):
                return (
                    "base",
                    effective_quals,
                    self._canonical_identifier_names(inner.names),
                )
            if isinstance(inner, c_ast.Struct):
                return ("struct", effective_quals, inner.name or f"anon:{id(inner)}")
            if isinstance(inner, c_ast.Union):
                return ("union", effective_quals, inner.name or f"anon:{id(inner)}")
            if isinstance(inner, c_ast.Enum):
                return ("enum", effective_quals, inner.name or f"anon:{id(inner)}",
                        self._canonical_identifier_names(self._enum_integer_names(inner)))
            return self._generic_type_key_from_type(
                inner,
                inherited_quals=effective_quals,
                top_level=top_level,
                strip_top_level_quals=False,
                decay_top_level=decay_top_level,
            )

        if isinstance(node_type, c_ast.PtrDecl):
            quals = tuple(
                sorted(
                    ()
                    if top_level and strip_top_level_quals
                    else inherited_quals + tuple(node_type.quals or ())
                )
            )
            return (
                "ptr",
                quals,
                self._generic_type_key_from_type(
                    node_type.type,
                    top_level=False,
                    strip_top_level_quals=False,
                    decay_top_level=False,
                ),
            )

        if isinstance(node_type, c_ast.ArrayDecl):
            if top_level and decay_top_level:
                return (
                    "ptr",
                    (),
                    self._generic_type_key_from_type(
                        node_type.type,
                        inherited_quals=inherited_quals,
                        top_level=False,
                        strip_top_level_quals=False,
                        decay_top_level=False,
                    ),
                )
            dim = None
            if node_type.dim is not None:
                try:
                    dim = int(self._eval_const_numeric(node_type.dim))
                except Exception:
                    dim = None
            return (
                "array",
                dim,
                self._generic_type_key_from_type(
                    node_type.type,
                    inherited_quals=inherited_quals,
                    top_level=False,
                    strip_top_level_quals=False,
                    decay_top_level=False,
                ),
            )

        if isinstance(node_type, c_ast.FuncDecl):
            params = []
            is_var_arg = False
            if node_type.args:
                for param in node_type.args.params:
                    if isinstance(param, c_ast.EllipsisParam):
                        is_var_arg = True
                        continue
                    param_type = param.type if hasattr(param, "type") else param
                    params.append(
                        self._generic_type_key_from_type(
                            param_type,
                            top_level=False,
                            strip_top_level_quals=False,
                            decay_top_level=False,
                        )
                    )
            func_key = (
                "func",
                self._generic_type_key_from_type(
                    node_type.type,
                    top_level=False,
                    strip_top_level_quals=False,
                    decay_top_level=False,
                ),
                tuple(params),
                is_var_arg,
            )
            if top_level and decay_top_level:
                return ("ptr", (), func_key)
            return func_key

        return None

    def _generic_integer_literal_type(self, raw):
        return self._make_identifier_type(integer_literal_type_name(raw, str(self.module.triple)).split())

    def _generic_base_rank(self, names):
        if "long" in names and names.count("long") > 1:
            return 4
        if "long" in names:
            return 3
        if "int" in names:
            return 2
        if "short" in names:
            return 1
        if "char" in names:
            return 0
        return -1

    @staticmethod
    def _generic_is_base_key(key):
        return isinstance(key, tuple) and len(key) == 3 and key[0] == "base"

    @classmethod
    def _enum_as_integer_key(cls, key):
        """The same type with each enumeration replaced by the integer type it is compatible with."""
        if not isinstance(key, tuple):
            return key
        if key[:1] == ("enum",):
            return ("base", key[1], key[3])
        return tuple(cls._enum_as_integer_key(part) for part in key)

    def _generic_integer_promotion_key(self, key):
        key = self._enum_as_integer_key(key)
        if not self._generic_is_base_key(key):
            return key
        _kind, quals, names = key
        if "float" in names or "double" in names:
            return key
        if self._generic_base_rank(names) < self._generic_base_rank(("int",)):
            return ("base", quals, ("int",))
        return key

    def _generic_usual_arithmetic_conversion_key(self, lhs_key, rhs_key):
        lhs = self._generic_integer_promotion_key(lhs_key)
        rhs = self._generic_integer_promotion_key(rhs_key)
        if not (self._generic_is_base_key(lhs) and self._generic_is_base_key(rhs)):
            return lhs

        lhs_names = lhs[2]
        rhs_names = rhs[2]
        if "_Complex" in lhs_names or "_Complex" in rhs_names:
            raise CodegenError("C complex types are not implemented for this generic type query")

        if "double" in lhs_names or "double" in rhs_names:
            return ("base", (), lhs_names if "long" in lhs_names else rhs_names if "long" in rhs_names else ("double",))
        if "float" in lhs_names or "float" in rhs_names:
            return ("base", (), ("float",))

        lhs_rank = self._generic_base_rank(lhs_names)
        rhs_rank = self._generic_base_rank(rhs_names)
        decision = _decide_usual_integer_conversion(
            lhs_rank,
            "unsigned" in lhs_names,
            rhs_rank,
            "unsigned" in rhs_names,
        )
        result_names = lhs_names if decision.source == "lhs" else rhs_names
        return ("base", (), result_names)

    def _validate_generic_designator_constant_names(self, node):
        """SSA-folded objects are not C integer constant-expression names."""
        if isinstance(node, c_ast.ID):
            scope = next((scope for scope in self.env.maps if node.name in scope), None)
            binding = scope[node.name][1] if scope is not None else None
            if (binding is None or scope.get('__pcc_enum_constant_' + node.name) is not binding):
                raise CodegenError('array designator requires an integer constant expression')
            return
        if isinstance(node, c_ast.UnaryOp) and node.op in ('sizeof', '_Alignof', '__alignof', '__alignof__'):
            return  # Its operand is checked by the pure type query, not read.
        if isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            if selected is None:
                raise CodegenError('no matching association in designator constant expression')
            self._validate_generic_designator_constant_names(selected)
            return
        for _name, child in node.children():
            self._validate_generic_designator_constant_names(child)

    def _validate_generic_initializer_designators(self, initializer, target, *, incomplete=False):
        """Validate designators using existing semantic types, never storage."""
        def contains_designator(node):
            # Compound literals inside value expressions are validated by
            # their own pure type owner, not this surrounding target's type.
            return (isinstance(node, c_ast.NamedInitializer)
                    or (isinstance(node, c_ast.InitList)
                        and any(contains_designator(child) for child in node.exprs or [])))

        if not contains_designator(initializer):
            return
        if isinstance(target, ir.ArrayType):
            normalized = self._normalize_array_init_list(initializer, target.element)
        elif _is_struct_ir_type(target) and not getattr(target, 'is_union', False):
            normalized = self._normalize_struct_init_list(initializer, target, recursive=False)
        else:
            normalized = initializer
        if not isinstance(normalized, c_ast.InitList):
            return
        cursor = 0
        continuation_unknown = False
        for expr in normalized.exprs or []:
            current = target
            if isinstance(expr, c_ast.NamedInitializer):
                # A nested designation resumes within that subobject, not at
                # the next top-level field. A new explicit path resets this.
                continuation_unknown = len(expr.name or []) > 1
                for depth, designator in enumerate(expr.name or []):
                    if isinstance(current, ir.ArrayType):
                        bounds = ((designator.start, designator.end)
                                  if isinstance(designator, c_ast.RangeDesignator)
                                  else (designator,))
                        indices = []
                        for bound in bounds:
                            self._validate_query_expression(bound)
                            if not self._query_bound_is_constant(bound):
                                raise CodegenError('array designator requires an integer constant expression')
                            self._validate_generic_designator_constant_names(bound)
                            index = int(self._eval_const_numeric(bound, integer_constant=True))
                            if index < 0 or (not (incomplete and depth == 0) and index >= current.count):
                                raise CodegenError('array designator is outside the declared extent')
                            indices.append(index)
                        if len(indices) == 2 and indices[0] > indices[1]:
                            raise CodegenError('array designator range is reversed')
                        if depth == 0:
                            cursor = max(indices) + 1
                        current = current.element
                    else:
                        # .field and [ID] share an AST node; the target type
                        # determines which namespace the designator belongs to.
                        path = (self._aggregate_field_path(current, designator.name)
                                if isinstance(designator, c_ast.ID) else None)
                        if path is None:
                            raise CodegenError('invalid compound initializer member designator')
                        continuation_unknown |= len(path) > 1
                        if depth == 0:
                            cursor = path[0] + 1
                        for index in path:
                            layout = self._aggregate_layout_by_index(current, index)
                            current = (layout.semantic_ir_type if layout is not None
                                       else self._aggregate_member_ir_type(current, index))
                if not isinstance(expr.expr, c_ast.InitList):
                    if isinstance(current, ir.ArrayType):
                        continuation_unknown |= not self._is_array_string_initializer(expr.expr, current)
                    elif _is_struct_ir_type(current) or getattr(current, 'is_union', False):
                        continuation_unknown |= not self._initializer_expr_matches_type(expr.expr, current)
                self._validate_generic_initializer_designators(expr.expr, current)
            else:
                # Do not invent a second ordinary-initializer validity owner:
                # scalar continuation after a nested designator follows C's
                # current-subobject rules, not just a top-level field cursor.
                if not contains_designator(expr):
                    cursor += 1
                    continue
                if continuation_unknown:
                    raise CodegenError('unsupported nested initializer continuation type query')
                if isinstance(target, ir.ArrayType):
                    current = target.element
                elif _is_struct_ir_type(target) or getattr(target, 'is_union', False):
                    members = self._aggregate_member_ir_types(target)
                    if cursor >= len(members):
                        raise CodegenError('unsupported nested initializer continuation type query')
                    current = members[cursor]
                self._validate_generic_initializer_designators(expr, current)
                cursor += 1

    @staticmethod
    def _generic_value_context_key(key):
        """Apply only the outer value conversions, retaining pointee identity."""
        if not isinstance(key, tuple) or not key:
            return key
        if key[0] == "array":
            return ("ptr", (), key[2])
        if key[0] == "func":
            return ("ptr", (), key)
        if key[0] in ("base", "ptr", "struct", "union", "enum"):
            return (key[0], (), *key[2:])
        return key

    def _generic_pointee_key(self, key, value_context):
        if not isinstance(key, tuple) or key[0] != "ptr":
            return None
        return self._generic_value_context_key(key[2]) if value_context else key[2]

    def _generic_member_key(self, node, value_context):
        """The type of a member, except for a bit-field, whose type has no one spelling."""
        aggregate = self._infer_member_aggregate_type(node)
        for index in self._aggregate_field_path(aggregate, node.field.name):
            declared = self._aggregate_member_decl_type(aggregate, index)
            layout, aggregate = self._member_layout_and_type(aggregate, index)
            if layout is not None and layout.is_bitfield:
                return None
        object_key = self._generic_expr_type_key(node.name, value_context=False)
        if node.type == "->":
            object_key = self._generic_pointee_key(self._generic_value_context_key(object_key), False)
        quals = object_key[1] if isinstance(object_key, tuple) and object_key[0] in ("struct", "union") else ()
        return self._generic_type_key_from_type(declared, inherited_quals=quals,
            strip_top_level_quals=value_context, decay_top_level=value_context)

    def _generic_expr_type_key(self, node, *, value_context=True):
        if node is None:
            return None

        if isinstance(node, c_ast.ID):
            decl_type = self._lookup_decl_ast_type(node.name)
            if decl_type is not None:
                return self._generic_type_key_from_type(
                    decl_type,
                    strip_top_level_quals=value_context,
                    decay_top_level=value_context,
                )
            return None

        if isinstance(node, c_ast.Constant):
            if node.type == "int":
                return self._generic_type_key_from_type(
                    self._generic_integer_literal_type(node.value)
                )
            if node.type == "char":
                return self._generic_type_key_from_type(
                    self._make_identifier_type(self._char_constant_type_name(node.value).split())
                )
            if node.type == "float":
                raw = node.value.lower()
                names = ["float"] if raw.endswith("f") else ["long", "double"] if raw.endswith("l") else ["double"]
                return self._generic_type_key_from_type(
                    self._make_identifier_type(names)
                )
            if node.type in ("string", "wstring"):
                # C wchar_t is a typedef of the target ABI integer type,
                # unlike the distinct nominal C++ fundamental type.
                element = (c_target_predefines(str(self.module.triple))["__WCHAR_TYPE__"]
                           if node.type == "wstring" else "char")
                key = ("array", len(self._string_literal_data(node)),
                       self._generic_type_key_from_type(self._make_identifier_type(element.split())))
                return self._generic_value_context_key(key) if value_context else key
            return None

        if isinstance(node, c_ast.CompoundLiteral):
            with self._unevaluated_declaration_scope():
                self._validate_query_expression(node.init)
                key = self._generic_type_key_from_type(node.type)
                declarator = node.type.type if isinstance(node.type, c_ast.Typename) else node.type
                incomplete = isinstance(key, tuple) and key[0] == "array" and key[1] is None
                if incomplete:
                    if not isinstance(declarator, c_ast.ArrayDecl) or declarator.dim is not None:
                        raise CodegenError('unsupported _Generic compound array extent inference')
                    element = self._resolve_query_declarator(declarator.type)
                    target = ir.ArrayType(element, 0)
                else:
                    target = self._resolve_query_declarator(declarator)
                # Fixed and inferred bounds share one typed designator owner.
                self._validate_generic_initializer_designators(node.init, target, incomplete=incomplete)
                if incomplete:
                    extent = self._infer_array_count_from_initializer(node.init, element)
                    if extent is None:
                        raise CodegenError('unsupported _Generic compound array extent inference')
                    key = ("array", extent, key[2])
            return self._generic_value_context_key(key) if value_context else key

        if isinstance(node, c_ast.Cast):
            return self._generic_type_key_from_type(node.to_type.type)

        if isinstance(node, c_ast.ArrayRef):
            array = self._generic_expr_type_key(node.name)
            if not isinstance(array, tuple) or array[0] != "ptr":
                array = self._generic_expr_type_key(node.subscript)
            return self._generic_pointee_key(array, value_context)

        if isinstance(node, c_ast.StructRef):
            return self._generic_member_key(node, value_context)

        if isinstance(node, c_ast.UnaryOp):
            if node.op in ("__real__", "__imag__"):
                key = self._generic_expr_type_key(node.expr, value_context=value_context)
                if self._generic_is_base_key(key) and "_Complex" in key[2]:
                    names = tuple(name for name in key[2] if name != "_Complex") or ("double",)
                    return ("base", key[1], names)
                return key
            if node.op == "&":
                # Address formation suppresses lvalue/array/function value
                # conversions; pointer-to-array is not pointer-to-pointer.
                expr_key = self._generic_expr_type_key(node.expr, value_context=False)
                return ("ptr", (), expr_key) if expr_key is not None else None
            if node.op == "*":
                return self._generic_pointee_key(self._generic_expr_type_key(node.expr), value_context)
            if node.op == "!":
                return self._generic_type_key_from_type(
                    self._make_identifier_type(["int"])
                )
            if node.op in ("+", "-", "~"):
                return self._generic_integer_promotion_key(self._generic_expr_type_key(node.expr))
            if node.op in ("p++", "p--", "++", "--"):
                return self._generic_expr_type_key(node.expr)
            if node.op == "sizeof":
                return self._generic_type_key_from_type(
                    self._make_identifier_type(["unsigned", "long"])
                )

        if isinstance(node, c_ast.BinaryOp):
            if node.op in ("&&", "||", "==", "!=", "<", "<=", ">", ">="):
                return self._generic_type_key_from_type(
                    self._make_identifier_type(["int"])
                )
            lhs_key = self._generic_expr_type_key(node.left)
            rhs_key = self._generic_expr_type_key(node.right)
            if lhs_key is None or rhs_key is None:
                return None
            if node.op in ("<<", ">>"):
                return self._generic_integer_promotion_key(lhs_key)
            if node.op in ("+", "-", "*", "/", "%", "&", "|", "^"):
                return self._generic_usual_arithmetic_conversion_key(lhs_key, rhs_key)
            return lhs_key

        if isinstance(node, c_ast.TernaryOp):
            true_key = self._generic_expr_type_key(node.iftrue)
            false_key = self._generic_expr_type_key(node.iffalse)
            if true_key == false_key:
                return true_key
            if true_key is None or false_key is None:
                return None
            true_key, false_key = self._enum_as_integer_key(true_key), self._enum_as_integer_key(false_key)
            if self._generic_is_base_key(true_key) and self._generic_is_base_key(false_key):
                return self._generic_usual_arithmetic_conversion_key(
                    true_key, false_key
                )
            return true_key

        if isinstance(node, c_ast.ExprList) and node.exprs:
            return self._generic_expr_type_key(node.exprs[-1])

        if isinstance(node, c_ast.FuncCall):
            if isinstance(node.name, c_ast.ID) and node.name.name == "__builtin_types_compatible_p":
                return self._generic_type_key_from_type(self._make_identifier_type(["int"]))
            if isinstance(node.name, c_ast.ID) and node.name.name == "__builtin_complex":
                element = self._complex_constructor_element(node)
                spelling = "float" if isinstance(element, ir.FloatType) else "double"
                return self._generic_type_key_from_type(self._make_identifier_type([spelling, "_Complex"]))
            atomic = self._atomic_value_object(node)
            if atomic is not None:
                return self._generic_expr_type_key(atomic, value_context=True)
            callee_key = self._generic_expr_type_key(node.name)
            if (
                isinstance(callee_key, tuple)
                and callee_key[0] == "ptr"
                and isinstance(callee_key[2], tuple)
                and callee_key[2][0] == "func"
            ):
                return callee_key[2][1]
            return None

        if isinstance(node, c_ast.StmtExpr):
            with self._unevaluated_declaration_scope():
                items = list(getattr(node.stmt, "block_items", None) or [])
                for item in items:
                    self._bind_query_statement(item)
                if items and self._is_expression_node(items[-1]):
                    return self._generic_expr_type_key(items[-1], value_context=value_context)
                return None

        if isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            if selected is not None:
                return self._generic_expr_type_key(selected, value_context=value_context)

        return None

    def _gnu_compatible_type_key(self, key, *, top_level=True):
        """Normalize C-compatible fixed type shapes without losing pointee qualifiers."""
        if not isinstance(key, tuple) or not key:
            raise CodegenError("unsupported GNU type compatibility operand")
        key = self._enum_as_integer_key(key)
        kind = key[0]
        if kind in ("base", "struct", "union"):
            quals = () if top_level else tuple(sorted(set(key[1])))
            value = key[2]
            if kind == "base":
                if value not in {
                    ("void",), ("_Bool",), ("char",), ("char", "signed"), ("char", "unsigned"),
                    ("short",), ("short", "unsigned"), ("int",), ("int", "unsigned"),
                    ("long",), ("long", "unsigned"), ("long", "long"), ("long", "long", "unsigned"),
                    ("__int128",), ("__int128", "unsigned"), ("_Float16",),
                    ("float",), ("double",), ("double", "long"),
                    ("_Complex", "float"), ("_Complex", "double"), ("_Complex", "double", "long"),
                }:
                    raise CodegenError("unsupported GNU compatibility base type: " + str(value))
            return (kind, quals, value)
        if kind == "ptr":
            quals = () if top_level else tuple(sorted(set(key[1])))
            return ("ptr", quals, self._gnu_compatible_type_key(key[2], top_level=False))
        if kind == "array":
            if key[1] is None:
                raise CodegenError("GNU compatibility of variably modified or incomplete arrays is unsupported")
            # Qualification of an array is the qualification of its element;
            # do not strip it through a pointer-to-array.
            return ("array", key[1], self._gnu_compatible_type_key(key[2], top_level=top_level))
        if kind == "func":
            params = key[2]
            if not params:
                raise CodegenError("GNU compatibility of unprototyped functions is unsupported")
            if params == (("base", (), ("void",)),):
                params = ()
            return ("func", self._gnu_compatible_type_key(key[1]),
                    tuple(self._gnu_compatible_type_key(self._generic_value_context_key(param)) for param in params),
                    key[3])
        raise CodegenError("unsupported GNU type compatibility operand: " + str(kind))

    def _gnu_typeof_expression_key(self, node, *, value_context=False):
        """Accept expression shapes with declaration-bound type information.

        The generic-selection fallback can approximate arithmetic and conditional
        expressions; do not use those guesses for a compatibility assertion.
        """
        if isinstance(node, (c_ast.ID, c_ast.Constant, c_ast.Cast)):
            if isinstance(node, c_ast.Cast):
                self._validate_explicit_cast(self._infer_sizeof_operand_ir_type(node.expr),
                                             self._resolve_query_declarator(node.to_type))
            return self._generic_expr_type_key(node, value_context=value_context)
        if isinstance(node, c_ast.UnaryOp):
            if node.op == "&":
                key = self._gnu_typeof_expression_key(node.expr)
                return ("ptr", (), key) if key is not None else None
            if node.op == "*":
                key = self._gnu_typeof_expression_key(node.expr, value_context=True)
                if isinstance(key, tuple) and key[0] == "ptr":
                    return self._generic_value_context_key(key[2]) if value_context else key[2]
            if node.op in ("++", "--", "p++", "p--"):
                # Only declaration-bound modifiable scalar identifiers are
                # admitted here. Inc/dec retains its type, not its promotion.
                if not isinstance(node.expr, c_ast.ID):
                    raise CodegenError("unsupported GNU typeof increment operand")
                key = self._gnu_typeof_expression_key(node.expr)
                dtype = self._infer_sizeof_operand_ir_type(node.expr)
                if (not isinstance(key, tuple) or key[0] not in ("base", "ptr")
                        or "const" in key[1]
                        or not (isinstance(dtype, (ir.IntType, ir.PointerType))
                                or self._is_floating_ir_type(dtype))
                        or (isinstance(dtype, ir.PointerType) and isinstance(dtype.pointee, ir.FunctionType))):
                    raise CodegenError("unsupported GNU typeof increment operand")
                return self._generic_value_context_key(key) if value_context else key
        if isinstance(node, c_ast.FuncCall) and (node.args is None or not node.args.exprs):
            # A declared zero-argument call supplies its result type without
            # evaluating the body or inventing argument conversion rules.
            key = self._gnu_typeof_expression_key(node.name, value_context=True)
            if isinstance(key, tuple) and key[0] == "ptr" and key[2][0] == "func" and key[2][2]:
                return key[2][1]
        raise CodegenError("unsupported GNU typeof expression type: " + type(node).__name__)

    def _gnu_type_operand(self, operand):
        if isinstance(operand, c_ast.UnaryOp) and operand.op == "typeof":
            operand = operand.expr
        if isinstance(operand, c_ast.Typename):
            key = self._generic_type_key_from_type(operand)
            key = self._gnu_compatible_type_key(key)
            return key, self._resolve_query_declarator(operand)
        # GNU typeof does not evaluate its expression. Keep arrays and
        # functions as declared, and do not decay away the pointed-to type.
        self._validate_query_expression(operand)
        key = self._gnu_compatible_type_key(self._gnu_typeof_expression_key(operand))
        inferred = self._infer_sizeof_operand_ir_type(operand)
        if isinstance(inferred, UnevaluatedVLAType):
            raise CodegenError("GNU typeof of variably modified types is unsupported")
        return key, inferred

    def _builtin_types_compatible_value(self, node):
        operands = node.args.exprs if node.args is not None else []
        if len(operands) != 2:
            raise CodegenError("__builtin_types_compatible_p requires two type operands")
        left, left_ir = self._gnu_type_operand(operands[0])
        right, right_ir = self._gnu_type_operand(operands[1])
        # Source keys retain signedness and nested qualifiers; nominal IR
        # identity also distinguishes same-named tags in different scopes.
        return int(left == right and self._same_ir_type_semantics(left_ir, right_ir))

    def _select_generic_association(self, node):
        controlling_key = self._generic_expr_type_key(node.expr)
        if controlling_key is None:
            raise CodegenError('unsupported _Generic controlling expression type inference')
        default_expr = compatible = None
        for assoc in node.associations or []:
            if assoc.type is None:
                default_expr = assoc.expr
                continue
            assoc_key = self._generic_type_key_from_type(assoc.type)
            if assoc_key == controlling_key:
                return assoc.expr
            if compatible is None and (self._enum_as_integer_key(assoc_key) == controlling_key
                                       or assoc_key == self._enum_as_integer_key(controlling_key)):
                compatible = assoc.expr
        return default_expr if compatible is None else compatible

    def codegen_Typename(self, node):
        # Used inside sizeof(type) — not directly code-generated
        return None, None

    def codegen_BinaryOp(self, node):
        # Short-circuit && and || before evaluating both sides
        if node.op == "&&":
            return self._codegen_short_circuit_and(node)
        elif node.op == "||":
            return self._codegen_short_circuit_or(node)

        lhs, _ = self.codegen(node.left)
        rhs, _ = self.codegen(node.right)
        if lhs is None or rhs is None:
            return ir.Constant(int64_t, 0), None
        lhs = self._decay_array_expr_to_pointer(node.left, lhs, "lhsarraydecay")
        rhs = self._decay_array_expr_to_pointer(node.right, rhs, "rhsarraydecay")

        if is_vector_ir_type(lhs.type) or is_vector_ir_type(rhs.type):
            return self._vector_binary(node.op, lhs, rhs), None
        if _is_complex_ir_type(lhs.type) or _is_complex_ir_type(rhs.type):
            return self._complex_binary(node.op, lhs, rhs), None

        # Pointer arithmetic: ptr + int or ptr - int
        if (
            node.op in ("+", "-")
            and isinstance(lhs.type, ir.PointerType)
            and isinstance(rhs.type, ir.IntType)
        ):
            rhs = self._integer_promotion(rhs)
            rhs = self._convert_int_value(rhs, int64_t, result_unsigned=False)
            if node.op == "-":
                rhs = self.builder.neg(rhs, "negidx")
            return self._offset_pointer(lhs, rhs, "ptradd"), None
        if (
            node.op == "+"
            and isinstance(rhs.type, ir.PointerType)
            and isinstance(lhs.type, ir.IntType)
        ):
            lhs = self._integer_promotion(lhs)
            lhs = self._convert_int_value(lhs, int64_t, result_unsigned=False)
            return self._offset_pointer(rhs, lhs, "ptradd"), None

        # Pointer subtraction: ptr - ptr -> int (element count)
        if (
            node.op == "-"
            and isinstance(lhs.type, ir.PointerType)
            and isinstance(rhs.type, ir.PointerType)
        ):
            lhs_int = self.builder.ptrtoint(lhs, int64_t)
            rhs_int = self.builder.ptrtoint(rhs, int64_t)
            diff = self.builder.sub(lhs_int, rhs_int, "ptrdiff")
            elem_size = self._ir_type_size(lhs.type.pointee)
            return (
                self.builder.sdiv(
                    diff, ir.Constant(int64_t, elem_size), "ptrdiff_elems"
                ),
                None,
            )

        # Promote int/pointer mix
        if isinstance(lhs.type, ir.PointerType) and isinstance(rhs.type, ir.IntType):
            rhs = self._implicit_convert(rhs, lhs.type)
        elif isinstance(rhs.type, ir.PointerType) and isinstance(lhs.type, ir.IntType):
            lhs = self._implicit_convert(lhs, rhs.type)

        # Promotion above can turn int/pointer into ptr/ptr; handle subtraction
        if (
            node.op == "-"
            and isinstance(lhs.type, ir.PointerType)
            and isinstance(rhs.type, ir.PointerType)
        ):
            lhs_int = self.builder.ptrtoint(lhs, int64_t)
            rhs_int = self.builder.ptrtoint(rhs, int64_t)
            diff = self.builder.sub(lhs_int, rhs_int, "ptrdiff")
            elem_size = self._ir_type_size(lhs.type.pointee)
            return (
                self.builder.sdiv(
                    diff, ir.Constant(int64_t, elem_size), "ptrdiff_elems"
                ),
                None,
            )

        is_unsigned = False
        if isinstance(lhs.type, ir.IntType) and self._is_floating_ir_type(rhs.type):
            lhs = self._implicit_convert(lhs, rhs.type)
        elif self._is_floating_ir_type(lhs.type) and isinstance(rhs.type, ir.IntType):
            rhs = self._implicit_convert(rhs, lhs.type)
        elif self._is_floating_ir_type(lhs.type) and self._is_floating_ir_type(
            rhs.type
        ):
            if lhs.type != rhs.type:
                target = self._common_float_type(lhs.type, rhs.type)
                lhs = self._implicit_convert(lhs, target)
                rhs = self._implicit_convert(rhs, target)
        elif isinstance(lhs.type, ir.IntType) and isinstance(rhs.type, ir.IntType):
            if node.op in ("<<", ">>"):
                lhs, rhs, is_unsigned = self._shift_operand_conversion(lhs, rhs)
            else:
                lhs, rhs, is_unsigned = self._usual_arithmetic_conversion(lhs, rhs)

        dispatch_type_double = 1
        dispatch_type_int = 0

        if isinstance(lhs.type, ir.IntType) and isinstance(rhs.type, ir.IntType):
            dispatch_type = dispatch_type_int
        else:
            dispatch_type = dispatch_type_double

        if node.op in ["+", "-", "*", "/", "%"]:
            if dispatch_type == dispatch_type_double:
                ops = {
                    "+": self._fadd,
                    "-": self._fsub,
                    "*": self._fmul,
                    "/": self._fdiv,
                    "%": self._frem,
                }
                return ops[node.op](lhs, rhs, "tmp"), None
            else:
                # SEC-P1-UBSAN guards (no-op unless the flag is enabled).
                if node.op in ("/", "%"):
                    self._maybe_ubsan_guard_div(lhs, rhs, signed=not is_unsigned)
                elif node.op in ("+", "-", "*"):
                    self._maybe_ubsan_guard_arith(
                        lhs, rhs, node.op, signed=not is_unsigned
                    )
                if node.op in ("/", "%") and is_unsigned:
                    op = self.builder.udiv if node.op == "/" else self.builder.urem
                else:
                    ops = {
                        "+": self.builder.add,
                        "-": self.builder.sub,
                        "*": self.builder.mul,
                        "/": self.builder.sdiv,
                        "%": self.builder.srem,
                    }
                    op = ops[node.op]
                result = op(lhs, rhs, "tmp")
                # Do not attach no-wrap flags by default. Even for signed
                # arithmetic, frontends need a proof before adding `nsw`;
                # otherwise LLVM is free to miscompile wrap-sensitive code.
                # Later passes can annotate proven-safe operations.
                return self._integer_precision_result(result, self._integer_precision(lhs), is_unsigned), None
        elif node.op in [">", "<", ">=", "<=", "!=", "=="]:
            if isinstance(lhs.type, ir.PointerType) and isinstance(
                rhs.type, ir.PointerType
            ):
                lhs_i = self.builder.ptrtoint(lhs, int64_t)
                rhs_i = self.builder.ptrtoint(rhs, int64_t)
                cmp = self.builder.icmp_unsigned(node.op, lhs_i, rhs_i, "ptrcmp")
            elif dispatch_type == dispatch_type_int:
                if is_unsigned:
                    cmp = self.builder.icmp_unsigned(node.op, lhs, rhs, "cmptmp")
                else:
                    cmp = self.builder.icmp_signed(node.op, lhs, rhs, "cmptmp")
            else:
                cmp = self._float_compare(node.op, lhs, rhs, "cmptmp")
            # clang CodeGen: comparison results are i32 (C int), not i64.
            # zext i1→i32 is cheaper and _to_bool handles i32 directly.
            return self.builder.zext(cmp, int32_t, "booltmp"), None
        elif node.op == "&":
            result = self.builder.and_(lhs, rhs, "andtmp")
            return self._integer_precision_result(result, self._integer_precision(lhs), is_unsigned), None
        elif node.op == "|":
            result = self.builder.or_(lhs, rhs, "ortmp")
            return self._integer_precision_result(result, self._integer_precision(lhs), is_unsigned), None
        elif node.op == "^":
            result = self.builder.xor(lhs, rhs, "xortmp")
            return self._integer_precision_result(result, self._integer_precision(lhs), is_unsigned), None
        elif node.op == "<<":
            self._maybe_ubsan_guard_shift(lhs, rhs)  # SEC-P1-UBSAN (no-op if off)
            result = self.builder.shl(lhs, rhs, "shltmp")
            return self._integer_precision_result(result, self._integer_precision(lhs), is_unsigned), None
        elif node.op == ">>":
            self._maybe_ubsan_guard_shift(lhs, rhs)  # SEC-P1-UBSAN (no-op if off)
            if is_unsigned:
                result = self.builder.lshr(lhs, rhs, "shrtmp")
            else:
                result = self.builder.ashr(lhs, rhs, "shrtmp")
            return self._integer_precision_result(result, self._integer_precision(lhs), is_unsigned), None
        else:
            func = self.module.globals.get("binary{0}".format(node.op))
            return self.builder.call(func, [lhs, rhs], "binop"), None

    def codegen_NoneType(self, node):
        return None, None


    def _has_wide_bitfield_expression(self, node):
        # Constant conditionals still have the common type of both operands.
        # Keep the existing fast path for expressions without wide fields.
        if node is None:
            return False
        if isinstance(node, c_ast.StructRef):
            try:
                current = self._infer_member_aggregate_type(node)
                for index in self._aggregate_field_path(current, node.field.name):
                    layout, current = self._member_layout_and_type(current, index)
                    if layout is not None and layout.is_bitfield and int32_t.width < layout.bit_width < current.width:
                        return True
            except (CodegenError, SemanticError):
                pass
        return any(self._has_wide_bitfield_expression(child) for _name, child in node.children())

    def _convert_to_common_arm_type(self, value, other):
        """Give the chosen arm of a constant conditional the type both arms have in common.

        The other arm is not evaluated, and only its type is read (C17 6.5.15p5)."""
        try:
            key = self._enum_as_integer_key(self._generic_expr_type_key(other))
        except (CodegenError, SemanticError):
            return value
        if not self._generic_is_base_key(key) or "void" in key[2] or "_Complex" in key[2]:
            return value
        names = list(key[2])
        other_type = self._integer_promotion_ir_type(self._get_ir_type(names))
        value_is_float = self._is_floating_ir_type(value.type)
        if value_is_float or self._is_floating_ir_type(other_type):
            if not (value_is_float or isinstance(value.type, ir.IntType)):
                return value
            return self._implicit_convert(value, self._usual_arithmetic_conversion_ir_type(value.type, other_type))
        if not isinstance(value.type, ir.IntType) or not isinstance(other_type, ir.IntType):
            return value
        value = self._integer_promotion(value)
        other_is_unsigned = self._is_unsigned_type_names(names) and self._get_ir_type(names).width >= int32_t.width
        decision = _decide_usual_integer_conversion(
            self._integer_precision(value), self._is_unsigned_val(value), other_type.width, other_is_unsigned)
        if decision.source == "lhs":
            return value
        return self._convert_int_value(value, other_type, result_unsigned=decision.is_unsigned)

    def codegen_TernaryOp(self, node):
        try:
            cond_const = self._eval_const_numeric(node.cond)
        except Exception:
            cond_const = None

        if cond_const is not None and not self._has_wide_bitfield_expression(node):
            chosen, other = (node.iftrue if node.iftrue is not None else node.cond), node.iffalse
            if not cond_const:
                chosen, other = other, chosen
            result = self._codegen_value_context_operand(chosen)
            result_val, _ = result
            if result_val is not None:
                converted = self._convert_to_common_arm_type(result_val, other)
                if converted is not result_val:
                    return converted, None
                semantic_type = self._get_expr_ir_type(
                    chosen, getattr(result_val, "type", None)
                )
                if semantic_type is not None:
                    self._set_expr_ir_type(node, self._decay_ir_type(semantic_type))
            return result

        cond_val, _ = self.codegen(node.cond)
        cmp = self._to_bool(cond_val)

        then_bb = self.builder.function.append_basic_block("ternary_true")
        else_bb = self.builder.function.append_basic_block("ternary_false")
        merge_bb = self.builder.function.append_basic_block("ternary_end")

        self.builder.cbranch(cmp, then_bb, else_bb)

        self.builder.position_at_end(then_bb)
        if node.iftrue is None:
            true_val = cond_val
        else:
            true_val, _ = self._codegen_value_context_operand(node.iftrue)
        true_bb_end = self.builder.block

        self.builder.position_at_end(else_bb)
        false_val, _ = self._codegen_value_context_operand(node.iffalse)
        false_bb_end = self.builder.block
        if (isinstance(self._get_expr_ir_type(node.iftrue), ir.VoidType)
                and isinstance(self._get_expr_ir_type(node.iffalse), ir.VoidType)):
            self._set_expr_ir_type(node, ir.VoidType())

        def zero_value(target_type):
            return self._zero_initializer(target_type)

        def pick_target_type(lhs, rhs):
            if lhs is None and rhs is None:
                return int64_t
            if lhs is None:
                return rhs.type
            if rhs is None:
                return lhs.type
            if isinstance(lhs.type, ir.ArrayType) or isinstance(rhs.type, ir.ArrayType):
                if isinstance(lhs.type, ir.PointerType):
                    return lhs.type
                if isinstance(rhs.type, ir.PointerType):
                    return rhs.type
                if isinstance(lhs.type, ir.ArrayType):
                    return ir.PointerType(lhs.type.element)
                return ir.PointerType(rhs.type.element)
            if lhs.type == rhs.type:
                return lhs.type
            if isinstance(lhs.type, ir.PointerType) and isinstance(
                rhs.type, ir.PointerType
            ):
                if lhs.type == rhs.type:
                    return lhs.type
                return voidptr_t
            if isinstance(lhs.type, ir.PointerType) and isinstance(
                rhs.type, ir.IntType
            ):
                return lhs.type
            if isinstance(rhs.type, ir.PointerType) and isinstance(
                lhs.type, ir.IntType
            ):
                return rhs.type
            if _is_complex_ir_type(lhs.type) or _is_complex_ir_type(rhs.type):
                return self._complex_common_type(lhs.type, rhs.type)
            if self._is_floating_ir_type(lhs.type) or self._is_floating_ir_type(
                rhs.type
            ):
                return self._common_float_type(lhs.type, rhs.type)
            if isinstance(lhs.type, ir.IntType) and isinstance(rhs.type, ir.IntType):
                return lhs.type if lhs.type.width >= rhs.type.width else rhs.type
            return lhs.type

        integer_decision = None
        if (
            true_val is not None
            and false_val is not None
            and isinstance(true_val.type, ir.IntType)
            and isinstance(false_val.type, ir.IntType)
        ):
            true_width = max(self._integer_precision(true_val), int32_t.width)
            false_width = max(self._integer_precision(false_val), int32_t.width)
            true_unsigned = (
                self._is_unsigned_val(true_val)
                if true_val.type.width >= int32_t.width
                else False
            )
            false_unsigned = (
                self._is_unsigned_val(false_val)
                if false_val.type.width >= int32_t.width
                else False
            )
            integer_decision = _decide_usual_integer_conversion(
                true_width,
                true_unsigned,
                false_width,
                false_unsigned,
            )
            target = true_val.type if integer_decision.source == "lhs" else false_val.type
            target = self._integer_promotion_ir_type(target)
        else:
            target = pick_target_type(true_val, false_val)
        incoming = []
        for branch_end, branch_val in (
            (true_bb_end, true_val),
            (false_bb_end, false_val),
        ):
            if branch_end.is_terminated:
                continue
            self.builder.position_at_end(branch_end)
            value = branch_val if branch_val is not None else zero_value(target)
            if integer_decision is not None and isinstance(value.type, ir.IntType):
                value = self._integer_promotion(value)
                value = self._convert_int_value(
                    value,
                    target,
                    result_unsigned=integer_decision.is_unsigned,
                )
                if self._integer_precision(value) != integer_decision.target_order:
                    value = self._integer_precision_result(value, integer_decision.target_order,
                        integer_decision.is_unsigned)
            elif value.type != target or isinstance(value.type, ir.ArrayType):
                value = self._implicit_convert(value, target)
            if _is_complex_ir_type(target):
                value = self._complex_parts(value)
            incoming.append((self.builder.block, value))
            self.builder.branch(merge_bb)

        self.builder.position_at_end(merge_bb)
        if not incoming:
            return zero_value(target), None
        if _is_complex_ir_type(target):
            return self._complex_phi(target, [(block, *parts) for block, parts in incoming], "ternary"), None
        result_is_unsigned = isinstance(target, ir.IntType) and (
            integer_decision.is_unsigned
            if integer_decision is not None
            else any(self._is_unsigned_val(value) for _pred, value in incoming)
        )
        result_has_unsigned_pointee = isinstance(target, ir.PointerType) and any(
            self._is_unsigned_pointee(value) for _pred, value in incoming
        )
        result_has_unsigned_return = isinstance(target, ir.PointerType) and any(
            self._is_unsigned_return(value) for _pred, value in incoming
        )
        if len(incoming) == 1:
            result = incoming[0][1]
            if result_is_unsigned:
                self._tag_unsigned(result)
            if result_has_unsigned_pointee:
                self._tag_unsigned_pointee(result)
            if result_has_unsigned_return:
                self._tag_unsigned_return(result)
            return result, None

        phi = self.builder.phi(target, "ternary")
        for pred, value in incoming:
            phi.add_incoming(value, pred)
        if result_is_unsigned:
            self._tag_unsigned(phi)
        if integer_decision is not None and integer_decision.target_order < target.width:
            self._integer_precisions[phi] = integer_decision.target_order
        if result_has_unsigned_pointee:
            self._tag_unsigned_pointee(phi)
        if result_has_unsigned_return:
            self._tag_unsigned_return(phi)
        return phi, None

    def codegen_Cast(self, node):
        dest_ir_type = self._resolve_ast_type(node.to_type.type)
        if isinstance(dest_ir_type, ir.VoidType):
            # The discarded operand may still lower to a non-void IR value.
            self._set_expr_ir_type(node, dest_ir_type)
        if isinstance(node.expr, c_ast.InitList) and (
            isinstance(dest_ir_type, ir.ArrayType)
            or _is_struct_ir_type(dest_ir_type)
            or getattr(dest_ir_type, "is_union", False)
        ):
            return self._materialize_compound_literal(node.to_type.type, node.expr)

        expr, ptr = self.codegen(node.expr)

        if (
            expr is not None
            and expr.type == dest_ir_type
            and (
                self._is_aggregate_ir_type(dest_ir_type)
                or isinstance(dest_ir_type, ir.ArrayType)
            )
        ):
            self._set_expr_ir_type(node, dest_ir_type)
            return expr, ptr

        if isinstance(expr.type, ir.ArrayType) and isinstance(dest_ir_type, ir.IntType):
            # C11 6.3.2.1p3: the operand is a pointer to the first element.
            expr = self._decay_array_expr_to_pointer(node.expr, expr, "castdecay")
        if (is_vector_ir_type(expr.type) or is_vector_ir_type(dest_ir_type)) and not isinstance(
                dest_ir_type, ir.VoidType):
            result = self._vector_cast(expr, dest_ir_type)
            self._tag_value_from_decl_type(result, node.to_type.type)
            return result, None
        self._validate_explicit_cast(expr.type, dest_ir_type)
        if isinstance(expr.type, ir.PointerType) and isinstance(dest_ir_type, ir.PointerType):
            unsigned_pointee = self._has_unsigned_scalar_pointee(node.to_type.type)
            if unsigned_pointee != self._is_unsigned_pointee(expr):
                # Signed/unsigned pointees share an IR type. Give the cast
                # its own value so changing this view cannot retag the source.
                if self._same_ir_type_semantics(expr.type, dest_ir_type):
                    result = self.builder.gep(expr, [ir.Constant(int64_t, 0)], name="castptr")
                else:
                    result = self._implicit_convert(expr, dest_ir_type)
                result._pcc_unsigned_pointee = unsigned_pointee
                self._tag_value_from_decl_type(result, node.to_type.type)
                return result, None
        # Check if casting to unsigned type
        is_unsigned = False
        if isinstance(node.to_type.type, c_ast.TypeDecl) and isinstance(
            node.to_type.type.type, c_ast.IdentifierType
        ):
            is_unsigned = self._is_unsigned_type_names(node.to_type.type.type.names)
        if (self._is_floating_ir_type(expr.type) or _is_complex_ir_type(expr.type)) and isinstance(
            dest_ir_type, ir.IntType
        ):
            # In particular, _Bool is a comparison with zero, not a numeric
            # float-to-integer conversion followed by truncation to one bit.
            result = self._implicit_convert(
                expr, dest_ir_type, target_unsigned=is_unsigned
            )
            self._tag_value_from_decl_type(result, node.to_type.type)
            return result, None
        if self._same_ir_type_semantics(expr.type, dest_ir_type):
            if isinstance(dest_ir_type, ir.IntType):
                if self._integer_precision(expr) != dest_ir_type.width:
                    expr = self._integer_precision_result(expr, dest_ir_type.width, is_unsigned)
                    ptr = None
                if is_unsigned:
                    if self._is_unsigned_val(expr):
                        self._tag_value_from_decl_type(expr, node.to_type.type)
                        return expr, None
                    result = self.builder.add(
                        expr, ir.Constant(dest_ir_type, 0), "casttmp"
                    )
                    self._tag_unsigned(result)
                    self._tag_value_from_decl_type(result, node.to_type.type)
                    return result, None
                if self._is_unsigned_val(expr):
                    result = self.builder.add(
                        expr, ir.Constant(dest_ir_type, 0), "casttmp"
                    )
                    self._tag_value_from_decl_type(result, node.to_type.type)
                    return result, None
                self._clear_unsigned(expr)
            if is_unsigned:
                self._tag_unsigned(expr)
            self._tag_value_from_decl_type(expr, node.to_type.type)
            return expr, ptr
        result = self._implicit_convert(expr, dest_ir_type)
        if is_unsigned:
            self._tag_unsigned(result)
        elif isinstance(dest_ir_type, ir.IntType):
            self._clear_unsigned(result)
        self._tag_value_from_decl_type(result, node.to_type.type)
        return result, None

    def codegen_CompoundLiteral(self, node):
        return self._materialize_compound_literal(node.type.type, node.init)

    def codegen_FuncCall(self, node):
        callee = None
        if isinstance(node.name, c_ast.ID):
            callee = node.name.name
            if self._is_offsetof_callee(callee):
                offset = self._offsetof_keyword_value(node)
                return self._tag_unsigned(ir.Constant(int64_t, offset)), None
            if callee == "__builtin_pcc_initializer_address":
                raise CodegenError("__builtin_pcc_initializer_address requires a static initializer")
            if callee == "__builtin_types_compatible_p":
                return ir.Constant(int32_t, self._builtin_types_compatible_value(node)), None
            if callee == "__builtin_va_start":
                return self._codegen_builtin_va_start(node)
            if callee == "__builtin_va_end":
                return self._codegen_builtin_va_end(node)
            if callee == "__builtin_va_copy":
                return self._codegen_builtin_va_copy(node)
            if callee == "__builtin_alloca":
                return self._codegen_builtin_alloca(node)
            if callee == "alloca":
                return self._codegen_builtin_alloca(node)
            if callee == "__builtin_va_arg":
                return ir.Constant(voidptr_t, None), None
            if callee == "__builtin_shuffle":
                return self._codegen_vector_shuffle(node)
            if callee == "__builtin_expect":
                return self._codegen_builtin_expect(node)
            if callee == "__builtin_complex":
                return self._codegen_complex_constructor(node)
            if callee in ("__builtin_pcc_exception", "__builtin_pcc_frame", "__builtin_pcc_unwind"):
                return self.codegen_unwind_builtin(callee, node)
            if callee == "__builtin_pcc_pointer_slot":
                return self._codegen_pointer_slot(node)
            if callee == "__builtin_pcc_slot_value":
                read, slot = self._slot_value_operands(node)
                self._validate_address_shape(slot)
                value, _ = self.codegen(read)
                self._set_expr_ir_type(node, value.type)
                return value, None
            if (callee in ("__builtin_setjmp", "__builtin_longjmp")
                    and not is_x86_64_windows_triple(str(self.module.triple))):
                return self._codegen_builtin_jump(callee, node)
            if callee == "__builtin_trap":
                return self._codegen_builtin_trap(node)
            if callee == "__builtin_assume":
                return ir.Constant(int64_t, 0), None
            if callee == "__builtin_constant_p":
                # The operand is not evaluated. The passes, and the C++ frontend, have answered for a constant.
                return ir.Constant(int32_t, 0), None
            if callee == "__builtin_prefetch":
                return self._codegen_builtin_prefetch(node)
            if callee == "__builtin_unreachable":
                return self._codegen_builtin_unreachable(node)
            if callee == "__builtin_classify_type":
                return self._codegen_builtin_classify_type(node)
            if callee == "__builtin_add_overflow":
                return self._codegen_builtin_overflow(node, "add")
            if callee == "__builtin_add_overflow_p":
                return self._codegen_builtin_overflow(node, "add", predicate=True)
            if callee == "__builtin_sub_overflow":
                return self._codegen_builtin_overflow(node, "sub")
            if callee == "__builtin_sub_overflow_p":
                return self._codegen_builtin_overflow(node, "sub", predicate=True)
            if callee == "__builtin_mul_overflow":
                return self._codegen_builtin_overflow(node, "mul")
            if callee == "__builtin_mul_overflow_p":
                return self._codegen_builtin_overflow(node, "mul", predicate=True)
            if callee in {"abs", "__builtin_abs"}:
                return self._codegen_builtin_abs(node, int32_t)
            if callee in {"labs", "__builtin_labs"}:
                width = builtin_scalar_layout(["long"], self.module.triple).size * 8
                return self._codegen_builtin_abs(node, ir.IntType(width))
            if callee in {
                "llabs",
                "imaxabs",
                "__builtin_llabs",
                "__builtin_imaxabs",
            }:
                return self._codegen_builtin_abs(node, int64_t)
            if callee in _UNSIGNED_ABS:
                width = builtin_scalar_layout(_UNSIGNED_ABS[callee], self.module.triple).size * 8
                result, _ = self._codegen_builtin_abs(node, ir.IntType(width))
                return self._tag_unsigned(result), None
            if callee == "__builtin_bswap16":
                return self._codegen_builtin_bswap(node, 16)
            if callee == "__builtin_bswap32":
                return self._codegen_builtin_bswap(node, 32)
            if callee == "__builtin_bswap64":
                return self._codegen_builtin_bswap(node, 64)
            if callee == "__builtin_rotateleft32":
                return self._codegen_builtin_rotate(node, 32, "left")
            if callee == "__builtin_rotateleft64":
                return self._codegen_builtin_rotate(node, 64, "left")
            if callee == "__builtin_rotateright32":
                return self._codegen_builtin_rotate(node, 32, "right")
            if callee == "__builtin_rotateright64":
                return self._codegen_builtin_rotate(node, 64, "right")
            if callee in _BIT_COUNTS:
                intrinsic, operand = _BIT_COUNTS[callee]
                width = builtin_scalar_layout(operand, self.module.triple).size * 8
                if intrinsic == "ffs":
                    return self._codegen_builtin_ffs(node, width)
                return self._codegen_builtin_bitcount(node, width, intrinsic)
            if callee == "__builtin_frame_address":
                return self._codegen_builtin_frame_address(node)
            if callee == "__builtin_memcmp":
                callee = "memcmp"
            if callee == "__builtin_memchr":
                callee = "memchr"
            if callee == "__builtin_strcmp":
                callee = "strcmp"
            if callee == "__builtin_strcpy":
                callee = "strcpy"
            if callee == "__builtin_sprintf":
                callee = "sprintf"
            if callee == "__builtin_snprintf":
                callee = "snprintf"
            if callee == "__builtin_inf":
                return self._ir_constant_from_value(_double, float("inf")), None
            if callee == "__builtin_inff":
                return self._ir_constant_from_value(_float, float("inf")), None
            if callee == "__builtin_infl":
                return self._ir_constant_from_value(_double, float("inf")), None
            if callee == "__builtin_nan":
                return self._ir_constant_from_value(_double, float("nan")), None
            if callee == "__builtin_nanf":
                return self._ir_constant_from_value(_float, float("nan")), None
            if callee == "__builtin_nanl":
                return self._ir_constant_from_value(_double, float("nan")), None
            if callee in ("__builtin_isnan", "__builtin_isnanf", "__builtin_isnanl"):
                return self._codegen_builtin_isnan(node)
            if callee in ("__builtin_isfinite", "__builtin_finite"):
                return self._codegen_builtin_isfinite(node)
            if callee in ("__builtin_isinf", "__builtin_isinff", "__builtin_isinfl"):
                return self._codegen_builtin_isinf(node)
            if callee == "__builtin_signbit":
                return self._codegen_builtin_signbit(node)
            if callee == "__builtin_isunordered":
                return self._codegen_builtin_isunordered(node)
            if callee == "__builtin_isless":
                return self._codegen_builtin_ordered_compare(node, "<", "isless")
            if callee == "__builtin_islessequal":
                return self._codegen_builtin_ordered_compare(
                    node, "<=", "islessequal"
                )
            if callee == "__builtin_isgreater":
                return self._codegen_builtin_ordered_compare(node, ">", "isgreater")
            if callee == "__builtin_isgreaterequal":
                return self._codegen_builtin_ordered_compare(
                    node, ">=", "isgreaterequal"
                )
            if callee == "__builtin_islessgreater":
                return self._codegen_builtin_islessgreater(node)
            if callee == "__builtin_copysign" and callee not in self.env:
                return self._codegen_builtin_copysign(node, _double)
            if callee == "__builtin_copysignf" and callee not in self.env:
                return self._codegen_builtin_copysign(node, _float)
            if callee == "__builtin_copysignl":
                return self._codegen_builtin_copysign(node, _double)
            if callee == "__sync_synchronize":
                return self._codegen_builtin_sync_synchronize(node)
            if callee in _SYNC_FETCH_OPERATIONS:
                operation, return_new, ordering = _SYNC_FETCH_OPERATIONS[callee]
                return self._codegen_builtin_atomic_fetch_op(
                    node, operation, return_new=return_new, ordering=ordering
                )
            if callee == "__sync_val_compare_and_swap":
                return self._codegen_builtin_sync_compare_and_swap(node, return_old=True)
            if callee == "__sync_bool_compare_and_swap":
                return self._codegen_builtin_sync_compare_and_swap(node, return_old=False)
            if callee == "__sync_lock_release":
                return self._codegen_builtin_atomic_clear(node, ordering="release")
            if callee == "__atomic_load_n":
                return self._codegen_builtin_atomic_load(node)
            if callee == "__atomic_store_n":
                return self._codegen_builtin_atomic_store(node)
            if callee == "__atomic_add_fetch":
                return self._codegen_builtin_atomic_fetch_op(node, "add")
            if callee == "__atomic_sub_fetch":
                return self._codegen_builtin_atomic_fetch_op(node, "sub")
            if callee == "__atomic_or_fetch":
                return self._codegen_builtin_atomic_fetch_op(node, "or")
            if callee == "__atomic_and_fetch":
                return self._codegen_builtin_atomic_fetch_op(node, "and")
            if callee == "__atomic_xor_fetch":
                return self._codegen_builtin_atomic_fetch_op(node, "xor")
            if callee == "__atomic_fetch_add":
                return self._codegen_builtin_atomic_fetch_op(node, "add", return_new=False)
            if callee == "__atomic_fetch_sub":
                return self._codegen_builtin_atomic_fetch_op(node, "sub", return_new=False)
            if callee == "__atomic_fetch_or":
                return self._codegen_builtin_atomic_fetch_op(node, "or", return_new=False)
            if callee == "__atomic_fetch_and":
                return self._codegen_builtin_atomic_fetch_op(node, "and", return_new=False)
            if callee == "__atomic_fetch_xor":
                return self._codegen_builtin_atomic_fetch_op(node, "xor", return_new=False)
            if callee == "__atomic_exchange_n":
                return self._codegen_builtin_atomic_fetch_op(
                    node, "xchg", return_new=False
                )
            if callee == "__atomic_compare_exchange_n":
                return self._codegen_builtin_atomic_compare_exchange(node)
            if callee == "__atomic_test_and_set":
                return self._codegen_builtin_atomic_test_and_set(node)
            if callee == "__atomic_clear":
                return self._codegen_builtin_atomic_clear(node)
            if callee == "__atomic_thread_fence":
                return self._codegen_builtin_atomic_thread_fence(node)
            # Only unmatched builtins fall back to libc aliases. In
            # particular, copysign's owned handlers preserve the float ABI
            # and must run before any alias can hide their builtin spelling.
            alias = self._BUILTIN_SYMBOL_ALIASES.get(callee)
            if alias is not None and callee not in self.env:
                callee = alias
            elif callee.startswith("__builtin_") and callee not in self.env:
                node, callee = self._library_builtin_call(node, callee)
        else:
            # Calling function pointer in struct: s.fn(args)
            call_args = []
            arg_nodes = []
            if node.args:
                arg_nodes = list(node.args.exprs)
                call_args = [self.codegen(arg)[0] for arg in arg_nodes]
            fp_val, _ = self.codegen(node.name)
            if isinstance(fp_val.type, ir.PointerType) and isinstance(
                fp_val.type.pointee, ir.FunctionType
            ):
                # Coerce args to match function pointer param types
                ftype = fp_val.type.pointee
                _validate_call_arity(ftype, len(call_args))
                coerced = []
                for j, a in enumerate(call_args):
                    arg_node = arg_nodes[j] if j < len(arg_nodes) else None
                    if j < len(ftype.args):
                        coerced.append(
                            self._coerce_arg(a, ftype.args[j], arg_node=arg_node)
                        )
                    else:
                        coerced.append(
                            self._default_arg_promotion(a, arg_node=arg_node)
                        )
                call_args = coerced
                ret_type = ftype.return_type
                call_target = self._concrete_no_prototype_callee(
                    fp_val, ftype, call_args, "fpcall.callabi"
                )
                if isinstance(ret_type, ir.VoidType):
                    self._set_expr_ir_type(node, ret_type)
                    self.emit_call(node, call_target, call_args)
                    return ir.Constant(int64_t, 0), None
                result = self.emit_call(node, call_target, call_args, "fpcall")
                return (
                    self._extend_call_result(
                        result,
                        returns_unsigned=ftype.returns_unsigned or self._is_unsigned_return(fp_val),
                    ),
                    None,
                )
            raise SemanticError("call target has no function-pointer type")

        try:
            _, callee_func = self.lookup(callee)
        except (KeyError, SemanticError):
            _, callee_func = self._declare_implicit_function(
                callee,
                call_arg_count=len(node.args.exprs) if node.args else 0,
            )

        call_args = []
        arg_nodes = []
        if node.args:
            arg_nodes = list(node.args.exprs)
            call_args = [self.codegen(arg)[0] for arg in arg_nodes]

        # Function pointer: load the pointer and call through it
        if not isinstance(callee_func, ir.Function):
            if hasattr(callee_func, "type") and isinstance(
                callee_func.type, ir.PointerType
            ):
                loaded = self._load_operand(node.name, callee_func, name="fptr")
                if self._is_unsigned_return_binding(callee_func):
                    self._tag_unsigned_return(loaded)
                # loaded could be a function pointer (ptr to FunctionType)
                # or the alloca's pointee could be a function ptr
                func_val = loaded
                if isinstance(func_val.type, ir.PointerType) and isinstance(
                    func_val.type.pointee, ir.FunctionType
                ):
                    ftype = func_val.type.pointee
                    _validate_call_arity(ftype, len(call_args))
                    coerced = [
                        self._coerce_arg(
                            a,
                            ftype.args[j],
                            arg_node=arg_nodes[j] if j < len(arg_nodes) else None,
                        )
                        if j < len(ftype.args)
                        else self._default_arg_promotion(
                            a,
                            arg_node=arg_nodes[j] if j < len(arg_nodes) else None,
                        )
                        for j, a in enumerate(call_args)
                    ]
                    ret_type = ftype.return_type
                    is_void = isinstance(ret_type, ir.VoidType)
                    call_target = self._concrete_no_prototype_callee(
                        func_val, ftype, coerced, "fpcall.callabi"
                    )
                    if is_void:
                        self._set_expr_ir_type(node, ret_type)
                        self.emit_call(node, call_target, coerced)
                        return ir.Constant(int64_t, 0), None
                    result = self.emit_call(node, call_target, coerced, "fpcall")
                    return (
                        self._extend_call_result(
                            result,
                            returns_unsigned=ftype.returns_unsigned or self._is_unsigned_return(func_val),
                        ),
                        None,
                    )
            raise SemanticError("call target '" + callee + "' has no function-pointer type")

        if callee_func is None or not isinstance(callee_func, (ir.Function,)):
            raise SemanticError("call target '" + callee + "' is not a function")

        # Convert arguments to match function parameter types
        converted = self._convert_call_args(
            call_args, callee_func, arg_nodes=arg_nodes
        )
        secure_memset_result = self._maybe_codegen_secure_clear(
            callee, converted
        )
        if secure_memset_result is not None:
            return secure_memset_result

        self._require_vector_call_abi(
            callee, [callee_func.function_type.return_type, *(value.type for value in converted)])

        # Call and handle return type
        call_target = self._direct_call_callee(callee_func, converted)

        try:
            is_void = isinstance(callee_func.return_value.type, ir.VoidType)
        except Exception:
            is_void = False
        try:
            if is_void:
                self._set_expr_ir_type(node, callee_func.function_type.return_type)
                self.emit_call(node, call_target, converted)
                return ir.Constant(int64_t, 0), None
            result = self.emit_call(node, call_target, converted, "calltmp")
        except (TypeError, IndexError) as exc:
            raise SemanticError("call to '" + callee + "' has incompatible arguments: " + str(exc)) from exc

        # Widen small int returns (e.g., i32 from strcmp) to i64
        return (
            self._extend_call_result(
                result, returns_unsigned=self._is_unsigned_return_binding(callee_func)
            ),
            None,
        )

    def _is_integer_zero_constant(self, value):
        if not isinstance(getattr(value, "type", None), ir.IntType):
            return False
        raw = getattr(value, "value", None)
        if raw is None:
            raw = getattr(value, "constant", None)
        try:
            return int(raw) == 0
        except (TypeError, ValueError):
            return False

    def _maybe_codegen_secure_clear(self, callee, converted):
        """Lower secret-clearing calls so dead-store elimination cannot erase
        the zero-fill of a buffer that dies (CWE-14 / CWE-226).

        Three call shapes are recognized:

          * ``memset(dst, 0, n)``          -> volatile ``llvm.memset``
          * ``explicit_bzero(dst, n)``     -> volatile ``llvm.memset`` (0)
          * ``memset_s(dst, smax, ch, n)`` -> bounded volatile ``llvm.memset`` (ch)

        The clear is a *volatile* ``llvm.memset`` (``isvolatile == true``). A
        volatile store is an observable side effect the optimizer is not allowed
        to remove, so the zero-fill survives ``-O2`` DSE without any extra
        optimization barrier. (An earlier revision also emitted glibc's inline
        ``asm sideeffect "" ... ~{memory}`` barrier for defense in depth, but it
        was redundant given the volatile store and, more importantly, the
        LLVM-free ``self`` backend cannot parse an inline-asm call — it broke
        real programs such as lz4 that memset internally. The volatile lowering
        is the mechanism the task explicitly lists as sufficient and it is
        backend-agnostic.) ``explicit_bzero`` returns ``void`` (modeled as 0);
        ``memset_s`` caps the write at ``smax`` and returns non-zero when
        ``n > smax`` rather than turning a bounded clear into an out-of-bounds
        volatile write."""
        if len(converted) < 2:
            return None
        # A translation unit that DEFINES a libc primitive must not have its
        # memset-zero calls turned into llvm.memset: LLVM's Darwin lowering
        # rewrites llvm.memset(p, 0, n) back into a `bzero` call, so libc's
        # own bzero would tail-branch to itself and recurse forever
        # (BUG-P1-SELF-MEM-INTRINSIC-LIBCALL-SELF-BRANCH). PCC_NO_BUILTIN=1 is
        # pcc's -fno-builtin: keep the plain call the source wrote.
        if _no_builtin_enabled() or callee in self._asm_labeled_functions:
            return None

        if callee == "memset":
            if len(converted) < 3:
                return None
            dst, fill, size = converted[:3]
            if not self._is_integer_zero_constant(fill):
                return None
            fill_byte = ir.Constant(int8_t, 0)
            result = None  # memset returns dst
        elif callee == "explicit_bzero":
            if len(converted) < 2:
                return None
            dst, size = converted[0], converted[1]
            fill_byte = ir.Constant(int8_t, 0)
            result = ir.Constant(int64_t, 0)  # void return, modeled as 0
        elif callee == "memset_s":
            # memset_s(void *dst, rsize_t smax, int ch, rsize_t n)
            if len(converted) < 4:
                return None
            dst, smax, ch, size = converted[:4]
            if isinstance(getattr(ch, "type", None), ir.IntType):
                fill_byte = self._convert_int_value(ch, int8_t)
            else:
                fill_byte = ir.Constant(int8_t, 0)
            result = None  # Filled after width-normalizing smax/size.
        else:
            return None

        if not isinstance(getattr(dst, "type", None), ir.PointerType):
            return None
        if dst.type == voidptr_t:
            dst_ptr = dst
        else:
            dst_ptr = self.builder.bitcast(dst, voidptr_t, name="secure.memset.dst")
        if getattr(size, "type", None) != int64_t:
            size = self._implicit_convert(size, int64_t)
        if callee == "memset_s":
            if getattr(smax, "type", None) != int64_t:
                smax = self._implicit_convert(smax, int64_t)
            in_bounds = self.builder.icmp_unsigned(
                "<=", size, smax, name="memset_s.in_bounds"
            )
            size = self.builder.select(
                in_bounds, size, smax, name="memset_s.size"
            )
            result = self.builder.select(
                in_bounds,
                ir.Constant(int64_t, 0),
                ir.Constant(int64_t, 22),
                name="memset_s.errno",
            )
        memset_intrinsic = self._get_or_declare_intrinsic(
            "llvm.memset.p0.i64",
            ir.VoidType(),
            [voidptr_t, int8_t, int64_t, bool_t],
        )
        self.builder.call(
            memset_intrinsic,
            [dst_ptr, fill_byte, size, true_bit],
            name="secure.memset",
        )
        return dst_ptr if result is None else result, None

    def _get_or_declare_intrinsic(self, name, ret_type, arg_types):
        existing = self.module.globals.get(name)
        if existing is not None:
            return existing
        return ir.Function(self.module, ir.FunctionType(ret_type, arg_types), name=name)

    def _builtin_va_list_storage(self, expr, *, for_copy=False):
        value, addr = self.codegen(expr)
        storage = addr if addr is not None else value
        from pcc.backend.self_backend_target_match import is_x86_64_linux_triple
        value_type = getattr(value, "type", None)
        if is_x86_64_linux_triple(str(self.module.triple)) and isinstance(
            value_type, ir.PointerType
        ):
            cursor_type = value_type.pointee
            indirect_cursor = isinstance(cursor_type, ir.PointerType)
            if indirect_cursor:
                cursor_type = cursor_type.pointee
            array_cursor = (for_copy and not indirect_cursor
                            and isinstance(cursor_type, ir.ArrayType) and cursor_type.count == 1)
            if array_cursor:
                cursor_type = cursor_type.element
            if _is_struct_ir_type(cursor_type):
                members = self._aggregate_member_ir_types(cursor_type)
                if (len(members) == 4
                    and isinstance(members[0], ir.IntType) and members[0].width == 32
                    and isinstance(members[1], ir.IntType) and members[1].width == 32
                    and isinstance(members[2], ir.PointerType)
                    and isinstance(members[3], ir.PointerType)):
                    # SysV va_list parameters adjust from record[1] to record*.
                    # The stdarg macros take &ap, yielding record** for those
                    # parameters but an array address for local va_list objects.
                    # Load the cursor, never the pointer variable's bytes.
                    storage = value
                    if indirect_cursor:
                        storage = self.builder.load(value, name="va_list.cursor")
                    elif array_cursor:
                        # va_copy needs equal pointee types for its load/store.
                        # A local list and a parameter both denote one cursor.
                        zero = ir.Constant(int32_t, 0)
                        storage = self.builder.gep(value, [zero, zero], inbounds=True,
                                                   name="va_list.cursor")
        if not isinstance(getattr(storage, "type", None), ir.PointerType):
            return None
        return storage

    def _codegen_builtin_va_start(self, node):
        if not node.args or not node.args.exprs:
            return ir.Constant(int64_t, 0), None
        ap_addr = self._builtin_va_list_storage(node.args.exprs[0])
        if ap_addr is None:
            return ir.Constant(int64_t, 0), None
        intrinsic = self._get_or_declare_intrinsic(
            "llvm.va_start", ir.VoidType(), [voidptr_t]
        )
        arg = ap_addr
        if arg.type != voidptr_t:
            arg = self.builder.bitcast(arg, voidptr_t, name="vastartarg")
        self.builder.call(intrinsic, [arg])
        return ir.Constant(int64_t, 0), None

    def _codegen_builtin_va_end(self, node):
        if not node.args or not node.args.exprs:
            return ir.Constant(int64_t, 0), None
        ap_addr = self._builtin_va_list_storage(node.args.exprs[0])
        if ap_addr is None:
            return ir.Constant(int64_t, 0), None
        intrinsic = self._get_or_declare_intrinsic(
            "llvm.va_end", ir.VoidType(), [voidptr_t]
        )
        arg = ap_addr
        if arg.type != voidptr_t:
            arg = self.builder.bitcast(arg, voidptr_t, name="vaendarg")
        self.builder.call(intrinsic, [arg])
        return ir.Constant(int64_t, 0), None

    def _codegen_builtin_va_copy(self, node):
        if not node.args or len(node.args.exprs) < 2:
            return ir.Constant(int64_t, 0), None
        dst_addr = self._builtin_va_list_storage(node.args.exprs[0], for_copy=True)
        src_addr = self._builtin_va_list_storage(node.args.exprs[1], for_copy=True)
        if dst_addr is None:
            return ir.Constant(int64_t, 0), None
        if src_addr is None:
            return ir.Constant(int64_t, 0), None
        src_val = self._safe_load(src_addr)
        dst_pointee = dst_addr.type.pointee
        if src_val.type != dst_pointee:
            src_val = self._implicit_convert(src_val, dst_pointee)
        self._safe_store(src_val, dst_addr)
        return ir.Constant(int64_t, 0), None

    def _codegen_aggregate_va_arg(self, ap_addr, aggregate_type):
        if ap_addr is None or not isinstance(getattr(ap_addr, "type", None), ir.PointerType):
            return None, None

        current_ap = self._safe_load(ap_addr)
        if not isinstance(getattr(current_ap, "type", None), ir.PointerType):
            return None, None

        src_ptr = current_ap if current_ap.type == voidptr_t else self.builder.bitcast(
            current_ap, voidptr_t, name="vaargsrc"
        )

        value_size = self._ir_type_size(aggregate_type)
        slot_size = self._align_up(value_size, 8)
        cursor = src_ptr
        if "windows" in str(self.module.triple):
            slot_size = 8
            if value_size not in (1, 2, 4, 8):
                pointer_slot = self.builder.bitcast(src_ptr, voidptr_t.as_pointer())
                src_ptr = self.builder.load(pointer_slot)
        aggregate_align = max(1, self._ir_type_align(aggregate_type))

        temp = self._alloca_in_entry(
            aggregate_type, f"vaarg_agg_{self._vaarg_counter}"
        )
        try:
            temp.align = aggregate_align
        except Exception:
            pass
        dst_ptr = self.builder.bitcast(temp, voidptr_t, name="vaargdst")

        memcpy = self._get_or_declare_intrinsic(
            "llvm.memcpy.p0.p0.i64",
            ir.VoidType(),
            [voidptr_t, voidptr_t, int64_t, ir.IntType(1)],
        )
        self.builder.call(
            memcpy,
            [
                dst_ptr,
                src_ptr,
                ir.Constant(int64_t, value_size),
                ir.Constant(ir.IntType(1), 0),
            ],
            name=f"vaargcpy.{self._vaarg_counter}",
        )

        next_ptr = self.builder.gep(
            cursor,
            [ir.Constant(int64_t, slot_size)],
            inbounds=True,
            name=f"vaargnext.{self._vaarg_counter}",
        )
        stored_next_ptr = next_ptr
        if ap_addr.type.pointee != next_ptr.type:
            stored_next_ptr = self.builder.bitcast(
                next_ptr,
                ap_addr.type.pointee,
                name=f"vaargnextcast.{self._vaarg_counter}",
            )
        self._safe_store(stored_next_ptr, ap_addr)

        return self._safe_load(temp), temp

    def _flatten_homogeneous_floating_members(self, ir_type):
        if self._is_floating_ir_type(ir_type):
            return [ir_type]

        if isinstance(ir_type, ir.ArrayType):
            nested = self._flatten_homogeneous_floating_members(ir_type.element)
            if nested is None:
                return None
            return nested * ir_type.count

        if not _is_struct_ir_type(ir_type):
            return None

        flattened = []
        for member_type in self._aggregate_member_ir_types(ir_type):
            nested = self._flatten_homogeneous_floating_members(member_type)
            if nested is None:
                return None
            flattened.extend(nested)

        if not flattened:
            return None

        first = flattened[0]
        if not all(str(member_type) == str(first) for member_type in flattened):
            return None
        return flattened

    def _coerce_variadic_aggregate_arg(self, arg):
        if not self._is_aggregate_ir_type(arg.type):
            return arg

        # The owned ELF and Win64 backends classify the original aggregate.
        # Packing it into integer chunks here loses SysV's SSE/INTEGER classes
        # (and can change the size of Win64's small direct aggregates). Darwin
        # retains its existing stack-varargs representation.
        from pcc.backend.self_backend_target_match import target_os_name
        if target_os_name(str(self.module.triple)) in ("linux", "win32"):
            return arg

        source_type = arg.type
        source_size = self._ir_type_size(source_type)
        source_align = max(1, self._ir_type_align(source_type))

        source_tmp = self._alloca_in_entry(source_type, "varargagg.src")
        try:
            source_tmp.align = source_align
        except Exception:
            pass
        self._safe_store(arg, source_tmp)
        source_ptr = self.builder.bitcast(source_tmp, voidptr_t, name="varargaggsrc")

        hfa_members = self._flatten_homogeneous_floating_members(source_type)
        if hfa_members and 1 <= len(hfa_members) <= 4:
            packed_type = ir.ArrayType(hfa_members[0], len(hfa_members))
            if self._ir_type_size(packed_type) == source_size:
                packed_align = max(1, self._ir_type_align(packed_type))
                packed_tmp = self._alloca_in_entry(packed_type, "varargagg.hfa")
                try:
                    packed_tmp.align = packed_align
                except Exception:
                    pass
                packed_ptr = self.builder.bitcast(
                    packed_tmp, voidptr_t, name="varargagghfaptr"
                )
                memcpy = self._get_or_declare_intrinsic(
                    "llvm.memcpy.p0.p0.i64",
                    ir.VoidType(),
                    [voidptr_t, voidptr_t, int64_t, ir.IntType(1)],
                )
                self.builder.call(
                    memcpy,
                    [
                        packed_ptr,
                        source_ptr,
                        ir.Constant(int64_t, source_size),
                        ir.Constant(ir.IntType(1), 0),
                    ],
                    name="varargagg.hfacpy",
                )
                return self._safe_load(packed_tmp)

        chunk_count = max(1, self._align_up(source_size, 8) // 8)
        packed_type = ir.ArrayType(int64_t, chunk_count)
        packed_tmp = self._alloca_in_entry(packed_type, "varargagg.i64")
        try:
            packed_tmp.align = 8
        except Exception:
            pass
        self._safe_store(ir.Constant(packed_type, None), packed_tmp)
        packed_ptr = self.builder.bitcast(packed_tmp, voidptr_t, name="varargaggi64ptr")
        memcpy = self._get_or_declare_intrinsic(
            "llvm.memcpy.p0.p0.i64",
            ir.VoidType(),
            [voidptr_t, voidptr_t, int64_t, ir.IntType(1)],
        )
        self.builder.call(
            memcpy,
            [
                packed_ptr,
                source_ptr,
                ir.Constant(int64_t, source_size),
                ir.Constant(ir.IntType(1), 0),
            ],
            name="varargagg.i64cpy",
        )
        return self._safe_load(packed_tmp)

    def _codegen_pointer_slot(self, node):
        """Address the stored pointer behind a pointer-to-pointer conversion.

        The C API traversal macro needs the owning slot for collector
        updates. Only this intrinsic looks through casts. Ordinary unary &
        keeps C's lvalue constraints and an rvalue never gets a temporary.
        """
        if not node.args or len(node.args.exprs) != 1:
            raise CodegenError("pointer slot requires one operand")
        operand = node.args.exprs[0]
        while isinstance(operand, c_ast.Cast) and not isinstance(operand.expr, c_ast.InitList):
            target = self._resolve_ast_type(operand.to_type.type)
            if not isinstance(target, ir.PointerType):
                raise CodegenError("pointer slot requires pointer conversions")
            operand = operand.expr
        address = self._codegen_lvalue_address(operand)
        if not isinstance(address.type.pointee, ir.PointerType):
            raise CodegenError("pointer slot requires a stored pointer")
        self._set_expr_ir_type(node, address.type)
        return address, None

    def _emit_data_prefetch(self, address, write, locality):
        intrinsic = self._get_or_declare_intrinsic(
            "llvm.prefetch.p0", ir.VoidType(), [voidptr_t, int32_t, int32_t, int32_t],
        )
        self.builder.call(intrinsic, [
            self.builder.bitcast(address, voidptr_t), ir.Constant(int32_t, write),
            ir.Constant(int32_t, locality), ir.Constant(int32_t, 1),
        ])

    def _codegen_builtin_prefetch(self, node):
        args = node.args.exprs if node.args else []
        if not 1 <= len(args) <= 3:
            raise CodegenError(f"{node.coord}: __builtin_prefetch expects one to three arguments")
        options = [0, 3]
        for i, arg in enumerate(args[1:]):
            value = self._eval_const_numeric(arg, integer_constant=True)
            if not isinstance(value, int) or not 0 <= value <= (1 if i == 0 else 3):
                raise CodegenError(f"{node.coord}: invalid __builtin_prefetch option")
            options[i] = value
        address, _ = self.codegen(args[0])
        if not isinstance(address.type, ir.PointerType):
            raise CodegenError(f"{node.coord}: __builtin_prefetch requires a pointer")
        # Even on targets without a hint instruction the address expression
        # must execute, including any observable calls or side effects.
        if str(self.module.triple).startswith(("aarch64-", "arm64-")):
            self._emit_data_prefetch(address, options[0], options[1])
        return None, None

    def _codegen_builtin_expect(self, node):
        if not node.args or not node.args.exprs:
            return ir.Constant(int64_t, 0), None
        value, _ = self.codegen(node.args.exprs[0])
        for hint in node.args.exprs[1:]:
            # The expected value is an ordinary argument with its side effects.
            self.codegen(hint)
        return value, None

    def _codegen_builtin_jump(self, callee, node):
        """GCC's jump pair, whose buffer has room for five words only.

        That is less than a jmp_buf. The context goes into a slot of the
        function that saves it, which must still be active for the jump, and
        the buffer's first word holds the address of the slot.
        """
        arguments = list(node.args.exprs) if node.args else []
        saves = callee == "__builtin_setjmp"
        if len(arguments) != (1 if saves else 2):
            raise SemanticError(f"wrong number of arguments to {callee}")
        buffer, _ = self.codegen(arguments[0])
        first_word = self.builder.bitcast(buffer, voidptr_t.as_pointer(), name="jump.buffer")
        name = "_setjmp" if saves else "_longjmp"
        if name not in self._declared_libc:
            self._declare_libc(name)
        _, function = self.lookup(name)
        if not saves:
            # GCC accepts only the value 1.
            self.codegen(arguments[1])
            context = self.builder.load(first_word, name="jump.context")
            self.builder.call(function, [context, ir.Constant(int32_t, 1)])
            return ir.Constant(int64_t, 0), None
        slot = self._alloca_in_entry(ir.ArrayType(int64_t, 40), "jump.slot")
        context = self.builder.bitcast(slot, voidptr_t, name="jump.context")
        self.builder.store(context, first_word)
        return self.builder.call(function, [context], name="jump.result"), None

    def _codegen_builtin_trap(self, node):
        intrinsic = self._get_or_declare_intrinsic("llvm.trap", ir.VoidType(), [])
        self.builder.call(intrinsic, [])
        if self.builder is not None and not self.builder.block.is_terminated:
            self.builder.unreachable()
            dead_bb = self.function.append_basic_block(name="after_trap")
            self.builder.position_at_end(dead_bb)
        return ir.Constant(int64_t, 0), None

    def _codegen_builtin_classify_type(self, node):
        if not node.args or not node.args.exprs:
            return ir.Constant(int32_t, 1), None
        arg_node = node.args.exprs[0]
        expr_key = self._generic_expr_type_key(arg_node)
        if isinstance(expr_key, tuple) and expr_key and expr_key[0] == "base":
            names = expr_key[2]
            if "_Complex" in names:
                return ir.Constant(int32_t, 9), None
            if "float" in names or "double" in names:
                return ir.Constant(int32_t, 8), None
            return ir.Constant(int32_t, 1), None
        value, _ = self.codegen(arg_node)
        if self._is_floating_ir_type(getattr(value, "type", None)):
            return ir.Constant(int32_t, 8), None
        return ir.Constant(int32_t, 1), None

    def _codegen_builtin_unreachable(self, node):
        if self.builder is not None and not self.builder.block.is_terminated:
            self.builder.unreachable()
            dead_bb = self.function.append_basic_block(name="after_unreachable")
            self.builder.position_at_end(dead_bb)
        return ir.Constant(int64_t, 0), None

    def _codegen_builtin_alloca(self, node):
        if not node.args or not node.args.exprs:
            return ir.Constant(voidptr_t, None), None

        size_val, _ = self.codegen(node.args.exprs[0])
        if not isinstance(getattr(size_val, "type", None), ir.IntType):
            size_val = self._implicit_convert(size_val, int64_t)

        # The entry block runs once, so a known size gets one fixed slot there.
        # Elsewhere every call needs storage of its own until the function
        # returns. Both are aligned to 16 bytes.
        if isinstance(size_val, ir.Constant) and self.builder.block is self.function.entry_basic_block:
            size = int(size_val.value) & ((1 << size_val.type.width) - 1)
            slot = self.builder.alloca(ir.ArrayType(ir.IntType(128), max(1, (size + 15) // 16)), name="builtinalloca")
            return self.builder.bitcast(slot, voidptr_t, name="builtinalloca.address"), None
        return self.builder.alloca_function_lifetime(int8_t, size_val, "builtinalloca"), None

    def _codegen_builtin_frame_address(self, node):
        if not node.args or not node.args.exprs:
            return ir.Constant(voidptr_t, None), None
        try:
            level = int(self._eval_const_numeric(node.args.exprs[0]))
        except Exception:
            level = 0
        if level != 0 or self.builder is None:
            return ir.Constant(voidptr_t, None), None
        if self._frame_address_marker is None:
            self._frame_address_marker = self._alloca_in_entry(
                int8_t, "__builtin_frame_address"
            )
        if self._frame_address_marker.type == voidptr_t:
            return self._frame_address_marker, None
        return self.builder.bitcast(
            self._frame_address_marker, voidptr_t, name="frameaddrcast"
        ), None

    def _codegen_builtin_ffs(self, node, width):
        if not node.args or not node.args.exprs:
            return ir.Constant(int32_t, 0), None

        arg, _ = self.codegen(node.args.exprs[0])
        arg_type = ir.IntType(width)
        if not isinstance(getattr(arg, "type", None), ir.IntType) or arg.type != arg_type:
            arg = self._implicit_convert(arg, arg_type)

        zero = ir.Constant(arg_type, 0)
        is_zero = self.builder.icmp_unsigned("==", arg, zero, name="ffsiszero")
        intrinsic = self._get_or_declare_intrinsic(
            f"llvm.cttz.i{width}",
            arg_type,
            [arg_type, ir.IntType(1)],
        )
        cttz = self.builder.call(
            intrinsic,
            [arg, ir.Constant(ir.IntType(1), 0)],
            name="ffstmp",
        )
        if cttz.type != int32_t:
            cttz = self.builder.trunc(cttz, int32_t, name="ffsi32")
        plus_one = self.builder.add(cttz, ir.Constant(int32_t, 1), name="ffsplusone")
        result = self.builder.select(is_zero, ir.Constant(int32_t, 0), plus_one)
        self._clear_unsigned(result)
        return result, None

    def _codegen_builtin_abs(self, node, target_type):
        if not node.args or not node.args.exprs:
            return ir.Constant(target_type, 0), None
        value, _ = self.codegen(node.args.exprs[0])
        if not isinstance(getattr(value, "type", None), ir.IntType):
            value = self._implicit_convert(value, target_type)
        if value.type != target_type:
            value = self._implicit_convert(value, target_type)
        zero = ir.Constant(target_type, 0)
        is_negative = self.builder.icmp_signed("<", value, zero, name="absneg")
        negated = self.builder.neg(value, name="abstmp")
        result = self.builder.select(is_negative, negated, value, name="abs")
        self._clear_unsigned(result)
        return result, None

    def _coerce_builtin_float_arg(self, expr, target_type=None):
        value, _ = self.codegen(expr)
        if target_type is None:
            if isinstance(getattr(value, "type", None), ir.HalfType):
                target_type = ir.HalfType()
            elif isinstance(getattr(value, "type", None), ir.FloatType):
                target_type = _float
            else:
                target_type = _double
        if not self._is_floating_ir_type(getattr(value, "type", None)):
            value = self._implicit_convert(value, target_type)
        elif value.type != target_type:
            value = self._implicit_convert(value, target_type)
        return value

    def _materialize_compound_literal(self, ast_type, init_node, address_only=False):
        dest_ir_type = self._compound_literal_ir_type(ast_type, init_node)
        if self.builder is None:
            if address_only:
                raise CodegenError('compound literal static addresses require constant-initializer lowering')
            return self._build_const_init(init_node, dest_ir_type), None
        tmp_ptr = self._alloca_in_entry(dest_ir_type, "compoundlit")
        self._safe_store(self._zero_initializer(dest_ir_type), tmp_ptr)
        self._init_runtime_value(tmp_ptr, dest_ir_type, init_node)
        if address_only:
            self._tag_address_from_decl_type(tmp_ptr, ast_type)
            return tmp_ptr, tmp_ptr
        if isinstance(dest_ir_type, ir.ArrayType):
            # An array expression decays to its original initial element; it
            # is never fetched and copied just to obtain a pointer value.
            zero = ir.Constant(int64_t, 0)
            value = self.builder.gep(tmp_ptr, [zero, zero], name="compoundlitdecay")
        else:
            value = self._safe_load(tmp_ptr, name="compoundlitval")
        self._tag_value_from_decl_type(value, ast_type)
        return value, tmp_ptr

    def _builtin_bool_to_i32(self, value, name):
        return self.builder.zext(value, int32_t, name=name), None

    def _classification_arg(self, node):
        # A finite long double can overflow to infinity on conversion to
        # double. C 7.12.3 classifies in the argument's own format.
        if not node.args or len(node.args.exprs) != 1:
            raise CodegenError(f"{node.coord}: floating classification requires one argument")
        value, _ = self.codegen(node.args.exprs[0])
        if _is_floating_ir_type_static(value.type):
            return value
        return self._implicit_convert(value, _double)

    def _codegen_builtin_isnan(self, node):
        value = self._classification_arg(node)
        result = self.builder.fcmp_unordered("!=", value, value, name="isnan")
        return self._builtin_bool_to_i32(result, "isnani32")

    def _codegen_builtin_isinf(self, node):
        value = self._classification_arg(node)
        pos_inf = ir.Constant(value.type, float("inf"))
        neg_inf = ir.Constant(value.type, float("-inf"))
        is_pos = self.builder.fcmp_ordered("==", value, pos_inf, name="isinfpos")
        is_neg = self.builder.fcmp_ordered("==", value, neg_inf, name="isinfneg")
        return self._builtin_bool_to_i32(
            self.builder.or_(is_pos, is_neg, name="isinf"),
            "isinfi32",
        )

    def _codegen_builtin_isfinite(self, node):
        value = self._classification_arg(node)
        not_nan = self.builder.fcmp_ordered("==", value, value, name="isfinitenotnan")
        pos_inf = self.builder.fcmp_ordered(
            "==", value, ir.Constant(value.type, float("inf")), name="isfiniteposinf"
        )
        neg_inf = self.builder.fcmp_ordered(
            "==", value, ir.Constant(value.type, float("-inf")), name="isfiniteneginf"
        )
        is_inf = self.builder.or_(pos_inf, neg_inf, name="isfiniteisinf")
        result = self.builder.and_(
            not_nan,
            self.builder.not_(is_inf, name="isfinite_not_inf"),
            name="isfinite",
        )
        return self._builtin_bool_to_i32(result, "isfinitei32")

    def _codegen_builtin_signbit(self, node):
        value = self._classification_arg(node)
        width = floating_ir_width(value.type)
        if width > 64:
            # All current targets are little endian. Read the sign/exponent
            # word at byte 8 (x87) or 14 (binary128), never x87 padding.
            slot = self._alloca_in_entry(value.type, "signbit.value")
            self.builder.store(value, slot)
            words = self.builder.bitcast(slot, int16_t.as_pointer())
            high = self.builder.gep(words, [ir.Constant(int64_t, width // 16 - 1)], name="signbit.high")
            bits = self.builder.load(high, name="signbitbits")
            int_type = int16_t
        else:
            int_type = ir.IntType(width)
            bits = self.builder.bitcast(value, int_type, name="signbitbits")
        sign_mask = ir.Constant(int_type, 1 << (int_type.width - 1))
        masked = self.builder.and_(bits, sign_mask, name="signbitmask")
        result = self.builder.icmp_unsigned(
            "!=", masked, ir.Constant(int_type, 0), name="signbit"
        )
        return self._builtin_bool_to_i32(result, "signbiti32")

    def _codegen_builtin_isunordered(self, node):
        if not node.args or len(node.args.exprs) < 2:
            return ir.Constant(int32_t, 0), None
        lhs = self._coerce_builtin_float_arg(node.args.exprs[0])
        rhs = self._coerce_builtin_float_arg(node.args.exprs[1], lhs.type)
        lhs_nan = self.builder.fcmp_unordered("!=", lhs, lhs, name="lhsnan")
        rhs_nan = self.builder.fcmp_unordered("!=", rhs, rhs, name="rhsnan")
        result = self.builder.or_(lhs_nan, rhs_nan, name="isunord")
        return self._builtin_bool_to_i32(result, "isunordi32")

    def _codegen_builtin_ordered_compare(self, node, op, name):
        if not node.args or len(node.args.exprs) < 2:
            return ir.Constant(int32_t, 0), None
        lhs = self._coerce_builtin_float_arg(node.args.exprs[0])
        rhs = self._coerce_builtin_float_arg(node.args.exprs[1], lhs.type)
        result = self.builder.fcmp_ordered(op, lhs, rhs, name=name)
        return self._builtin_bool_to_i32(result, f"{name}i32")

    def _codegen_builtin_islessgreater(self, node):
        if not node.args or len(node.args.exprs) < 2:
            return ir.Constant(int32_t, 0), None
        lhs = self._coerce_builtin_float_arg(node.args.exprs[0])
        rhs = self._coerce_builtin_float_arg(node.args.exprs[1], lhs.type)
        result = self.builder.fcmp_ordered("!=", lhs, rhs, name="islessgreater")
        return self._builtin_bool_to_i32(result, "islessgreateri32")

    def _codegen_builtin_copysign(self, node, target_type):
        if not node.args or len(node.args.exprs) < 2:
            return ir.Constant(target_type, 0.0), None
        magnitude = self._coerce_builtin_float_arg(node.args.exprs[0], target_type)
        sign = self._coerce_builtin_float_arg(node.args.exprs[1], target_type)

        if isinstance(target_type, ir.HalfType):
            int_type = ir.IntType(16)
            sign_mask = ir.Constant(int_type, 0x8000)
            value_mask = ir.Constant(int_type, 0x7FFF)
        elif isinstance(target_type, ir.FloatType):
            int_type = ir.IntType(32)
            sign_mask = ir.Constant(int_type, 0x80000000)
            value_mask = ir.Constant(int_type, 0x7FFFFFFF)
        else:
            int_type = ir.IntType(64)
            sign_mask = ir.Constant(int_type, 0x8000000000000000)
            value_mask = ir.Constant(int_type, 0x7FFFFFFFFFFFFFFF)

        magnitude_bits = self.builder.bitcast(
            magnitude, int_type, name="copysignmagbits"
        )
        sign_bits = self.builder.bitcast(sign, int_type, name="copysignsignbits")
        magnitude_bits = self.builder.and_(
            magnitude_bits, value_mask, name="copysignmag"
        )
        sign_bits = self.builder.and_(sign_bits, sign_mask, name="copysignsign")
        result_bits = self.builder.or_(
            magnitude_bits, sign_bits, name="copysignbits"
        )
        return self.builder.bitcast(result_bits, target_type, name="copysigntmp"), None

    def _codegen_builtin_overflow(self, node, operation, *, predicate=False):
        """`__builtin_{add,sub,mul}_overflow` and the `_p` forms, which only ask.

        GCC "Integer Overflow Builtins": the operation is done as if with
        infinite precision, and overflows when the third argument's type
        cannot hold the result.
        """
        if not node.args or len(node.args.exprs) != 3:
            raise SemanticError(f"__builtin_{operation}_overflow takes three arguments")
        lhs, _ = self.codegen(node.args.exprs[0])
        rhs, _ = self.codegen(node.args.exprs[1])
        out, _ = self.codegen(node.args.exprs[2])
        if predicate:
            result_type, unsigned = out.type, self._is_unsigned_val(out)
        else:
            result_type = getattr(out.type, "pointee", None)
            unsigned = self._is_unsigned_pointee(out)
        if not all(isinstance(kind, ir.IntType) for kind in (lhs.type, rhs.type, result_type)):
            raise SemanticError(f"__builtin_{operation}_overflow takes integers")

        width = result_type.width
        if width >= 32 and all(self._int_type_holds(width, unsigned, value) for value in (lhs, rhs)):
            result, overflow = self._overflow_intrinsic(operation, lhs, rhs, result_type, unsigned)
        else:
            result, overflow = self._widened_overflow(operation, lhs, rhs, result_type, unsigned)
        if unsigned:
            self._tag_unsigned(result)
        if not predicate:
            self._safe_store(result, out)
        overflow_i32 = self.builder.zext(overflow, int32_t, name=f"{operation}ovi32")
        self._clear_unsigned(overflow_i32)
        return overflow_i32, None

    def _int_type_holds(self, width, unsigned, value):
        """Whether an integer type can hold every value of ``value``'s type."""
        if self._is_unsigned_val(value):
            return value.type.width <= width if unsigned else value.type.width < width
        if unsigned:
            return isinstance(value, ir.Constant) and value.type.width <= width and 0 <= int(value.value)
        return value.type.width <= width

    def _overflow_intrinsic(self, operation, lhs, rhs, result_type, unsigned):
        lhs = self._convert_int_value(lhs, result_type)
        rhs = self._convert_int_value(rhs, result_type)
        pair_type = ir.LiteralStructType([result_type, ir.IntType(1)])
        intrinsic = self._get_or_declare_intrinsic(
            f"llvm.{'u' if unsigned else 's'}{operation}.with.overflow.i{result_type.width}",
            pair_type,
            [result_type, result_type],
        )
        pair = self.builder.call(intrinsic, [lhs, rhs], name=f"{operation}ovtmp")
        return (
            self.builder.extract_value(pair, 0, name=f"{operation}ovval"),
            self.builder.extract_value(pair, 1, name=f"{operation}ovflag"),
        )

    def _widened_overflow(self, operation, lhs, rhs, result_type, unsigned):
        """Compute in a type that holds the exact result, then see if it fits."""
        signed_bits = [value.type.width + self._is_unsigned_val(value) for value in (lhs, rhs)]
        needed = sum(signed_bits) if operation == "mul" else max(signed_bits) + 1
        needed = max(needed, result_type.width + bool(unsigned))
        if max(lhs.type.width, rhs.type.width, result_type.width) > 64:
            raise SemanticError(f"__builtin_{operation}_overflow does not support these 128-bit operand types")
        # The product of two unsigned 64-bit values needs all 128 bits. It never
        # reaches the values whose upper half could be a sign extension.
        wide = ir.IntType(64 if needed <= 64 else 128)
        exact = getattr(self.builder, operation)(
            self._convert_int_value(lhs, wide), self._convert_int_value(rhs, wide),
            name=f"{operation}ovwide",
        )
        result = self.builder.trunc(exact, result_type) if result_type.width < wide.width else exact
        extend = self.builder.zext if unsigned else self.builder.sext
        held = extend(result, wide) if result_type.width < wide.width else result
        return result, self.builder.icmp_unsigned("!=", held, exact, name=f"{operation}ovflag")

    def _codegen_builtin_sync_synchronize(self, node):
        self.builder.fence("seq_cst")
        return ir.Constant(int64_t, 0), None

    def _codegen_builtin_sync_compare_and_swap(self, node, *, return_old):
        """`__sync_val_compare_and_swap` returns the old value, the `bool` form whether it stored."""
        if not node.args or len(node.args.exprs) < 3:
            return ir.Constant(int32_t, 0), None
        ptr, _ = self.codegen(node.args.exprs[0])
        expected, _ = self.codegen(node.args.exprs[1])
        desired, _ = self.codegen(node.args.exprs[2])
        if not isinstance(getattr(ptr, "type", None), ir.PointerType):
            return ir.Constant(int32_t, 0), None
        pointee_type = ptr.type.pointee
        if expected.type != pointee_type:
            expected = self._implicit_convert(expected, pointee_type)
        if desired.type != pointee_type:
            desired = self._implicit_convert(desired, pointee_type)
        cell = self._compare_exchange_object(ptr)
        pair = self.builder.cmpxchg(
            cell,
            self._atomic_value(expected, cell.type.pointee),
            self._atomic_value(desired, cell.type.pointee),
            "seq_cst",
            "seq_cst",
            name="sync.cmpxchg",
        )
        if return_old:
            old = self._atomic_value(self.builder.extract_value(pair, 0, name="sync.cas.old"), pointee_type)
            if self._is_unsigned_pointee(ptr):
                self._tag_unsigned_loaded_value(old)
            return old, None
        success = self.builder.extract_value(pair, 1, name="sync.cas.success")
        result = self.builder.zext(success, int32_t, name="sync.cas.i32")
        self._clear_unsigned(result)
        return result, None

    def _codegen_builtin_bswap(self, node, width):
        if not node.args or not node.args.exprs:
            return ir.Constant(ir.IntType(width), 0), None

        arg, _ = self.codegen(node.args.exprs[0])
        arg_type = ir.IntType(width)
        returns_unsigned = self._is_unsigned_val(arg)

        if not isinstance(getattr(arg, "type", None), ir.IntType) or arg.type != arg_type:
            arg = self._implicit_convert(arg, arg_type)

        mask = ir.Constant(arg_type, 0xFF)
        result = ir.Constant(arg_type, 0)
        byte_count = width // 8

        for index in range(byte_count):
            piece = arg
            if index:
                piece = self.builder.lshr(
                    piece,
                    ir.Constant(arg_type, index * 8),
                    name=f"bswapshr{index}",
                )
            piece = self.builder.and_(piece, mask, name=f"bswapmask{index}")
            shift = (byte_count - 1 - index) * 8
            if shift:
                piece = self.builder.shl(
                    piece,
                    ir.Constant(arg_type, shift),
                    name=f"bswapshl{index}",
                )
            result = self.builder.or_(result, piece, name=f"bswapor{index}")

        return self._extend_call_result(result, returns_unsigned=returns_unsigned), None

    def _codegen_builtin_rotate(self, node, width, direction):
        if not node.args or len(node.args.exprs) < 2:
            return ir.Constant(ir.IntType(width), 0), None

        value, _ = self.codegen(node.args.exprs[0])
        amount, _ = self.codegen(node.args.exprs[1])
        value_type = ir.IntType(width)
        returns_unsigned = self._is_unsigned_val(value)

        if (
            not isinstance(getattr(value, "type", None), ir.IntType)
            or value.type != value_type
        ):
            value = self._implicit_convert(value, value_type)
        if (
            not isinstance(getattr(amount, "type", None), ir.IntType)
            or amount.type != value_type
        ):
            amount = self._implicit_convert(amount, value_type)

        mask = ir.Constant(value_type, width - 1)
        amount = self.builder.and_(amount, mask, name=f"rot{direction}amt")
        inverse = self.builder.sub(
            ir.Constant(value_type, 0), amount, name=f"rot{direction}invtmp"
        )
        inverse = self.builder.and_(inverse, mask, name=f"rot{direction}inv")

        if direction == "left":
            lhs = self.builder.shl(value, amount, name=f"rot{direction}lhs")
            rhs = self.builder.lshr(value, inverse, name=f"rot{direction}rhs")
        else:
            lhs = self.builder.lshr(value, amount, name=f"rot{direction}lhs")
            rhs = self.builder.shl(value, inverse, name=f"rot{direction}rhs")

        result = self.builder.or_(lhs, rhs, name=f"rot{direction}")
        return self._extend_call_result(result, returns_unsigned=returns_unsigned), None

    def _codegen_builtin_bitcount(self, node, width, intrinsic_base):
        if not node.args or not node.args.exprs:
            return ir.Constant(int32_t, 0), None

        arg, _ = self.codegen(node.args.exprs[0])
        arg_type = ir.IntType(width)
        if not isinstance(getattr(arg, "type", None), ir.IntType) or arg.type != arg_type:
            arg = self._implicit_convert(arg, arg_type)

        counted = intrinsic_base
        if counted == "parity":
            intrinsic_base = "ctpop"
        elif counted == "clrsb":
            # The leading bits that repeat the sign become leading zeros.
            intrinsic_base = "ctlz"
            arg = self.builder.xor(arg, self.builder.ashr(arg, ir.Constant(arg_type, width - 1)))
        # The zero counts take a flag: whether a zero operand is undefined.
        flags = [] if intrinsic_base == "ctpop" else [ir.Constant(ir.IntType(1), 0)]
        intrinsic = self._get_or_declare_intrinsic(
            f"llvm.{intrinsic_base}.i{width}",
            arg_type,
            [arg_type] + [flag.type for flag in flags],
        )
        result = self.builder.call(intrinsic, [arg] + flags, name=f"{intrinsic_base}tmp")
        if result.type != int32_t:
            result = self.builder.trunc(result, int32_t, name=f"{intrinsic_base}i32")
        if counted == "parity":
            result = self.builder.and_(result, ir.Constant(int32_t, 1))
        elif counted == "clrsb":
            result = self.builder.sub(result, ir.Constant(int32_t, 1))
        self._clear_unsigned(result)
        return result, None

    def _atomic_order_value(self, node):
        try:
            # GCC reserves the upper bits for target-specific modifiers such
            # as __ATOMIC_HLE_ACQUIRE.  The base memory model is always the
            # low 16 bits.  A runtime order cannot be represented directly in
            # LLVM IR, so conservatively use seq_cst rather than silently
            # weakening it to monotonic.
            return int(self._eval_const_numeric(node)) & 0xFFFF
        except Exception:
            return None

    def _atomic_ordering(self, node, is_store):
        value = self._atomic_order_value(node)
        if value is None:
            return "seq_cst"
        if is_store:
            return {
                0: "monotonic",  # __ATOMIC_RELAXED
                3: "release",    # __ATOMIC_RELEASE
                4: "release",    # __ATOMIC_ACQ_REL
                5: "seq_cst",    # __ATOMIC_SEQ_CST
            }.get(value, "seq_cst")
        return {
            0: "monotonic",  # __ATOMIC_RELAXED
            1: "acquire",    # __ATOMIC_CONSUME
            2: "acquire",    # __ATOMIC_ACQUIRE
            5: "seq_cst",    # __ATOMIC_SEQ_CST
        }.get(value, "seq_cst")

    def _atomic_rmw_ordering(self, node):
        value = self._atomic_order_value(node)
        if value is None:
            return "seq_cst"
        return {
            0: "monotonic",  # __ATOMIC_RELAXED
            1: "acquire",    # __ATOMIC_CONSUME
            2: "acquire",    # __ATOMIC_ACQUIRE
            3: "release",    # __ATOMIC_RELEASE
            4: "acq_rel",    # __ATOMIC_ACQ_REL
            5: "seq_cst",    # __ATOMIC_SEQ_CST
        }.get(value, "seq_cst")

    def _codegen_builtin_atomic_thread_fence(self, node):
        if not node.args or not node.args.exprs:
            return ir.Constant(int64_t, 0), None
        order_value = self._atomic_order_value(node.args.exprs[0])
        if order_value is None:
            order_value = 5
        ordering = {
            0: None,       # __ATOMIC_RELAXED: no inter-thread ordering edge
            1: "acquire",  # __ATOMIC_CONSUME is implemented as acquire
            2: "acquire",
            3: "release",
            4: "acq_rel",
            5: "seq_cst",
        }.get(order_value, "seq_cst")
        if ordering is not None:
            self.builder.fence(ordering)
        return ir.Constant(int64_t, 0), None

    def _atomic_object(self, ptr):
        """Address the byte that stores a `_Bool`, which is i1 as a value."""
        if ptr.type.pointee == ir.IntType(1):
            return self.builder.bitcast(ptr, ir.IntType(8).as_pointer(), name="atomic.bool.byte")
        return ptr

    def _compare_exchange_object(self, ptr):
        """Address a pointer as an integer of the same width: `cmpxchg` compares integers."""
        if isinstance(ptr.type.pointee, ir.PointerType):
            return self.builder.bitcast(ptr, int64_t.as_pointer(), name="atomic.pointer.word")
        return self._atomic_object(ptr)

    def _atomic_value(self, value, dtype):
        """Convert between a `_Bool` or pointer value and the integer that stores it."""
        if value.type == dtype:
            return value
        if isinstance(value.type, ir.PointerType):
            return self.builder.ptrtoint(value, dtype, name="atomic.pointer.stored")
        if isinstance(dtype, ir.PointerType):
            return self.builder.inttoptr(value, dtype, name="atomic.pointer.value")
        if value.type == ir.IntType(1):
            return self.builder.zext(value, dtype, name="atomic.bool.stored")
        return self.builder.trunc(value, dtype, name="atomic.bool.value")

    def _codegen_builtin_atomic_load(self, node):
        if not node.args or len(node.args.exprs) < 2:
            return ir.Constant(int64_t, 0), None
        ptr, _ = self.codegen(node.args.exprs[0])
        if not isinstance(getattr(ptr, "type", None), ir.PointerType):
            return ir.Constant(int64_t, 0), None
        pointee_type = ptr.type.pointee
        align = max(1, self._ir_type_align(pointee_type))
        ordering = self._atomic_ordering(node.args.exprs[1], is_store=False)
        result = self.builder.load_atomic(self._atomic_object(ptr), ordering, align)
        result = self._atomic_value(result, pointee_type)
        if self._is_unsigned_pointee(ptr):
            self._tag_unsigned_loaded_value(result)
        return result, ptr

    def _codegen_builtin_atomic_store(self, node):
        if not node.args or len(node.args.exprs) < 3:
            return ir.Constant(int64_t, 0), None
        ptr, _ = self.codegen(node.args.exprs[0])
        value, _ = self.codegen(node.args.exprs[1])
        if not isinstance(getattr(ptr, "type", None), ir.PointerType):
            return ir.Constant(int64_t, 0), None
        pointee_type = ptr.type.pointee
        if value.type != pointee_type:
            value = self._implicit_convert(value, pointee_type)
        align = max(1, self._ir_type_align(pointee_type))
        ordering = self._atomic_ordering(node.args.exprs[2], is_store=True)
        cell = self._atomic_object(ptr)
        self.builder.store_atomic(self._atomic_value(value, cell.type.pointee), cell, ordering, align)
        return ir.Constant(int64_t, 0), None

    def _codegen_builtin_atomic_fetch_op(self, node, op, *, return_new=True, ordering=None):
        # return_new=True  -> __atomic_<op>_fetch (returns the NEW value)
        # return_new=False -> __atomic_fetch_<op> (returns the OLD value,
        #                     which is exactly what atomicrmw yields). Without
        #                     this the fetch_* family fell through to an
        #                     undefined `__atomic_fetch_<op>` libcall.
        # The older `__sync` names carry their ordering instead of an argument.
        if not node.args or len(node.args.exprs) < (3 if ordering is None else 2):
            return ir.Constant(int64_t, 0), None
        ptr, _ = self.codegen(node.args.exprs[0])
        value, _ = self.codegen(node.args.exprs[1])
        if not isinstance(getattr(ptr, "type", None), ir.PointerType):
            return ir.Constant(int64_t, 0), None
        pointee_type = ptr.type.pointee
        if not isinstance(pointee_type, ir.IntType) and not (
            op == "xchg" and isinstance(pointee_type, ir.PointerType)
        ):
            return ir.Constant(int64_t, 0), None
        if value.type != pointee_type:
            value = self._implicit_convert(value, pointee_type)
        if ordering is None:
            ordering = self._atomic_rmw_ordering(node.args.exprs[2])
        cell = self._atomic_object(ptr) if op == "xchg" else ptr
        old = self.builder.atomic_rmw(
            op, cell, self._atomic_value(value, cell.type.pointee), ordering, name=f"atomic.{op}.old"
        )
        old = self._atomic_value(old, pointee_type)
        if not return_new:
            result = old
        elif op == "add":
            result = self.builder.add(old, value, name="atomic.add.new")
        elif op == "sub":
            result = self.builder.sub(old, value, name="atomic.sub.new")
        elif op == "or":
            result = self.builder.or_(old, value, name="atomic.or.new")
        elif op == "and":
            result = self.builder.and_(old, value, name="atomic.and.new")
        elif op == "xor":
            result = self.builder.xor(old, value, name="atomic.xor.new")
        else:
            result = old
        if self._is_unsigned_pointee(ptr):
            self._tag_unsigned_loaded_value(result)
        return result, None

    def _codegen_builtin_atomic_compare_exchange(self, node):
        if not node.args or len(node.args.exprs) < 6:
            return ir.Constant(int32_t, 0), None
        ptr, _ = self.codegen(node.args.exprs[0])
        expected_ptr, _ = self.codegen(node.args.exprs[1])
        desired, _ = self.codegen(node.args.exprs[2])
        if not isinstance(getattr(ptr, "type", None), ir.PointerType):
            return ir.Constant(int32_t, 0), None
        if not isinstance(getattr(expected_ptr, "type", None), ir.PointerType):
            return ir.Constant(int32_t, 0), None
        pointee_type = ptr.type.pointee
        if not isinstance(pointee_type, (ir.IntType, ir.PointerType)):
            return ir.Constant(int32_t, 0), None
        expected = self._safe_load(expected_ptr)
        if expected.type != pointee_type:
            expected = self._implicit_convert(expected, pointee_type)
        if desired.type != pointee_type:
            desired = self._implicit_convert(desired, pointee_type)
        success_order = self._atomic_rmw_ordering(node.args.exprs[4])
        failure_order = self._atomic_ordering(node.args.exprs[5], is_store=False)
        cell = self._compare_exchange_object(ptr)
        pair = self.builder.cmpxchg(
            cell,
            self._atomic_value(expected, cell.type.pointee),
            self._atomic_value(desired, cell.type.pointee),
            success_order,
            failure_order,
            name="atomic.cmpxchg",
        )
        old = self._atomic_value(
            self.builder.extract_value(pair, 0, name="atomic.cmpxchg.old"), pointee_type
        )
        success = self.builder.extract_value(pair, 1, name="atomic.cmpxchg.ok")
        stored_expected = old
        if stored_expected.type != expected_ptr.type.pointee:
            stored_expected = self._implicit_convert(
                stored_expected, expected_ptr.type.pointee
            )
        self._safe_store(stored_expected, expected_ptr)
        result = self.builder.zext(success, int32_t, name="atomic.cmpxchg.i32")
        self._clear_unsigned(result)
        return result, None

    def _codegen_builtin_atomic_test_and_set(self, node):
        if not node.args or len(node.args.exprs) < 2:
            return ir.Constant(int32_t, 0), None
        ptr, _ = self.codegen(node.args.exprs[0])
        if not isinstance(getattr(ptr, "type", None), ir.PointerType):
            return ir.Constant(int32_t, 0), None
        pointee_type = ptr.type.pointee
        if not isinstance(pointee_type, ir.IntType):
            return ir.Constant(int32_t, 0), None
        cell = self._atomic_object(ptr)
        stored_type = cell.type.pointee
        ordering = self._atomic_rmw_ordering(node.args.exprs[1])
        old = self.builder.atomic_rmw(
            "xchg", cell, ir.Constant(stored_type, 1), ordering, name="atomic.test_and_set.old"
        )
        is_set = self.builder.icmp_unsigned(
            "!=", old, ir.Constant(stored_type, 0), name="atomic.test_and_set.bool"
        )
        result = self.builder.zext(is_set, int32_t, name="atomic.test_and_set.i32")
        self._clear_unsigned(result)
        return result, None

    def _codegen_builtin_atomic_clear(self, node, *, ordering=None):
        if not node.args or len(node.args.exprs) < (2 if ordering is None else 1):
            return ir.Constant(int64_t, 0), None
        ptr, _ = self.codegen(node.args.exprs[0])
        if not isinstance(getattr(ptr, "type", None), ir.PointerType):
            return ir.Constant(int64_t, 0), None
        pointee_type = ptr.type.pointee
        if not isinstance(pointee_type, (ir.IntType, ir.PointerType)):
            return ir.Constant(int64_t, 0), None
        if ordering is None:
            ordering = self._atomic_ordering(node.args.exprs[1], is_store=True)
        align = max(1, self._ir_type_align(pointee_type))
        cell = self._atomic_object(ptr)
        self.builder.store_atomic(
            ir.Constant(cell.type.pointee, None if isinstance(pointee_type, ir.PointerType) else 0),
            cell, ordering, align
        )
        return ir.Constant(int64_t, 0), None

    def _convert_call_args(self, call_args, callee_func, arg_nodes=None):
        """Convert call arguments to match function parameter types."""
        _validate_call_arity(callee_func.function_type, len(call_args))
        converted = []
        param_types = [p.type for p in callee_func.args]

        for i, arg in enumerate(call_args):
            arg_node = arg_nodes[i] if arg_nodes and i < len(arg_nodes) else None
            if i < len(param_types):
                expected = param_types[i]
                arg = self._coerce_arg(arg, expected, arg_node=arg_node)
            else:
                arg = self._default_arg_promotion(arg, arg_node=arg_node)
            converted.append(arg)
        return converted

    def _default_arg_promotion(self, arg, arg_node=None):
        """Apply C default argument promotions for variadic calls."""
        value_type = getattr(arg, "type", None)
        semantic_type = self._get_expr_ir_type(arg_node, value_type)
        # C17 6.5.2.2p4: arguments must have complete object types.
        # A void expression can lower to a sentinel or the discarded operand.
        if arg is None or isinstance(value_type, ir.VoidType) or isinstance(semantic_type, ir.VoidType):
            raise CodegenError("void expression cannot be a variadic or unprototyped argument")
        arg = self._decay_array_expr_to_pointer(arg_node, arg, "varargarraydecay")
        if isinstance(arg.type, ir.ArrayType):
            return self._implicit_convert(arg, ir.PointerType(arg.type.element))
        if _is_complex_ir_type(arg.type):
            raise CodegenError("C complex types are not implemented as variadic or unprototyped arguments")
        if self._is_aggregate_ir_type(arg.type):
            if getattr(arg.type, "is_opaque", False):
                raise CodegenError("incomplete structure or union cannot be a variadic or unprototyped argument")
            return self._coerce_variadic_aggregate_arg(arg)
        if isinstance(arg.type, (ir.HalfType, ir.FloatType)):
            return self.builder.fpext(arg, ir.DoubleType())
        if isinstance(arg.type, ir.IntType) and arg.type.width < int32_t.width:
            return self._integer_promotion(arg)
        return arg

    def _coerce_arg(self, arg, expected, arg_node=None):
        """Coerce a single argument to the expected type."""
        self._require_complex_call_abi(expected)
        if arg is None or isinstance(getattr(arg, "type", None), ir.VoidType):
            return (
                ir.Constant(expected, None)
                if isinstance(expected, ir.PointerType)
                else ir.Constant(int64_t, 0)
            )
        arg = self._decay_array_expr_to_pointer(arg_node, arg, "argarraydecay")
        if arg.type == expected:
            return arg
        if getattr(expected, "is_transparent_union", False):
            return self._transparent_union_argument(arg, expected, arg_node)
        # Array values decay to pointers at the call site; do not try to
        # synthesize globals from function-local SSA array values here.
        if isinstance(arg.type, ir.ArrayType) and isinstance(expected, ir.PointerType):
            return self._implicit_convert(arg, expected)
        # Pointer -> different pointer: bitcast
        if isinstance(arg.type, ir.PointerType) and isinstance(
            expected, ir.PointerType
        ):
            return self.builder.bitcast(arg, expected)
        if isinstance(expected, ir.PointerType) and self._is_aarch64_linux_va_list(arg.type):
            # The library table declares a va_list parameter as a pointer.
            # AAPCS64 passes this 32-byte structure as the address of a copy.
            copy = self._alloca_in_entry(arg.type, "va_list.copy")
            self.builder.store(arg, copy)
            return self.builder.bitcast(copy, expected)
        # Numeric conversions
        return self._implicit_convert(arg, expected)

    def _is_aarch64_linux_va_list(self, ir_type):
        from pcc.backend.self_backend_target_match import is_aarch64_linux_triple

        if not is_aarch64_linux_triple(str(self.module.triple)) or not _is_struct_ir_type(ir_type):
            return False
        members = self._aggregate_member_ir_types(ir_type)
        return (len(members) == 5 and all(isinstance(member, ir.PointerType) for member in members[:3])
                and all(isinstance(member, ir.IntType) and member.width == 32 for member in members[3:]))

    def _transparent_union_argument(self, arg, expected, arg_node):
        """GCC "Common Type Attributes": pass one member's value as the union.

        ``_mark_transparent_union`` admitted only unions of pointer-size
        pointers and integers, which every supported target passes like that
        member. A pointer needs a pointer member; an integer needs an integer
        member or must be a null pointer constant.
        """
        kind = ir.PointerType if isinstance(arg.type, ir.PointerType) else ir.IntType
        member = next((member for member in expected.member_types_by_index if isinstance(member, kind)), None)
        if member is None and kind is ir.IntType and self._is_null_pointer_constant(arg_node):
            member = expected.member_types_by_index[0]
            arg = ir.Constant(member, None)
        if member is None or not isinstance(arg.type, kind) and not isinstance(arg.type, ir.PointerType):
            raise CodegenError("the argument matches no member of the transparent union parameter")
        slot = self._alloca_in_entry(expected, "transparentunion")
        self.builder.store(self._implicit_convert(arg, member),
                           self.builder.bitcast(slot, ir.PointerType(member)))
        return self.builder.load(slot)

    def _is_null_pointer_constant(self, node):
        """An integer constant expression with the value 0 (C17 6.3.2.3p3)."""
        if node is None:
            return False
        try:
            return int(self._eval_const_numeric(node)) == 0
        except Exception:
            return False

    def _mark_transparent_union(self, union_type):
        """Honor GNU ``transparent_union`` where the union travels like its members."""
        members = getattr(union_type, "member_types_by_index", ())
        if (not members or getattr(union_type, "bitfield_member_indices", ())
                or self._ir_type_size(union_type) != 8
                or any(not isinstance(member, (ir.PointerType, ir.IntType)) or self._ir_type_size(member) != 8
                       for member in members)):
            raise CodegenError("GNU attribute 'transparent_union' is implemented only for a union "
                               "whose members are all 8-byte pointers or integers")
        union_type.is_transparent_union = True

    def _implicit_function_name_literal(self, node):
        """Share the implicit array's spelling and extent without emitting IR."""
        name = self._function_display_name or (
            self.function.name if self.function is not None else node.name
        )
        return name, ir.ArrayType(int8_t, len(c_string_units(name)) + 1)

    def codegen_ID(self, node):
        if node.name in {"__func__", "__FUNCTION__", "__PRETTY_FUNCTION__"}:
            func_name, _array_type = self._implicit_function_name_literal(node)
            gv = self._make_global_string_constant(func_name, name_hint="funcname")
            ptr = self._const_pointer_to_first_elem(gv, cstring)
            # `__func__` behaves like an implicitly-declared local array object,
            # not a `char *`. Keep the expression's semantic type as the array
            # so downstream array-ref lowering emits a byte load instead of
            # decaying the whole expression into a pointer comparison.
            node.ir_type = gv.type.pointee
            return ptr, gv

        valtype, var = self.lookup(node.name)
        node.ir_type = valtype
        # Enum constants are stored as ir.Constant, not alloca'd
        if isinstance(var, ir.values.Constant):
            return self._propagate_binding_tags(var, var), None
        # Function reference: return function pointer directly
        if isinstance(var, ir.Function):
            self._require_vector_call_abi(node.name, [var.function_type.return_type, *var.function_type.args])
            return self._propagate_binding_tags(var, var), None
        if self._is_vla_binding(var):
            return self._propagate_binding_tags(var, var), var
        # Array types: decay to pointer to first element
        if isinstance(valtype, ir.ArrayType):
            ptr = self.builder.gep(
                var,
                [ir.Constant(int64_t, 0), ir.Constant(int64_t, 0)],
                name="arraydecay",
            )
            return self._propagate_binding_tags(ptr, var), var
        # Guard: only load from pointer types
        if not isinstance(var.type, ir.PointerType):
            return self._propagate_binding_tags(var, var), None
        result = self._safe_load(var)
        return self._propagate_binding_tags(result, var), var

    def _subscript_is_integer_first(self, name, subscript):
        """True for E1[E2] with an integer E1 and a pointer or array E2."""
        try:
            name_type = self._infer_operand_ir_type(name)
            if not isinstance(name_type, ir.IntType):
                return False
            subscript_type = self._infer_operand_ir_type(subscript)
        except CodegenError:
            return False
        return isinstance(subscript_type, (ir.ArrayType, ir.PointerType, UnevaluatedVLAType))

    def codegen_ArrayRef(self, node, address_only=False):

        if self._vector_operand_type(node.name) is not None:
            return self._codegen_vector_subscript(node, address_only)
        name = node.name
        subscript = node.subscript
        prepared_name = prepared_subscript = None
        if address_only:
            if (self._address_base_contains_statement_expression(name)
                    or self._address_base_contains_statement_expression(subscript)):
                # Preserve the existing base-before-index sequence, including
                # C++17 projections. Both values are retained if C i[p] swaps
                # their semantic roles; neither operand is evaluated again.
                prepared_name = self._codegen_scoped_address_operand(name)
                prepared_subscript = self._codegen_scoped_address_operand(subscript)
                base_type, index_type = prepared_name[2], prepared_subscript[2]
            else:
                base_type = self._infer_operand_ir_type(name)
                index_type = self._infer_operand_ir_type(subscript)
            if isinstance(base_type, UnevaluatedVLAType):
                base_type = self._decay_ir_type(base_type)
            if isinstance(index_type, UnevaluatedVLAType):
                index_type = self._decay_ir_type(index_type)
            if not isinstance(base_type, (ir.ArrayType, ir.PointerType)):
                if isinstance(index_type, (ir.ArrayType, ir.PointerType)):
                    name, subscript = subscript, name
                    base_type, index_type = index_type, base_type
                    prepared_name, prepared_subscript = prepared_subscript, prepared_name
                else:
                    raise CodegenError('address-only subscript requires a pointer or array')
            if not isinstance(index_type, ir.IntType):
                raise CodegenError('array subscript requires an integer index')
            if prepared_name is not None:
                name_ir, name_ptr, _dtype = prepared_name
                if isinstance(base_type, ir.ArrayType):
                    if name_ptr is None:
                        raise CodegenError('scoped array address requires stored array')
                    name_ir = name_ptr
            elif isinstance(base_type, ir.ArrayType):
                self._validate_address_shape(name)
                name_ptr = self._codegen_lvalue_address(name)
                name_ir = name_ptr
            else:
                name_ir, name_ptr = self.codegen(name)
        else:
            if self._subscript_is_integer_first(name, subscript):
                # i[p] is p[i]: the operands of [] are unsequenced, so the
                # pointer operand may be generated first.
                name, subscript = subscript, name
            name_ir, name_ptr = self.codegen(name)
        if name_ir is None:
            return ir.Constant(int64_t, 0), None
        if (
            name_ptr is None
            and isinstance(name_ir, ir.values.Constant)
            and isinstance(name_ir.type, ir.ArrayType)
        ):
            gv = ir.GlobalVariable(
                self.module, name_ir.type, self.module.get_unique_name("strlit")
            )
            gv.initializer = name_ir
            gv.global_constant = True
            gv.linkage = "internal"
            if self._is_unsigned_pointee(name_ir):
                self._tag_unsigned_pointee(gv)
            name_ptr = gv
        if prepared_subscript is not None:
            subscript_ir, subscript_ptr, _dtype = prepared_subscript
        else:
            subscript_ir, subscript_ptr = self.codegen(subscript)
        if subscript_ir is None:
            return ir.Constant(int64_t, 0), None

        if _is_complex_ir_type(subscript_ir.type):
            raise CodegenError("array subscript requires an integer index")
        if isinstance(subscript_ir.type, ir.IntType):
            subscript_ir = self._implicit_convert(subscript_ir, ir.IntType(64))
        else:
            subscript_ir = self.builder.fptoui(subscript_ir, ir.IntType(64))

        # Pointer subscript: p[i] -> *(p + i)
        name_type = base_type if address_only else (self._get_expr_ir_type(name) or name_ir.type)
        if isinstance(name_type, ir.PointerType) and isinstance(
            name_ir.type, ir.PointerType
        ):
            value_ir_type = name_type.pointee
            elem_ptr = self.builder.gep(name_ir, [subscript_ir], name="ptridx")
            # If GEP result points to an array, return pointer (array decay)
            if isinstance(elem_ptr.type, ir.PointerType) and isinstance(
                elem_ptr.type.pointee, ir.ArrayType
            ):
                if self._is_unsigned_pointee(name_ir) or self._is_unsigned_pointee(
                    name_ptr
                ):
                    self._tag_unsigned_pointee(elem_ptr)
                node.ir_type = elem_ptr.type.pointee
                return elem_ptr, elem_ptr
            value_result = elem_ptr if address_only else self._safe_load(elem_ptr)
            if self._is_unsigned_pointee(name_ir) or self._is_unsigned_pointee(
                name_ptr
            ):
                self._tag_unsigned_loaded_value(value_result)
            node.ir_type = value_ir_type
            return value_result, elem_ptr

        # Non-array type (opaque struct etc): treat as pointer subscript
        if not isinstance(name_type, ir.ArrayType):
            ptr = (
                self._implicit_convert(name_ir, ir.PointerType(int8_t))
                if not isinstance(name_ir.type, ir.PointerType)
                else name_ir
            )
            elem_ptr = self.builder.gep(ptr, [subscript_ir], name="ptridx")
            value_result = elem_ptr if address_only else self._safe_load(elem_ptr)
            if self._is_unsigned_pointee(name_ir) or self._is_unsigned_pointee(ptr):
                self._tag_unsigned_loaded_value(value_result)
            node.ir_type = (
                elem_ptr.type.pointee
                if isinstance(elem_ptr.type, ir.PointerType)
                else name_type
            )
            return value_result, elem_ptr

        # Array subscript: a[i] using GEP for correct stride calculation
        value_ir_type = name_type.element

        # If no address pointer, use name_ir as base
        if name_ptr is None:
            name_ptr = name_ir
        if name_ptr is None:
            return ir.Constant(int64_t, 0), None

        # GEP requires a pointer base; if name_ptr is a pointer to array, use GEP
        if isinstance(name_ptr.type, ir.PointerType):
            zero = ir.Constant(int64_t, 0)
            if isinstance(subscript_ir.type, ir.IntType):
                if subscript_ir.type.width < 64:
                    idx = self.builder.sext(subscript_ir, int64_t)
                elif subscript_ir.type.width > 64:
                    idx = self.builder.trunc(subscript_ir, int64_t)
                else:
                    idx = subscript_ir
            else:
                idx = subscript_ir
            elem_ptr = self.builder.gep(name_ptr, [zero, idx], name="arridx")

            # If element is sub-array, return pointer (array decay)
            if isinstance(value_ir_type, ir.ArrayType):
                if self._is_unsigned_pointee(name_ir) or self._is_unsigned_pointee(
                    name_ptr
                ):
                    self._tag_unsigned_pointee(elem_ptr)
                node.ir_type = value_ir_type
                return elem_ptr, elem_ptr
            else:
                value_result = elem_ptr if address_only else self._safe_load(elem_ptr)
                if self._is_unsigned_pointee(name_ir) or self._is_unsigned_pointee(
                    name_ptr
                ):
                    self._tag_unsigned_loaded_value(value_result)
                node.ir_type = value_ir_type
                return value_result, elem_ptr

        # Fallback: byte offset arithmetic (for non-pointer base)
        elem_size = self._ir_type_size(value_ir_type)
        stride = ir.Constant(ir.IntType(64), elem_size)
        offset = self.builder.mul(stride, subscript_ir, "array_add")
        base_int = (
            self.builder.ptrtoint(name_ptr, ir.IntType(64))
            if isinstance(name_ptr.type, ir.PointerType)
            else (
                name_ptr
                if isinstance(name_ptr.type, ir.IntType)
                else self.builder.ptrtoint(name_ptr, ir.IntType(64))
            )
        )
        addr = self.builder.add(offset, base_int, "addtmp")
        value_ptr = self.builder.inttoptr(addr, ir.PointerType(value_ir_type))
        if isinstance(value_ir_type, ir.ArrayType):
            node.ir_type = value_ir_type
            return value_ptr, value_ptr
        else:
            value_result = value_ptr if address_only else self._safe_load(value_ptr)
            if self._is_unsigned_pointee(name_ir) or self._is_unsigned_pointee(
                name_ptr
            ):
                self._tag_unsigned_loaded_value(value_result)
            node.ir_type = value_ir_type
            return value_result, value_ptr

    def codegen_Return(self, node):

        if node.expr is None:
            # C89 allows a bare return here; the caller must not use the value.
            func_ret_type = self.function.return_value.type
            if isinstance(func_ret_type, ir.VoidType):
                self.builder.ret_void()
            else:
                self.builder.ret(self._zero_initializer(func_ret_type))
        else:
            retval, _ = self.codegen(node.expr)
            # Implicit convert to function return type
            func_ret_type = self.function.return_value.type
            if isinstance(func_ret_type, ir.VoidType):
                self.builder.ret_void()
                return None, None
            if retval.type != func_ret_type:
                retval = self._implicit_convert(
                    retval,
                    func_ret_type,
                    target_unsigned=(
                        True if self._is_unsigned_return_binding(self.function) else None
                    ),
                )
            self.builder.ret(retval)
        return None, None

    def codegen_Compound(self, node):
        return self._codegen_compound_items(node, use_new_scope=True)

    def codegen_StmtExpr(self, node, address_only=False, preserve_final_lvalue=False):
        if address_only:
            self._validate_address_shape(node)
        result = ir.Constant(int64_t, 0)
        result_ptr = None
        final_address = False
        with self.new_scope():
            items = list(getattr(node.stmt, "block_items", None) or [])
            for index, stmt in enumerate(items):
                if self.builder and self.builder.block.is_terminated:
                    current = self._codegen_after_jump(stmt, items[index + 1:])
                    if current is None:
                        continue
                else:
                    if stmt is items[-1] and (address_only or preserve_final_lvalue):
                        if address_only or (self._is_stored_lvalue_shape(stmt)
                                            and not self._is_whole_vla_designator(stmt)):
                            address = self._codegen_lvalue_address(stmt)
                            current = address, address
                            final_address = True
                        elif isinstance(stmt, c_ast.StmtExpr):
                            current = self.codegen_StmtExpr(stmt, preserve_final_lvalue=True)
                        else:
                            # Chosen in the actual declaration scope before
                            # evaluation, not a failed address/value retry.
                            current = self.codegen(stmt)
                    else:
                        current = self.codegen(stmt)

                if self._is_expression_node(stmt):
                    current_val, current_ptr = current
                    if current_val is not None:
                        result = current_val
                        result_ptr = current_ptr
                        semantic_type = self._get_expr_ir_type(
                            stmt, getattr(current_val, "type", None)
                        )
                        if semantic_type is not None:
                            self._set_expr_ir_type(node, semantic_type)
        if address_only and not final_address:
            raise CodegenError('address-only statement expression has no reachable final lvalue')
        return result, result_ptr

    def _stmt_contains_label(self, node):
        if node is None:
            return False
        if isinstance(node, c_ast.Label):
            return True
        for _name, child in node.children():
            if isinstance(child, list):
                if any(self._stmt_contains_label(item) for item in child):
                    return True
                continue
            if self._stmt_contains_label(child):
                return True
        return False

    def _stmt_contains_switch_label(self, node):
        if node is None:
            return False
        if isinstance(node, (c_ast.Case, c_ast.Default)):
            return True
        if isinstance(node, c_ast.Switch):
            return False
        for _name, child in node.children():
            if isinstance(child, list):
                if any(self._stmt_contains_switch_label(item) for item in child):
                    return True
                continue
            if self._stmt_contains_switch_label(child):
                return True
        return False

    def _codegen_after_jump(self, stmt, following):
        """Lower the parts of `stmt` that matter although control cannot reach it.

        C11 6.8.6.1: a jump can enter the statement at a label inside it, and
        a declaration is in scope at the labels that follow it in its block.
        Both are lowered in a block without predecessors, so an initializer
        that the jump passes is not executed.
        """
        if isinstance(stmt, (c_ast.Label, c_ast.Compound)) or self._switch_contexts and isinstance(
                stmt, (c_ast.Case, c_ast.Default)):
            return self.codegen(stmt)

        def entered(item):
            return self._stmt_contains_label(item) or self._switch_contexts and self._stmt_contains_switch_label(item)
        declares = isinstance(stmt, (c_ast.Decl, c_ast.Typedef)) and any(entered(item) for item in following)
        if not declares and not entered(stmt):
            return None
        self.builder.position_at_end(self.function.append_basic_block("unreachable"))
        return self.codegen(stmt)

    def _codegen_compound_items(self, node, use_new_scope):
        scope = self.new_scope() if use_new_scope else nullcontext()
        outer_stack = self._vla_stack_base

        with scope:
            if node.block_items:
                for index, stmt in enumerate(node.block_items):
                    if self.builder and self.builder.block.is_terminated:
                        self._codegen_after_jump(stmt, node.block_items[index + 1:])
                        continue
                    self.codegen(stmt)
            if use_new_scope and self._vla_stack_base is not outer_stack and not self.builder.block.is_terminated:
                self._restore_vla_stack(outer_stack)
        return None, None

    def codegen_FuncDecl(self, node):
        ir_type = self._resolve_ast_type(node.type)
        return ir_type, None

    def codegen_FuncDef(self, node):
        definition_linkage = node.decl.definition_linkage
        if definition_linkage not in ("external", "external_odr"):
            raise SemanticError("unsupported function definition linkage: " + definition_linkage)
        if definition_linkage == "external_odr":
            from pcc.backend.definition_linkage import supports_external_odr_function_definitions
            if not supports_external_odr_function_definitions(str(self.module.triple)):
                raise SemanticError("external_odr function definitions unavailable for target: " + str(self.module.triple))
            if "static" in node.decl.storage or "inline" in node.decl.funcspec:
                raise SemanticError("external_odr conflicts with C static/inline linkage")

        # deep level func have deep level
        # we don't want funcdecl in codegen_decl too
        self._check_function_alignment(node.decl)
        ir_type, _ = self.codegen(node.decl.type)
        funcname = node.decl.name
        self._record_decl_ast_type(funcname, node.decl.type)

        self.return_type = ir_type  # for call in C
        if not hasattr(self, "func_return_types"):
            self.func_return_types = {}
        self.func_return_types[funcname] = ir_type

        param_infos, is_var_arg = self._funcdef_param_infos(node)
        if getattr(node.decl.type, "args", None) is None:
            is_var_arg = True
        arg_types = [param_type for _name, param_type, _decl in param_infos]
        for value_type in (ir_type, *arg_types):
            self._require_complex_call_abi(value_type)

        function_type = ir.FunctionType(ir_type, arg_types, var_arg=is_var_arg)
        function_type.returns_unsigned = self._func_decl_returns_unsigned(node.decl.type)
        prior_state = self._file_scope_function_states.get(funcname)
        if node.param_decls and prior_state is not None:
            prior_decl = self.module.globals.get(prior_state.symbol_name)
            if isinstance(prior_decl, ir.Function):
                prior_type = prior_decl.function_type
                if self._function_arg_types_match(prior_type.args, arg_types):
                    function_type = prior_type
        symbol_name = self._register_file_scope_function(
            funcname,
            function_type,
            storage=node.decl.storage,
            funcspec=node.decl.funcspec,
            is_definition=True,
        )
        function_state = self._file_scope_function_states.get(funcname)
        needs_internal_linkage = (
            function_state is not None and function_state.linkage == "internal"
        )

        with self.new_function():
            self._function_display_name = funcname
            self._label_value_tags = {
                label_name: index + 1
                for index, label_name in enumerate(
                    self._collect_function_label_names(node.body)
                )
            }

            existing = self.module.globals.get(symbol_name)
            if existing and isinstance(existing, ir.Function):
                if existing.is_declaration:
                    self.function = existing
                    if needs_internal_linkage:
                        self.function.linkage = "internal"
                else:
                    raise SemanticError(f"redefinition of function '{funcname}'")
            else:
                try:
                    self.function = ir.Function(
                        self.module,
                        function_type,
                        name=symbol_name,
                    )
                    if needs_internal_linkage:
                        self.function.linkage = "internal"
                except Exception:
                    raise SemanticError(f"failed to define function '{funcname}'")
            if definition_linkage == "external_odr":
                if needs_internal_linkage:
                    raise SemanticError("external_odr conflicts with internal function linkage")
                self.function.linkage = "weak_odr"
            from pcc.frontends.c.codegen.c_gnu_attributes import attributes_named
            if attributes_named(node.decl.attributes, "weak"):
                from pcc.backend.definition_linkage import supports_external_odr_function_definitions
                if needs_internal_linkage or definition_linkage != "external":
                    raise SemanticError(f"weak declaration of '{funcname}' must be public")
                if not supports_external_odr_function_definitions(str(self.module.triple)):
                    raise CodegenError("weak function definitions are not implemented for target "
                                       + str(self.module.triple))
                self.function.linkage = "weak"
            self._record_gnu_initializer(node.decl, self.function)
            if self._func_decl_returns_unsigned(node.decl.type):
                self._mark_unsigned_return(self.function)
            # Add stack protector attribute for security hardening
            self.function.attributes.add("sspstrong")
            # PCC_NO_BUILTIN=1 is the -fno-builtin equivalent, required when a
            # translation unit DEFINES a libc primitive: without it LLVM turns
            # the body's memset-zero back into a `bzero` call (Darwin TLI),
            # so libc's own bzero tail-branches to itself and recurses
            # forever (BUG-P1-SELF-MEM-INTRINSIC-LIBCALL-SELF-BRANCH).
            if _no_builtin_enabled():
                # clang's -fno-builtin emits the function-level string attr
                # "no-builtins"; the bare `nobuiltin` keyword is a call-site
                # attribute and does not stop InstCombine from recognizing
                # libc calls inside the body.
                self.function.attributes.add('"no-builtins"')
            # Attach DWARF debug info
            func_line = getattr(getattr(node, "coord", None), "line", 1) or 1
            self._di_create_function(self.function, funcname, ir_type, func_line)
            self.block = self.function.append_basic_block()
            self.builder = ir.IRBuilder(self.block)
            if len(self.env.maps) > 1:
                self.env.maps[1][funcname] = (ir_type, self.function)
            self.define(funcname, (ir_type, self.function))
            self._enter_volatile_function(funcname)
            self.begin_unwinding(funcname)
            for param_idx, (pname, arg_type, p) in enumerate(param_infos):
                if param_idx >= len(arg_types):
                    break
                var = self._alloca_in_entry(arg_type, pname)
                self.define(pname, (arg_type, var))
                if isinstance(p, c_ast.Decl):
                    self._record_decl_ast_type(pname, p.type)
                    if self._volatile_function and self._unaliased_type(p.type)[1]:
                        self._mark_volatile_slot(var)
                self._safe_store(self.function.args[param_idx], var)
                if isinstance(p, c_ast.Decl):
                    self._mark_declared_signedness(var, p.type)

            for _pname, _arg_type, p in param_infos:
                if isinstance(p, c_ast.Decl):
                    self._emit_vla_param_bound_side_effects(p.type)

            # Phase 2: try SSA → LLVM lowering for eligible functions.
            # Falls back to AST codegen if SSA IR is unavailable or
            # the function uses constructs not yet in the SSA subset.
            _used_ssa_lowering = False
            if self._has_ssa_function(funcname):
                import os
                # Snapshot the current block count so we can roll back any
                # orphan blocks created by _lower_ssa_function when SSA
                # lowering raises partway through.
                _ssa_prev_block_count = len(self.function.basic_blocks)
                try:
                    _used_ssa_lowering = self._lower_ssa_function(
                        funcname, ir_type,
                    )
                except Exception as _ssa_err:
                    if os.environ.get("PCC_DEBUG_SSA_LOWER_FAIL"):
                        import traceback
                        print(f"[ssa-lower] {funcname} fell back: {_ssa_err}", flush=True)
                        traceback.print_exc()
                    _used_ssa_lowering = False
                if not _used_ssa_lowering:
                    # Remove any partial blocks created while trying SSA.
                    while len(self.function.basic_blocks) > _ssa_prev_block_count:
                        self.function.basic_blocks.pop()
                    # Reset the builder to the entry block so AST codegen
                    # continues there rather than at the middle of a
                    # half-built SSA block.
                    self.builder.position_at_end(self.function.basic_blocks[_ssa_prev_block_count - 1])

            if not _used_ssa_lowering:
                self._vla_definition = node
                self._codegen_compound_items(node.body, use_new_scope=False)

            self.finish_unwinding()
            if not self.builder.block.is_terminated:
                if isinstance(ir_type, ir.VoidType):
                    self.builder.ret_void()
                else:
                    self.builder.ret(self._zero_initializer(ir_type))

            self._di_attach_function_call_locations(self.function, node)

            return None, None

    def _unnamed_aggregate(self, node, build):
        """The one type that this definition without a tag gives all its declarators (C11 6.7.2.1p8)."""
        held = self._unnamed_aggregates.get(id(node.decls))
        if held is None or held[0] is not node.decls:
            held = (node.decls, build(node))  # The list stays alive, so its id has no other owner.
            self._unnamed_aggregates[id(node.decls)] = held
        return held[1]

    def codegen_Struct(self, node):
        if isinstance(node, c_ast.VectorType):
            return self._declared_vector_type(node)
        if node.name is None and node.decls:
            return self._unnamed_aggregate(node, self._struct_type)
        return self._struct_type(node)

    def _struct_type(self, node):
        # Generate LLVM types for struct members
        # If this is a reference to a named struct without decls, look it up
        if node.name and node.decls is None:
            tag_key = self._tag_type_key(node.name)
            if tag_key in self.env:
                return self.env[tag_key][0]
            opaque = self.module.context.get_identified_type(
                self._aggregate_type_name("struct", node.name)
            )
            self.define(tag_key, (opaque, None))
            return opaque

        from pcc.frontends.c.codegen.c_gnu_attributes import attributes_named
        pack_limit = self._pack_limit(node)
        if (any(decl.bitsize is not None for decl in node.decls)
                or attributes_named(node.attributes, "packed") or attributes_named(node.attributes, "aligned")
                or pack_limit and any(self._ir_type_align(self._resolve_struct_member_ir_type(decl)) > pack_limit
                                      for decl in node.decls)
                or any(self._member_needs_explicit_layout(decl) for decl in node.decls)):
            return self._build_layout_backed_struct(node)

        member_types = []
        member_names = []
        member_decl_types = []
        for decl in node.decls:
            member_types.append(self._resolve_struct_member_ir_type(decl))
            member_names.append(decl.name)
            member_decl_types.append(decl.type)
        # Create the struct type
        struct_type = self._identified_aggregate_type("struct", node.name, member_types)
        struct_type.members = member_names
        struct_type.member_decl_types = member_decl_types
        struct_type.visible_field_paths = self._compute_visible_field_paths(
            member_names, member_types
        )

        # Register named structs for later reuse
        if node.name:
            self.define(self._tag_type_key(node.name), (struct_type, None))

        return struct_type

    def codegen_Union(self, node):
        if node.name is None and node.decls:
            return self._unnamed_aggregate(node, self._union_type)
        return self._union_type(node)

    def _union_type(self, node):
        """Model union as a struct with alignment-preserving storage."""
        if node.name and node.decls is None:
            tag_key = self._tag_type_key(node.name)
            if tag_key in self.env:
                return self.env[tag_key][0]
            opaque = self.module.context.get_identified_type(
                self._aggregate_type_name("union", node.name)
            )
            self.define(tag_key, (opaque, None))
            return opaque

        if node.decls is not None and len(node.decls) == 0:
            union_type = self._identified_aggregate_type("union", node.name, [])
            union_type.members = []
            union_type.member_types = {}
            union_type.member_decl_types = {}
            union_type.member_types_by_index = []
            union_type.member_decl_types_by_index = []
            union_type.named_member_indices = {}
            union_type.visible_field_paths = {}
            union_type.is_union = True
            union_type.bitfield_member_indices = frozenset()
            union_type.bitfield_layouts = {}
            if node.name:
                self.define(self._tag_type_key(node.name), (union_type, None))
            return union_type

        member_names = []
        bitfield_member_indices = set()
        bitfield_widths = {}
        member_types = {}
        member_decl_types = {}
        member_types_by_index = []
        member_decl_types_by_index = []
        named_member_indices = {}
        max_size = 0
        max_align = 1
        zero_width_align = 1
        from pcc.frontends.c.codegen.c_gnu_attributes import attributes_named, gnu_alignment
        pack_limit = self._pack_limit(node)  # As in _build_layout_backed_struct.
        limited_align = 1
        union_packed = bool(attributes_named(getattr(node, "attributes", ()), "packed"))
        exact_bitfields = union_packed or bool(pack_limit)
        for field_index, decl in enumerate(node.decls):
            if decl.bitsize is not None:
                bitfield_member_indices.add(field_index)
                bitfield_widths[field_index] = self._eval_const_numeric(decl.bitsize)
            if isinstance(decl.type, c_ast.ArrayDecl):
                ir_t = self._build_array_ir_type(decl.type)
            else:
                ir_t = self._resolve_ast_type(decl.type)
            member_names.append(decl.name)
            member_types_by_index.append(ir_t)
            member_decl_types_by_index.append(decl.type)
            if decl.name is not None:
                member_types[decl.name] = ir_t
                member_decl_types[decl.name] = decl.type
                named_member_indices[decl.name] = field_index
            sz = self._ir_type_size(ir_t)
            al = self._ir_type_align(ir_t)
            if decl.bitsize is not None and decl.name is None:
                # Its bytes count, but its type only where the ABI says so.
                bit_width = self._eval_const_numeric(decl.bitsize)
                sz = (bit_width + 7) // 8
                if not self._unnamed_bitfield_aligns_record():
                    al = 1
                elif bit_width == 0:
                    zero_width_align = max(zero_width_align, al)
            if decl.bitsize is not None and exact_bitfields:
                # Without the padding of its type's alignment only its own bytes count.
                sz = (bitfield_widths[field_index] + 7) // 8
            requested = self._declared_alignment(decl)
            if requested is not None:
                if decl.bitsize is not None and getattr(decl, "align", ()):
                    raise SemanticError("an alignment specifier cannot apply to a bit-field")
                if getattr(decl, "align", ()) and requested < al:
                    raise SemanticError(f"alignment {requested} of member '{decl.name}' is less strict "
                                        f"than its type's {al}")
                # GNU aligned never decreases a member's alignment.
                al = max(al, requested)
            if pack_limit and not (decl.bitsize is not None and bitfield_widths[field_index] == 0):
                al = min(al, pack_limit)
                limited_align = max(limited_align, al if decl.bitsize is not None else 1)
            if sz > max_size:
                max_size = sz
            if al > max_align:
                max_align = al

        if union_packed:
            requests = [self._declared_alignment(decl) or 1 for decl in node.decls]
            max_align = max([zero_width_align, limited_align] + [
                min(requested, pack_limit or requested) for requested in requests])
        record_alignment = gnu_alignment(getattr(node, "attributes", ()), self._eval_const_numeric)
        if record_alignment is not None:
            max_align = max(max_align, record_alignment)
        transparent = bool(attributes_named(getattr(node, "attributes", ()), "transparent_union"))
        # Use a struct {align_type, [padding x i8]} to preserve alignment
        # Pick an alignment element: i64 for 8, i32 for 4, i16 for 2, i8 for 1
        align_map = {8: int64_t, 4: int32_t, 2: int16_t, 1: int8_t}
        align_type = align_map.get(max_align, int64_t)
        align_size = min(max_align, 8)
        if max_align > 8:
            # Body bytes equal the rounded C size so array strides agree.
            max_size = self._align_up(max_size, max_align)
        pad_size = max_size - align_size
        triple = str(self.module.triple)
        floating_body = floating_union_body(
            [member for member, decl in zip(member_types_by_index, node.decls)
             if decl.bitsize is None or decl.name is not None],
            self._align_up(max_size, max_align), max_align, "x86_64" in triple and "windows" not in triple)
        if floating_body is not None:
            union_body = floating_body
        elif pad_size > 0:
            union_body = [align_type, ir.ArrayType(int8_t, pad_size)]
        else:
            union_body = [align_type]
        union_type = self._identified_aggregate_type("union", node.name, union_body)
        union_type.members = member_names
        union_type.member_types = member_types
        union_type.member_decl_types = member_decl_types
        union_type.member_types_by_index = member_types_by_index
        union_type.member_decl_types_by_index = member_decl_types_by_index
        union_type.named_member_indices = named_member_indices
        union_type.visible_field_paths = self._compute_visible_field_paths(
            member_names, member_types_by_index
        )
        union_type.is_union = True
        union_type.bitfield_member_indices = frozenset(bitfield_member_indices)
        union_type.bitfield_layouts = {
            index: StructFieldLayout(
                name=node.decls[index].name, byte_offset=0, semantic_ir_type=member_types_by_index[index],
                decl_type=node.decls[index].type, is_bitfield=True, bit_width=width,
                storage_ir_type=self._bitfield_storage_ir_type(node.decls[index]),
                storage_align=1 if union_packed else 0,
                is_unsigned=self._is_unsigned_scalar_decl_type(node.decls[index].type))
            for index, width in bitfield_widths.items()}
        if exact_bitfields:
            for index, width in bitfield_widths.items():
                if width:
                    union_type.bitfield_layouts[index] = self._packed_bitfield_layout(node.decls[index], 0)
        if max_align > 8 or union_packed or pack_limit:
            # The IR body cannot carry this alignment; record the C layout.
            union_type.custom_align = max_align
            union_type.custom_size = self._align_up(max_size, max_align)
        if transparent:
            self._mark_transparent_union(union_type)

        if node.name:
            self.define(self._tag_type_key(node.name), (union_type, None))

        return union_type

    def _finalize_aggregate_field_access(
        self, node, typed_field_addr, semantic_field_type, decl_type=None, address_only=False
    ):
        if address_only:
            self._tag_address_from_decl_type(typed_field_addr, decl_type)
            self._set_expr_ir_type(node, semantic_field_type)
            return typed_field_addr, typed_field_addr
        if isinstance(semantic_field_type, ir.ArrayType):
            elem_ptr = self.builder.gep(
                typed_field_addr,
                [ir.Constant(int64_t, 0), ir.Constant(int64_t, 0)],
                name="arraydecay",
            )
            if decl_type is not None:
                self._tag_value_from_decl_type(elem_ptr, decl_type)
            self._set_expr_ir_type(node, semantic_field_type)
            return elem_ptr, typed_field_addr

        field_value = self._safe_load(typed_field_addr)
        if decl_type is not None:
            self._tag_value_from_decl_type(field_value, decl_type)
        self._set_expr_ir_type(node, semantic_field_type)
        return field_value, typed_field_addr

    def _codegen_bitfield_access(self, node, aggregate_addr, layout, address_only):
        if address_only:
            raise CodegenError("cannot take the address of a bit-field")
        ref = BitFieldRef.for_layout(self._byte_offset_ptr(
            aggregate_addr, layout.storage_byte_offset, ir.PointerType(layout.storage_ir_type), name="bitfieldptr",
        ), layout)
        value = self._load_bitfield(ref)
        self._set_expr_ir_type(node, value.type)
        return value, ref

    def _codegen_aggregate_path_access(
        self, node, aggregate_addr, aggregate_type, field_path, address_only=False
    ):
        field_index = field_path[0]
        is_last = len(field_path) == 1

        if getattr(aggregate_type, "has_custom_layout", False):
            layout = self._aggregate_layout_by_index(aggregate_type, field_index)
            if layout is None:
                raise RuntimeError(
                    f"Field '{node.field.name}' not found in struct"
                )

            if layout.is_bitfield:
                if not is_last:
                    raise RuntimeError(
                        f"Field '{node.field.name}' not found in struct"
                    )
                return self._codegen_bitfield_access(node, aggregate_addr, layout, address_only)

            typed_field_addr = self._byte_offset_ptr(
                aggregate_addr,
                layout.byte_offset,
                ir.PointerType(layout.semantic_ir_type),
                name="fieldptr",
            )
            if is_last:
                return self._finalize_aggregate_field_access(
                    node,
                    typed_field_addr,
                    layout.semantic_ir_type,
                    layout.decl_type,
                    address_only=address_only,
                )
            if not self._is_aggregate_ir_type(layout.semantic_ir_type):
                raise RuntimeError(f"Field '{node.field.name}' not found in struct")
            return self._codegen_aggregate_path_access(
                node,
                typed_field_addr,
                layout.semantic_ir_type,
                field_path[1:],
                address_only=address_only,
            )

        if getattr(aggregate_type, "is_union", False):
            if field_index in aggregate_type.bitfield_layouts:
                return self._codegen_bitfield_access(
                    node, aggregate_addr, aggregate_type.bitfield_layouts[field_index], address_only)
            member_ir_type = self._aggregate_member_ir_type(aggregate_type, field_index)
            decl_type = self._aggregate_member_decl_type(aggregate_type, field_index)
            semantic_field_type = self._refine_member_ir_type(
                aggregate_type, field_index, member_ir_type
            )
            typed_field_addr = self.builder.bitcast(
                aggregate_addr,
                ir.PointerType(semantic_field_type),
            )
            if is_last:
                return self._finalize_aggregate_field_access(
                    node,
                    typed_field_addr,
                    semantic_field_type,
                    decl_type,
                    address_only=address_only,
                )
            if not self._is_aggregate_ir_type(semantic_field_type):
                raise RuntimeError(f"Field '{node.field.name}' not found in struct")
            return self._codegen_aggregate_path_access(
                node,
                typed_field_addr,
                semantic_field_type,
                field_path[1:],
                address_only=address_only,
            )

        if not hasattr(aggregate_type, "members"):
            raise SemanticError(
                f"field '{node.field.name}' accessed on incomplete struct"
            )

        if field_index >= len(aggregate_type.elements):
            raise RuntimeError(f"Field '{node.field.name}' not found in struct")

        field_addr = self.builder.gep(
            aggregate_addr,
            [ir.Constant(int64_t, 0), ir.Constant(ir.IntType(32), field_index)],
            inbounds=True,
        )

        field_type = self._aggregate_member_ir_type(aggregate_type, field_index)
        decl_type = self._aggregate_member_decl_type(aggregate_type, field_index)
        semantic_field_type = self._refine_member_ir_type(
            aggregate_type, field_index, field_type
        )

        typed_field_addr = field_addr
        target_ptr_type = ir.PointerType(semantic_field_type)
        field_pointee = getattr(field_addr.type, "pointee", None)
        target_pointee = getattr(target_ptr_type, "pointee", None)
        if field_pointee != target_pointee:
            try:
                typed_field_addr = self.builder.bitcast(
                    field_addr, target_ptr_type
                )
            except Exception:
                typed_field_addr = field_addr

        if is_last:
            return self._finalize_aggregate_field_access(
                node,
                typed_field_addr,
                semantic_field_type,
                decl_type,
                address_only=address_only,
            )
        if not self._is_aggregate_ir_type(semantic_field_type):
            raise RuntimeError(f"Field '{node.field.name}' not found in struct")
        return self._codegen_aggregate_path_access(
            node,
            typed_field_addr,
            semantic_field_type,
            field_path[1:],
            address_only=address_only,
        )

    def _codegen_aggregate_field_access(
        self, node, aggregate_addr, aggregate_type, field_name, address_only=False
    ):
        direct_field_index = self._aggregate_direct_member_index(
            aggregate_type, field_name
        )
        if direct_field_index is not None:
            return self._codegen_direct_aggregate_field_access(
                node,
                aggregate_addr,
                aggregate_type,
                direct_field_index,
                address_only=address_only,
            )

        field_path = self._aggregate_field_path(aggregate_type, field_name)
        if field_path is None:
            if not hasattr(aggregate_type, "members") and not getattr(
                aggregate_type, "is_union", False
            ):
                raise SemanticError(
                    f"field '{field_name}' accessed on incomplete struct"
                )
            raise RuntimeError(f"Field '{field_name}' not found in struct")
        return self._codegen_aggregate_path_access(
            node,
            aggregate_addr,
            aggregate_type,
            field_path,
            address_only=address_only,
        )

    def _codegen_direct_aggregate_field_access(
        self, node, aggregate_addr, aggregate_type, field_index, address_only=False
    ):
        if getattr(aggregate_type, "has_custom_layout", False):
            layout = self._aggregate_layout_by_index(aggregate_type, field_index)
            if layout is None:
                raise RuntimeError(f"Field '{node.field.name}' not found in struct")

            if layout.is_bitfield:
                return self._codegen_bitfield_access(node, aggregate_addr, layout, address_only)

            typed_field_addr = self._byte_offset_ptr(
                aggregate_addr,
                layout.byte_offset,
                ir.PointerType(layout.semantic_ir_type),
                name="fieldptr",
            )
            return self._finalize_aggregate_field_access(
                node,
                typed_field_addr,
                layout.semantic_ir_type,
                layout.decl_type,
                address_only=address_only,
            )

        if getattr(aggregate_type, "is_union", False):
            if field_index in aggregate_type.bitfield_layouts:
                return self._codegen_bitfield_access(
                    node, aggregate_addr, aggregate_type.bitfield_layouts[field_index], address_only)
            member_ir_type = self._aggregate_member_ir_type(aggregate_type, field_index)
            decl_type = self._aggregate_member_decl_type(aggregate_type, field_index)
            semantic_field_type = self._refine_member_ir_type(
                aggregate_type, field_index, member_ir_type
            )
            typed_field_addr = self.builder.bitcast(
                aggregate_addr,
                ir.PointerType(semantic_field_type),
            )
            return self._finalize_aggregate_field_access(
                node,
                typed_field_addr,
                semantic_field_type,
                decl_type,
                address_only=address_only,
            )

        if not hasattr(aggregate_type, "members"):
            raise SemanticError(
                f"field '{node.field.name}' accessed on incomplete struct"
            )

        if field_index >= len(aggregate_type.elements):
            raise RuntimeError(f"Field '{node.field.name}' not found in struct")

        field_addr = self.builder.gep(
            aggregate_addr,
            [ir.Constant(int64_t, 0), ir.Constant(ir.IntType(32), field_index)],
            inbounds=True,
        )
        field_type = self._aggregate_member_ir_type(aggregate_type, field_index)
        decl_type = self._aggregate_member_decl_type(aggregate_type, field_index)
        semantic_field_type = self._refine_member_ir_type(
            aggregate_type, field_index, field_type
        )

        typed_field_addr = field_addr
        target_ptr_type = ir.PointerType(semantic_field_type)
        field_pointee = getattr(field_addr.type, "pointee", None)
        target_pointee = getattr(target_ptr_type, "pointee", None)
        if field_pointee != target_pointee:
            try:
                typed_field_addr = self.builder.bitcast(field_addr, target_ptr_type)
            except Exception:
                typed_field_addr = field_addr

        return self._finalize_aggregate_field_access(
            node,
            typed_field_addr,
            semantic_field_type,
            decl_type,
            address_only=address_only,
        )

    def codegen_StructRef(self, node):

        if node.type == '.' and self._is_stored_lvalue_shape(node.name):
            struct_addr = self._codegen_lvalue_address(node.name)
            struct_type = self._get_expr_ir_type(node.name) or struct_addr.type.pointee
            target = ir.PointerType(struct_type)
            if struct_addr.type != target:
                struct_addr = self.builder.bitcast(struct_addr, target)
            return self._codegen_aggregate_field_access(
                node, struct_addr, struct_type, node.field.name)

        if isinstance(node.name, c_ast.StructRef):
            inner_val, inner_addr = self.codegen(node.name)
            if node.type == "->":
                # Chain: (a->b)->c — need to use the VALUE of a->b as pointer base
                # inner_val is the loaded field value (a pointer to next struct)
                base = inner_val
                semantic_base_type = self._get_expr_ir_type(node.name)
                if (
                    isinstance(semantic_base_type, ir.PointerType)
                    and base.type != semantic_base_type
                ):
                    try:
                        base = self.builder.bitcast(base, semantic_base_type)
                    except Exception:
                        pass
                struct_type = (
                    base.type.pointee if hasattr(base.type, "pointee") else int8_t
                )
                struct_addr = base
            else:
                # Chain: (a->b).c — use the ADDRESS of a->b as struct base
                semantic_base_type = self._get_expr_ir_type(node.name)
                if semantic_base_type is not None:
                    expected_addr_type = ir.PointerType(semantic_base_type)
                    if inner_addr.type != expected_addr_type:
                        try:
                            inner_addr = self.builder.bitcast(
                                inner_addr, expected_addr_type
                            )
                        except Exception:
                            pass
                struct_type = (
                    inner_addr.type.pointee
                    if hasattr(inner_addr.type, "pointee")
                    else int8_t
                )
                struct_addr = inner_addr
        elif isinstance(node.name, c_ast.ID):
            _, struct_instance_addr = self.lookup(node.name.name)
            if not isinstance(struct_instance_addr.type, ir.PointerType):
                raise Exception("Invalid struct reference")

            if node.type == "->":
                if isinstance(struct_instance_addr.type.pointee, ir.ArrayType):
                    ptr_val = self.builder.gep(
                        struct_instance_addr,
                        [ir.Constant(int64_t, 0), ir.Constant(int64_t, 0)],
                        name="structrefarraydecay",
                    )
                else:
                    ptr_val = self._load_operand(node.name, struct_instance_addr)
                struct_type = (
                    ptr_val.type.pointee if hasattr(ptr_val.type, "pointee") else int8_t
                )
                struct_addr = ptr_val
            else:
                struct_type = (
                    struct_instance_addr.type.pointee
                    if hasattr(struct_instance_addr.type, "pointee")
                    else int8_t
                )
                struct_addr = struct_instance_addr
        else:
            # Cast/UnaryOp/other expression as struct base: ((Type*)ptr)->field
            if node.type == '.' and isinstance(node.name, c_ast.StmtExpr):
                val, addr = self.codegen_StmtExpr(node.name, preserve_final_lvalue=True)
            else:
                val, addr = self.codegen(node.name)
            semantic_base_type = self._get_expr_ir_type(node.name)
            if node.type == "->":
                struct_addr = val
                if (
                    isinstance(semantic_base_type, ir.PointerType)
                    and struct_addr.type != semantic_base_type
                ):
                    try:
                        struct_addr = self.builder.bitcast(
                            struct_addr, semantic_base_type
                        )
                    except Exception:
                        pass
                struct_type = (
                    struct_addr.type.pointee
                    if hasattr(struct_addr.type, "pointee")
                    else int8_t
                )
            else:
                struct_addr = addr if addr else val
                if addr is not None and semantic_base_type is not None:
                    expected_addr_type = ir.PointerType(semantic_base_type)
                    if struct_addr.type != expected_addr_type:
                        try:
                            struct_addr = self.builder.bitcast(
                                struct_addr, expected_addr_type
                            )
                        except Exception:
                            pass
                    struct_type = (
                        struct_addr.type.pointee
                        if hasattr(struct_addr.type, "pointee")
                        else int8_t
                    )
                else:
                    struct_type = (
                        semantic_base_type
                        if semantic_base_type is not None
                        else (val.type if hasattr(val.type, "members") else int8_t)
                    )
                if (
                    addr is None
                    and not isinstance(getattr(struct_addr, "type", None), ir.PointerType)
                    and (
                        getattr(struct_type, "has_custom_layout", False)
                        or _is_struct_ir_type(struct_type)
                    )
                ):
                    materialized = self._alloca_in_entry(val.type, "structrval")
                    self._safe_store(val, materialized)
                    struct_addr = materialized

        return self._codegen_aggregate_field_access(
            node,
            struct_addr,
            struct_type,
            node.field.name,
        )

    def codegen_EmptyStatement(self, node):
        return None, None

    def codegen_ExprList(self, node):
        # Comma operator: evaluate all, return last
        result = None
        result_ptr = None
        last_expr = None
        for expr in node.exprs:
            last_expr = expr
            result, result_ptr = self._codegen_value_context_operand(expr)
        if last_expr is not None:
            semantic_result_type = self._get_expr_ir_type(
                last_expr, getattr(result, "type", None)
            )
            if semantic_result_type is not None:
                self._set_expr_ir_type(node, self._decay_ir_type(semantic_result_type))
        return result, result_ptr

    def codegen_GenericSelection(self, node):
        selected = self._select_generic_association(node)
        if selected is None:
            raise SemanticError("no matching association in _Generic selection")
        result = self.codegen(selected)
        result_val, _ = result
        if result_val is not None:
            semantic_type = self._get_expr_ir_type(
                selected, getattr(result_val, "type", None)
            )
            if semantic_type is not None:
                self._set_expr_ir_type(node, semantic_type)
        return result

    def codegen_Label(self, node):
        label_bb = self._ensure_label_block(node.name)
        if not self.builder.block.is_terminated:
            self.builder.branch(label_bb)
        self.builder.position_at_end(label_bb)
        if node.stmt:
            self.codegen(node.stmt)
        return None, None


    def codegen_Goto(self, node):
        target_bb = self._ensure_label_block(node.name)
        self.builder.branch(target_bb)
        return None, None

    def codegen_ComputedGoto(self, node):
        target_val, _ = self.codegen(node.expr)
        if target_val is None:
            raise SemanticError("computed goto requires a target expression")

        if isinstance(target_val.type, ir.PointerType):
            target_tag = self.builder.ptrtoint(target_val, int64_t)
        elif isinstance(target_val.type, ir.IntType):
            target_tag = self._implicit_convert(target_val, int64_t)
        else:
            raise SemanticError("computed goto target must be an integer or pointer")

        current_bb = self.builder.block
        default_bb = self.builder.function.append_basic_block("computed_goto_default")
        switch_inst = self.builder.switch(target_tag, default_bb)
        for label_name, tag in self._label_value_tags.items():
            switch_inst.add_case(
                ir.Constant(int64_t, tag),
                self._ensure_label_block(label_name),
            )

        default_builder = ir.IRBuilder(default_bb)
        default_builder.unreachable()
        self.builder.position_at_end(current_bb)
        return None, None

    def codegen_Enum(self, node):
        self._enum_integer_names(node)
        return None, None

    def _enum_integer_names(self, node):
        """Define the enumerators that an enum specifier lists, and return the integer type it is compatible with.

        GCC and Clang take the first of these that holds every value: unsigned
        int and unsigned long without negative values, int and long with them.
        The enumerators are of type int if int holds them all, and of the type
        of the enumeration if not (C23 6.7.3.3p12).
        """
        key = self._enum_tag_key(node.name) if node.name else None
        if node.values is None:
            return self.env.get(key, ["int"])
        values = {}
        following = self._eval_const_numeric(c_ast.Constant("int", "0"))
        for enumerator in node.values.enumerators:
            value = self._eval_const_numeric(enumerator.value) if enumerator.value else following
            values[enumerator.name] = value
            # A later value of the list may read this one.
            self._define_enumerator(enumerator.name, value, ["int"] if self._fits_int(value, value) else ["long", "long"])
            following = self._following_value(value)
        low, high = min(values.values()), max(values.values())
        names = self._integer_names_for(low, high)
        if not self._fits_int(low, high):
            for name, value in values.items():
                self._define_enumerator(name, value, names)
        if key:
            self.env[key] = names
        return names

    # The signatures say int for pcc1: an enumerator may need all 64 bits of an unsigned long.
    @staticmethod
    def _following_value(value: int) -> int:
        return value + 1

    @staticmethod
    def _fits_int(low: int, high: int) -> bool:
        return -(1 << 31) <= low and high < 1 << 31

    def _integer_names_for(self, low: int, high: int) -> list:
        triple = str(self.module.triple)
        if "msvc" in triple or low < 0 and self._fits_int(low, high):
            return ["int"]
        if 0 <= low and high < 1 << 32:
            return ["unsigned", "int"]
        names = ["long"] if low < 0 else ["unsigned", "long"]
        if builtin_scalar_layout(names, triple).size == 4:
            names.append("long")
        return names

    def _define_enumerator(self, name, value, type_names):
        ir_type = self._get_ir_type(type_names)
        constant = ir.Constant(ir_type, value)
        if self._is_unsigned_type_names(type_names):
            self._tag_unsigned(constant)
        self.define(name, (ir_type, constant))
        # Declaration identity is separate from an unrelated outer
        # object of the same name or an SSA-bound const object.
        self.env["__pcc_enum_constant_" + name] = constant
        self._record_decl_ast_type(name, self._make_identifier_type(type_names))

    def _validate_integer_constant_operands(self, node, *, evaluated=True):
        """Check ICE operands even where short circuiting suppresses evaluation.

        Nonconstant identifiers/calls do not become integer constant operands
        merely by being unselected. Undefined arithmetic in an unselected arm
        is different: its integer operands are valid and need not be evaluated.
        """
        if isinstance(node, c_ast.Constant):
            if node.type in ("string", "wstring", "float", "double"):
                raise CodegenError("non-integer operand in integer constant expression")
            self._eval_const_expr(node, integer_constant=True)
            return
        if isinstance(node, c_ast.ID):
            self._eval_const_expr(node, integer_constant=True)
            return
        if isinstance(node, c_ast.Cast):
            target = self._resolve_ast_type(node.to_type.type)
            if not isinstance(target, ir.IntType):
                raise CodegenError("non-integer cast in integer constant expression")
            if isinstance(node.expr, c_ast.Constant) and node.expr.type in ("float", "double"):
                return
            self._validate_integer_constant_operands(node.expr, evaluated=evaluated)
            return
        if isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            if selected is None:
                raise SemanticError("no matching association in _Generic selection")
            self._validate_integer_constant_operands(selected, evaluated=evaluated)
            return
        if isinstance(node, c_ast.UnaryOp):
            if node.op in ("sizeof", "_Alignof", "__alignof", "__alignof__"):
                return
            if node.op == "&" and isinstance(node.expr, c_ast.StructRef) and self._is_offsetof_like_structref(node.expr):
                return
            if node.op in ("+", "-", "~", "!"):
                self._validate_integer_constant_operands(node.expr, evaluated=evaluated)
                return
        if isinstance(node, c_ast.BinaryOp):
            self._validate_integer_constant_operands(node.left, evaluated=evaluated)
            rhs_evaluated = evaluated
            if evaluated and node.op in ("&&", "||"):
                lhs = self._eval_const_numeric(node.left, integer_constant=True)
                rhs_evaluated = bool(lhs) if node.op == "&&" else not bool(lhs)
            self._validate_integer_constant_operands(node.right, evaluated=rhs_evaluated)
            return
        if isinstance(node, c_ast.TernaryOp):
            self._validate_integer_constant_operands(node.cond, evaluated=evaluated)
            selected_true = bool(self._eval_const_numeric(node.cond, integer_constant=True)) if evaluated else False
            self._validate_integer_constant_operands(node.iftrue, evaluated=evaluated and selected_true)
            self._validate_integer_constant_operands(node.iffalse, evaluated=evaluated and not selected_true)
            return
        if isinstance(node, c_ast.ExprList) and not evaluated:
            for expr in node.exprs:
                self._validate_integer_constant_operands(expr, evaluated=False)
            return
        if isinstance(node, c_ast.FuncCall) and isinstance(node.name, c_ast.ID):
            if node.name.name == "__builtin_types_compatible_p":
                self._builtin_types_compatible_value(node)
                return
            if self._is_offsetof_callee(node.name.name):
                self._offsetof_keyword_value(node)
                return
        raise CodegenError("invalid operand in integer constant expression: " + type(node).__name__)

    def _record_constant_object(self, node, storage):
        """Remember the value of a const arithmetic object with static storage.

        C17 6.6p10 lets an implementation accept other forms of constant
        expressions. GCC and Clang accept the name of such an object in the
        initializer of an object with static storage, and only there.
        """
        from pcc.frontends.c.codegen.c_gnu_attributes import attributes_named
        declared = node.type
        if (not isinstance(declared, c_ast.TypeDecl) or "const" not in (declared.quals or ())
                or self._unaliased_type(declared)[1] or attributes_named(node.attributes, "weak")
                or is_thread_local_storage(node.storage)):
            return
        initializer, value_type = storage.initializer, storage.value_type
        if not isinstance(initializer, ir.Constant) or _is_complex_ir_type(value_type):
            return
        if isinstance(value_type, ir.IntType):
            width, unsigned = value_type.width, self._is_unsigned_scalar_decl_type(declared)
            value = int(self._constant_raw_value(initializer) or 0) & (1 << width) - 1  # As the object stores it.
            if not unsigned and width > 1 and value >> width - 1:
                value -= 1 << width
            self._constant_objects[id(storage)] = ConstIntValue(value, width, unsigned)
        elif isinstance(value_type, (ir.FloatType, ir.DoubleType)):
            self._constant_objects[id(storage)] = self._round_complex_part(
                float(self._constant_raw_value(initializer) or 0.0), value_type)

    def _eval_const_numeric(self, node, *, integer_constant=False):
        """Strip C integer metadata only at a consumer's numeric boundary."""
        value = self._eval_const_expr(node, integer_constant=integer_constant)
        if isinstance(value, ConstIntValue):
            return value.value
        return value

    def _eval_const_expr(self, node, *, integer_constant=False):
        """Evaluate without runtime IR, preserving C integer widths/signs.

        Integer constant expressions additionally restrict floating operands
        and casts; ordinary arithmetic initializers may contain floating values.
        """
        def evaluate(expr):
            return self._eval_const_expr(expr, integer_constant=integer_constant)

        def is_float_value(value):
            return isinstance(value, float)

        def is_int_value(value):
            return isinstance(value, ConstIntValue)

        def cast_int_value(value, width, is_unsigned):
            mask = (1 << width) - 1
            value = int(value) & mask
            if is_unsigned:
                return value
            sign_bit = 1 << (width - 1)
            if value & sign_bit:
                value -= 1 << width
            return value

        def make_int(value, width=32, is_unsigned=False):
            return ConstIntValue(
                cast_int_value(numeric_value(value), width, is_unsigned),
                width,
                is_unsigned,
            )

        def coerce_int_value(value):
            if is_int_value(value):
                return value
            return make_int(value)

        def numeric_value(value):
            if is_int_value(value):
                return value.value
            return value

        def integer_promotion(value):
            value = coerce_int_value(value)
            if value.width == 1 or value.width < 32:
                return make_int(value.value, 32, False)
            return value

        def convert_int_value(value, width, is_unsigned):
            return make_int(numeric_value(value), width, is_unsigned)

        def usual_arithmetic_conversion(lhs, rhs):
            lhs = integer_promotion(lhs)
            rhs = integer_promotion(rhs)

            lhs_unsigned = lhs.is_unsigned
            rhs_unsigned = rhs.is_unsigned
            lhs_width = lhs.width
            rhs_width = rhs.width

            decision = _decide_usual_integer_conversion(
                lhs_width,
                lhs_unsigned,
                rhs_width,
                rhs_unsigned,
            )
            target_width = decision.target_order
            result_unsigned = decision.is_unsigned

            lhs = convert_int_value(lhs, target_width, result_unsigned)
            rhs = convert_int_value(rhs, target_width, result_unsigned)
            return lhs, rhs, result_unsigned

        def parse_int_constant(raw):
            type_name = integer_literal_type_name(raw, str(self.module.triple))
            return make_int(integer_literal_value(raw), builtin_scalar_layout(type_name.split(), str(self.module.triple)).size * 8, type_name.startswith("unsigned"))

        def cast_const_value(value, target_decl_type):
            target_ir_type = self._resolve_ast_type(target_decl_type)
            if isinstance(target_ir_type, ir.IntType):
                if target_ir_type.width == 1:
                    return make_int(int(numeric_value(value) != 0), 1, True)
                is_unsigned = self._is_unsigned_scalar_decl_type(target_decl_type)
                if is_float_value(value):
                    width = target_ir_type.width
                    lower = 0 if is_unsigned else -(1 << (width - 1))
                    upper = (1 << (width if is_unsigned else width - 1)) - 1
                    if not math.isfinite(value) or not lower <= int(value) <= upper:
                        raise CodegenError("floating constant is outside integer cast range")
                return make_int(numeric_value(value), target_ir_type.width, is_unsigned)
            if self._is_floating_ir_type(target_ir_type):
                return float(numeric_value(value))
            raise CodegenError("Not a constant expression: non-arithmetic cast")

        def arithmetic_type_value(expr):
            # A conditional expression converts its selected value to the
            # common type of BOTH arms, without evaluating the unselected arm.
            if isinstance(expr, c_ast.GenericSelection):
                selected = self._select_generic_association(expr)
                if selected is None:
                    raise SemanticError("no matching association in _Generic selection")
                return arithmetic_type_value(selected)
            if isinstance(expr, c_ast.BinaryOp):
                if expr.op in ("&&", "||", "==", "!=", "<", "<=", ">", ">="):
                    return make_int(0)
                lhs = arithmetic_type_value(expr.left)
                if expr.op in ("<<", ">>"):
                    return integer_promotion(lhs)
                rhs = arithmetic_type_value(expr.right)
                if is_float_value(lhs) or is_float_value(rhs):
                    return 0.0
                return usual_arithmetic_conversion(lhs, rhs)[0]
            if isinstance(expr, c_ast.TernaryOp):
                lhs = arithmetic_type_value(expr.iftrue)
                rhs = arithmetic_type_value(expr.iffalse)
                if is_float_value(lhs) or is_float_value(rhs):
                    return 0.0
                return usual_arithmetic_conversion(lhs, rhs)[0]
            if isinstance(expr, c_ast.UnaryOp):
                if expr.op == "!":
                    return make_int(0)
                if expr.op in ("sizeof", "_Alignof", "__alignof", "__alignof__"):
                    return make_int(0, 64, True)
                if expr.op in ("+", "-", "~"):
                    value = arithmetic_type_value(expr.expr)
                    return value if is_float_value(value) else integer_promotion(value)
            if isinstance(expr, c_ast.Constant):
                value = self._eval_const_expr(expr)
                return 0.0 if is_float_value(value) else make_int(0, value.width, value.is_unsigned)
            if isinstance(expr, c_ast.ID) and expr.name in self.env:
                _, binding = self.env[expr.name]
                if isinstance(binding, ir.Constant) and isinstance(binding.type, ir.IntType):
                    return make_int(0, binding.type.width, self._is_unsigned_val(binding))
                if self._initializer_depth and id(binding) in self._constant_objects:
                    return self._constant_objects[id(binding)]
            if isinstance(expr, c_ast.FuncCall) and isinstance(expr.name, c_ast.ID):
                if self._is_offsetof_callee(expr.name.name):
                    return make_int(0, 64, True)
            ir_type = self._infer_sizeof_operand_ir_type(expr)
            if self._is_floating_ir_type(ir_type):
                return 0.0
            if isinstance(ir_type, ir.IntType):
                key = self._generic_expr_type_key(expr)
                if not self._generic_is_base_key(key):
                    raise CodegenError("cannot determine constant-expression integer signedness")
                return make_int(0, ir_type.width, "unsigned" in key[2])
            raise CodegenError("non-arithmetic conditional constant expression")

        def c_float_div(lhs, rhs):
            if rhs == 0.0:
                if lhs == 0.0:
                    return float("nan")
                sign = math.copysign(1.0, lhs) * math.copysign(1.0, rhs)
                return math.copysign(float("inf"), sign)
            return lhs / rhs

        if isinstance(node, c_ast.Constant):
            if node.type in ("string", "wstring"):
                raise CodegenError("Not a constant expression: string operand")
            if node.type in ("float", "double"):
                if integer_constant:
                    raise CodegenError("floating operand in integer constant expression")
                return self._parse_float_constant(node.value)
            if node.type == "char":
                value, type_name = decode_c_character_constant(node.value, str(self.module.triple))
                width = builtin_scalar_layout(type_name.split(), str(self.module.triple)).size * 8
                return make_int(value, width, type_name.startswith("unsigned"))
            try:
                return parse_int_constant(node.value)
            except ValueError as exc:
                raise CodegenError("invalid integer constant: " + node.value) from exc
        elif isinstance(node, c_ast.UnaryOp):
            if node.op == "sizeof":
                value = self._codegen_sizeof(node.expr)
                return make_int(self._constant_raw_value(value), value.type.width, True)
            if node.op in ("_Alignof", "__alignof", "__alignof__"):
                value = self._codegen_alignof(node.expr)
                return make_int(self._constant_raw_value(value), value.type.width, True)
            if (
                node.op == "&"
                and isinstance(node.expr, c_ast.StructRef)
                and self._is_offsetof_like_structref(node.expr)
            ):
                offset, _ = self._eval_offsetof_structref(node.expr)
                return make_int(offset, 64, True)
            val = evaluate(node.expr)
            if node.op in ("-", "+", "~", "!") and is_int_value(val):
                promoted = integer_promotion(val)
                status, folded = _fold_c_integer_unary(
                    node.op,
                    promoted.width,
                    promoted.is_unsigned,
                    numeric_value(promoted),
                )
                if status == _C_FOLD_POISON:
                    raise CodegenError(
                        f"undefined integer constant expression: {node.op}"
                    )
                if status == _C_FOLD_CONSTANT:
                    if node.op == "!":
                        return make_int(folded)
                    return make_int(
                        folded,
                        promoted.width,
                        promoted.is_unsigned,
                    )
            if node.op == "-":
                return -numeric_value(val)
            if node.op == "+":
                return val
            if node.op == "!":
                return make_int(0 if numeric_value(val) else 1)
            if node.op == "~":
                raise CodegenError("bitwise complement requires an integer operand")
        elif isinstance(node, c_ast.BinaryOp):
            l = evaluate(node.left)
            if node.op == "&&" and not numeric_value(l):
                return make_int(0)
            if node.op == "||" and numeric_value(l):
                return make_int(1)
            r = evaluate(node.right)
            if node.op == "&&":
                return make_int(1 if numeric_value(r) else 0)
            if node.op == "||":
                return make_int(1 if numeric_value(r) else 0)
            use_float = is_float_value(l) or is_float_value(r)

            if use_float:
                lhs = float(numeric_value(l))
                rhs = float(numeric_value(r))
                if node.op == "+":
                    return lhs + rhs
                if node.op == "-":
                    return lhs - rhs
                if node.op == "*":
                    return lhs * rhs
                if node.op == "/":
                    return c_float_div(lhs, rhs)
                if node.op in ("==", "!=", "<", "<=", ">", ">="):
                    if node.op == "==":
                        result = lhs == rhs
                    elif node.op == "!=":
                        result = lhs != rhs
                    elif node.op == "<":
                        result = lhs < rhs
                    elif node.op == "<=":
                        result = lhs <= rhs
                    elif node.op == ">":
                        result = lhs > rhs
                    else:
                        result = lhs >= rhs
                    return make_int(1 if result else 0)
                raise CodegenError(
                    f"invalid floating constant-expression operator: {node.op}"
                )

            if node.op in ("<<", ">>"):
                lhs = integer_promotion(coerce_int_value(l))
                rhs = integer_promotion(coerce_int_value(r))
                result_width = lhs.width
                result_unsigned = lhs.is_unsigned
            else:
                lhs, rhs, result_unsigned = usual_arithmetic_conversion(l, r)
                result_width = lhs.width
            status, folded = _fold_c_integer_binary(
                node.op,
                result_width,
                result_unsigned,
                numeric_value(lhs),
                numeric_value(rhs),
            )
            if status == _C_FOLD_POISON:
                raise CodegenError(
                    f"undefined integer constant expression: {node.op}"
                )
            if status != _C_FOLD_CONSTANT:
                raise CodegenError(
                    f"unsupported integer constant-expression operator: {node.op}"
                )
            if node.op in ("==", "!=", "<", "<=", ">", ">="):
                return make_int(folded)
            return make_int(folded, result_width, result_unsigned)
        elif isinstance(node, c_ast.TernaryOp):
            cond = evaluate(node.cond)
            selected = node.iftrue if numeric_value(cond) else node.iffalse
            value = evaluate(selected)
            common = arithmetic_type_value(node)
            if is_float_value(common):
                return float(numeric_value(value))
            return convert_int_value(value, common.width, common.is_unsigned)
        elif isinstance(node, c_ast.ID):
            # Only true integer constant bindings (for example enum values)
            # participate in constant-expression evaluation. Ordinary locals
            # and globals must not silently fold to zero.
            if node.name in self.env:
                _, val = self.env[node.name]
                if isinstance(val, ir.values.Constant) and isinstance(
                    val.type, ir.IntType
                ):
                    raw_value = self._constant_raw_value(val)
                    return make_int(
                        int(raw_value),
                        val.type.width,
                        self._is_unsigned_val(val),
                    )
                if self._initializer_depth and not integer_constant and id(val) in self._constant_objects:
                    return self._constant_objects[id(val)]
            raise CodegenError(f"Not a constant expression: identifier '{node.name}'")
        elif isinstance(node, c_ast.Cast):
            target_type = self._resolve_ast_type(node.to_type.type)
            if integer_constant and not isinstance(target_type, ir.IntType):
                raise CodegenError("non-integer cast in integer constant expression")
            # C permits a floating literal only as the immediate operand of an
            # integer cast in an integer constant expression (C11 6.6p6).
            if (
                isinstance(target_type, ir.IntType)
                and isinstance(node.expr, c_ast.Constant)
                and node.expr.type in ("float", "double")
            ):
                value = self._eval_const_expr(node.expr)
            elif (
                not integer_constant
                and isinstance(target_type, ir.IntType)
                and isinstance(node.expr, c_ast.Cast)
                and isinstance(self._resolve_ast_type(node.expr.to_type.type), ir.PointerType)
            ):
                # Numeric address constants can round-trip through a pointer
                # in static initializers. Do not treat general pointer
                # arithmetic or symbol addresses as arithmetic constants.
                address = node.expr
                while isinstance(address, c_ast.Cast) and isinstance(
                    self._resolve_ast_type(address.to_type.type), ir.PointerType
                ):
                    address = address.expr
                value = evaluate(address)
                if not is_int_value(value):
                    raise CodegenError("pointer constant requires an integer address")
                value = make_int(value, pointer_scalar_layout().size * 8, True)
            else:
                value = evaluate(node.expr)
            return cast_const_value(value, node.to_type.type)
        elif isinstance(node, c_ast.GenericSelection):
            selected = self._select_generic_association(node)
            if selected is None:
                raise SemanticError("no matching association in _Generic selection")
            return evaluate(selected)
        elif isinstance(node, c_ast.FuncCall):
            if isinstance(node.name, c_ast.ID):
                callee = node.name.name
                if callee == "__builtin_types_compatible_p":
                    return make_int(self._builtin_types_compatible_value(node), 32)
                if self._is_offsetof_callee(callee):
                    return make_int(self._offsetof_keyword_value(node), 64, True)
                if not integer_constant and callee in ("__builtin_inf", "__builtin_inff", "__builtin_infl"):
                    return float("inf")
                if not integer_constant and callee in ("__builtin_nan", "__builtin_nanf", "__builtin_nanl"):
                    return float("nan")
            raise CodegenError(f"Not a constant expression: {type(node).__name__}")
        raise CodegenError(f"Not a constant expression: {type(node).__name__}")

    def codegen_InitList(self, node):
        # InitList as expression — return first element or zero
        if node.exprs:
            return self.codegen(node.exprs[0])
        return ir.Constant(int64_t, 0), None

    def codegen_DeclList(self, node):
        for decl in node.decls:
            self.codegen(decl)
        return None, None

    def codegen_Typedef(self, node):
        # typedef int myint; / typedef int* intptr; / typedef struct{...} Name;
        self._define_typedef(node)
        from pcc.frontends.c.codegen.c_gnu_attributes import attributes_named
        if attributes_named(getattr(node, "attributes", ()), "transparent_union"):
            self._mark_transparent_union(self._get_ir_type([node.name]))

    def _define_typedef(self, node):
        unsigned_pointee = self._has_unsigned_scalar_pointee(node.type)
        self._record_typedef_ast_type(node.name, node.type)
        self.define(f"__typedef_unsigned_pointee_{node.name}", unsigned_pointee)
        if isinstance(node.type, c_ast.TypeDecl):
            if isinstance(node.type.type, c_ast.IdentifierType):
                base_type = node.type.type.names
                self.define(f"__typedef_{node.name}", base_type)
            elif isinstance(node.type.type, c_ast.Struct):
                if node.type.type.name:
                    # Named struct: store reference to struct name for lazy resolution
                    self.codegen_Struct(node.type.type)  # ensure it's registered
                    self.define(
                        f"__typedef_{node.name}", f"__struct_{node.type.type.name}"
                    )
                else:
                    struct_type = self.codegen_Struct(node.type.type)
                    self.define(f"__typedef_{node.name}", struct_type)
            elif isinstance(node.type.type, c_ast.Union):
                if node.type.type.name:
                    self.codegen_Union(node.type.type)
                    self.define(
                        f"__typedef_{node.name}", f"__struct_{node.type.type.name}"
                    )
                else:
                    union_type = self.codegen_Union(node.type.type)
                    self.define(f"__typedef_{node.name}", union_type)
            elif isinstance(node.type.type, c_ast.Enum):
                # typedef enum { A, B, C } MyEnum;
                self.define(f"__typedef_{node.name}", self._enum_integer_names(node.type.type))
        elif isinstance(node.type, c_ast.ArrayDecl):
            self.define(f"__typedef_{node.name}", self._build_array_ir_type(node.type))
        elif isinstance(node.type, c_ast.PtrDecl):
            inner = node.type.type
            if isinstance(inner, c_ast.FuncDecl):
                fp_type = self._build_func_ptr_type(inner)
                self.define(f"__typedef_{node.name}", fp_type)
            elif isinstance(inner, c_ast.TypeDecl):
                if isinstance(inner.type, c_ast.IdentifierType):
                    base_ir = self._get_ir_type(inner.type.names)
                elif isinstance(inner.type, c_ast.Struct):
                    base_ir = self.codegen_Struct(inner.type)
                elif isinstance(inner.type, c_ast.Union):
                    base_ir = self.codegen_Union(inner.type)
                else:
                    base_ir = get_ir_type(
                        inner.type.names if hasattr(inner.type, "names") else ["int"]
                    )
                if isinstance(base_ir, ir.VoidType):
                    ptr_type = voidptr_t
                else:
                    ptr_type = ir.PointerType(base_ir)
                self.define(f"__typedef_{node.name}", ptr_type)
            else:
                # A pointer to a pointer or to an array, at any depth.
                levels = 1
                while isinstance(inner, c_ast.PtrDecl) and isinstance(inner.type, (c_ast.PtrDecl, c_ast.ArrayDecl)):
                    levels, inner = levels + 1, inner.type
                pointer = (self._build_array_ir_type(inner) if isinstance(inner, c_ast.ArrayDecl)
                           else self._resolve_ast_type(inner))
                for _ in range(levels):
                    pointer = ir.PointerType(pointer)
                self.define(f"__typedef_{node.name}", pointer)
        elif isinstance(node.type, c_ast.FuncDecl):
            func_type, _ = self._build_function_ir_type(node.type)
            self.define(f"__typedef_{node.name}", func_type)
        return None, None
