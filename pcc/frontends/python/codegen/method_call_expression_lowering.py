"""Method-call expression lowering for L1CodeGen."""

from __future__ import annotations

import os

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    Attr,
    BinOp,
    BoolExpr,
    BoolLit,
    BoolType,
    ByteArrayType,
    BytesLit,
    BytesType,
    Call,
    ClassType,
    Compare,
    ComplexType,
    DictExpr,
    DictType,
    DynType,
    Expr,
    FloatLit,
    FloatType,
    IntLit,
    IntType,
    ListExpr,
    ListType,
    MemoryViewType,
    Name,
    NoneLit,
    NoneType,
    SetType,
    StrLit,
    StrType,
    Subscript,
    TupleExpr,
    TupleType,
    Type,
    UnaryOp,
)
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.call_object_lowering import (
    borrowed_receiver_slot,
    emit_slot_call_packs,
    name_keeps_operand,
)
from pcc.frontends.python.codegen.freestanding_abi_constants import (
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_COROUTINE,
    PY_TYPE_GEN,
    PY_TYPE_STR,
    PY_TYPE_USER_CLASS_START,
)
from pcc.frontends.python.codegen.param_contract_lowering import continue_if_exact_type
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.hoist_boxing import (
    COMPREHENSION_SENTINELS, closure_boxed_parameters, receiver_cell_read,
)
from pcc.frontends.python.codegen.local_bound_lowering import is_bound_here
from pcc.frontends.python.codegen.static_object_operands import emit_nonmoving_literal_operand
from pcc.frontends.python.codegen.operand_owner import operand_can_lose_its_owner
from pcc.frontends.python.codegen.set_lowering import SET_ALGEBRA_METHOD_NAMES
from pcc.frontends.python.codegen.text_method_contract import (
    text_method_operands_proven,
)
from pcc.frontends.python.codegen.builtin_exceptions import builtin_call_is_rebound, builtin_exc_tag_or_missing
from pcc.frontends.python.codegen.class_model_lowering import _class_type_like
from pcc.frontends.python.symbol_names import identifier_symbol


_NUMERIC_BUILTIN_BASES = frozenset(("int", "float", "bool", "complex"))


def _class_derives_from_builtin(classes, info, names) -> bool:
    """Whether a compiled class has one of the builtins ``names`` among its
    ancestors, following the bases this compile resolves to classes."""
    pending = [info]
    seen = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        for base in current.bases_ast:
            ident = getattr(base, "ident", None)
            if ident is None:
                continue
            base_info = classes.get(ident)
            if base_info is not None and base_info is not current:
                pending.append(base_info)
            elif ident in names:
                return True
    return False

_I1 = ir.IntType(1)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()
# PyObjectHeader.type_tag
_TYPE_TAG_OFFSET = 8
# How many classes of ``self`` a method keeps (_branch_on_family), a power of
# two. Classes that one module makes have successive numbers.
_KEPT_CLASSES = 8
_PYOBJ = ir.IntType(8).as_pointer()
# Builtin bases whose __new__ the run-time super() allocator lookup reaches.
_RUNTIME_NEW_BASES = frozenset(("builtins.tuple", "builtins.int", "builtins.float", "builtins.complex", "builtins.bytes"))
_DYN_LIST_METHOD_NATIVE = frozenset(
    {
        "append",
        "extend",
        "insert",
        "pop",
        "remove",
        "index",
        "count",
        "sort",
        "clear",
    }
)
_DYN_DICT_METHOD_NATIVE = frozenset(
    {
        "get",
        "keys",
        "values",
        "items",
        "setdefault",
        "pop",
        "popitem",
    }
)
_DYN_SET_METHOD_NATIVE = frozenset(
    {
        "add",
        "remove",
        "discard",
        "update",
        "pop",
    }
)
_STR_METHOD_NATIVE = frozenset(
    {
        "upper",
        "lower",
        "strip",
        "lstrip",
        "rstrip",
        "split",
        "join",
        "replace",
        "find",
        "count",
        "encode",
        "startswith",
        "endswith",
        "splitlines",
        "isdigit",
        "isalpha",
        "isspace",
        "isalnum",
        "isupper",
        "islower",
        "isascii",
        "isidentifier",
        "isprintable",
        "isnumeric",
        "isdecimal",
        "istitle",
    }
)
_BYTES_METHOD_NATIVE = frozenset(
    {
        "decode",
        "find",
        "hex",
        "upper",
        "translate",
        "replace",
    }
)


def _same_type_kind(a: Type, b: Type) -> bool:
    return type(a) is type(b)


def _method_node_kind(node) -> str:
    if node is None:
        return ""
    return type(node).__name__


def _method_is_name(node) -> bool:
    return isinstance(node, Name) or _method_node_kind(node) == "Name"


def _method_ident(node) -> Optional[str]:
    try:
        ident = node.ident
    except AttributeError:
        return None
    if ident is None:
        return None
    return str(ident)


def _super_new_is_type_new(codegen, info) -> bool:
    """Whether ``super().__new__`` in the class ``info`` is ``type.__new__``.

    Its declared bases say so: one of them is ``type``, or ABCMeta, whose own
    work the runtime's type.__new__ does, or a class whose bases say so and
    that has no ``__new__`` of its own.
    """
    lowering = codegen.class_lowering
    pending = [info]
    seen = set()
    while pending:
        current = pending.pop()
        if current.name in seen:
            continue
        seen.add(current.name)
        for base in getattr(current, "bases_ast", None) or ():
            if lowering._abc_marker(base) == "abc.ABCMeta":
                return True
        for name in lowering._class_declared_base_names(current):
            if name == "type":
                return True
            parent = lowering.classes.get(codegen._resolve_class_alias(name))
            if parent is None:
                continue
            if "__new__" in parent.methods:
                return False
            pending.append(parent)
    return False


def _finish_dynamic_super_result(host, result, declared):
    """Match the declared parent's result ABI after a live method lookup."""
    if declared is not None:
        method_fn, method_fd = declared
        ret_ty = method_fn.function_type.return_type
        if method_fd is not None and not isinstance(ret_ty, (ir.PointerType, ir.VoidType)):
            scalar = marshal.marshal_from_object(
                host.builder, host.module, host.runtime, result, method_fd.return_ty,
            )
            host._gc_release(result)
            return scalar
    host._note_owned_dynamic_call_value(result)
    return result


def _literal_super_arguments(codegen, expr, method, skip_self):
    """Flatten only literal packs with a complete, ordered parent binding.

    In particular, preserve every extra keyword in **kwargs. Expanding from
    formal names would both drop extras and read missing dictionary keys.
    """
    if expr.kwargs or method is None:
        return None
    args = expr.args
    keys = []
    pairs = []
    unpack = codegen._split_starstar_kwargs_unpack(args)
    if unpack is not None:
        args, mapping = unpack
        if not isinstance(mapping, DictExpr):
            return None
        for key, value in mapping.pairs:
            if not isinstance(key, StrLit) or key.value in keys:
                return None
            keys.append(key.value)
            pairs.append((key.value, value))
    positional = []
    for arg in args:
        if codegen._is_starred_unpack_expr(arg):
            pack = arg.args[0]
            if not isinstance(pack, TupleExpr) or codegen._has_unpacked_operands(pack.elems, ()):
                return None
            positional.extend(pack.elems)
        else:
            positional.append(arg)
    if codegen._has_unpacked_operands(tuple(positional), ()):
        return None
    fixed = 0
    named = []
    rest = extra = False
    for index, formal in enumerate(method.args):
        if skip_self and index == 0 or not formal.name:
            continue
        if formal.kind == "*args":
            rest = True
        elif formal.kind == "**kwargs":
            extra = True
        elif formal.kind == "kw_only":
            named.append(formal.name)
        else:
            if formal.name in keys:
                return None
            fixed += 1
    if len(positional) < fixed or len(positional) > fixed and not rest:
        return None
    if keys[:len(named)] != named or len(keys) > len(named) and not extra:
        return None
    return tuple(positional), tuple(pairs)


# A checked method call lowers its arguments once per arm. Bound what that can
# repeat; a larger argument list takes the ordinary call alone.
_CHECKED_CALL_OPERAND_NODES = 24


def _operands_can_lower_twice(operands) -> bool:
    """Whether every operand may be lowered in two exclusive branches.

    A lambda or a comprehension defines a function of its own, so its
    lowering must stay unique.
    """
    work = list(operands)
    count = 0
    while work:
        node = work.pop()
        count += 1
        if count > _CHECKED_CALL_OPERAND_NODES:
            return False
        if isinstance(node, (Name, IntLit, FloatLit, BoolLit, NoneLit, StrLit, BytesLit)):
            continue
        if isinstance(node, Attr):
            work.append(node.obj)
        elif isinstance(node, Subscript):
            work.append(node.obj)
            work.append(node.idx)
        elif isinstance(node, (BinOp, Compare)):
            work.append(node.lhs)
            work.append(node.rhs)
        elif isinstance(node, UnaryOp):
            work.append(node.operand)
        elif isinstance(node, BoolExpr):
            work.append(node.left)
            work.append(node.right)
        elif isinstance(node, (TupleExpr, ListExpr)):
            work.extend(node.elems)
        elif isinstance(node, Call) and isinstance(node.func, (Name, Attr)):
            if isinstance(node.func, Name) and node.func.ident in COMPREHENSION_SENTINELS:
                return False
            work.append(node.func)
            work.extend(node.args)
            work.extend(value for _, value in node.kwargs)
        else:
            return False
    return True


def _on_another_object(operation: Expr, receiver: Name) -> Expr:
    """``operation`` with ``receiver``, of any class, in the place of ``self``."""
    dynamic = receiver.ty
    if isinstance(operation, Subscript):
        return Subscript(span=operation.span, ty=dynamic, obj=receiver, idx=operation.idx)
    if isinstance(operation, UnaryOp):
        return UnaryOp(span=operation.span, ty=dynamic, op=operation.op, operand=receiver)
    if isinstance(operation, Compare):
        return Compare(span=operation.span, ty=operation.ty, op=operation.op, lhs=receiver, rhs=operation.rhs)
    return Call(span=operation.span, ty=operation.ty, func=operation.func, args=(receiver,))


# How a class statement names the adapter it publishes for a method, by kind.
_PUBLISHED_ENTRY_ROLES = {"instance": "_method", "property_getter": "_property"}


def _stands(host, expr) -> bool:
    """Whether reading ``expr`` runs nothing and cannot fail, and gives the
    same object before the lookup of a method as after it: a constant, or a
    bound local that no other function has."""
    if isinstance(expr, Name):
        return is_bound_here(host, expr) and name_keeps_operand(host, expr, ())
    return (isinstance(expr, (StrLit, NoneLit, BoolLit))
            or isinstance(expr, IntLit) and isinstance(expr.ty, IntType) and expr.ty.name == "int")


def _guarded_vector_method(name, args):
    """A fixed builtin descriptor and the exact receiver tags that own it."""
    if name == "send" and len(args) == 1:
        return "py_gen_send", (PY_TYPE_GEN, PY_TYPE_COROUTINE)
    if name == "find" and 1 <= len(args) <= 3:
        # A literal's representation is known before argument evaluation.
        # Other needles can require __index__ or a subclass payload. Keep
        # those on the full binder, including its order of type checks.
        if (isinstance(args[0], (BytesLit, BoolLit))
                or isinstance(args[0], IntLit) and 0 <= args[0].value < 256):
            return "py_bytes_find_range", (PY_TYPE_BYTES, PY_TYPE_BYTEARRAY)
        if isinstance(args[0], StrLit):
            return "py_str_find_range", (PY_TYPE_STR,)
    return "", ()


class MethodCallExpressionLoweringMixin:
    def _class_attr_needs_runtime_lookup(self, class_info, attr_name: str) -> bool:
        if class_info is None:
            return False
        if self.class_lowering.lookup_class_attr(class_info, attr_name) is not None:
            return True
        class_attr_state = getattr(
            self,
            "_class_attr_runtime_state",
            {},
        ).get((class_info.name, attr_name))
        return class_attr_state in ("live", "unknown", "deleted")

    def _direct_virtual_dispatch_enabled(self) -> bool:
        """Route an overridden ``self.foo(...)`` through one MRO lookup.

        A method some subclass overrides cannot be called directly, so it took
        the general attribute protocol: an MRO walk for ``__getattribute__``,
        one for ``__getattr__``, a field-index scan and one for the name; then
        a method object; then the caller's argument tuple; then a second tuple
        in the call of the method to prepend the receiver -- three allocations
        and four MRO-shaped scans per call, all refcounted down again
        afterwards.

        Only one thing there is genuinely dynamic: which class the receiver
        turns out to be.  ``py_instance_method_call_direct`` keeps that lookup
        and drops the rest, given an argument tuple that already holds the
        receiver at index 0.

        Off by default while it is being qualified.
        """
        return bool(getattr(self, "_direct_virtual_method_calls", False))

    def _direct_virtual_dispatch_is_sound(self, attr_name: str) -> bool:
        """True when the closed-world class graph cannot redirect ``attr_name``.

        The runtime entry resolves the name straight out of the receiver's MRO,
        which is what ``self.foo()`` means only while nothing intercepts
        attribute access and no field shadows the name.  Both are closed-world
        questions, and this is the same graph walk
        ``method_overridden_by_subclass`` already uses -- so the check stays
        with the compiler rather than costing a scan at every call.
        """
        class_lowering = getattr(self, "class_lowering", None)
        if class_lowering is None:
            return False
        if attr_name.startswith("__") and attr_name.endswith("__"):
            # Dunders reach the instance through their own protocols.
            return False
        for info in class_lowering.classes.values():
            methods = getattr(info, "methods", {}) or {}
            if "__getattribute__" in methods or "__getattr__" in methods:
                return False
            # __slots__ needs no check of its own: it is a class-body
            # assignment, so it never appears in `methods`, and
            # ClassLowering._declare_slots appends each slot to
            # `field_names` -- which the next test already rejects.
            if attr_name in (getattr(info, "field_names", ()) or ()):
                return False
        # A native extension class outside this closure could still intercept
        # attribute access, so the receiver has to be a class this unit owns.
        return not bool(getattr(self, "_native_module_exports", None))

    def _emit_virtual_method_call(
        self,
        obj_expr: Expr,
        attr_name: str,
        args: tuple[Expr, ...],
        span,
    ) -> ir.Value:
        """``self.foo(a, b)`` as one lookup-and-call on a receiver-first tuple."""
        elems = (obj_expr,) + tuple(args)
        full_args = self._emit_tuple_literal(TupleExpr(
            span=span,
            ty=TupleType(
                name="tuple",
                elems=tuple(getattr(e, "ty", None) for e in elems),
            ),
            elems=elems,
        ))
        # The receiver is lowered a second time here: `elems[0]` above already
        # emitted it inside the tuple.  `_method_is_name` gates this path, so
        # the repeat is a plain Name load with no effects to duplicate -- but
        # the two values carry independent ownership state, and a Name whose
        # load ever produces a fresh object (an exact-int object lane, a
        # valueclass box) would leave one of them unconsumed.  Emit it once
        # and share it before this path is qualified.
        receiver = self._emit_expr(obj_expr)
        name_ptr = self._attr_name_ptr(attr_name)
        result = self.builder.call(
            self.runtime["py_instance_method_call_direct"],
            [receiver, name_ptr, full_args],
            name=self._fresh(f"virtual.{attr_name}"),
        )
        # It tail-calls py_func_call_kwargs, so the result is a NEW reference,
        # the same category every py_obj_call site records.  Without this the
        # shape classifier guesses from the AST instead.
        self._note_owned_dynamic_call_value(result)
        self._gc_release(full_args)
        self._emit_post_call_err_check(span)
        return result

    def _emit_overridden_method_call(
        self,
        obj_expr: Expr,
        attr_name: str,
        args: tuple[Expr, ...],
        kwargs: tuple,
        span,
        call_expr: Optional[Call] = None,
    ) -> ir.Value:
        """The override fallback: one MRO lookup when that is provably enough."""
        if call_expr is not None:
            parked = self._maybe_emit_looked_up_may_park_call(call_expr)
            if parked is not None:
                return parked
        if call_expr is not None and self._slot_call_result_sink(call_expr) is not None:
            return self._emit_slot_method_call(call_expr, "method." + attr_name)
        if (
            self._direct_virtual_dispatch_enabled()
            and not kwargs
            and not self._has_unpacked_operands(args, kwargs)
            and _method_is_name(obj_expr)
            and self._direct_virtual_dispatch_is_sound(attr_name)
        ):
            return self._emit_virtual_method_call(obj_expr, attr_name, args, span)
        return self._emit_callable_attribute_call(
            obj_expr,
            attr_name,
            args,
            kwargs,
            span,
        )

    def _maybe_emit_looked_up_may_park_call(self, expr: Call) -> Optional[ir.Value]:
        """Call a method that can park, but that a subclass or a run-time
        base may replace, so that only the live lookup finds it. Return None
        for a call that the frame plan does not expect to park.
        """
        if len(getattr(self, "_generator_ctx_stack", ())) == 0:
            return None
        from pcc.frontends.python.codegen.generator_lowering import _spill_function
        from pcc.frontends.python.codegen.vthread_effect_analysis import (
            vthread_proven_export_method_call_key, vthread_proven_method_call_key,
        )
        context = _spill_function(self)
        if context is None:
            return None
        cache = getattr(self, "_vthread_binding_cache", None)
        name = vthread_proven_method_call_key(
            expr, context[1], getattr(self, "_vthread_may_park_method_keys", set()),
            self.ast_module, context[0], proof_cache=cache,
        )
        if name is None:
            name = vthread_proven_export_method_call_key(
                expr, getattr(self, "_native_module_exports", None), self.ast_module, cache,
            )
        return None if name is None else self._emit_may_park_value_call(expr, name)

    def _maybe_emit_unproven_may_park_call(self, expr: Call) -> Optional[ir.Value]:
        """Call a method of an object of unknown class so that a parking
        method parks this resumable function, not its carrier."""
        from pcc.frontends.python.codegen.generator_lowering import (
            _spill_function, looked_up_parking_method_key,
        )
        context = _spill_function(self)
        if context is None or self._expr_looks_cpython(expr.func.obj):
            return None
        name = looked_up_parking_method_key(self, expr, context[0], context[1])
        return None if name is None else self._emit_may_park_value_call(expr, name)

    def _emit_closure_method_call(self, obj_expr, attr_name, args, kwargs, span, call_expr):
        """Call a function-local class closure method through its function object.

        Its native entry takes the class statement's captures as trailing
        parameters, so a direct call cannot supply them: the attribute lookup
        finds the function object that the defining execution published.
        """
        if call_expr is not None and self._slot_call_result_sink(call_expr) is not None:
            return self._emit_slot_method_call(call_expr, "method." + attr_name)
        return self._emit_callable_attribute_call(obj_expr, attr_name, args, kwargs, span)

    def _emit_callable_attribute_call(
        self,
        obj_expr: Expr,
        attr_name: str,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        span,
        call_expr: Optional[Call] = None,
    ) -> ir.Value:
        if call_expr is not None:
            parked = self._maybe_emit_looked_up_may_park_call(call_expr)
            if parked is not None:
                return parked
            # Preserve the original Call identity through lookup and invocation.
            # The shared object-call ABI roots the callable before its arguments
            # and publishes the NEW result before retiring any of those owners.
            return self._emit_slot_method_call(call_expr, "method." + attr_name)
        obj_val = self._emit_expr(obj_expr)
        return self._emit_callable_attribute_call_on_value(
            obj_val, attr_name, args, kwargs, span,
            release_receiver=self._method_receiver_is_owned(obj_expr, obj_val),
        )

    def _method_receiver_is_owned(self, obj_expr: Expr, obj_val: ir.Value) -> bool:
        """Whether a method call's receiver is a temporary it must release.

        ``make()(2).method()`` creates its receiver: the call consumes it as
        it consumes argument temporaries, or the object (and, through it, its
        class) leaks. A receiver loaded from a name or a field is borrowed.
        The emitter's own record decides first; the expression shape covers
        the receivers no emitter recorded.
        """
        return bool(
            isinstance(obj_val.type, ir.PointerType)
            and obj_val not in self._cpy_values
            and (
                self._value_is_owned_object(obj_val)
                or self._pcc_pointer_source_is_owned(obj_expr)
            )
        )

    def _emit_callable_attribute_call_on_value(
        self,
        obj_val: ir.Value,
        attr_name: str,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        span,
        *,
        attribute_error_span=None,
        release_receiver: bool = False,
    ) -> ir.Value:
        name_ptr = self._attr_name_ptr(attr_name)
        kwdict_unpack = self._split_starstar_kwargs_unpack(args)
        if not kwargs and kwdict_unpack is None:
            return self._emit_loaded_method_call(
                obj_val, name_ptr, attr_name, args, span,
                attribute_error_span=attribute_error_span, release_receiver=release_receiver,
            )
        if (kwdict_unpack is None and self._can_call_keyword_sources(args, kwargs)
                and self._can_vector_loaded_method_call(args + tuple(value for _, value in kwargs), obj_val)):
            return self._emit_rooted_method_call(
                obj_val, attr_name, args, attribute_error_span, span, "method." + attr_name, release_receiver, kwargs,
            )
        keywords = kwargs
        if kwdict_unpack is not None and not kwargs:
            keywords = tuple(("**", item.args[0]) for item in args[len(kwdict_unpack[0]):])
        if self._can_call_unpacked(args if kwdict_unpack is None else kwdict_unpack[0], keywords):
            return self._emit_rooted_method_call(
                obj_val, attr_name, args if kwdict_unpack is None else kwdict_unpack[0], attribute_error_span, span,
                "method." + attr_name, release_receiver, keywords,
            )
        # Keywords too take the loaded-method route: binding a method object
        # (captures tuple plus a copied signature) for a single call was most
        # of `builder.call(..., name=...)` in a native frontend worker.
        self_slot = self._alloca_in_entry(
            _PYOBJ, self._fresh(f"method.self.{attr_name}"), init_null=True
        )
        callable_obj = self.builder.call(
            self.runtime["py_obj_load_method"],
            [obj_val, name_ptr, self_slot],
            name=self._fresh(f"callable.attr.{attr_name}"),
        )
        if release_receiver:
            self._release_receiver_if_lookup_failed(callable_obj, obj_val, attr_name)
        if attribute_error_span is not None:
            self._emit_attribute_error_if_null(callable_obj, attr_name, attribute_error_span)
        else:
            self._emit_post_call_err_check(span)
        arg_exprs = args
        kwargs_expr = None
        if kwdict_unpack is not None:
            arg_exprs, kwargs_expr = kwdict_unpack
        args_tuple = self._emit_dynamic_call_args_tuple(arg_exprs)
        kwargs_obj = self._emit_dynamic_call_kwargs_object(
            kwargs,
            kwargs_expr,
            span,
        )
        self_val = self.builder.load(
            self_slot, name=self._fresh(f"method.self.{attr_name}.val")
        )
        result = self.builder.call(
            self.runtime["py_obj_call_method_kwargs"],
            [callable_obj, self_val, args_tuple, kwargs_obj],
            name=self._fresh(f"callable.attr.{attr_name}.call"),
        )
        self._gc_release(args_tuple)
        if kwargs or kwargs_expr is not None:
            self._gc_release(kwargs_obj)
        self._gc_release(callable_obj)
        if release_receiver:
            self._gc_release(obj_val)
        self._emit_post_call_err_check(span)
        self._note_owned_dynamic_call_value(result)
        return result

    def _release_receiver_if_lookup_failed(
        self, callable_obj: ir.Value, obj_val: ir.Value, attr_name: str
    ) -> None:
        """Release an owned receiver when ``py_obj_load_method`` failed.

        The lookup error leaves no call to consume the receiver; the success
        edge releases it after the call.
        """
        missing = self.builder.icmp_unsigned(
            "==", callable_obj, ir.Constant(callable_obj.type, None),
            name=self._fresh(f"callable.attr.{attr_name}.missing"),
        )
        release_bb = self.current_function.append_basic_block(
            self._fresh(f"callable.attr.{attr_name}.release.receiver")
        )
        loaded_bb = self.current_function.append_basic_block(
            self._fresh(f"callable.attr.{attr_name}.loaded")
        )
        self.builder.cbranch(missing, release_bb, loaded_bb)
        self.builder.position_at_end(release_bb)
        self._gc_release(obj_val)
        self.builder.branch(loaded_bb)
        self.builder.position_at_end(loaded_bb)

    def _emit_loaded_method_call(
        self,
        obj_val: ir.Value,
        name_ptr: ir.Value,
        attr_name: str,
        args: tuple[Expr, ...],
        span,
        *,
        attribute_error_span=None,
        release_receiver: bool = False,
    ) -> ir.Value:
        """Positional ``obj.name(args)`` without allocating a bound method.

        ``py_obj_load_method`` resolves ``obj.name`` before the arguments are
        evaluated, as the attribute load did; for a plain class function it
        returns the function and the receiver instead of a bound object.
        """
        label = "method." + attr_name
        if self._method_call_stands(args, obj_val):
            held = obj_val if release_receiver else self._gc_retain(obj_val, name=self._fresh(label + ".receiver"))
            result = self._emit_standing_method_call(
                held, name_ptr, args, attribute_error_span or span, span, label, release=held,
            )
            self._note_owned_dynamic_call_value(result)
            return result
        if (self._can_vector_loaded_method_call(args, obj_val)
                or self._can_call_unpacked(args, ()) and not self._value_is_never_gc_object(obj_val)):
            return self._emit_rooted_method_call(
                obj_val, attr_name, args, attribute_error_span, span, label, release_receiver,
            )
        self_slot = self._alloca_in_entry(
            _PYOBJ, self._fresh(f"method.self.{attr_name}"), init_null=True
        )
        callable_obj = self.builder.call(
            self.runtime["py_obj_load_method"],
            [obj_val, name_ptr, self_slot],
            name=self._fresh(f"callable.attr.{attr_name}"),
        )
        if release_receiver:
            self._release_receiver_if_lookup_failed(callable_obj, obj_val, attr_name)
        if attribute_error_span is not None:
            self._emit_attribute_error_if_null(
                callable_obj, attr_name, attribute_error_span
            )
        else:
            self._emit_post_call_err_check(span)
        args_tuple = self._emit_dynamic_call_args_tuple(args)
        self_val = self.builder.load(
            self_slot, name=self._fresh(f"method.self.{attr_name}.val")
        )
        result = self.builder.call(
            self.runtime["py_obj_call_method"],
            [callable_obj, self_val, args_tuple],
            name=self._fresh(f"callable.attr.{attr_name}.call"),
        )
        self._gc_release(args_tuple)
        self._gc_release(callable_obj)
        if release_receiver:
            self._gc_release(obj_val)
        self._emit_post_call_err_check(span)
        self._note_owned_dynamic_call_value(result)
        return result

    def _emit_rooted_method_call(self, obj_val, attr_name, args, attr_span, span, label, owned, keywords=()):
        """_emit_loaded_method_call with the receiver and each argument in a
        root of its own, so that the call needs no tuple of them, and no
        mapping of its ``keywords``."""
        output = self._new_slot_call_root(label + ".result")
        receiver = self._new_slot_call_root(label + ".receiver")
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        try:
            self._try_err_block = self._slot_call_cleanup_block((output, receiver), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if not owned:
                obj_val = self._gc_retain(obj_val, name=self._fresh(label + ".receiver.held"))
            self._publish_slot_call_owned(receiver, obj_val, label=label + ".receiver")
            added = self._emit_slot_generic_method_call(
                receiver, attr_name, attr_span, args, keywords, output, (output, receiver), target, label, span,
            )
            self._release_slot_call_roots((receiver,) + added)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return self._take_slot_call_root(output)

    def _emit_slot_method_call(self, expr, label, receiver_slot=None):
        """``obj.name(args)`` whose result an expression consumes as an object.

        Calls load the method without binding it, also with explicit
        keywords. Unpacking remains on the general call path. ``receiver_slot``
        is the root of a receiver that was evaluated already."""
        if self._has_unpacked_operands(expr.args, expr.kwargs):
            loaded = (not self._expr_looks_cpython(expr.func.obj)
                      and not self._expr_returns_unsafe_raw_pointer(expr.func.obj)
                      and self._calls_method_of_roots(expr))
            return self._emit_slot_call_object(expr, label, loaded_positional_method=loaded)
        if expr.kwargs:
            operands = expr.args + tuple(value for _, value in expr.kwargs)
            eligible = (not self._expr_looks_cpython(expr.func.obj)
                        and not self._expr_returns_unsafe_raw_pointer(expr.func.obj)
                        and not any(self._expr_returns_unsafe_raw_pointer(arg) for arg in operands))
            if eligible and getattr(self, "_generator_ctx_stack", ()):
                from pcc.frontends.python.codegen.generator_lowering import (
                    _spill_function, generator_expr_suspends,
                )
                context = _spill_function(self)
                eligible = context is not None and not generator_expr_suspends(self, expr, context[0], context[1])
            return self._emit_slot_call_object(expr, label, loaded_positional_method=eligible)
        return self._emit_slot_loaded_method_call(expr, label, receiver_slot)

    def _method_call_stands(self, arguments, receiver) -> bool:
        """Whether one runtime call can find a method and enter it with these
        arguments. Python finds the method before it evaluates an argument; a
        constant and a private local that is bound are the same after that as
        before (pcc/proof/method_call.py)."""
        return (self.builder._direct_indexed_no_text and len(arguments) <= 3
                and self._can_vector_loaded_method_call(arguments, receiver)
                and all(_stands(self, argument) for argument in arguments))

    def _emit_standing_method_call(self, receiver, name_ptr, arguments, attr_span, span, label, release=None):
        """``receiver.name(arguments)`` with arguments for which
        _method_call_stands: an owned result. The call gives back ``release``,
        an object that the caller owns, also where it fails."""
        words = [receiver, name_ptr]
        for argument in arguments:
            word = emit_nonmoving_literal_operand(self, argument)
            if word is None:
                word = self.builder.load(
                    self._slot_call_name_source(argument)[0], name=self._fresh(label + ".argument"))
            words.append(word)
        made = self.builder.call(
            self.runtime["py_call_method_at_" + str(len(arguments))], words + [ir.new_call_site(self.module)],
            name=self._fresh(label + ".made"),
        )
        # NULL: the call raised. 2: the lookup did, which stands elsewhere in the line.
        answer = self.builder.ptrtoint(made, _I64, name=self._fresh(label + ".answer"))
        failed = self.builder.icmp_unsigned(
            "==", self.builder.and_(answer, ir.Constant(_I64, ~2)), ir.Constant(_I64, 0),
            name=self._fresh(label + ".failed"),
        )
        raised = self._append_unlikely_block(label + ".raised")
        called = self.current_function.append_basic_block(self._fresh(label + ".called"))
        self.builder.cbranch(failed, raised, called)
        self.builder.position_at_end(raised)
        if release is not None:
            self._gc_release(release)
        self._emit_post_call_err_check(attr_span, error_status=self.builder.sub(ir.Constant(_I64, 1), answer))
        self._emit_post_call_err_check(span)
        self.builder.unreachable()
        self.builder.position_at_end(called)
        if release is not None:
            self._gc_release(release)
        return made

    def _emit_method_call_at_once(self, expr, label, receiver, output) -> bool:
        """``receiver.name(args)`` by one runtime call that finds the method
        and enters it. Whether the call was emitted."""
        attr = expr.func
        if attr.name in ("send", "find") or not self._method_call_stands(expr.args, receiver):
            return False
        made = self._emit_standing_method_call(
            self.builder.load(receiver, name=self._fresh(label + ".receiver.value")),
            self._attr_name_ptr(self._slot_attribute_runtime_name(attr)), expr.args, attr.span, expr.span, label,
        )
        self._publish_slot_call_owned(output, made, label=label)
        return True

    def _emit_method_call_of_roots(self, expr, label, receiver, output, roots, target) -> bool:
        """``receiver.name(args)`` by a load and a call that take the roots of
        the operands. Whether the call was emitted."""
        attr = expr.func
        if attr.name in ("send", "find") or not self._loads_method_of_roots(expr.args, receiver):
            return False
        method = self._new_slot_call_root(label + ".method")
        roots.append(method)
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        first = self._emit_method_load_of_roots(
            receiver, self._attr_name_ptr(self._slot_attribute_runtime_name(attr)), attr.name, method, output,
            attr.span, label,
        )
        self._emit_vector_loaded_method_call(
            expr.args, roots, target, label, method, receiver, None, output, expr.span, first_root=first,
        )
        return True

    def _emit_slot_loaded_method_call(self, expr, label, receiver_slot=None):
        """A positional ``obj.name(args)`` object operand without a bound method.

        The receiver, the method ``py_obj_load_method`` resolves (before the
        arguments evaluate, as the attribute load did) and the argument
        tuple each live in a registered root while the arguments evaluate,
        so a collector that moves them updates them; the call reads them
        back and publishes its result into the consumer's slot. A plain
        class function is called with the receiver as ``self``.
        """
        attr = expr.func
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root(label + ".result")
            roots.append(output)
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = receiver_slot
            if receiver is None:
                receiver = borrowed_receiver_slot(self, attr.obj, label + ".receiver", roots, expr.args)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if (self._emit_method_call_at_once(expr, label, receiver, output)
                    or self._emit_method_call_of_roots(expr, label, receiver, output, roots, target)):
                self._release_slot_call_roots(tuple(roots[1:]) if sink is None else tuple(roots))
                if sink is None:
                    return self._take_slot_call_root(output)
                return self.builder.load(output, name=self._fresh(label + ".output"))
            method = self._new_slot_call_root(label + ".method")
            roots.append(method)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            # py_obj_load_method stores the receiver here when the method is
            # a plain class function; only whether it did is kept.
            loaded_self = self._alloca_in_entry(
                _CSTR, self._fresh(label + ".self"), init_null=True
            )
            vector = self._can_vector_loaded_method_call(expr.args, receiver)
            runtime_name = ""
            arguments = None
            if (vector and attr.name in ("send", "find")
                    and (isinstance(attr.obj.ty, DynType)
                         or attr.name == "find" and isinstance(attr.obj.ty, (BytesType, ByteArrayType, StrType)))
                    and not self._expr_looks_cpython(attr.obj)
                    and not self._expr_returns_unsafe_raw_pointer(attr.obj)):
                runtime_name, tags = _guarded_vector_method(attr.name, expr.args)
            if runtime_name:
                # Leave the method root empty only for immutable builtin
                # descriptors. All other receivers finish LOAD_METHOD
                # before joining the same argument evaluation.
                lookup = self.current_function.append_basic_block(self._fresh(attr.name + ".lookup"))
                arguments = self.current_function.append_basic_block(self._fresh(attr.name + ".argument"))
                continue_if_exact_type(
                    self, self.builder.load(receiver), tags, lookup, attr.name + ".receiver",
                )
                self.builder.store(ir.Constant(_CSTR, None), loaded_self)
                self.builder.branch(arguments)
                self.builder.position_at_end(lookup)
            self._slot_call_runtime_call(
                "py_obj_load_method", (receiver,), result_slot=method,
                suffix_args=(self._attr_name_ptr(self._slot_attribute_runtime_name(attr)), loaded_self),
                span=attr.span,
            )
            self._emit_attribute_error_if_null(
                self.builder.load(method, name=self._fresh(label + ".checked.method")),
                attr.name, attr.span,
            )
            if arguments is not None:
                self.builder.branch(arguments)
                self.builder.position_at_end(arguments)
            has_self = self.builder.zext(
                self.builder.icmp_unsigned(
                    "!=",
                    self.builder.load(loaded_self, name=self._fresh(label + ".self.value")),
                    ir.Constant(_CSTR, None),
                    name=self._fresh(label + ".self.bound"),
                ),
                _I64,
                name=self._fresh(label + ".self.flag"),
            )
            if vector:
                self._emit_vector_loaded_method_call(
                    expr.args, roots, target, label, method, receiver, has_self, output, expr.span,
                    guarded_runtime=runtime_name,
                )
            else:
                args = self._emit_slot_call_args_tuple(expr.args, label + ".args")
                roots.append(args)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._slot_call_runtime_call(
                    "py_obj_call_loaded_method", (method, receiver, args),
                    result_slot=output, suffix_args=(has_self,), span=expr.span,
                )
            self._release_slot_call_roots(tuple(roots[1:]) if sink is None else tuple(roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is None:
            return self._take_slot_call_root(output)
        return self.builder.load(output, name=self._fresh(label + ".output"))

    def _resumable_may_park_method(self, owner, method_name: str) -> bool:
        """Whether a resumable caller delegates to this method's continuation."""
        if len(getattr(self, "_generator_ctx_stack", ())) == 0:
            return False
        if owner.name + "." + method_name in getattr(
            self, "_vthread_may_park_method_keys", set(),
        ):
            return True
        return method_name in getattr(owner, "may_park_methods", set())

    def _external_void_receiver(self, receiver: Expr) -> bool:
        # A local alias of an external annotated formal is no more an exact
        # runtime proof than the formal itself. Concrete constructor call
        # expressions and lexical self retain their independent lowering.
        if not isinstance(receiver, Name) or receiver.ident == "self":
            return False
        ty = receiver.ty
        return (isinstance(ty, ClassType) and bool(ty.module)
                and ty.module != self.ast_module.name and not ty.valueclass)

    def _external_void_managed_source(self, info, fn, method_name):
        """Accept only the actual provider's source-owned pointer ABI fact."""
        owner = getattr(info, "owning_module", None)
        class_name = getattr(info, "export_class_name", None)
        if not owner or owner == self.ast_module.name or not class_name:
            return None
        table = self._native_module_exports
        provider = table.get(owner) if isinstance(table, dict) else None
        if not isinstance(provider, dict):
            return None
        exported_class = provider.get(class_name)
        if (not isinstance(exported_class, dict) or exported_class.get("kind") != "class"
                or exported_class.get("owning_module") != owner
                or exported_class.get("class_name") != class_name):
            return None
        found = False
        for row in exported_class.get("methods", ()):
            if row.get("name") != method_name:
                continue
            if (row.get("void_managed_pointer_abi") is not True
                    or row.get("kind") != "instance"
                    or row.get("returns_none") is not True
                    or row.get("manual_pointer_abi") is not False
                    or row.get("is_async") is not False):
                return None
            if row.get("symbol") == fn.name:
                found = True
        return provider if found else None

    def _method_may_park(self, owner, name, fd) -> bool:
        """Whether the method can suspend the virtual thread that calls it."""
        return (name in getattr(owner, "may_park_methods", set())
                or owner.name + "." + name in getattr(self, "_vthread_may_park_method_keys", set())
                or id(fd) in getattr(self, "_vthread_may_park_method_ids", set()))

    def _published_method_entry(self, owner, name, fn, fd):
        """The native entry that ``owner``'s function object for the instance
        method ``name`` has when a call may run its body ``fn`` directly
        instead, or None."""
        if self._method_may_park(owner, name, fd):
            return None
        if owner.owning_module and owner.owning_module != self.ast_module.name:
            return self._external_method_adapter(owner, fn, name)
        return self._own_method_adapter(owner, name)

    def _published_property_entry(self, owner, name, getter):
        """The native entry of the getter that ``owner``'s property ``name`` has, or None."""
        if owner.owning_module and owner.owning_module != self.ast_module.name:
            return self._external_method_adapter(owner, getter, name, "property_getter")
        return self._own_method_adapter(owner, name)

    def _external_method_adapter(self, info, fn, method_name, kind="instance"):
        """The native entry another module published for this method, or
        property getter by ``kind``, or None.

        The ordinary top-level instance-method publication emits the
        <class>_<method>_method_native_adapter. Do not guess this symbol
        for split/aliased/colliding names, synthetic mixin owners, private
        names, or any noncanonical method ABI.
        """
        owner = getattr(info, "owning_module", None)
        class_name = getattr(info, "export_class_name", None)
        table = self._native_module_exports
        if (not owner or owner == self.ast_module.name or not class_name
                or not isinstance(table, dict)
                or not class_name.isascii() or not method_name.isascii()
                or method_name.startswith("__") and not method_name.endswith("__")):
            return None
        provider = table.get(owner)
        if not isinstance(provider, dict):
            return None
        exported_class = provider.get(class_name)
        if (not isinstance(exported_class, dict) or exported_class.get("kind") != "class"
                or exported_class.get("owning_module") != owner):
            return None
        canonical = "user_" + self._module_symbol_suffix(owner) + "_" + class_name + "_" + method_name
        role = _PUBLISHED_ENTRY_ROLES[kind]
        if fn.name != canonical or class_name + "_" + method_name + role in provider:
            return None
        source_method = None
        for row in exported_class.get("methods", ()):
            if row.get("name") != method_name:
                continue
            if source_method is not None:
                return None
            source_method = row
        if (source_method is None or source_method.get("symbol") != canonical
                or source_method.get("kind") != kind
                or source_method.get("manual_pointer_abi") is not False
                or source_method.get("is_async") is not False):
            return None
        # Reject another class export that could own the same physical body
        # symbol (underscores or duplicate source declarations). Every
        # admitted adapter must belong to exactly one actual source row.
        symbol_owners = 0
        for export in provider.values():
            if (not isinstance(export, dict) or export.get("kind") != "class"
                    or export.get("owning_module") != owner):
                continue
            for row in export.get("methods", ()):
                if row.get("symbol") == canonical:
                    symbol_owners += 1
                    if symbol_owners > 1:
                        return None
        if symbol_owners != 1:
            return None
        adapter_name = canonical + role + "_native_adapter"
        adapter = self.module.globals.get(adapter_name)
        if adapter is None:
            return ir.Function(
                self.module, ir.FunctionType(_CSTR, [_CSTR, _CSTR]), name=adapter_name,
            )
        if (not isinstance(adapter, ir.Function)
                or adapter.function_type.return_type != _CSTR
                or tuple(adapter.function_type.args) != (_CSTR, _CSTR)):
            return None
        return adapter

    def _own_method_adapter(self, info, method_name):
        """The native entry this module's class statement publishes for a
        method or property getter, or None.

        A call may be lowered before its class statement. The adapter is then
        only named here; the class statement, or the end of the module,
        defines it.
        """
        fn = info.methods.get(method_name)
        kind = info.method_kinds.get(method_name, "instance")
        role = _PUBLISHED_ENTRY_ROLES.get(kind)
        if kind == "property_getter":
            fd = self._property_accessor_definition(info, method_name, "getter")
        else:
            fd = self.class_lowering._find_method_def(info.name, method_name)
        if (not isinstance(fn, ir.Function) or fd is None or fd.name != method_name
                or fd.is_async or fd.manual_pointer_abi or info.valueclass
                or info.owning_module and info.owning_module != self.ast_module.name
                or role is None
                or method_name.startswith("__") and not method_name.endswith("__")
                or fn.name in self._manual_pointer_abi_functions
                or self.class_lowering.method_name_is_closure(info, method_name)):
            return None
        orig_name = info.name + "_" + method_name + role
        adapter_name = (
            "user_" + self._module_symbol_suffix(self.ast_module.name or "mod")
            + "_" + identifier_symbol(orig_name) + "_native_adapter"
        )
        adapter = self.module.globals.get(adapter_name)
        if adapter is not None:
            return adapter if self._native_adapter_bodies.get(adapter_name) is fn else None
        adapter = ir.Function(
            self.module, ir.FunctionType(_CSTR, [_CSTR, _CSTR]), name=adapter_name,
        )
        runtime_args = tuple(arg for arg in fd.args if arg.name != "")
        self._native_adapter_bodies[adapter_name] = fn
        self._declared_method_adapters[adapter_name] = (orig_name, fn, runtime_args, fd.return_ty)
        return adapter

    def _receiver_class_is_proven(self, receiver: Expr) -> bool:
        """Whether lowering itself fixed the class of ``receiver``.

        Method dispatch bound ``self``, and an ordinary constructor call
        returns an instance of the class it names. Every other class hint
        comes from an annotation or an inferred local type. Neither is checked
        when a value flows in, so any object, or None, can be there at run
        time. A resumable body takes the receiver from its frame, where a
        function borrowed from the class can have put any object too.
        """
        if isinstance(receiver, Name):
            return (receiver.ident in ("self", "cls") and self.current_class is not None
                    and not getattr(self, "_generator_ctx_stack", ()))
        if not isinstance(receiver, Call):
            return False
        callee = receiver.func
        made = None
        if isinstance(callee, Name):
            if callee.ident == "super":
                return True
            if self._names_class(callee.ident):
                made = callee.ident
            else:
                made = self.env_class_object_hint.get(callee.ident)
        elif isinstance(callee, Attr):
            export = self._native_module_expr_export_info(callee.obj, callee.name)
            if (export is not None and isinstance(export[1], dict)
                    and export[1].get("kind") == "class"):
                made = self._class_hint_for_expr(receiver)
        return made is not None and self.class_lowering.constructor_makes_instance(made)

    def _expected_receiver_class(self, receiver: Expr) -> Optional[str]:
        """The class an annotation or an inferred type names for the instance
        ``receiver``, or None when there is none or it is proven."""
        return None if self._receiver_class_is_proven(receiver) else self._instance_receiver_class(receiver)

    def _instance_receiver_class(self, receiver: Expr) -> Optional[str]:
        """The class named for the instance ``receiver``, proven or not."""
        classes = self.class_lowering.classes
        if (isinstance(receiver, Name)
                and (receiver.ident in classes or receiver.ident in self.env_class_object_hint)):
            return None
        hint = self._class_hint_for_expr(receiver)
        info = classes.get(hint) if hint is not None else None
        if (info is None or info.valueclass
                or self._expr_looks_cpython(receiver)
                or self._expr_returns_unsafe_raw_pointer(receiver)):
            return None
        return hint

    def _method_keeps_low_level_abi(self, info, method_name: str) -> bool:
        """Whether only a direct call reaches this method's body.

        A valueclass payload and an explicit machine ABI (raw pointers,
        ``pcc.i64``, a freestanding module) have no ordinary object call.
        """
        return info.valueclass or not self._ordinary_call_needs_runtime_binding(
            None, self._native_class_method_def(info, method_name), True, True)

    def _property_follows_receiver(self, receiver: Name, owner, name: str, kind: str) -> bool:
        """Whether the live object chooses the ``kind`` accessor of property
        ``name``, which the hinted class of ``receiver`` takes from ``owner``.

        It does where the class is only a hint, unless only a direct call
        reaches the accessor (see ``_method_keeps_low_level_abi``). A store
        or a delete first asks the ``__setattr__`` or ``__delattr__`` of the
        object's class, which can be a subclass even of a proven one.
        """
        hinted = self.class_lowering.classes.get(self.env_class_hint.get(receiver.ident))
        if (owner.valueclass or hinted is not None and hinted.valueclass
                or kind == "getter" and self._receiver_class_is_proven(receiver)):
            return False
        fd = self._property_accessor_definition(owner, name, kind)
        if fd is None:
            return not (self._freestanding_module or self._runtime_port_module)
        return self._ordinary_call_needs_runtime_binding(None, fd, True, True)

    def _call_loads_positional_method(self, expr: Call, owner, fd) -> bool:
        """Whether a runtime-bound call may load its method without binding it.

        Keep runtime signature binding, but do not create an escaping method
        object for an immediate positional call whose operands stay in this
        invocation.
        """
        attr = expr.func
        if (fd is None or fd.is_async
                or self._has_unpacked_operands(expr.args, expr.kwargs) and not self._calls_method_of_roots(expr)
                or self._resumable_may_park_method(owner, attr.name)
                or attr.name in getattr(owner, "may_park_methods", set())
                or not isinstance(attr.obj, (Name, Attr))
                or self._expr_looks_cpython(attr.obj)
                or self._expr_returns_unsafe_raw_pointer(attr.obj)
                or any(self._expr_returns_unsafe_raw_pointer(arg)
                       for arg in expr.args + tuple(value for _, value in expr.kwargs))):
            return False
        if getattr(self, "_generator_ctx_stack", ()):
            from pcc.frontends.python.codegen.generator_lowering import (
                _spill_function, generator_expr_suspends,
            )
            context = _spill_function(self)
            return context is not None and not generator_expr_suspends(
                self, expr, context[0], context[1],
            )
        return True

    def _maybe_emit_checked_method_call(self, expr: Call, owner, allow_direct=True, open_class=False,
                                        reassigned=False):
        """Call a method whose receiver class is a hint, not a proof, or an
        ``open_class`` that a class made at run time can derive from, or one
        whose method an assignment may have ``reassigned``.

        Compare the live method with the hinted class's published native
        entry. A match calls that body directly. Any other receiver (an
        unrelated class, None, an instance attribute, a replaced method)
        takes the ordinary attribute call, as every receiver does without
        ``allow_direct`` or for a static or class method: a subclass can
        replace the first and is the ``cls`` of the second. Return None when
        the method has an explicit low-level ABI or a continuation, which
        have no such call.
        """
        attr = expr.func
        fn = owner.methods.get(attr.name)
        fd = self._native_class_method_def(owner, attr.name)
        operands = expr.args + tuple(value for _, value in expr.kwargs)
        kind = owner.method_kinds.get(attr.name, "instance")
        if (fn is None or fd is None or owner.valueclass
                or not open_class and not reassigned and self._receiver_class_is_proven(attr.obj)
                or self._resumable_may_park_method(owner, attr.name)
                or self._expr_looks_cpython(attr.obj)
                or self._expr_returns_unsafe_raw_pointer(attr.obj)
                or any(self._expr_returns_unsafe_raw_pointer(arg) for arg in operands)
                or not self._ordinary_call_needs_runtime_binding(expr, fd, True, True)
                and not (reassigned and self._binds_value_records(expr, fd))):
            return None
        adapter = None
        if (allow_direct and kind == "instance" and not self._live_method_dispatch
                and not self._ordinary_call_needs_runtime_binding(expr, fd, True)
                and _operands_can_lower_twice(operands)):
            adapter = self._published_method_entry(owner, attr.name, fn, fd)
        if adapter is not None and getattr(self, "_generator_ctx_stack", ()):
            from pcc.frontends.python.codegen.generator_lowering import (
                _spill_function, generator_expr_suspends,
            )
            context = _spill_function(self)
            if context is None or generator_expr_suspends(self, expr, context[0], context[1]):
                adapter = None
        if adapter is None:
            return self._emit_runtime_bound_user_call(
                expr, owner.name + "." + attr.name, fn,
                loaded_positional_method=self._call_loads_positional_method(expr, owner, fd),
            )
        return self._emit_checked_method_call(expr, owner, fd, fn, adapter, reassigned)

    def _maybe_emit_self_method_call(self, expr: Call, owner, family) -> Optional[ir.Value]:
        """Call ``owner``'s method on ``self`` once the object is known to be
        one of ``family``, the class whose subclasses all take that method, or
        on a ``cls`` that is known to be such a class.

        A function belongs to no class. ``call = Lender.call`` in another
        class, ``Lender.call(x)`` and ``types.MethodType`` give its body any
        object, whose own method is meant then. Return None where the direct
        call needs no look at the object: inside the arm that has looked, and
        for a method that only a direct call reaches or that can park.
        """
        attr = expr.func
        fn = owner.methods.get(attr.name)
        fd = self._native_class_method_def(owner, attr.name)
        if (self._known_receiver == attr.obj.ident or fn is None or fd is None
                or self._method_keeps_low_level_abi(owner, attr.name)
                or self._method_may_park(owner, attr.name, fd)):
            return None
        kind = owner.method_kinds.get(attr.name, "instance")
        if (self._live_method_dispatch
                or not _operands_can_lower_twice(expr.args + tuple(value for _, value in expr.kwargs))):
            return self._emit_runtime_bound_user_call(
                expr, owner.name + "." + attr.name, fn,
                loaded_positional_method=self._call_loads_positional_method(expr, owner, fd),
            )
        return self._emit_checked_method_call(expr, owner, fd, fn, None, family=family)

    def _maybe_emit_self_operation(self, receiver: Name, owner, name: str, args, operation) -> Optional[ir.Value]:
        """_maybe_emit_self_method_call for the special method ``name`` that
        ``operation`` calls on ``self``: ``len(self)``, ``self[key]``, ``-self``.

        Any other object takes the operation itself, as it would without a
        class hint. None when that is for every object.
        """
        fn = owner.methods[name]
        fd = self._native_class_method_def(owner, name)
        family = self.current_class
        if (operation is None or fd is None or family is None or self._live_method_dispatch
                or self._resolve_method_mro(family.name, name) is not owner
                or self.class_lowering.method_overridden_by_subclass(family, name)
                or getattr(self, "_generator_ctx_stack", ())
                or self._method_may_park(owner, name, fd)
                or not _operands_can_lower_twice(args)):
            return None
        call = Call(
            span=operation.span, ty=operation.ty,
            func=Attr(span=operation.span, ty=DynType(name="dyn"), obj=receiver, name=name), args=args)
        return self._emit_checked_method_call(
            call, owner, fd, fn, None, family=family, operation=operation)

    def _branch_on_family(self, receiver, family, label) -> tuple:
        """Ask whether the object in the slot ``receiver``, a ``self``, is an
        instance of ``family`` or of a subclass. Return the blocks for yes and
        for no, both without an end.

        Every class has a number that its instances carry and no other object
        has. The function keeps those that the runtime answered yes for, each
        at the place its last bits name and one higher, for the places start
        at zero. So an object of a known class takes two loads and a compare.
        A number that several classes can share is not kept.
        """
        function = self.current_function
        kept_name = ".self.classes." + function.name
        kept = self.module.globals.get(kept_name)
        if kept is None:
            places = ir.ArrayType(_I64, _KEPT_CLASSES)
            kept = ir.GlobalVariable(self.module, places, name=kept_name)
            kept.linkage = "internal"
            kept.initializer = ir.Constant(places, None)
        b = self.builder

        def class_number(value):
            head = b.bitcast(b.gep(value, [ir.Constant(_I64, _TYPE_TAG_OFFSET)]), _I32.as_pointer())
            return b.zext(b.load(head), _I64, name=self._fresh(label + ".class"))

        def place_of(number):
            return b.gep(kept, [ir.Constant(_I64, 0), b.and_(number, ir.Constant(_I64, _KEPT_CLASSES - 1))])

        one = ir.Constant(_I64, 1)
        zero = ir.Constant(_I64, 0)
        object_bb = function.append_basic_block(self._fresh(label + ".object"))
        own_bb = function.append_basic_block(self._fresh(label + ".direct"))
        other_bb = self._append_unlikely_block(label + ".live")
        ask_bb = self._append_unlikely_block(label + ".ask")
        family_bb = self._append_unlikely_block(label + ".family")
        keep_bb = self._append_unlikely_block(label + ".keep")
        value = b.load(receiver, name=self._fresh(label + ".receiver.value"))
        b.cbranch(b.icmp_unsigned("==", b.and_(b.ptrtoint(value, _I64), one), zero), object_bb, other_bb)
        b.position_at_end(object_bb)
        number = class_number(value)
        b.cbranch(b.icmp_unsigned("==", b.load(place_of(number)), b.add(number, one)), own_bb, ask_bb)
        b.position_at_end(ask_bb)
        answer = b.call(self.runtime["py_isinstance"], [value, b.load(family.global_var)])
        b.cbranch(b.icmp_unsigned("!=", answer, zero), family_bb, other_bb)
        b.position_at_end(family_bb)
        # Read again, so that no run that knows the class saves a register.
        number = class_number(value)
        alone = b.icmp_unsigned(
            "<", b.sub(number, ir.Constant(_I64, PY_TYPE_USER_CLASS_START)),
            ir.Constant(_I64, PY_TYPE_CEXT_TAG_BASE - PY_TYPE_USER_CLASS_START))
        b.cbranch(alone, keep_bb, own_bb)
        b.position_at_end(keep_bb)
        b.store(b.add(number, one), place_of(number))
        b.branch(own_bb)
        return own_bb, other_bb

    def _branch_on_subclass(self, receiver, family, label) -> tuple:
        """_branch_on_family for a ``cls``: is it ``family`` or a subclass?"""
        b = self.builder
        function = self.current_function
        zero = ir.Constant(_I64, 0)
        own_bb = function.append_basic_block(self._fresh(label + ".direct"))
        other_bb = self._append_unlikely_block(label + ".live")
        ask_bb = self._append_unlikely_block(label + ".ask")
        object_bb = self._append_unlikely_block(label + ".object")
        class_bb = self._append_unlikely_block(label + ".class")
        value = b.load(receiver, name=self._fresh(label + ".receiver.value"))
        own = b.load(family.global_var)
        b.cbranch(b.icmp_unsigned("==", value, own), own_bb, ask_bb)
        b.position_at_end(ask_bb)
        tagged = b.and_(b.ptrtoint(value, _I64), ir.Constant(_I64, 1))
        b.cbranch(b.icmp_unsigned("==", tagged, zero), object_bb, other_bb)
        b.position_at_end(object_bb)
        head = b.bitcast(b.gep(value, [ir.Constant(_I64, _TYPE_TAG_OFFSET)]), _I32.as_pointer())
        b.cbranch(b.icmp_unsigned("==", b.load(head), ir.Constant(_I32, PY_TYPE_CLASS)), class_bb, other_bb)
        b.position_at_end(class_bb)
        answer = b.call(self.runtime["pcc_class_mro_holds"], [value, own])
        b.cbranch(b.icmp_unsigned("!=", answer, zero), own_bb, other_bb)
        return own_bb, other_bb

    def _emit_receiver_direct_call(self, fn, owner, call: Call, receiver: Expr, result_slot) -> ir.Value:
        """Call the body ``fn`` that ``receiver.name`` is known to be."""
        name = call.func.name
        kind = owner.method_kinds.get(name, "instance")
        if kind == "static":
            return self._emit_static_method_call(
                fn, owner, name, call.args, kwargs=call.kwargs, park_expr=call, result_slot=result_slot)
        value = self._emit_expr(receiver)
        if kind == "classmethod":
            if receiver.ident != "cls":
                value = self.class_lowering.emit_super_start_class(value, False)
                self._emit_post_call_err_check(getattr(call, "span", None))
                receiver = None
        return self._emit_direct_method_call(
            fn, value, owner, name, call.args, kwargs=call.kwargs, park_expr=call, receiver_expr=receiver)

    def _emit_checked_method_call(self, expr: Call, owner, fd, fn, adapter, any_result=False,
                                  family=None, operation=None) -> ir.Value:
        """Lower both arms of a call whose operands may be lowered twice.

        The direct arm is for a receiver whose live method has the native
        entry ``adapter``, or for a ``self`` or ``cls`` that belongs to
        ``family``. The live arm calls the receiver's own method, or does the
        ``operation`` that ``expr`` is the method call of.

        The receiver is evaluated once. Each arm evaluates the arguments
        itself, after the method is decided, so the direct arm keeps the
        static argument ABI and Python's lookup-before-arguments order holds.
        With ``any_result`` the live arm may yield an object of another type
        than the method declares.
        """
        attr = expr.func
        label = "method." + attr.name + ".checked"
        return_type = fn.function_type.return_type
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        saved_live = self._live_method_dispatch
        saved_known = self._known_receiver
        sinks = self._slot_call_result_sinks
        sink = self._slot_call_result_sink(expr)
        scalar_slot = None
        output = sink
        roots = []
        if sink is None:
            if isinstance(return_type, (ir.IntType, ir.DoubleType)) and not any_result:
                # Both arms yield the declared machine scalar.
                scalar_slot = self._alloca_in_entry(return_type, name=self._fresh(label + ".scalar"))
            else:
                output = self._new_slot_call_root(label + ".result")
                roots.append(output)
        lexical_context = None
        previous_lexical = False
        lexical_state = 0
        if getattr(self, "_generator_ctx_stack", ()):
            lexical_context = self._generator_ctx_stack[-1]
            previous_lexical = lexical_context.get("lexical_slot_operands", False)
            lexical_state = lexical_context["next_state"]
            lexical_context["lexical_slot_operands"] = True
        placeholder = self._fresh(".checked.receiver")
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = borrowed_receiver_slot(
                self, attr.obj, label + ".receiver", roots,
                expr.args + tuple(value for _, value in expr.kwargs),
            )
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self.env[placeholder] = (receiver, _CSTR, DynType(name="dyn"))
            bound = Name(span=attr.obj.span, ty=DynType(name="dyn"), ident=placeholder)
            call = Call(
                span=expr.span, ty=expr.ty,
                func=Attr(span=attr.span, ty=attr.ty, obj=bound, name=attr.name),
                args=expr.args, kwargs=expr.kwargs, operand_order=expr.operand_order,
            )
            function = self.current_function
            if family is None:
                matches = self.builder.call(
                    self.runtime["py_obj_method_has_native_entry"],
                    [self.builder.load(receiver, name=self._fresh(label + ".receiver.value")),
                     self._attr_name_ptr(self._slot_attribute_runtime_name(attr)),
                     self.builder.bitcast(adapter, _CSTR)],
                    name=self._fresh(label + ".entry.match"),
                )
                direct_bb = function.append_basic_block(self._fresh(label + ".direct"))
                live_bb = function.append_basic_block(self._fresh(label + ".live"))
                self.builder.cbranch(
                    self.builder.icmp_signed("!=", matches, ir.Constant(_I64, 0)), direct_bb, live_bb,
                )
            else:
                if attr.obj.ident == "cls" and self._cls_is_the_receiving_class(family):
                    direct_bb, live_bb = self._branch_on_subclass(receiver, family, label)
                else:
                    direct_bb, live_bb = self._branch_on_family(receiver, family, label)
            done_bb = function.append_basic_block(self._fresh(label + ".done"))

            self.builder.position_at_end(direct_bb)
            published = False
            if scalar_slot is None:
                sinks.append((call, output, False))
            # The calls on it in this arm's arguments need no second look.
            if family is not None:
                self._known_receiver = attr.obj.ident
            try:
                raw = self._emit_receiver_direct_call(
                    fn, owner, call, bound if family is None else attr.obj,
                    output if scalar_slot is None else None,
                )
            finally:
                self._known_receiver = saved_known
                if scalar_slot is None:
                    published = sinks.pop()[2]
            if scalar_slot is not None:
                self.builder.store(raw, scalar_slot)
            elif not published:
                # Pointer results were published at the call; a scalar or void
                # result boxes from the method's declared return type.
                if isinstance(raw.type, ir.PointerType):
                    raise L1CodegenError("checked method call left its result unpublished: " + attr.name)
                if isinstance(raw.type, ir.VoidType):
                    boxed = self._emit_none_literal()
                else:
                    boxed = marshal.marshal_to_object(
                        self.builder, self.module, self.runtime, raw, fd.return_ty,
                    )
                self._publish_slot_call_owned(output, boxed, label="checked method result")
            self.builder.branch(done_bb)

            self.builder.position_at_end(live_bb)
            # Calls nested in this arm's arguments use the ordinary call too:
            # lowering both of their arms again would double at every level.
            self._live_method_dispatch = True
            if scalar_slot is None:
                sinks.append((call, output, False))
            try:
                raw = self._emit_runtime_bound_user_call(
                    call, label + ".live", fn, method_receiver=receiver,
                    operation=None if operation is None else _on_another_object(operation, bound),
                )
            finally:
                self._live_method_dispatch = saved_live
                if scalar_slot is None:
                    sinks.pop()
            if scalar_slot is not None:
                self.builder.store(raw, scalar_slot)
            self.builder.branch(done_bb)

            self.builder.position_at_end(done_bb)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if scalar_slot is None:
                self._slot_call_note_published(output)
            own_output = scalar_slot is None and sink is None
            self._release_slot_call_roots(tuple(roots[1:]) if own_output else tuple(roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
            self.env.pop(placeholder, None)
            if lexical_context is not None:
                lexical_context["lexical_slot_operands"] = previous_lexical
                if lexical_context["next_state"] != lexical_state:
                    raise L1CodegenError("checked method call introduced a resume edge")
        if scalar_slot is not None:
            return self.builder.load(scalar_slot, name=self._fresh(label + ".value"))
        if sink is not None:
            return self.builder.load(output, name=self._fresh(label + ".output"))
        return self._take_slot_call_root(output, source_expr=expr if operation is None else operation)

    def _maybe_emit_guarded_external_void_method(self, expr, info, fd, fn, kind, provider):
        """Use a direct void ABI only for the method the live receiver loaded.

        The ordinary method loader is authoritative, including descriptor
        lookup, class/instance mutation, and lookup-before-arguments. Only a
        bound receiver plus the exact capture-free native entry admits the
        direct body; every other binding calls that same captured callable.
        Neither branch evaluates a receiver or argument twice.
        """
        attr = expr.func
        if (kind != "instance" or fd is None or fd.is_async
                or fd.name != attr.name or expr.kwargs
                or self._has_unpacked_operands(expr.args, expr.kwargs)
                or len(expr.args) > 8 or len(fd.args) != len(expr.args) + 1
                or getattr(self, "_generator_ctx_stack", ())
                or self.class_lowering.method_name_is_closure(info, attr.name)):
            return None
        for formal in fd.args:
            if not formal.name or formal.kind not in ("pos", "pos_only"):
                return None
        if len(fn.function_type.args) != len(fd.args):
            return None
        for param in fn.function_type.args:
            if param != _CSTR:
                return None
        adapter = self._external_method_adapter(info, fn, attr.name)
        if adapter is None:
            return None
        for row in provider[info.export_class_name].get("methods", ()):
            if row.get("name") == attr.name and (
                    row.get("void_managed_pointer_abi") is not True
                    or row.get("has_return_annotation") is not True):
                return None

        label = "method." + attr.name + ".live_void"
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root(label + ".result")
            roots.append(output)
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            receiver = self._emit_slot_call_operand(attr.obj, label + ".receiver")
            roots.append(receiver)
            method = self._new_slot_call_root(label + ".method")
            roots.append(method)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            loaded_self = self._alloca_in_entry(
                _CSTR, self._fresh(label + ".self"), init_null=True,
            )
            self._slot_call_runtime_call(
                "py_obj_load_method", (receiver,), result_slot=method,
                suffix_args=(self._attr_name_ptr(self._slot_attribute_runtime_name(attr)), loaded_self),
                span=attr.span,
            )
            self._emit_attribute_error_if_null(
                self.builder.load(method, name=self._fresh(label + ".checked.method")),
                attr.name, attr.span,
            )
            raw_self = self.builder.load(loaded_self, name=self._fresh(label + ".self.value"))
            bound = self.builder.icmp_unsigned(
                "!=", raw_self, ir.Constant(_CSTR, None), name=self._fresh(label + ".bound"),
            )
            same_self = self.builder.icmp_unsigned(
                "==", raw_self, self.builder.load(receiver), name=self._fresh(label + ".same.self"),
            )
            exact_receiver = self.builder.and_(bound, same_self, name=self._fresh(label + ".exact.self"))
            has_self = self.builder.zext(bound, _I64, name=self._fresh(label + ".self.flag"))

            argument_roots = []
            for argument in expr.args:
                root = self._emit_slot_call_operand(argument, label + ".argument")
                roots.append(root)
                argument_roots.append(root)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            match = self.builder.call(
                self.runtime["py_func_slot_has_native_entry"],
                [self._as_gc_ptr(method), self.builder.bitcast(adapter, _CSTR)],
                name=self._fresh(label + ".entry.match"),
            )
            direct_test = self.builder.and_(
                exact_receiver, self.builder.icmp_signed("!=", match, ir.Constant(_I64, 0)),
                name=self._fresh(label + ".direct.test"),
            )
            function = self.current_function
            direct = function.append_basic_block(self._fresh(label + ".direct"))
            dynamic = function.append_basic_block(self._fresh(label + ".dynamic"))
            done = function.append_basic_block(self._fresh(label + ".done"))
            self.builder.cbranch(direct_test, direct, dynamic)

            self.builder.position_at_end(direct)
            current_args = [self.builder.load(receiver, name=self._fresh(label + ".current.receiver"))]
            for root in argument_roots:
                value = root if self._value_is_never_gc_object(root) else self.builder.load(
                    root, name=self._fresh(label + ".current.argument"),
                )
                current_args.append(value)
            # Every operand owner stays in its registered root through the
            # direct body and its error check. The void result is Python None.
            self._call_user(fn, current_args, "", span=expr.span)
            self._publish_slot_call_owned(output, self._emit_none_literal(), label="direct void method")
            self.builder.branch(done)

            self.builder.position_at_end(dynamic)
            args = self._new_slot_call_root(label + ".args")
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots) + (args,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            value = self.builder.call(
                self.runtime["py_tuple_new"], [ir.Constant(_I64, len(argument_roots))],
                name=self._fresh(label + ".tuple"),
            )
            self._publish_slot_call_owned(args, value, label="live void arguments")
            self._emit_post_call_err_check(expr.span)
            for index, root in enumerate(argument_roots):
                self._slot_call_runtime_call(
                    "py_tuple_set_item", (args, root),
                    suffix_args=(ir.Constant(_I64, index),), argument_order=(0, 2, 1),
                    span=expr.args[index].span,
                )
            self._slot_call_runtime_call(
                "py_obj_call_loaded_method", (method, receiver, args),
                result_slot=output, suffix_args=(has_self,), span=expr.span,
            )
            self._release_slot_call_roots((args,))
            self.builder.branch(done)

            self.builder.position_at_end(done)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_note_published(output)
            self._release_slot_call_roots(tuple(roots[1:]) if sink is None else tuple(roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh(label + ".output"))
        return self._take_slot_call_root(output)

    def _cls_is_the_receiving_class(self, current_class) -> bool:
        """Whether ``cls`` is the parameter through which the function being
        lowered received its class: ``current_class`` or a subclass."""
        function = getattr(self, "current_func_def", None)
        if function is None or not function.args or function.args[0].name != "cls":
            return False
        if (function.name not in ("__new__", "__init_subclass__", "__class_getitem__")
                and current_class.method_kinds.get(function.name) != "classmethod"):
            return False
        from pcc.frontends.python.pipeline_exports import scope_binding_counts
        return "cls" not in scope_binding_counts(function.body, (), False)

    def _emit_method_call(self, expr: Call) -> ir.Value:
        """Lower ``obj.method(args)`` using the class method registry.

        Fast path: if ``obj`` is a Name bound in the local env to a
        ``DynType`` instance of a known class in the current module,
        and ``method`` is a direct member of that class (no MRO
        walking), dispatch to the declared pcc method function. The
        generic ``py_obj_call_method`` path is used otherwise.
        """
        attr = expr.func
        assert isinstance(attr, Attr)

        if (
            attr.name == "__new__"
            and _method_is_name(attr.obj)
            and self._native_builtin_value_for_name(_method_ident(attr.obj)) == "builtins.object"
            and len(expr.args) == 1
            and not self._has_unpacked_operands(expr.args, expr.kwargs)
            and not expr.kwargs
        ):
            # The new instance can immediately become a method receiver.
            # Publish it before checking errors or retiring the class operand.
            return self._emit_owned_operand_runtime_call(expr, "py_object_new", 1)
        if (
            attr.name == "__new__"
            and _method_is_name(attr.obj)
            and _method_ident(attr.obj) == "type"
        ):
            return self._emit_type_new_call(expr)
        if (
            attr.name == "__new__"
            and self.class_lowering._abc_marker(attr.obj) == "abc.ABCMeta"
        ):
            # The runtime's type.__new__ does ABCMeta's own work.
            return self._emit_type_new_call(expr)
        if self.class_lowering._typing_marker(attr):
            # typing.TypeVar(...): its value is in the _typing module, and the
            # program need not have a module typing to look it up on.
            return self._emit_slot_call_object(expr, "typing." + attr.name + ".call")
        if (
            attr.name == "__getattribute__"
            and _method_is_name(attr.obj)
            and _method_ident(attr.obj) == "object"
            and len(expr.args) == 2
            and not expr.kwargs
        ):
            obj_val = self._emit_as_object(expr.args[0])
            name_ptr = self._emit_attr_name_ptr_arg(
                expr.args[1],
                "object.getattribute.name",
            )
            result = self.builder.call(
                self.runtime["py_obj_getattr_default"],
                [obj_val, name_ptr],
                name=self._fresh("object.getattribute"),
            )
            # A NEW reference, or NULL with AttributeError set. An operand
            # root waiting for it takes it before the error check can park.
            sink = self._slot_call_result_sink(expr)
            if sink is not None:
                self._publish_slot_call_owned(sink, result, label="object.__getattribute__")
            self._emit_post_call_err_check(self._expr_span_or_none(expr))
            if sink is not None:
                return self.builder.load(sink, name=self._fresh("object.getattribute.current"))
            self._note_owned_dynamic_call_value(result)
            return result

        # Path A scaffold dispatch (Issue 1). ON mode routes
        # ``self.builder.X(...)`` and similar IRBuilder method calls
        # through the closed-world lowering instead of py_cpy_* dynamic
        # dispatch. Method coverage is added incrementally; anything
        # not yet implemented raises ScaffoldUnsupportedError with a
        # clear message rather than silently falling back.
        if self._ir_scaffold_enabled():
            scaffold_value = self._maybe_emit_ir_scaffold_call(expr)
            if scaffold_value is not None:
                return scaffold_value

        # Before the class of the compiled provider: its methods wrap the
        # runtime's calls, which find an instance of a subclass themselves
        # and which can park a virtual thread here.
        native_threading_method = self._maybe_emit_threading_instance_method(expr)
        if native_threading_method is not None:
            return native_threading_method

        # Decide from signature/receiver metadata before loading a receiver
        # or evaluating any call operand. Descriptor binding remains a runtime
        # getattr of the original receiver, so static/class/unbound methods
        # keep their Python behavior on the shared signature-binding path.
        class_object = self._class_object_hint_for_expr(attr.obj)
        receiver_class = class_object or self._class_hint_for_expr(attr.obj)
        if receiver_class is None and attr.name in self._vthread_may_park_method_names:
            parked = self._maybe_emit_unproven_may_park_call(expr)
            if parked is not None:
                return parked
        if receiver_class is not None:
            binding_owner = self._resolve_method_mro(receiver_class, attr.name)
            binding_fd = self._native_class_method_def(binding_owner, attr.name)
            if binding_owner is not None and not binding_owner.valueclass:
                kind = binding_owner.method_kinds.get(attr.name, "instance")
                if kind == "property_getter":
                    # The call applies to what the getter returns.
                    return self._emit_callable_attribute_call(
                        attr.obj, attr.name, expr.args, expr.kwargs, expr.span, call_expr=expr,
                    )
                bound_receiver = kind == "classmethod" or kind != "static" and class_object is None
                # An instance's __getattribute__ runs before argument
                # evaluation, even when its target method has a proven direct
                # signature. A compatible subclass can introduce the hook.
                receiver_info = self.class_lowering.classes.get(receiver_class)
                attribute_hook = class_object is None and (
                    self._resolve_method_mro(receiver_class, "__getattribute__") is not None
                    or (receiver_info is not None
                        and self.class_lowering.method_overridden_in_program(
                            receiver_info, "__getattribute__"
                        ))
                )
                if attribute_hook:
                    # The hook can replace the declared method with any
                    # callable, including one with a different return kind.
                    result = self._emit_slot_call_object(expr, attr.name + ".intercepted")
                    self._note_owned_dynamic_call_value(result)
                    return result
                # A resumable caller delegates to a may-park method's
                # continuation, and that delegation publishes the child's
                # result into the consumer's slot (take_generator_frame_result).
                # Runtime binding would hand the consumer the continuation
                # object itself: ``self.leaf(v) + 1`` resumed to None.
                sink_requires_object = self._slot_call_result_sink(expr) is not None
                if sink_requires_object and self._resumable_may_park_method(
                    binding_owner, attr.name,
                ):
                    sink_requires_object = False
                # On an instance receiver the direct method ABI publishes into
                # the consumer's slot itself (_emit_direct_method_call). A
                # class-object receiver or a staticmethod takes the static
                # call, which does not.
                if (sink_requires_object and class_object is None and kind != "static"
                        and self._direct_method_result_slot(
                            binding_owner, attr.name, expr,
                        ) is not None):
                    sink_requires_object = False
                binding_fn = binding_owner.methods.get(attr.name)
                if (class_object is None and binding_fn is not None and kind == "instance"
                        and isinstance(binding_fn.function_type.return_type, ir.VoidType)
                        and self._external_void_receiver(attr.obj)
                        and not attr.name.startswith("__")
                        and not self._resumable_may_park_method(binding_owner, attr.name)
                        and attr.name not in getattr(binding_owner, "may_park_methods", set())
                        and not any(self._expr_returns_unsafe_raw_pointer(arg) for arg in expr.args)
                        and self._ordinary_call_needs_runtime_binding(
                            expr, binding_fd, bound_receiver, True,
                        )):
                    provider = self._external_void_managed_source(
                        binding_owner, binding_fn, attr.name,
                    )
                    if provider is not None:
                        guarded = self._maybe_emit_guarded_external_void_method(
                            expr, binding_owner, binding_fd, binding_fn, kind, provider,
                        )
                        if guarded is not None:
                            return guarded
                        return self._emit_runtime_bound_user_call(
                            expr, binding_owner.name + "." + attr.name, binding_fn,
                        )
                # A class hint is not a proof about the live receiver.
                overridden = receiver_info is not None and (
                    self.class_lowering.method_overridden_in_program(receiver_info, attr.name))
                reassigned = overridden and self.class_lowering.method_only_reassigned(
                    receiver_info, attr.name)
                if (class_object is None and receiver_info is not None
                        and not (isinstance(attr.obj, Name)
                                 and self._name_holds_class_object(attr.obj.ident))
                        and (not overridden or reassigned or binding_owner.owning_module
                             and binding_owner.owning_module != self.ast_module.name)):
                    checked = self._maybe_emit_checked_method_call(
                        expr, binding_owner, allow_direct=not overridden or reassigned,
                        open_class=self.class_lowering.class_open_at_run_time(receiver_info),
                        reassigned=reassigned)
                    if checked is not None:
                        return checked
                if self._ordinary_call_needs_runtime_binding(
                    expr, binding_fd, bound_receiver, sink_requires_object,
                ):
                    if binding_fn is not None:
                        parked = self._maybe_emit_looked_up_may_park_call(expr)
                        if parked is not None:
                            return parked
                        return self._emit_runtime_bound_user_call(
                            expr, binding_owner.name + "." + attr.name, binding_fn,
                            loaded_positional_method=(
                                class_object is None
                                and self._call_loads_positional_method(expr, binding_owner, binding_fd)),
                        )

        if attr.name in ("format", "format_map"):
            if self._resolve_str_literal_value(attr.obj) is not None:
                native = self._maybe_emit_str_method(expr)
                if native is not None:
                    return native

        # Typed-container method dispatch on pcc-native containers —
        # stays on pcc runtime so the produced binary has no libpython
        # dep. Only a curated method set is recognised; anything else
        # surfaces as NotImplementedError rather than falling through
        # to the generic CPython helper.
        obj_ty0 = attr.obj.ty
        if (self._has_unpacked_operands(expr.args, expr.kwargs)
                and not self._expr_looks_cpython(attr.obj)
                and (isinstance(obj_ty0, (ListType, TupleType, DictType, StrType, BytesType, ByteArrayType))
                     or (self._is_native_set_dyn(obj_ty0)
                         and attr.name not in SET_ALGEBRA_METHOD_NAMES))):
            # The typed fast paths take fixed operands. The generic call binds
            # the unpacked arguments against the receiver's method object, as
            # for a dynamic receiver, instead of a CPython method call. Set
            # algebra binds * and ** operands itself (py_set_call_method_slots).
            return self._emit_slot_method_call(expr, "method." + attr.name)
        if (isinstance(obj_ty0, (StrType, BytesType, ByteArrayType))
                and not self._expr_looks_cpython(attr.obj)
                and not text_method_operands_proven(
                    expr, "str" if isinstance(obj_ty0, StrType) else "bytes",
                )):
            # The per-name str/bytes helpers below trust their operands. A
            # call whose operands are not proven calls the type's own member,
            # which raises CPython's TypeError or ValueError. It is loaded
            # without a bound object: ``text.startswith(prefix)`` with an
            # untyped prefix is such a call.
            if (getattr(self, "_freestanding_module", False)
                    or getattr(self, "_runtime_port_module", False)
                    or getattr(self, "_generator_ctx_stack", ())):
                return self._emit_slot_call_object(expr, "method." + attr.name)
            return self._emit_slot_method_call(expr, "method." + attr.name)
        if isinstance(obj_ty0, (BytesType, ByteArrayType)) and attr.name in ("strip", "lstrip", "rstrip"):
            native = self._emit_owned_strip_method(expr)
            if native is not None:
                return native
        if isinstance(obj_ty0, ListType):
            native = self._maybe_emit_list_method(expr, obj_ty0)
            if native is not None:
                return native
        if isinstance(obj_ty0, TupleType):
            native = self._maybe_emit_tuple_method(expr)
            if native is not None:
                return native
        if isinstance(obj_ty0, DictType):
            native = self._maybe_emit_dict_method(expr, obj_ty0)
            if native is not None:
                return native
        if self._is_native_set_dyn(obj_ty0):
            # A set annotation admits a subclass instance, which holds its
            # items elsewhere: only a set built right here takes the kernels
            # untested. The runtime's add tests the receiver itself.
            built_here = isinstance(attr.obj, Call) and (
                attr.obj.is_set_literal
                or isinstance(attr.obj.func, Name) and attr.obj.func.ident == "set"
            )
            if attr.name == "add" or built_here or self._expr_looks_cpython(attr.obj):
                native = self._maybe_emit_set_method(expr)
            else:
                native = self._maybe_emit_set_method_via_dyn(expr)
            if native is not None:
                return native
        elif isinstance(obj_ty0, SetType) and not self._expr_looks_cpython(attr.obj):
            # frozenset: the dynamic set path, which keeps a frozenset's
            # mutators off the native kernels.
            native = self._maybe_emit_set_method_via_dyn(expr)
            if native is not None:
                return native
        if isinstance(obj_ty0, StrType):
            native = self._maybe_emit_str_method(expr)
            if native is not None:
                return native
        if (
            isinstance(obj_ty0, ComplexType)
            and attr.name == "conjugate"
            and not expr.args
            and not expr.kwargs
        ):
            # A rooted receiver and the NEW result published into the
            # consumer's root: repr(z.conjugate()) is an object operand.
            return self._emit_owned_operand_runtime_call(
                expr, "py_complex_conjugate", 1, operand_exprs=(attr.obj,),
            )
        if (
            isinstance(obj_ty0, DynType)
            and obj_ty0.name == "coroutine"
            and attr.name == "close"
            and not expr.args
            and not expr.kwargs
        ):
            # Keep the receiver owned through close and publish its actual
            # return value before checking errors or retiring that owner.
            return self._emit_owned_unary_runtime_call(expr, "py_coroutine_close")
        builtin_type_call = self._maybe_emit_builtin_type_method(expr)
        if builtin_type_call is not None:
            return builtin_type_call
        # A lexically proven virtual-thread builtin must lower to the native
        # scheduler even when its public Python facade is a compiled sibling.
        # That facade deliberately traps on host-only execution; generic
        # module alias dispatch would otherwise call its stub.
        native_virtual_thread_call = self._emit_native_virtual_thread_call(expr)
        if native_virtual_thread_call is not None:
            return native_virtual_thread_call
        native_module_alias_call = self._maybe_emit_native_module_alias_call(expr)
        if native_module_alias_call is not None:
            return native_module_alias_call
        native_os_call = self._emit_native_os_call(expr)
        if native_os_call is not None:
            return native_os_call
        native_platform_call = self._emit_native_platform_call(expr)
        if native_platform_call is not None:
            return native_platform_call
        native_builtin_module_call = self._emit_native_builtin_module_call(expr)
        if native_builtin_module_call is not None:
            return native_builtin_module_call
        native_math_call = self._emit_native_math_call(expr)
        if native_math_call is not None:
            return native_math_call
        native_gc_callbacks_method = self._emit_native_gc_callbacks_method(expr)
        if native_gc_callbacks_method is not None:
            return native_gc_callbacks_method
        native_gc_call = self._emit_native_gc_call(expr)
        if native_gc_call is not None:
            return native_gc_call
        native_weakref_call = self._emit_native_weakref_call(expr)
        if native_weakref_call is not None:
            return native_weakref_call
        native_asyncio_call = self._emit_native_asyncio_call(expr)
        if native_asyncio_call is not None:
            return native_asyncio_call
        native_threading_call = self._emit_native_threading_call(expr)
        if native_threading_call is not None:
            return native_threading_call
        native_shlex_call = self._emit_native_shlex_call(expr)
        if native_shlex_call is not None:
            return native_shlex_call
        native_os_environ_call = self._emit_native_os_environ_call(expr)
        if native_os_environ_call is not None:
            return native_os_environ_call
        native_sys_stream_call = self._emit_native_sys_stream_call(expr)
        if native_sys_stream_call is not None:
            return native_sys_stream_call
        native_open = self._emit_native_open_call(expr)
        if native_open is not None:
            return native_open
        native_file_method = self._emit_native_file_method(expr)
        if native_file_method is not None:
            return native_file_method
        native_fileinput_ctor = self._emit_native_fileinput_call(expr)
        if native_fileinput_ctor is not None:
            return native_fileinput_ctor
        native_fileinput_method = self._emit_native_fileinput_method(expr)
        if native_fileinput_method is not None:
            return native_fileinput_method
        native_sys_exit_call = self._emit_native_sys_exit_call(expr)
        if native_sys_exit_call is not None:
            return native_sys_exit_call
        native_os_path_call = self._emit_native_os_path_call(expr)
        if native_os_path_call is not None:
            return native_os_path_call
        if isinstance(attr.obj, Name):
            builtin_module = self._native_builtin_module_for_name(attr.obj.ident)
            if (
                builtin_module == "builtins"
                and attr.name == "int"
                and 1 <= len(expr.args) <= 2
            ):
                result = self._maybe_emit_int_builtin(expr)
                if result is not None:
                    return result
            if (
                builtin_module == "builtins"
                and attr.name == "str"
                and len(expr.args) == 1
                and not expr.kwargs
            ):
                return self._emit_str_builtin(expr)
            builtin_value = self._native_builtin_value_for_name(attr.obj.ident)
            if builtin_value == "os.path":
                return self._emit_cpy_method_call_src(
                    self._emit_cpy_attr(
                        self._emit_cpython_module_value("os"),
                        "path",
                    ),
                    attr.name,
                    expr.args,
                    kwargs=expr.kwargs,
                    operand_order=expr.operand_order,
                )

        compiled_builtin_call = self._maybe_emit_native_builtin_compiled_call(expr)
        if compiled_builtin_call is not None:
            return compiled_builtin_call

        # Case -1: ``<CPython value>.method(args)``.
        #
        # Chained access (``os.path.join``) lowers the inner attr chain
        # through ``_emit_attr``, which already routes through
        # ``py_cpy_getattr`` whenever the root is an imported module or
        # a CPython-flagged local. If the resulting SSA value lands in
        # ``_cpy_values``, dispatch the method call through libpython.
        if isinstance(attr.obj, Name):
            builtin_module = self._native_builtin_module_for_name(attr.obj.ident)
            if builtin_module is not None:
                if (
                    builtin_module == "builtins"
                    and attr.name == "int"
                    and 1 <= len(expr.args) <= 2
                ):
                    result = self._maybe_emit_int_builtin(expr)
                    if result is not None:
                        return result
                if builtin_module == "builtins" and self._builtin_function_wrapper(attr.name) is not None:
                    return self._emit_slot_call_object(expr, "builtins." + attr.name + ".call")
                if self._native_export_module_in_program(builtin_module):
                    # A callable that the module holds as a value: sys.__excepthook__(...).
                    return self._emit_slot_call_object(expr, builtin_module + "." + attr.name + ".call")
                return self._emit_cpy_method_call_src(
                    self._emit_cpython_module_value(builtin_module),
                    attr.name,
                    expr.args,
                    kwargs=expr.kwargs,
                    operand_order=expr.operand_order,
                )
            if self._cpy_env_flags.get(attr.obj.ident, False):
                if attr.name in _STR_METHOD_NATIVE:
                    native = self._maybe_emit_str_method_via_dyn(expr)
                    if native is not None:
                        return native
                return self._emit_cpy_method_call_src(
                    self._emit_expr(attr.obj),
                    attr.name,
                    expr.args,
                    kwargs=expr.kwargs,
                    operand_order=expr.operand_order,
                )
        # ``super(...)`` is recognised below (Case 0) before anything reads
        # its value: a receiver-type guess keyed on the method name
        # (``super().count()`` as ``str.count``) would evaluate builtin super.
        super_receiver = self._is_method_super_call(attr.obj)
        if (self.current_class is None and isinstance(attr.obj, Call)
                and isinstance(attr.obj.func, Name) and attr.obj.func.ident == "super"
                and len(attr.obj.args) == 2 and not attr.obj.kwargs
                and not builtin_call_is_rebound(self, attr.obj)
                and not self._iterator_builtin_is_shadowed("super")):
            # An explicit super(T, obj) also works outside a method. Read both
            # live operands rather than inferring a parent from the name T.
            operands = self._vector_super_operands(expr, attr.obj.args)
            if operands is not None:
                return self._emit_vector_super_call(expr, None, attr.obj.args, operands)
        if isinstance(attr.obj, Call) and not super_receiver:
            # A method call on a CPython-call RESULT (e.g.
            # ``numpy.arange(10).sum()``): the result is a real CPython object,
            # so the method must dispatch through libpython. The bare-``Attr``
            # branch above does not fire because the receiver is a ``Call``, and
            # the native fall-through below would use ``py_obj_getattr`` (pcc's
            # object model) on the real CPython object -> AttributeError. Detect
            # the cpy call STRUCTURALLY (callable is a CPython-module attribute)
            # so a non-matching ``Call`` receiver is not pre-emitted (avoids
            # double-evaluating/calling it in the native path); the cpy path
            # emits the receiver exactly once.
            cfunc = attr.obj.func
            if (
                isinstance(cfunc, Attr)
                and isinstance(cfunc.obj, Name)
                and self._cpy_env_flags.get(cfunc.obj.ident, False)
            ):
                return self._emit_cpy_method_call_src(
                    self._emit_expr(attr.obj),
                    attr.name,
                    expr.args,
                    kwargs=expr.kwargs,
                    operand_order=expr.operand_order,
                )
            call_receiver_hint = self._class_hint_for_expr(attr.obj)
            if (
                call_receiver_hint is None
                and isinstance(attr.obj.ty, DynType)
                and attr.name in _BYTES_METHOD_NATIVE
            ):
                native = self._maybe_emit_bytes_method_via_dyn(expr)
                if native is not None:
                    return native
            if (
                call_receiver_hint is None
                and isinstance(attr.obj.ty, DynType)
                and attr.name in _STR_METHOD_NATIVE
            ):
                native = self._maybe_emit_str_method_via_dyn(expr)
                if native is not None:
                    return native
        if (
            isinstance(attr.obj, (BinOp, Subscript, Call))
            and self._expr_looks_cpython(attr.obj)
        ):
            # A method call on a BINARY-OP, SUBSCRIPT, or (deep-chain) CALL result
            # that is itself a CPython value (e.g. ``(a + b).sum()``,
            # ``a[1:4].sum()``, or ``np.arange(4).reshape(2,2).sum()`` on numpy):
            # the binop (``py_cpy_binop``) / subscript / chained call yields a real
            # CPython object, so the method must dispatch through libpython. Detect
            # STRUCTURALLY (the receiver is cpy via ``_expr_looks_cpython``, which
            # recurses through BinOp operands, Subscript objects, and Call funcs)
            # so a non-cpy receiver is not pre-emitted; the cpy path emits the
            # receiver exactly once. The narrow Call-receiver branch above is a
            # fast path for the simple ``module.fn(...).method()`` shape and fires
            # first; this generalised branch additionally catches DEEPER chains
            # whose inner callable is itself a Call (where ``cfunc.obj`` is not a
            # Name). Inert in no-libpython (no CPython modules => never looks cpy
            # => bootstrap unaffected). Without this the native fall-through would
            # run ``py_obj_getattr`` (pcc's object model) on the real CPython
            # object -> AttributeError; the stored form ``c = a[1:4]; c.sum()``
            # already worked via the assignment's cpy-value tagging.
            return self._emit_cpy_method_call_src(
                self._emit_expr(attr.obj),
                attr.name,
                expr.args,
                kwargs=expr.kwargs,
                operand_order=expr.operand_order,
            )

        # Generator intrinsics. The ``send``/``throw``/``close`` names are
        # common user methods, so only short-circuit when inference marked the
        # receiver as a native generator. A generic DynType receiver must use
        # normal dynamic dispatch.
        gen_intrinsic_ok = (
            isinstance(attr.obj.ty, DynType) and attr.obj.ty.name == "generator"
        )
        gen_runtime_name = ""
        if (
            gen_intrinsic_ok
            and attr.name == "send"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            gen_runtime_name = "py_gen_send"
        elif (
            gen_intrinsic_ok
            and attr.name == "throw"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            gen_runtime_name = "py_gen_throw"
        elif (
            gen_intrinsic_ok
            and attr.name == "close"
            and not expr.args
            and not expr.kwargs
        ):
            gen_runtime_name = "py_gen_close"
        if gen_runtime_name:
            # These runtime producers return a NEW yield/return owner, or
            # NULL with TLS set. Keep the receiver and explicit argument in
            # independent roots, and publish the result before error checks
            # or lease release can park. close() can return the generator's
            # return value, so it has the same ownership boundary as send().
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            sink = self._slot_call_result_sink(expr)
            output = sink
            roots = []
            if output is None:
                output = self._new_slot_call_root(gen_runtime_name + ".result")
                roots.append(output)
            operands = []
            try:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                receiver = self._emit_slot_call_operand(attr.obj, gen_runtime_name + ".receiver")
                roots.append(receiver)
                operands.append(receiver)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                for argument_expr in expr.args:
                    argument = self._emit_slot_call_operand(argument_expr, gen_runtime_name + ".argument")
                    roots.append(argument)
                    operands.append(argument)
                    self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                    self._cpy_operand_cleanup_block = self._try_err_block
                self._slot_call_runtime_call(
                    gen_runtime_name, tuple(operands), result_slot=output, span=expr.span,
                )
                self._release_slot_call_roots(tuple(operands))
                if sink is None:
                    return self._take_slot_call_root(output)
                return self.builder.load(output, name=self._fresh("gen.result.current"))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy

        # Case 0: ``super().method(args)`` inside a method body.
        # Resolve the method by walking the current class's declared
        # bases. The ``self`` argument is forwarded unchanged.
        current_class = self.current_class
        if super_receiver:
            super_args = attr.obj.args
            from_class = current_class
            if len(super_args) == 2:
                from_expr = super_args[0]
                if not isinstance(from_expr, Name):
                    from_class = None
                else:
                    local_class_hints = getattr(self, "env_class_object_hint", {})
                    if from_expr.ident in local_class_hints:
                        from_class_name = local_class_hints[from_expr.ident]
                    elif from_expr.ident in self.env:
                        from_class_name = None
                    else:
                        from_class_name = self._resolve_class_alias(from_expr.ident)
                    from_class = self.class_lowering.classes.get(from_class_name)
            if (
                from_class is not None
                and attr.name == "__new__"
                and _super_new_is_type_new(self, from_class)
            ):
                # ``super().__new__(mcls, name, bases, ns, **kw)`` in a
                # metaclass subclass is ``type.__new__``.  Builtin ``type``
                # has no ClassInfo entry, so the ordinary super lookup below
                # cannot resolve it and historically returned NULL.  Route
                # the builtin base through the same native class constructor
                # used for an explicit ``type.__new__`` call, which records
                # ``mcls`` as the new class's metaclass.
                return self._emit_type_new_call(expr)
            if (from_class is not None and attr.name == "__new__"
                    and self._class_has_runtime_new_base(from_class)):
                return self._emit_runtime_super_new_slots(expr, from_class, super_args)
            if from_class is not None and attr.name == "__new__":
                # Follow a single-inheritance chain until either a user class
                # actually defines ``__new__`` or the chain reaches builtin
                # object.  Looking only at the immediate base made
                # ``class SingletonBase(Root): super().__new__(cls)`` return
                # NULL when Root did not override object.__new__; the later
                # class-attribute store then surfaced a misleading
                # AttributeError.  Keep multiple/foreign bases on the generic
                # super path because they require runtime C3 lookup.
                delegates_to_object = False
                candidate = from_class
                seen_super_new_classes: set[str] = set()
                while candidate is not None:
                    candidate_name = getattr(candidate, "name", "")
                    if candidate_name in seen_super_new_classes:
                        break
                    seen_super_new_classes.add(candidate_name)
                    base_names = self.class_lowering._class_declared_base_names(
                        candidate
                    )
                    if len(base_names) == 0 or base_names == ("object",):
                        delegates_to_object = True
                        break
                    if len(base_names) != 1:
                        break
                    base_name = base_names[0]
                    if base_name == "object":
                        delegates_to_object = True
                        break
                    base_info = self.class_lowering.classes.get(base_name)
                    if base_info is None:
                        # Another module's class, whose own ``__new__``
                        # only the run-time MRO shows.
                        return self._emit_runtime_super_new_slots(expr, from_class, super_args)
                    if "__new__" in base_info.methods:
                        break
                    candidate = base_info
                if delegates_to_object and len(expr.args) == 1 and not expr.kwargs:
                    # ``super().__new__(cls)`` for an ordinary Python class is
                    # builtin ``object.__new__``. ``object`` has no ClassInfo,
                    # so the generic foreign-super fallback below cannot
                    # resolve a callable and historically returned NULL. Use
                    # the same native allocator as normal class construction,
                    # preserving the runtime class argument for subclasses.
                    return self._emit_owned_operand_runtime_call(expr, "py_instance_new", 1)
                # ``__new__`` is a staticmethod without the decorator: the call
                # gives the class itself, and nothing is bound.
                return self._emit_runtime_super_new_slots(expr, from_class, super_args)
            if from_class is not None and attr.name == "__init__":
                declared_bases = self.class_lowering._class_declared_base_names(from_class)
                if len(declared_bases) > 1 and any(
                    base == "dict" or builtin_exc_tag_or_missing(base) >= 0
                    for base in declared_bases
                ):
                    # The class after this one in the receiver's MRO decides,
                    # and a builtin base among them answers from its own
                    # namespace: only the run-time lookup knows both.
                    return self._emit_dynamic_super_call(expr, attr.name, from_class, super_args)
            if (
                from_class is not None
                and from_class.dynamic_layout
                and attr.name != "__new__"
            ):
                # Its bases are run-time values: no compile-time parent.
                return self._emit_dynamic_super_call(expr, attr.name, from_class, super_args)
            if from_class is None and len(super_args) == 2 and attr.name != "__new__":
                return self._emit_dynamic_super_call(expr, attr.name, None, super_args)
            parent_info = (
                self._resolve_super_method(from_class, attr.name)
                if from_class is not None
                else None
            )
            if parent_info is not None and parent_info.method_kinds.get(attr.name) == "property_getter":
                # The call applies to what the inherited getter returns.
                return self._emit_dynamic_super_call(expr, attr.name, from_class, super_args)
            if parent_info is not None:
                current_method_kind = (
                    getattr(self, "current_method_kind", None) or "instance"
                )
                if (
                    getattr(self, "current_func_def", None) is not None
                    and self.current_func_def.name in current_class.method_kinds
                ):
                    current_method_kind = current_class.method_kinds.get(
                        self.current_func_def.name,
                        current_method_kind,
                    )
                receiver_param = self._super_receiver_param(current_class)
                receiver_name = receiver_param.name if receiver_param is not None else ""
                operands = (expr.args, expr.kwargs)
                parent_fd = self.class_lowering._find_method_def(parent_info.name, attr.name)
                skip_self = parent_info.method_kinds.get(attr.name, "instance") != "static"
                if self._has_unpacked_operands(expr.args, expr.kwargs):
                    operands = _literal_super_arguments(self, expr, parent_fd, skip_self)
                elif self._super_call_needs_runtime_binding(expr.args, expr.kwargs, parent_fd, skip_self):
                    operands = None
                method_fn = parent_info.methods[attr.name]
                kind = parent_info.method_kinds.get(attr.name, "instance")
                code = method_fn
                if kind == "instance":
                    code = self._published_method_entry(parent_info, attr.name, method_fn, parent_fd)
                if (operands is None or code is None or self._super_receiver_needs_runtime_check(
                        super_args, current_method_kind, receiver_name)
                        or self.class_lowering.method_name_is_closure(parent_info, attr.name)):
                    # CPython's supercheck decides from the receiver's value
                    # whether it is an instance or a class; a closure method's
                    # captures live in the object its class published.
                    # Dynamic packs also need the published signature.
                    # A missing **key can select a default, so reading every
                    # remaining parameter from the mapping is incorrect.
                    return self._emit_dynamic_super_call(
                        expr, attr.name, from_class, super_args, declared=(method_fn, parent_fd),
                    )
                span = getattr(expr, "span", None)
                # An explicit start class can differ from the __class__ cell
                # captured by a local method, even with the same receiver.
                method, method_self, recv_val = self._emit_super_method_operands(
                    super_args, attr.name, from_class, code, span,
                )
                receiver = recv_val
                owns_receiver = False
                if kind == "static":
                    receiver = None
                elif kind == "classmethod" and current_method_kind != "classmethod":
                    receiver = self.class_lowering.emit_super_start_class(recv_val)
                    owns_receiver = True
                    self._emit_post_call_err_check(span, release_on_error=(method, method_self))
                elif operand_can_lose_its_owner(
                        self, Name(span=span, ty=DynType(name="dyn"), ident=receiver_name), recv_val,
                        tuple(operands[0]) + tuple(value for _name, value in operands[1])):
                    receiver = self._gc_retain(recv_val, name=self._fresh("super.receiver.owner"))
                    owns_receiver = True
                return self._emit_super_method_call(
                    (method, method_self),
                    method_fn,
                    (receiver, owns_receiver),
                    parent_info,
                    attr.name,
                    operands[0],
                    kwargs=operands[1],
                    result_slot=self._slot_call_result_sink(expr),
                )
            if from_class is not None and attr.name not in ("__init__", "__new__"):
                # No compile-time class defines the name: resolve it in the
                # receiver's MRO when the call runs, as CPython does. The
                # runtime path evaluates the receiver once and raises
                # CPython's RuntimeError for a zero-argument super() in a
                # function without parameters.
                return self._emit_dynamic_super_call(expr, attr.name, from_class, super_args)
            if attr.name in ("__init__", "__new__"):
                if attr.name == "__init__":
                    base = self._foreign_super_initializer_base(from_class)
                    if (base == "type" and len(expr.args) in (1, 3) and not expr.kwargs
                            and not self._has_starred_unpack(expr.args)):
                        # type.__init__(cls, name, bases, ns) only checks
                        # its arity; the class is complete after __new__.
                        for argument in expr.args:
                            value = self._emit_as_object(argument)
                            self._gc_release_if_owned(value, argument)
                        return self._emit_none_literal()
                    if (base in ("object", "type", "dict", "BaseException")
                            or self._super_mro_is_runtime_complete(from_class)):
                        # Even a class with no explicit bases can precede a
                        # mixin in the receiver's MRO. Resolve zero-argument
                        # initializers there too, including object.__init__.
                        return self._emit_dynamic_super_call(expr, attr.name, from_class, super_args)
                elif from_class is not None or len(super_args) == 2:
                    # A base or an origin that compiling cannot name.
                    return self._emit_runtime_super_new_slots(expr, from_class, super_args)
                raise L1CodegenError(
                    "native super()." + attr.name
                    + " has no implemented initializer for this foreign base"
                )

        # Case 1: ``self.method(...)`` inside a method body of the
        # currently-lowered class. Try the method on the class itself,
        # then walk the declared bases.
        if (
            current_class is not None
            and _method_is_name(attr.obj)
            and _method_ident(attr.obj) == "self"
        ):
            receiver_class_name = self._self_receiver_class_name()
            if receiver_class_name is None:
                receiver_class_name = current_class.name
            method_info = self._resolve_method_mro(receiver_class_name, attr.name)
            if method_info is not None:
                if attr.name not in method_info.methods:
                    return self._emit_overridden_method_call(
                        attr.obj,
                        attr.name,
                        expr.args,
                        expr.kwargs,
                        expr.span,
                        call_expr=expr,
                    )
                receiver_info = self.class_lowering.classes.get(
                    receiver_class_name
                )
                # This body is emitted once and shared by ``current_class``
                # and every subclass that inherits it, so the runtime
                # receiver is any class in that subtree -- not just the one
                # inference pinned to ``self``.  ``_SHA256.hexdigest`` was
                # lowered with ``self`` inferred as ``_SHA224`` (which
                # inherits it), passed the override check because nothing
                # derives from ``_SHA224``, and emitted a direct
                # ``bl _SHA224.digest``.  A ``_SHA256`` receiver then ran it
                # and got a 28-byte digest where 32 was due -- silently, and
                # for every caller of ``hashlib.sha256(...).hexdigest()``.
                # Direct dispatch is sound only when every class the body can
                # run under resolves the name to the same function.
                override_roots = [receiver_info]
                if current_class is not None and current_class is not receiver_info:
                    override_roots.append(current_class)
                if any(
                    root is not None
                    and self.class_lowering.method_overridden_by_subclass(
                        root, attr.name
                    )
                    for root in override_roots
                ):
                    return self._emit_overridden_method_call(
                        attr.obj,
                        attr.name,
                        expr.args,
                        expr.kwargs,
                        expr.span,
                        call_expr=expr,
                    )
                if current_class is not None and current_class is not receiver_info:
                    lexical_info = self._resolve_method_mro(
                        current_class.name, attr.name
                    )
                    if lexical_info is not method_info:
                        return self._emit_overridden_method_call(
                            attr.obj,
                            attr.name,
                            expr.args,
                            expr.kwargs,
                            expr.span,
                            call_expr=expr,
                        )
                if self.class_lowering.method_name_is_closure(method_info, attr.name):
                    return self._emit_closure_method_call(
                        attr.obj, attr.name, expr.args, expr.kwargs, expr.span, expr,
                    )
                # Every subclass of either class takes this method.
                shared = self._resolve_method_mro(current_class.name, attr.name) is method_info
                checked = self._maybe_emit_self_method_call(
                    expr, method_info, current_class if shared else receiver_info)
                if checked is not None:
                    return checked
                kind = method_info.method_kinds.get(attr.name, "instance")
                if kind == "static":
                    # ``self.static_method(args)`` — Python lets you
                    # call staticmethods via the instance; drop the
                    # self receiver and dispatch as a plain class call.
                    method_fn = method_info.methods[attr.name]
                    return self._emit_static_method_call(
                        method_fn,
                        method_info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                    )
                if kind == "classmethod":
                    # A classmethod reached through ``self`` binds to the
                    # receiver's class (``type(self)``), or to the receiver
                    # itself inside a classmethod.
                    current_kind = getattr(self, "current_method_kind", None) or "instance"
                    if (
                        getattr(self, "current_func_def", None) is not None
                        and self.current_func_def.name in current_class.method_kinds
                    ):
                        current_kind = current_class.method_kinds.get(
                            self.current_func_def.name, current_kind,
                        )
                    receiver = self._emit_expr(attr.obj)
                    cls_ptr = self.class_lowering.emit_super_start_class(
                        receiver, current_kind == "classmethod",
                    )
                    self._emit_post_call_err_check(getattr(expr, "span", None))
                    method_fn = method_info.methods[attr.name]
                    return self._emit_direct_method_call(
                        method_fn,
                        cls_ptr,
                        method_info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                    )
                self_val = self._emit_direct_method_receiver(attr.obj, method_info, attr.name)
                method_fn = method_info.methods[attr.name]
                try:
                    return self._emit_direct_method_call(
                        method_fn,
                        self_val,
                        method_info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                        receiver_expr=attr.obj,
                    )
                except L1CodegenError as e:
                    if "too many positional args" not in str(e):
                        raise
                    return self._emit_static_method_call(
                        method_fn,
                        method_info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                    )

        # Case 1b: ``cls.method(...)``. In a classmethod ``cls`` is the class
        # the call came through, often a subclass of the one with this body,
        # and a classmethod called on it receives that same class. Any other
        # ``cls``, such as the receiver of a metaclass method, is a value like
        # any other, and a plain function read from a class is not bound.
        if (
            current_class is not None
            and _method_is_name(attr.obj)
            and _method_ident(attr.obj) == "cls"
        ):
            method_info = self._resolve_method_mro(current_class.name, attr.name)
            if method_info is not None:
                kind = method_info.method_kinds.get(attr.name, "instance")
                if (kind not in ("static", "classmethod")
                        or not self._cls_is_the_receiving_class(current_class)
                        or self.class_lowering.method_overridden_by_subclass(current_class, attr.name)):
                    return self._emit_callable_attribute_call(
                        attr.obj,
                        attr.name,
                        expr.args,
                        expr.kwargs,
                        expr.span,
                        call_expr=expr,
                    )
                checked = self._maybe_emit_self_method_call(expr, method_info, current_class)
                if checked is not None:
                    return checked
                method_fn = method_info.methods[attr.name]
                if kind == "static":
                    return self._emit_static_method_call(
                        method_fn,
                        method_info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                    )
                return self._emit_direct_method_call(
                    method_fn,
                    self._emit_direct_method_receiver(attr.obj, method_info, attr.name),
                    method_info,
                    attr.name,
                    expr.args,
                    kwargs=expr.kwargs,
                    park_expr=expr,
                    receiver_expr=attr.obj,
                )

        # Case 2: ``ClassName.method(...)`` — direct static/classmethod
        # dispatch on a bare class reference (no instance).
        obj_ident = _method_ident(attr.obj)
        if _method_is_name(attr.obj) and self._names_class(obj_ident):
            class_info = self.class_lowering.classes[obj_ident]
            info = self._resolve_method_mro(obj_ident, attr.name)
            if (info is not None and self.class_lowering.method_name_assigned_in_module(attr.name)
                    and not self._method_keeps_low_level_abi(info, attr.name)):
                # ``C.made = other`` or ``setattr(C, "made", other)`` can have
                # replaced the method: call what the class holds now.
                return self._emit_callable_attribute_call(
                    attr.obj, attr.name, expr.args, expr.kwargs, expr.span, call_expr=expr,
                )
            class_attr_known = (
                self.class_lowering.lookup_class_attr(class_info, attr.name) is not None
            )
            class_attr_state = getattr(
                self,
                "_class_attr_runtime_state",
                {},
            ).get((class_info.name, attr.name))
            class_attr_runtime_candidate = (
                class_attr_known
                or class_attr_state == "live"
                or class_attr_state == "unknown"
                or class_attr_state == "deleted"
            )
            if (
                class_attr_runtime_candidate
                and info is not None
                and attr.name in info.methods
            ):
                callable_obj = self._emit_attr(attr)
                kwdict_unpack = self._split_starstar_kwargs_unpack(expr.args)
                arg_exprs = expr.args
                kwargs_expr = None
                if kwdict_unpack is not None:
                    arg_exprs, kwargs_expr = kwdict_unpack
                args_tuple = self._emit_dynamic_call_args_tuple(arg_exprs)
                kwargs_obj = self._emit_dynamic_call_kwargs_object(
                    expr.kwargs,
                    kwargs_expr,
                    expr.span,
                )
                result = self.builder.call(
                    self.runtime["py_obj_call"],
                    [callable_obj, args_tuple, kwargs_obj],
                    name=self._fresh(f"callable.attr.{attr.name}.call"),
                )
                self._gc_release(args_tuple)
                if expr.kwargs:
                    self._gc_release(kwargs_obj)
                self._gc_release(callable_obj)
                self._emit_post_call_err_check(expr.span)
                return result
            if class_attr_runtime_candidate:
                return self._emit_callable_attribute_call(
                    attr.obj,
                    attr.name,
                    expr.args,
                    expr.kwargs,
                    expr.span,
                    call_expr=expr,
                )
            call_receiver = None
            # ``__new__`` is a static method: the class's MRO ends with
            # object's, before the metaclass, and its class is an argument.
            if info is None and attr.name != "__new__":
                metaclass_name = getattr(class_info, "metaclass_name", None)
                if metaclass_name is not None:
                    meta_info = self.class_lowering.classes.get(metaclass_name)
                    if meta_info is not None and attr.name in meta_info.methods:
                        info = meta_info
                        call_receiver = self._emit_class_receiver(class_info)
            if info is not None:
                kind = info.method_kinds.get(attr.name, "instance")
                if kind == "static":
                    method_fn = info.methods[attr.name]
                    return self._emit_static_method_call(
                        method_fn,
                        info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                    )
                if kind == "classmethod":
                    if call_receiver is not None:
                        cls_ptr = call_receiver
                    else:
                        cls_ptr = self._emit_class_receiver(class_info)
                    method_fn = info.methods[attr.name]
                    return self._emit_direct_method_call(
                        method_fn,
                        cls_ptr,
                        info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                    )
                # Explicit base-class instance dispatch such as
                # ``Base.method(self, ...)`` should pass the caller's
                # explicit receiver as the first positional argument.
                method_fn = info.methods[attr.name]
                if call_receiver is not None:
                    return self._emit_direct_method_call(
                        method_fn,
                        call_receiver,
                        info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                    )
                return self._emit_static_method_call(
                    method_fn,
                    info,
                    attr.name,
                    expr.args,
                    kwargs=expr.kwargs,
                    park_expr=expr,
                )
            # ``KnownClass.method(...)`` where the method is not resolvable
            # on the natively-known MRO (e.g. the base class is
            # CPython-backed, as in numpy's ``GnuFCompiler(FCompiler)``).
            # The receiver is a CLASS object, so the name-scan instance
            # fallbacks below must not run — they would match an unrelated
            # same-named method and pass the class as ``self``. Dispatch
            # dynamically instead: getattr on the class object, then call
            # with all explicit args (CPython unbound-call semantics).
            extern_ret = self._maybe_emit_class_lowering_extern_method(expr)
            if extern_ret is not None:
                return extern_ret
            return self._emit_callable_attribute_call(
                attr.obj,
                attr.name,
                expr.args,
                expr.kwargs,
                expr.span,
                call_expr=expr,
            )

        native_external = self._maybe_emit_class_lowering_extern_method(expr)
        if native_external is not None:
            return native_external

        if isinstance(attr.obj, Attr):
            class_export = self._native_module_expr_export_info(
                attr.obj.obj,
                attr.obj.name,
            )
            if (
                class_export is not None
                and isinstance(class_export[1], dict)
                and class_export[1].get("kind") == "class"
            ):
                receiver_hint = self._class_hint_for_expr(attr.obj)
                if receiver_hint is not None:
                    info = self._resolve_method_mro(receiver_hint, attr.name)
                    if info is not None and attr.name in info.methods:
                        kind = info.method_kinds.get(attr.name, "instance")
                        method_fn = info.methods[attr.name]
                        if kind == "static":
                            return self._emit_static_method_call(
                                method_fn,
                                info,
                                attr.name,
                                expr.args,
                                kwargs=expr.kwargs,
                                park_expr=expr,
                            )
                        if kind == "classmethod":
                            cls_ptr = self._emit_class_receiver(info)
                            return self._emit_direct_method_call(
                                method_fn,
                                cls_ptr,
                                info,
                                attr.name,
                                expr.args,
                                kwargs=expr.kwargs,
                                park_expr=expr,
                            )
                        return self._emit_static_method_call(
                            method_fn,
                            info,
                            attr.name,
                            expr.args,
                            kwargs=expr.kwargs,
                            park_expr=expr,
                        )

        # A name bound to a class object (``Alias = MyClass``, or a local
        # ``cls = MyClass``) is not an instance, although inference gives it
        # the class's type. Its attribute is the class's own, looked up when
        # the call runs: ``Alias.method(obj)`` passes ``obj`` itself.
        if isinstance(attr.obj, Name) and self._name_holds_class_object(attr.obj.ident):
            return self._emit_method_call_fallback(expr, attr)

        # Case 3: ``other_obj.method(...)`` — first try the class hint
        # recorded at assignment time, walking up the MRO of that
        # class for the first definition of the method. Fall back to
        # the first class in the module that declares the method so
        # single-class programs keep working when the hint is missing.
        if isinstance(attr.obj, Name):
            hint = self.env_class_hint.get(attr.obj.ident)
            if hint is not None:
                info = self._resolve_method_mro(hint, attr.name)
                if info is not None:
                    if attr.name not in info.methods:
                        return self._emit_callable_attribute_call(
                            attr.obj,
                            attr.name,
                            expr.args,
                            expr.kwargs,
                            expr.span,
                            call_expr=expr,
                        )
                    receiver_info = self.class_lowering.classes.get(hint)
                    if (
                        receiver_info is not None
                        and self.class_lowering.method_overridden_by_subclass(
                            receiver_info, attr.name
                        )
                    ):
                        return self._emit_callable_attribute_call(
                            attr.obj,
                            attr.name,
                            expr.args,
                            expr.kwargs,
                            expr.span,
                            call_expr=expr,
                        )
                    kind = info.method_kinds.get(attr.name, "instance")
                    if kind == "static":
                        method_fn = info.methods[attr.name]
                        return self._emit_static_method_call(
                            method_fn,
                            info,
                            attr.name,
                            expr.args,
                            kwargs=expr.kwargs,
                            park_expr=expr,
                        )
                    obj_val = self._emit_direct_method_receiver(attr.obj, info, attr.name)
                    receiver_expr = attr.obj
                    if kind == "classmethod":
                        # The classmethod binds the receiver's class, not the base
                        # that defines it; an instance the receiver expression
                        # created is released here, not passed on.
                        if self._method_receiver_is_owned(attr.obj, obj_val):
                            self._gc_release(obj_val)
                        receiver_expr = None
                        bound_info = info if receiver_info is None else receiver_info
                        obj_val = self._emit_class_receiver(bound_info)
                    method_fn = info.methods[attr.name]
                    return self._emit_direct_method_call(
                        method_fn,
                        obj_val,
                        info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                        receiver_expr=receiver_expr,
                    )
                class_info = self.class_lowering.classes.get(hint)
                if class_info is not None and self._class_attr_needs_runtime_lookup(
                    class_info, attr.name
                ):
                    return self._emit_callable_attribute_call(
                        attr.obj,
                        attr.name,
                        expr.args,
                        expr.kwargs,
                        expr.span,
                        call_expr=expr,
                    )

        receiver_hint = self._class_hint_for_expr(attr.obj)
        if receiver_hint is not None:
            info = self._resolve_method_mro(receiver_hint, attr.name)
            if info is not None:
                if attr.name not in info.methods:
                    return self._emit_callable_attribute_call(
                        attr.obj,
                        attr.name,
                        expr.args,
                        expr.kwargs,
                        expr.span,
                        call_expr=expr,
                    )
                receiver_info = self.class_lowering.classes.get(receiver_hint)
                if (
                    receiver_info is not None
                    and self.class_lowering.method_overridden_by_subclass(
                        receiver_info, attr.name
                    )
                ):
                    return self._emit_callable_attribute_call(
                        attr.obj,
                        attr.name,
                        expr.args,
                        expr.kwargs,
                        expr.span,
                        call_expr=expr,
                    )
                kind = info.method_kinds.get(attr.name, "instance")
                if kind == "static":
                    # Attribute evaluation still runs for a static method,
                    # but the resulting instance is not a bound argument.
                    receiver = self._emit_expr(attr.obj)
                    if self._method_receiver_is_owned(attr.obj, receiver):
                        self._gc_release(receiver)
                    method_fn = info.methods[attr.name]
                    return self._emit_static_method_call(
                        method_fn,
                        info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                    )
                obj_val = self._emit_direct_method_receiver(attr.obj, info, attr.name)
                receiver_expr = attr.obj
                if kind == "classmethod":
                    # The classmethod binds the receiver's class, not the base
                    # that defines it; an instance the receiver expression
                    # created is released here, not passed on.
                    if self._method_receiver_is_owned(attr.obj, obj_val):
                        self._gc_release(obj_val)
                    receiver_expr = None
                    bound_info = info if receiver_info is None else receiver_info
                    obj_val = self._emit_class_receiver(bound_info)
                method_fn = info.methods[attr.name]
                return self._emit_direct_method_call(
                    method_fn,
                    obj_val,
                    info,
                    attr.name,
                    expr.args,
                    kwargs=expr.kwargs,
                    park_expr=expr,
                    receiver_expr=receiver_expr,
                )
            class_info = self.class_lowering.classes.get(receiver_hint)
            if class_info is not None:
                # No class in the receiver's MRO declares the method, so it
                # is looked up on the receiver's run-time type (a subclass,
                # object's namespace, __getattr__), as CPython does. Another
                # class that happens to declare the name is not this
                # receiver's method.
                return self._emit_callable_attribute_call(
                    attr.obj,
                    attr.name,
                    expr.args,
                    expr.kwargs,
                    expr.span,
                    call_expr=expr,
                )

        if isinstance(attr.obj, Name):
            # Last closed-world fallback: any class declaring the method.
            # Keep this after receiver_hint so typed loop variables like
            # ``for gv in self._globals: gv.render()`` dispatch to the
            # receiver's class instead of the first same-named method found.
            # Guard: if the receiver has a known primitive shape
            # (set/list/dict/str/...) the dispatch above already handled
            # it (or returned None on purpose). Falling through to "any
            # class with that method name" would let an unrelated
            # registered class (e.g. ``ir.IRBuilder.add``) shadow the
            # primitive's method, which is wrong now that more
            # cross-module classes are exported.
            receiver_is_unhinted_module_global = (
                attr.obj.ident in getattr(self, "_module_globals", {})
                and self.env_class_hint.get(attr.obj.ident) is None
                and attr.obj.ident not in self.class_lowering.classes
            )
            receiver_is_module_alias = (
                attr.obj.ident in getattr(self, "_native_module_aliases", {})
                or attr.obj.ident in getattr(self, "_native_module_object_aliases", {})
                or self._native_builtin_module_for_name(attr.obj.ident) is not None
            )
            obj_ty_for_guard = attr.obj.ty
            # A container receiver's method never belongs to a user class, even
            # when exactly one class defines a method of that name: ``s.clear()``
            # on a set called ``Bag.clear`` with the set as ``self``.  Scalar
            # and None types stay out of this list: a global initialised to
            # None and rebound later still infers as NoneType, and its method
            # calls resolve through the unique class (the self-hosted backend's
            # instruction-record buffer is one such receiver).
            if isinstance(
                obj_ty_for_guard,
                (
                    ListType,
                    DictType,
                    TupleType,
                    StrType,
                    BytesType,
                    ByteArrayType,
                    MemoryViewType,
                    SetType,
                ),
            ):
                obj_ty_for_guard = None
            elif isinstance(obj_ty_for_guard, DynType) and (
                attr.name in _DYN_LIST_METHOD_NATIVE
                or attr.name in _DYN_DICT_METHOD_NATIVE
                or attr.name in _DYN_SET_METHOD_NATIVE
                or attr.name in _STR_METHOD_NATIVE
            ):
                obj_ty_for_guard = None
            elif isinstance(obj_ty_for_guard, DynType) and obj_ty_for_guard.name in (
                "set",
                "frozenset",
            ):
                obj_ty_for_guard = None
            elif isinstance(obj_ty_for_guard, DynType):
                obj_ty_for_guard = None
            elif receiver_hint is None and _class_type_like(obj_ty_for_guard) is not None:
                # The receiver's static type names a class this module does
                # not lower, such as an imported class in a one-module
                # library compile. Another class declaring the same method
                # name is not its class; the attribute is looked up on the
                # receiver's run-time type.
                return self._emit_callable_attribute_call(
                    attr.obj,
                    attr.name,
                    expr.args,
                    expr.kwargs,
                    expr.span,
                    call_expr=expr,
                )
            else:
                obj_ty_for_guard = "ok"
            if (
                obj_ty_for_guard is not None
                and not receiver_is_unhinted_module_global
                and not receiver_is_module_alias
            ):
                candidate_info = None
                candidate_count = 0
                for info in self.class_lowering.classes.values():
                    if attr.name in info.methods:
                        candidate_info = info
                        candidate_count += 1
                        if candidate_count > 1:
                            break
                if candidate_count > 1 or (
                    candidate_info is not None
                    and isinstance(attr.obj.ty, (IntType, FloatType, BoolType))
                    and _class_derives_from_builtin(
                        self.class_lowering.classes,
                        candidate_info,
                        _NUMERIC_BUILTIN_BASES,
                    )
                ):
                    # An int or float receiver is an instance of a numeric
                    # subclass only when its run-time type says so: an exact
                    # 3 answers ``bit_length`` from int, not from the one
                    # subclass that redefines it.
                    return self._emit_callable_attribute_call(
                        attr.obj,
                        attr.name,
                        expr.args,
                        expr.kwargs,
                        expr.span,
                        call_expr=expr,
                    )
                if candidate_info is not None:
                    kind = candidate_info.method_kinds.get(
                        attr.name, "instance"
                    )
                    checked = self._maybe_emit_checked_method_call(expr, candidate_info)
                    if checked is not None:
                        return checked
                    if kind == "static":
                        method_fn = candidate_info.methods[attr.name]
                        return self._emit_static_method_call(
                            method_fn,
                            candidate_info,
                            attr.name,
                            expr.args,
                            kwargs=expr.kwargs,
                            park_expr=expr,
                        )
                    obj_val = self._emit_direct_method_receiver(attr.obj, candidate_info, attr.name)
                    receiver_expr = attr.obj
                    if kind == "classmethod":
                        # The classmethod binds the class; an instance the receiver
                        # expression created is released here, not passed on.
                        if self._method_receiver_is_owned(attr.obj, obj_val):
                            self._gc_release(obj_val)
                        receiver_expr = None
                        obj_val = self._emit_class_receiver(candidate_info)
                    method_fn = candidate_info.methods[attr.name]
                    return self._emit_direct_method_call(
                        method_fn,
                        obj_val,
                        candidate_info,
                        attr.name,
                        expr.args,
                        kwargs=expr.kwargs,
                        park_expr=expr,
                        receiver_expr=receiver_expr,
                    )

        return self._emit_method_call_fallback(expr, attr)

    def _super_mro_is_runtime_complete(self, info):
        """Whether a super() lookup at run time finds every initializer
        that a base of ``info`` has.

        The class statement builds the MRO from user classes, imported ones
        and markers such as abc.ABC and Generic. list, dict, set, the three
        descriptor classes and the builtin exceptions answer from their
        native namespaces. The other builtin classes inherit object's
        initializer, all but bytearray: a lookup would pass over its own.
        """
        if info is None:
            return False
        seen = set()
        pending = [info]
        while pending:
            current = pending.pop()
            if current.name in seen:
                continue
            seen.add(current.name)
            for name in self.class_lowering._class_declared_base_names(current):
                name = self._resolve_class_alias(name)
                parent = self.class_lowering.classes.get(name)
                if parent is not None:
                    pending.append(parent)
                elif name == "bytearray":
                    return False
        return True

    def _foreign_super_initializer_base(self, info):
        """Identify a foreign terminal base, never infer it from call syntax.

        Native class metadata omits builtin bases. A single-inheritance chain
        is unambiguous here; mixed foreign MROs require a runtime builtin-base
        descriptor and must not silently acquire exception semantics.
        """
        seen = set()
        while info is not None and info.name not in seen:
            seen.add(info.name)
            names = self.class_lowering._class_declared_base_names(info)
            bases = getattr(info, "bases_ast", ())
            if len(bases) == 1 and self.class_lowering._abc_marker(bases[0]) == "abc.ABCMeta":
                # ABCMeta defines no __init__ of its own.
                return "type"
            if not names:
                if bases:
                    return None
                return "object"
            if len(names) != 1:
                return None
            name = self._resolve_class_alias(names[0])
            parent = self.class_lowering.classes.get(name)
            if parent is not None:
                info = parent
                continue
            if name == "dict" or name == "object":
                return name
            if name == "type" and not self._iterator_builtin_is_shadowed(name):
                return name
            if builtin_exc_tag_or_missing(name) >= 0:
                return "BaseException"
            return None
        return None

    def _name_holds_class_object(self, ident) -> bool:
        """Whether ``ident`` names a class object other than a class
        statement's own name, which ``ClassName.method(...)`` handles."""
        if self._names_class(ident):
            return False
        if getattr(self, "env_class_object_hint", {}).get(ident) is not None:
            return True
        if self.current_func_def is not None and ident in self.env:
            return False
        return self._resolve_class_alias(ident) in self.class_lowering.classes

    def _is_method_super_call(self, expr) -> bool:
        """Whether ``expr`` is ``super()`` or ``super(T, obj)`` in a method."""
        return (
            self.current_class is not None
            and isinstance(expr, Call)
            and isinstance(expr.func, Name)
            and expr.func.ident == "super"
            and not builtin_call_is_rebound(self, expr)
            and len(expr.args) in (0, 2)
            and not expr.kwargs
        )

    def _super_receiver_param(self, from_class):
        """The parameter zero-argument ``super()`` takes its receiver from.

        CPython uses the frame's first positional parameter; a function with
        none raises ``RuntimeError("super(): no arguments")``. A closure
        method's trailing capture parameters are not source parameters.
        """
        fd = getattr(self, "current_func_def", None)
        if fd is None:
            return None
        captures = ()
        if from_class is not None:
            captures, _sources = self.class_lowering.local_method_captures(from_class.name, fd)
        for arg in fd.args:
            if arg.name and arg.kind in ("pos", "pos_only") and arg.name not in captures:
                return arg
        return None

    def _super_receiver_expr(self, name, span, kept=False):
        """What zero-argument ``super()`` takes from the parameter ``name``: its
        value now. A parameter that a nested function captures is a cell."""
        if name in closure_boxed_parameters(self, self.current_func_def):
            return receiver_cell_read(name, span, kept)
        return Name(span=span, ty=DynType(name="dyn"), ident=name)

    def _super_receiver_needs_runtime_check(self, super_args, method_kind, receiver_name):
        """Whether only the receiver's run-time value decides its role.

        The direct path knows that an instance method's receiver is an
        instance and a classmethod's is a class. A staticmethod parameter or
        an arbitrary ``super(T, expr)`` operand can hold either, which
        CPython's supercheck tells apart when the call runs. So can a
        captured parameter, which another function can assign.
        """
        if (not receiver_name or method_kind == "static"
                or receiver_name in closure_boxed_parameters(self, self.current_func_def)):
            return True
        if len(super_args) == 2:
            receiver = super_args[1]
            return not (isinstance(receiver, Name) and receiver.ident == receiver_name)
        return False

    def _emit_super_object(self, expr):
        """``super(...)`` kept as a value, such as ``parent = super(T, self)``."""
        sources = expr.args
        if not sources:
            receiver_param = self._super_receiver_param(self.current_class)
            if receiver_param is None or self.current_class is None:
                message = "super(): no arguments" if receiver_param is None else "super(): __class__ cell not found"
                self._emit_builtin_exception_and_branch("RuntimeError", message, expr.span)
                return self._emit_none_literal()
            sources = (self.class_lowering.defining_class_expr(expr.span),
                       self._super_receiver_expr(receiver_param.name, expr.span, kept=True))
        elif len(sources) == 1:
            # An explicit class alone leaves super unbound, even in a method.
            sources = (sources[0], NoneLit(span=expr.span, ty=NoneType(name="None")))
        return self._emit_owned_operand_runtime_call(expr, "py_super_new", 2, operand_exprs=sources)

    def _emit_super_bound_attribute(self, super_args, attr_name, from_class, span):
        """``super(...).name``: CPython's super lookup and binding, a NEW ref.

        Returns None after emitting ``RuntimeError("super(): no arguments")``
        for a zero-argument ``super()`` without a positional parameter.
        """
        operands = self._emit_super_operands(super_args, from_class, span)
        if operands is None:
            return None
        from_val, recv_val, owned = operands
        return self._call_releasing_operands(
            "py_super_getattr",
            (ir.Constant(_CSTR, None), from_val, recv_val, self._super_attr_name_ptr(attr_name)),
            owned, span, name="super.attr." + attr_name,
        )

    def _emit_super_method_operands(self, super_args, attr_name, from_class, code, span):
        """What ``super(...).name(...)`` calls: ``(method, self, receiver)``.

        ``method`` and ``self`` are NEW references. ``self`` is NULL when the
        attribute is already bound, and ``method`` is NULL when it is the one
        whose compiled entry is ``code`` (None to always load it). Returns
        None as _emit_super_bound_attribute does.
        """
        operands = self._emit_super_operands(super_args, from_class, span)
        if operands is None:
            return None
        from_val, recv_val, owned = operands
        out_self = self._alloca_in_entry(_CSTR, name=self._fresh("super.self.slot"), init_null=True)
        method = self._call_releasing_operands(
            "py_super_method",
            (
                from_val, recv_val, self._super_attr_name_ptr(attr_name),
                ir.Constant(_CSTR, None) if code is None else self.builder.bitcast(code, _CSTR),
                out_self,
            ),
            owned, span, name="super.method." + attr_name,
        )
        return method, self.builder.load(out_self, name=self._fresh("super.self")), recv_val

    def _super_attr_name_ptr(self, attr_name):
        """The run-time name: mangled in the lexical class, as CPython compiles it."""
        if self.current_class is not None:
            attr_name = self.class_lowering.mangle_private_attr_name(self.current_class, attr_name)
        return self._attr_name_ptr(attr_name)

    def _emit_super_operands(self, super_args, from_class, span):
        """The class and receiver of ``super(...)``, with the operands to
        release after the lookup; None when ``super()`` has no receiver."""
        if len(super_args) == 2:
            from_val = self._emit_as_object(super_args[0])
            recv_val = self._emit_as_object(super_args[1])
            return from_val, recv_val, ((from_val, super_args[0]), (recv_val, super_args[1]))
        receiver_param = self._super_receiver_param(from_class)
        if receiver_param is None:
            self._emit_builtin_exception_and_branch("RuntimeError", "super(): no arguments", span)
            return None
        if self.env.get(receiver_param.name) is None:
            raise L1CodegenError(
                "super() receiver " + receiver_param.name + " is not bound in "
                + self.current_func_def.name
            )
        receiver = self._super_receiver_expr(receiver_param.name, span)
        if not isinstance(receiver, Name):
            recv_val = self._emit_as_object(receiver)
            from_val, owned_from = self._emit_releasing_on_error(
                ((recv_val, True),), "super.receiver",
                lambda: self.class_lowering.emit_defining_class(from_class, span),
            )
            if owned_from:
                self._note_owned_object_value(from_val)
                return from_val, recv_val, ((from_val, None), (recv_val, receiver))
            return from_val, recv_val, ((recv_val, receiver),)
        recv_val = self._emit_name(receiver)
        from_val, owned_from = self.class_lowering.emit_defining_class(from_class, span)
        if not owned_from:
            # A module-scope class's cell is borrowed: releasing it here
            # dropped the class once per super() call until it was freed.
            return from_val, recv_val, ()
        self._note_owned_object_value(from_val)
        return from_val, recv_val, ((from_val, None),)

    def _emit_super_attribute_value(self, expr):
        """``super(...).name`` read as a value: the bound attribute."""
        from_class = self.current_class
        bound = self._emit_super_bound_attribute(expr.obj.args, expr.name, from_class, expr.span)
        if bound is None:
            return self._emit_none_literal()
        if isinstance(expr.ty, (IntType, FloatType, BoolType)):
            scalar = marshal.marshal_from_object(
                self.builder, self.module, self.runtime, bound, expr.ty,
            )
            self._gc_release(bound, self._release_context_label("super.attr." + expr.name))
            return scalar
        self._note_owned_dynamic_call_value(bound)
        return bound

    def _vector_super_operands(self, expr, super_args):
        """Choose named slots, a deferred positional pack or positional slots."""
        # super_getattro answers these attributes on the proxy itself.
        if (expr.func.name in ("__class__", "__thisclass__", "__self__", "__self_class__")
                or len(expr.args) > 8
                or getattr(self, "_generator_ctx_stack", ()) or getattr(self, "_async_body_depth", 0)
                or self._has_unpacked_operands(super_args, ())
                or any(self._expr_returns_unsafe_raw_pointer(item) or self._expr_looks_cpython(item)
                       for item in super_args)):
            return None
        if expr.kwargs or self._has_starstar_unpack(expr.args, ()):
            positional, keywords = self._slot_call_split_operands(expr)
            deferred = self._slot_call_deferred_star(positional)
            if deferred is not None and keywords:
                operands = (deferred,) + tuple(value for _, value in keywords)
                if any(self._expr_returns_unsafe_raw_pointer(item) or self._expr_looks_cpython(item)
                       for item in operands):
                    return None
                return positional, keywords, None
            planned = self._checked_keyword_sources(positional, keywords, allow_explicit=True)
            if planned is not None:
                return planned
            # Several ** operands, or a * among other arguments.
            operands = tuple(self._slot_call_deferred_star((item,)) or item for item in positional)
            operands += tuple(value for _, value in keywords)
            if any(self._expr_returns_unsafe_raw_pointer(item) or self._expr_looks_cpython(item)
                   for item in operands):
                return None
            return positional, keywords, None
        operands = tuple(self._slot_call_deferred_star((item,)) or item for item in expr.args)
        if (self._has_unpacked_operands(expr.args, ()) and not self._can_call_unpacked(expr.args, ())
                or any(self._expr_returns_unsafe_raw_pointer(item) or self._expr_looks_cpython(item)
                       for item in operands)):
            return None
        return expr.args, (), None

    def _explicit_super_entry(self, super_args, name, operands):
        """An adapter to test in the live lookup, and its matching body.

        Only borrow a receiver kept by its own slot across plain operands.
        The name of the start class suggests a target but proves nothing
        about the runtime MRO, the descriptor, or instance binding.
        """
        from pcc.frontends.python.codegen.call_object_lowering import name_keeps_operand

        positional, keywords, plan = operands
        if (len(super_args) != 2 or not isinstance(super_args[0], Name)
                or plan is not None or keywords
                or not name_keeps_operand(self, super_args[1], positional)
                or any(not name_keeps_operand(self, arg, ()) for arg in positional)):
            return None
        start = self.class_lowering.classes.get(super_args[0].ident)
        if start is None or start.dynamic_layout:
            return None
        owner = self._resolve_super_method(start, name)
        if (owner is None or owner.method_kinds.get(name, "instance") != "instance"
                or owner.owning_module and owner.owning_module != self.ast_module.name):
            return None
        fd = self.class_lowering._find_method_def(owner.name, name)
        body = owner.methods.get(name)
        if (fd is None or body is None or fd.decorators or not isinstance(fd.return_ty, DynType)
                or len(fd.args) != len(positional) + 1
                or any(not arg.name or arg.kind not in ("pos", "pos_only") for arg in fd.args)
                or any(not isinstance(arg.annotation, DynType) for arg in fd.args[1:])
                or not isinstance(body.function_type.return_type, ir.PointerType)
                or any(not isinstance(ty, ir.PointerType) for ty in body.function_type.args)):
            return None
        entry = self._published_method_entry(owner, name, body, fd)
        return None if entry is None else (entry, body)

    def _emit_local_super_call(self, expr, super_args, positional, declared, output, roots, target):
        """Only materialize method and self roots for a dynamic binding.

        The receiver and all arguments have private frame slots. Read the
        arguments after lookup, including checks for unbound names. On a
        miss, transfer both owned references before any fallible operation.
        """
        attr = expr.func
        entry, body = declared
        method, bound, receiver = self._emit_super_method_operands(
            super_args, attr.name, None, entry, attr.span,
        )
        direct = self.current_function.append_basic_block(self._fresh("super.direct"))
        generic = self.current_function.append_basic_block(self._fresh("super.method"))
        done = self.current_function.append_basic_block(self._fresh("super.done"))
        self.builder.cbranch(self.builder.icmp_unsigned("==", method, ir.Constant(_CSTR, None)),
                             direct, generic)
        self.builder.position_at_end(direct)
        values = [receiver]
        for argument in positional:
            slot, _ = self._slot_call_name_source(argument)
            values.append(self.builder.load(slot))
        self._call_user(body, values, self._fresh("super.body"), span=expr.span,
                        result_slot=output, null_signals_error=True)
        self.builder.branch(done)

        self.builder.position_at_end(generic)
        method_slot = self._new_slot_call_root("super.method")
        self_slot = self._new_slot_call_root("super.self")
        self._publish_slot_call_owned(method_slot, method)
        self._publish_slot_call_owned(self_slot, bound)
        cold = roots + [method_slot, self_slot]
        has_self = self.builder.zext(self.builder.icmp_unsigned("!=", bound, ir.Constant(_CSTR, None)), _I64)
        self._emit_vector_loaded_method_call(
            positional, cold, target, "super", method_slot, self_slot, has_self, output, expr.span,
        )
        self._release_slot_call_roots(tuple(cold[len(roots):]))
        self.builder.branch(done)
        self.builder.position_at_end(done)

    def _emit_vector_super_call(self, expr, from_class, super_args, operands):
        """Look up the live MRO entry before evaluating any call argument.

        py_super_method returns a NEW function and NEW self, or just a NEW
        callable for class, static and descriptor results. Only a matching
        plain instance entry may skip binding and call the body directly.
        """
        attr = expr.func
        if not super_args:
            param = self._super_receiver_param(from_class)
            if param is None:
                self._emit_builtin_exception_and_branch("RuntimeError", "super(): no arguments", expr.span)
                return self._emit_none_literal()
            receiver_expr = self._super_receiver_expr(param.name, expr.span)
        else:
            receiver_expr = super_args[1]
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("super.result")
            roots.append(output)
        declared = self._explicit_super_entry(super_args, attr.name, operands)
        if declared is not None:
            try:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                self._emit_local_super_call(expr, super_args, operands[0], declared, output, roots, target)
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            if sink is not None:
                return self.builder.load(output, name=self._fresh("super.call.current"))
            return self._take_slot_call_root(output, source_expr=expr)
        method = self._new_slot_call_root("super.method")
        bound = self._new_slot_call_root("super.self")
        roots.extend((method, bound))
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if super_args:
                origin = self._emit_slot_call_operand(super_args[0], "super.origin", later=(receiver_expr,))
            else:
                origin = self._new_slot_call_root("super.origin")
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots) + (origin,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if not super_args:
                self._emit_defining_class_into(origin, from_class, attr.obj.span)
            receiver = self._emit_slot_call_read_operand(receiver_expr, "super.receiver")
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots) + (origin, receiver), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                "py_super_method", (origin, receiver), result_slot=method,
                suffix_args=(self._super_attr_name_ptr(attr.name), ir.Constant(_CSTR, None), self._as_gc_ptr(bound)),
                span=attr.span,
            )
            self._slot_call_note_published(bound)
            self._release_slot_call_roots((origin, receiver))
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            positional, keywords, plan = operands
            if plan is not None:
                self._emit_slot_call_keyword_sources(
                    positional, keywords, roots, target, "super", expr.span, output,
                    method, bound, plan=plan,
                )
            elif self._can_call_unpacked(positional, keywords):
                self._emit_slot_call_unpacked(
                    positional, keywords, roots, target, "super", expr.span, output, method, bound,
                )
            elif keywords:
                args, kwargs = emit_slot_call_packs(
                    self, positional, keywords, roots, target, "super", expr.span, method,
                )
                self._slot_call_runtime_call(
                    "py_obj_call_method_kwargs", (method, bound, args, kwargs),
                    result_slot=output, span=expr.span,
                )
            else:
                has_self = self.builder.zext(self.builder.icmp_unsigned(
                    "!=", self.builder.load(bound), ir.Constant(_CSTR, None)), _I64)
                self._emit_vector_loaded_method_call(
                    positional, roots, target, "super", method, bound, has_self, output, expr.span,
                )
            self._release_slot_call_roots(tuple(roots[1:]) if sink is None else tuple(roots))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("super.call.current"))
        return self._take_slot_call_root(output, source_expr=expr)

    def _emit_dynamic_super_call(self, expr, attr_name, from_class, super_args, declared=None):
        """``super(...).name(args)`` resolved when it runs, as in CPython.

        For a parent that compiling cannot name: a class whose bases are
        run-time values, a name no declared base defines, or an explicit
        ``super(T, obj)`` whose ``T`` is not a known class; and for a known
        parent with a dynamic receiver or unpacked arguments. The runtime finds
        the start type from the receiver, searches the MRO after the defining
        class, binds the attribute and the call takes ordinary arguments.
        ``declared`` is the known parent's ``(function, FuncDef)``: its scalar
        result is unboxed as the direct call would return it.
        """
        if declared is None or self._has_unpacked_operands(expr.args, ()):
            operands = self._vector_super_operands(expr, super_args)
            if operands is not None:
                result = self._emit_vector_super_call(expr, from_class, super_args, operands)
                if declared is None or self._slot_call_result_sink(expr) is not None:
                    return result
                return _finish_dynamic_super_result(self, result, declared)
        span = getattr(expr, "span", None)
        looked_up = self._emit_super_method_operands(super_args, attr_name, from_class, None, span)
        if looked_up is None:
            return self._emit_none_literal()
        method, method_self, _receiver = looked_up
        kwdict_unpack = self._split_starstar_kwargs_unpack(expr.args)
        arg_exprs = expr.args
        kwargs_expr = None
        if kwdict_unpack is not None:
            arg_exprs, kwargs_expr = kwdict_unpack
        held = ((method, True), (method_self, True))
        args_tuple = self._emit_releasing_on_error(
            held, "super.args", lambda: self._emit_dynamic_call_args_tuple(arg_exprs),
        )
        kwargs_obj = self._emit_releasing_on_error(
            held + ((args_tuple, True),), "super.kwargs",
            lambda: self._emit_dynamic_call_kwargs_object(expr.kwargs, kwargs_expr, span),
        )
        result = self.builder.call(
            self.runtime["py_obj_call_method_kwargs"],
            [method, method_self, args_tuple, kwargs_obj],
            name=self._fresh("super.call." + attr_name),
        )
        sink = self._slot_call_result_sink(expr)
        if sink is not None:
            # A consumer's operand root takes the NEW result at once.
            self._publish_slot_call_owned(sink, result, label="super call")
        self._gc_release(args_tuple)
        if expr.kwargs or kwargs_expr is not None:
            self._gc_release(kwargs_obj)
        self._gc_release(method)
        self._gc_release(method_self)
        self._emit_post_call_err_check(span)
        if sink is not None:
            return self.builder.load(sink, name=self._fresh("super.call.current"))
        return _finish_dynamic_super_result(self, result, declared)

    def _emit_defining_class_into(self, origin, from_class, span):
        """Publish zero-argument super()'s ``__class__`` into ``origin``."""
        defining, owned = self.class_lowering.emit_defining_class(from_class, span)
        if owned:
            self._publish_slot_call_owned(origin, defining, label="super __class__")
            return
        borrowed = self._alloca_in_entry(_CSTR, name=self._fresh("super.class.cell"), init_null=True)
        self.builder.store(defining, borrowed)
        self._slot_call_copy_source(origin, borrowed, borrowed=True, span=span)

    def _class_has_runtime_new_base(self, info):
        """Whether ``info`` derives from builtin tuple, int, float, bytes or
        an exception, whose type objects carry a native ``__new__`` the
        run-time MRO finds, or
        from bases that only its class statement's execution knows."""
        if info.dynamic_layout:
            return True
        from pcc.frontends.python.pipeline_exports import _codegen_annotation_module_bindings

        # Method bodies can be emitted before runtime import statements have
        # populated value aliases. Reuse the existing source-verified import
        # binding analysis; unknown/rebound globals stay conservative.
        bindings = _codegen_annotation_module_bindings(
            self.ast_module, self._annotation_module_bindings_cache
        )
        pending = [info]
        seen = set()
        while pending:
            current = pending.pop()
            if current.name in seen:
                continue
            seen.add(current.name)
            for base in self.class_lowering._class_declared_base_names(current):
                name = self._resolve_class_alias(base)
                parent = self.class_lowering.classes.get(name)
                if parent is not None:
                    pending.append(parent)
                elif (self._native_builtin_value_for_name(base) in _RUNTIME_NEW_BASES
                        or bindings.get(base) in _RUNTIME_NEW_BASES
                        or name == "frozenset" and not self._iterator_builtin_is_shadowed(name)
                        or builtin_exc_tag_or_missing(name) >= 0):
                    return True
        return False

    def _emit_runtime_super_new_slots(self, expr, from_class, super_args):
        fd = getattr(self, "current_func_def", None)
        if not super_args and (fd is None or not fd.args):
            raise L1CodegenError("super() allocator has no receiver parameter")
        if len(super_args) not in (0, 2):
            raise L1CodegenError("super() allocator requires zero or two arguments")
        receiver_expr = super_args[1] if super_args else self._super_receiver_expr(fd.args[0].name, expr.span)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        output = self._new_slot_call_root("super.new.result")
        roots = [output]
        try:
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if super_args:
                origin = self._emit_slot_call_operand(super_args[0], "super.new.from")
            else:
                origin = self._new_slot_call_root("super.new.from")
            roots.append(origin)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if not super_args:
                self._emit_defining_class_into(origin, from_class, expr.span)
            receiver = self._emit_slot_call_operand(receiver_expr, "super.new.receiver")
            roots.append(receiver)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            callable_root = self._new_slot_call_root("super.new.callable")
            roots.append(callable_root)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            status = self.builder.call(
                self.runtime["py_super_new_lookup_slots"],
                [self._as_gc_ptr(receiver), self._as_gc_ptr(origin), self._as_gc_ptr(callable_root)],
                name=self._fresh("super.new.lookup"),
            )
            self._slot_call_note_published(callable_root)
            self._slot_call_check_status(status, "super allocator lookup", expr.span)
            self._emit_post_call_err_check(expr.span)
            # Python resolves the attribute before evaluating call operands.
            positional, keywords = self._slot_call_split_operands(expr)
            if not self._emit_checked_allocator_call(
                expr, positional, keywords, roots, target, "super.new", callable_root, output, (receiver, origin),
            ):
                args = self._emit_slot_call_args_tuple(positional, "super.new.args")
                roots.append(args)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                kwargs = self._emit_slot_call_kwargs_object(keywords, None, expr.span, "super.new.kwargs", callable_root)
                roots.append(kwargs)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                status = self.builder.call(
                    self.runtime["py_obj_call_slots"],
                    [self._as_gc_ptr(callable_root), self._as_gc_ptr(args),
                     self._as_gc_ptr(kwargs), self._as_gc_ptr(output)],
                    name=self._fresh("super.new.invoke"),
                )
                self._slot_call_note_published(output)
                self._slot_call_check_status(status, "super allocator call", expr.span)
                self._emit_post_call_err_check(expr.span)
            self._release_slot_call_roots(tuple(roots[1:]))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return self._take_slot_call_root(output)
