"""Class hint, MRO, and external class helper lowering for L1CodeGen."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Attr, Call, ClassDef, ClassType, Expr, FuncDef, ImportFrom, ListExpr, Name, Return, StrLit, TupleExpr, TupleType
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.builtin_exceptions import means_builtin_class
from pcc.frontends.python.codegen.class_override_index import CLASS_ATTRIBUTE_NAMES
from pcc.frontends.python.pipeline_closed_world import resolve_class_base_export
from pcc.frontends.python.symbol_names import identifier_symbol

_I8 = ir.IntType(8)
_CSTR = _I8.as_pointer()


def _class_type_like(ty) -> Optional[ClassType]:
    if isinstance(ty, ClassType):
        return ty
    kind = type(ty).__name__
    if kind != "ClassType" and kind != "ValueClassType":
        return None
    name = getattr(ty, "name", None)
    if not isinstance(name, str):
        return None
    module = getattr(ty, "module", "") or ""
    fields = getattr(ty, "fields", ()) or ()
    bases = getattr(ty, "bases", ()) or ()
    properties = getattr(ty, "properties", ()) or ()
    valueclass = bool(getattr(ty, "valueclass", False))
    return ClassType(
        name=name,
        module=module,
        fields=tuple(fields),
        bases=tuple(bases),
        properties=tuple(properties),
        valueclass=valueclass,
    )


def _first_mro_class_export(native_table, cname):
    if means_builtin_class(cname):
        return None
    for mod_name, mod_exports in native_table.items():
        c_info = mod_exports.get(cname)
        if not c_info and "." in cname:
            # Find last "." manually — str.rfind has no
            # native closed-world dispatch.
            idx = -1
            i = len(cname) - 1
            while i >= 0:
                if cname[i] == ".":
                    idx = i
                    break
                i -= 1
            if idx >= 0:
                prefix = cname[:idx]
                short = cname[idx + 1 :]
                if prefix == mod_name:
                    c_info = mod_exports.get(short)

        if isinstance(c_info, dict) and c_info.get("kind") == "class":
            return mod_name, c_info
    return None


def _declared_member_owner(classes, class_name: str, name: str, kind: str):
    """Walk live class declarations in the existing breadth-first order.

    Only presence checks can stop at a different property accessor. Keep
    the queue local to a query and avoid allocating it for a leaf.
    """
    cname = class_name
    queue = None
    visited = None
    cursor = 0
    while True:
        info = classes.get(cname)
        if info is not None:
            if kind == "attribute":
                if name in info.class_attrs:
                    return info
            elif kind == "property":
                if (name in info.properties or name in info.property_setters
                        or name in info.property_deleters):
                    return info
            elif kind == "getter":
                if name in info.properties:
                    return info
            elif kind == "setter":
                if name in info.property_setters:
                    return info
            elif kind == "deleter" and name in info.property_deleters:
                return info
            for base in info.bases_ast:
                if isinstance(base, Name) and base.ident != "object":
                    if queue is None:
                        queue = []
                        visited = {class_name}
                    if base.ident not in visited:
                        visited.add(base.ident)
                        queue.append(base.ident)
        if queue is None or cursor >= len(queue):
            return None
        cname = queue[cursor]
        cursor += 1


class ClassModelLoweringMixin:
    def _self_receiver_class_name(self) -> Optional[str]:
        # Prefer the inferred ``self`` slot type over ``current_class``.
        # ``current_class`` is the lexical class whose method body is being
        # lowered; for mixin/inherited methods the runtime receiver can be a
        # composed subclass such as ``L1CodeGen``.  Using the lexical class
        # first mis-lowers ``self.attr`` against the mixin's class layout and
        # broke the stage1 bootstrap smoke compile with ``AttributeError:
        # module``.  ``current_class`` is only a fallback when inference did
        # not provide a receiver type.
        slot = self.env.get("self")
        slot_ty = _class_type_like(slot[2]) if slot is not None else None
        if slot_ty is not None:
            cache_key = (slot_ty.module, slot_ty.name)
            cached = getattr(self, "_self_receiver_class_name_cache", None)
            if cached is not None and cached[0] == cache_key:
                return cached[1]
            registered = self._ensure_class_type_registered(slot_ty)
            if registered is not None:
                self._self_receiver_class_name_cache = (cache_key, registered)
                return registered
        current_class = self.current_class
        if current_class is not None:
            return current_class.name
        return None

    def _native_class_export_candidates(
        self,
        native_table,
        class_name: str,
        module_name: str,
    ):
        if not module_name and "." in class_name:
            resolved = resolve_class_base_export(native_table, "", class_name)
            return () if resolved is None else (resolved,)
        if module_name:
            exports = native_table.get(module_name)
            if exports is None:
                return ()
            info = exports.get(class_name)
            if isinstance(info, dict) and info.get("kind") == "class":
                return ((module_name, info),)
            return ()
        if means_builtin_class(class_name):
            return ()

        cached_source = getattr(self, "_native_class_export_index_source", None)
        index = getattr(self, "_native_class_export_index", None)
        if index is None or cached_source is not native_table:
            index = {}
            for export_module_name, exports in native_table.items():
                for export_name, info in exports.items():
                    if not isinstance(info, dict) or info.get("kind") != "class":
                        continue
                    entry = (export_module_name, info)
                    entries = index.get(export_name)
                    if entries is None:
                        index[export_name] = [entry]
                    else:
                        entries.append(entry)
            self._native_class_export_index_source = native_table
            self._native_class_export_index = index

        entries = index.get(class_name)
        if entries is None:
            return ()
        return tuple(entries)

    def _class_hint_for_expr(self, expr: Expr) -> Optional[str]:
        if isinstance(expr, Name):
            if expr.ident == "self" and self.current_class is not None:
                return self.current_class.name
            expr_ty = _class_type_like(expr.ty)
            if expr_ty is not None:
                alias_name = self._resolve_class_alias(expr_ty.name)
                if (
                    alias_name != expr_ty.name
                    and alias_name in self.class_lowering.classes
                ):
                    return alias_name
                registered = self._ensure_class_type_registered(expr_ty)
                if registered is not None:
                    return registered
            hint = self.env_class_hint.get(expr.ident)
            if hint is not None:
                return hint
            slot = self.env.get(expr.ident)
            slot_ty = _class_type_like(slot[2]) if slot is not None else None
            if slot_ty is not None:
                return self._ensure_class_type_registered(slot_ty)
        expr_ty = _class_type_like(expr.ty)
        if expr_ty is not None:
            return self._ensure_class_type_registered(expr_ty)
        if isinstance(expr, Attr):
            # Handle chained native-module class references like
            # ``datetime.datetime`` and ``pkg.submod.Class``.
            export = self._native_module_expr_export_info(expr.obj, expr.name)
            if export is not None:
                mod_name, info = export
                if isinstance(info, dict) and info.get("kind") == "class":
                    registered = self._ensure_class_type_registered(
                        ClassType(
                            name=expr.name,
                            module=mod_name,
                            fields=(),
                            bases=(),
                        )
                    )
                    if registered is not None:
                        return registered
                    expected_global = (
                        ".class."
                        + self._module_symbol_suffix(mod_name)
                        + "."
                        + identifier_symbol(expr.name)
                    )
                    for registered in self.class_lowering.classes.values():
                        if registered.global_var.name == expected_global:
                            return registered.name
                    return expr.name
        if not isinstance(expr, Call):
            return None
        if isinstance(expr.func, Name):
            name = expr.func.ident
            if self._names_class(name):
                return name
            # A rebind such as ``cls = Decoder; cls()`` stores a class object
            # in a normal Python local.  Its call result is an instance of the
            # hinted class even when stage inference widens the Call to DynType.
            class_object_hint = getattr(self, "env_class_object_hint", {}).get(name)
            if class_object_hint is not None:
                return class_object_hint
            return None
        if isinstance(expr.func, Attr):
            # Check if this is a cross-module class instantiation.
            export = self._native_module_expr_export_info(
                expr.func.obj,
                expr.func.name,
            )
            if export is not None:
                mod_name, info = export
                if isinstance(info, dict) and info.get("kind") == "class":
                    registered = self._ensure_class_type_registered(
                        ClassType(
                            name=expr.func.name,
                            module=mod_name,
                            fields=(),
                            bases=(),
                        )
                    )
                    if registered is not None:
                        return registered
                    expected_global = (
                        ".class."
                        + self._module_symbol_suffix(mod_name)
                        + "."
                        + identifier_symbol(expr.func.name)
                    )
                    for registered in self.class_lowering.classes.values():
                        if registered.global_var.name == expected_global:
                            return registered.name
                    return expr.func.name

        if not isinstance(expr.func, Attr):
            return None
        receiver_hint = self._class_hint_for_expr(expr.func.obj)
        if receiver_hint is None:
            return None
        info = self._resolve_method_mro(receiver_hint, expr.func.name)
        if info is None:
            return None
        fd = self.class_lowering._find_method_def(info.name, expr.func.name)
        if fd is None:
            return None
        ret_hint = self._class_hint_from_annotation(fd.return_ty)
        if ret_hint is not None:
            return ret_hint
        if self._method_returns_receiver(fd):
            return receiver_hint
        return None

    def _ensure_class_type_registered(self, ty: ClassType) -> Optional[str]:
        coerced_ty = _class_type_like(ty)
        if coerced_ty is None:
            return None
        ty = coerced_ty
        # Check if the class is already registered locally.
        # Use the local key if it exists and matches the module.
        local_info = self.class_lowering.classes.get(ty.name)
        if local_info is not None:
            # Verify module ownership if available.
            owning = getattr(local_info, "owning_module", None)
            if owning is None:
                owning = self.ast_module.name or ""
            if not ty.module or owning == ty.module:
                return ty.name

        # Check by qualified name to handle shadowed classes.
        if ty.module:
            qualified = f"{ty.module}.{ty.name}"
            if qualified in self.class_lowering.classes:
                return qualified

        cache_key = (ty.module, ty.name)
        if cache_key in self._class_type_export_cache:
            return self._class_type_export_cache[cache_key]
        native_table = self._native_module_exports
        if native_table is None:
            self._class_type_export_cache[cache_key] = None
            return None
        candidates = list(
            self._native_class_export_candidates(native_table, ty.name, ty.module)
        )
        if len(candidates) != 1:
            self._class_type_export_cache[cache_key] = None
            return None
        module_name, info = candidates[0]
        owning_module = info.get("owning_module", module_name)
        from pcc.frontends.python.pipeline_import_policy import COMPILE_TIME_ONLY_IMPORT_MODULES
        if (module_name in COMPILE_TIME_ONLY_IMPORT_MODULES
                or owning_module in COMPILE_TIME_ONLY_IMPORT_MODULES):
            # A compile-time-only module (typing, abc) is never initialized,
            # so its classes have no class object: binding this type to the
            # provider's class global read null. Its values (abc.ABC) lower
            # through their own owners instead.
            self._class_type_export_cache[cache_key] = None
            return None
        for base_name in info.get("base_names", ()):
            # A bare name is a name of the class's own module; the same name
            # in another module may well derive from this class.
            own_base = resolve_class_base_export(native_table, owning_module, base_name)
            if own_base is not None:
                base_candidates = (own_base,)
            else:
                base_candidates = self._native_class_export_candidates(native_table, base_name, "")
            for base_module, base_info in base_candidates:
                base_owner = base_info.get("owning_module", base_module)
                base_class_name = base_info.get("class_name", base_name)
                base_ty = ClassType(
                    name=base_class_name, module=base_module, fields=(), bases=()
                )
                if base_owner != base_module:
                    base_ty = ClassType(
                        name=base_class_name, module=base_owner, fields=(), bases=()
                    )
                self._ensure_class_type_registered(base_ty)
                break
        class_info = self.class_lowering.declare_extern_class(
            owning_module=owning_module,
            class_name=info["class_name"],
            field_names=info["field_names"],
            methods=info["methods"],
            local_name=ty.name,
            field_types=info.get("field_types", ()),
        )
        # declare_extern_class resolves every base to its registered owning
        # identity. Do not replace that graph with ambiguous leaf aliases.
        self._class_type_export_cache[cache_key] = class_info.name
        return class_info.name

    def _maybe_emit_class_lowering_extern_method(
        self,
        expr: Call,
    ) -> Optional[ir.Value]:
        attr = expr.func
        if not isinstance(attr, Attr):
            return None
        obj_ty = attr.obj.ty
        obj_cls_ty = _class_type_like(obj_ty)
        if not (
            obj_cls_ty is not None
            and obj_cls_ty.name == "ClassLowering"
            and attr.name == "declare_extern_class"
        ):
            return None
        ordered = self._ordered_declare_extern_class_args(expr)
        if ordered is None:
            return None
        recv = self._emit_expr(attr.obj)
        args_ir: list[ir.Value] = [recv]
        for arg in ordered:
            raw = self._emit_expr(arg)
            args_ir.append(
                marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    raw,
                    arg.ty,
                )
            )
        sym = (
            "user_pcc_frontends_python_codegen_class_gen_"
            "ClassLowering_declare_extern_class"
        )
        existing = self.module.globals.get(sym)
        if isinstance(existing, ir.Function):
            fn = existing
        else:
            param_tys: list[ir.Type] = []
            i = 0
            while i < len(args_ir):
                param_tys.append(_CSTR)
                i += 1
            fnty = ir.FunctionType(
                _CSTR,
                param_tys,
                var_arg=False,
            )
            fn = ir.Function(self.module, fnty, name=sym)
            fn.linkage = "external"
        return self._call_user(
            fn,
            args_ir,
            self._fresh("ClassLowering.declare_extern_class.ret"),
        )

    def _ordered_declare_extern_class_args(
        self,
        expr: Call,
    ) -> Optional[list[Expr]]:
        names = (
            "owning_module",
            "class_name",
            "field_names",
            "methods",
            "local_name",
            "field_types",
        )
        out: list[Expr] = []
        i = 0
        while i < len(expr.args):
            if i >= len(names):
                return None
            out.append(expr.args[i])
            i += 1
        while i < len(names):
            found: Optional[Expr] = None
            for name, value in expr.kwargs:
                if name == names[i]:
                    found = value
                    break
            if found is None:
                if names[i] == "field_types":
                    found = TupleExpr(
                        span=expr.span,
                        ty=TupleType(name="tuple", elems=()),
                        elems=(),
                    )
                else:
                    return None
            out.append(found)
            i += 1
        return out

    def _list_elem_class_hint_for_expr(self, expr: Expr) -> Optional[str]:
        if not isinstance(expr, ListExpr) or not expr.elems:
            return None
        hint: Optional[str] = None
        for elem in expr.elems:
            elem_hint = self._class_hint_for_expr(elem)
            if elem_hint is None:
                return None
            if hint is None:
                hint = elem_hint
            elif hint != elem_hint:
                return None
        return hint

    def _class_hint_from_annotation(self, ann) -> Optional[str]:
        ann_cls = _class_type_like(ann)
        if ann_cls is not None:
            registered = self._ensure_class_type_registered(ann_cls)
            if registered is not None:
                return registered
            if ann_cls.name in self.class_lowering.classes:
                return ann_cls.name
            return None
        ann_name = getattr(ann, "name", None)
        if ann_name in self.class_lowering.classes:
            return ann_name
        if ann_name is not None:
            registered = self._ensure_class_type_registered(
                ClassType(
                    name=ann_name,
                    module="",
                    fields=(),
                    bases=(),
                )
            )
            if registered is not None:
                return registered
        if isinstance(ann, Name) and ann.ident in self.class_lowering.classes:
            return ann.ident
        if isinstance(ann, StrLit) and ann.value in self.class_lowering.classes:
            return ann.value
        return None

    def _method_returns_receiver(self, fd: FuncDef) -> bool:
        if not fd.args:
            return False
        receiver_name = fd.args[0].name or "self"
        saw_return = False
        for stmt in fd.body:
            if isinstance(stmt, Return):
                saw_return = True
                if not (
                    isinstance(stmt.value, Name) and stmt.value.ident == receiver_name
                ):
                    return False
        return saw_return

    def _resolve_super_method(self, info, method_name: str):
        """Walk the bases of ``info`` and return the first one that
        defines ``method_name``. Models a single-inheritance ``super()``
        call — the multi-base case needs full C3 linearisation which
        remains TODO in :class:`ClassLowering`.
        """
        for base_expr in info.bases_ast:
            if not isinstance(base_expr, Name) or base_expr.ident == "object":
                continue
            found = self._resolve_method_mro(base_expr.ident, method_name)
            if found is not None:
                return found
        return None

    def _resolve_property_setter_mro(self, class_name: str, prop_name: str):
        """Walk the MRO of ``class_name`` for a ``@<prop>.setter``."""
        return _declared_member_owner(self.class_lowering.classes, class_name, prop_name, "setter")

    def _resolve_property_deleter_mro(self, class_name: str, prop_name: str):
        """Walk the MRO of ``class_name`` for a ``@<prop>.deleter``."""
        return _declared_member_owner(self.class_lowering.classes, class_name, prop_name, "deleter")

    def _resolve_property_mro(self, class_name: str, prop_name: str):
        return _declared_member_owner(self.class_lowering.classes, class_name, prop_name, "getter")

    def _answers_missing_attributes(self, class_name: str) -> bool:
        """Whether an instance of ``class_name`` or a subclass can have
        ``__getattr__``, which a getter's AttributeError also reaches."""
        info = self.class_lowering.classes.get(class_name)
        return (self._resolve_method_mro(class_name, "__getattr__") is not None
                or info is not None and self.class_lowering.method_overridden_by_subclass(info, "__getattr__"))

    def _class_has_property(self, class_name: str, attr_name: str) -> bool:
        """Whether ``attr_name`` is a property somewhere in the class's MRO.

        A property is a data descriptor: reads, writes and deletes go through
        it, never through an instance field that a ``self.<name> = ...`` in a
        method also declared.
        """
        return _declared_member_owner(self.class_lowering.classes, class_name, attr_name, "property") is not None

    def _property_accessor_takes_protocol_args(self, owner_info, prop_name: str, kind: str, accessor) -> bool:
        """Whether ``accessor`` can be called with ``property``'s own arguments.

        ``property`` calls ``fget(obj)``, ``fset(obj, value)`` and
        ``fdel(obj)``.  An accessor that declares further parameters
        (defaults, ``*args``, keyword-only or ``**kwargs``) is bound by the
        runtime property call as an ordinary call binds it, so its symbol
        must not be called with only the protocol arguments.
        """
        protocol_count = 2 if kind == "setter" else 1
        if len(accessor.args) != protocol_count:
            return False
        definition = self._property_accessor_definition(owner_info, prop_name, kind)
        if definition is None:
            return True
        positional = 0
        for arg in definition.args:
            if arg.name == "":
                continue  # ``/`` or ``*`` separator
            if arg.kind != "pos" and arg.kind != "pos_only":
                return False
            positional += 1
        return positional == protocol_count

    def _property_accessor_definition(self, owner_info, prop_name: str, kind: str):
        """The last ``kind`` accessor of ``prop_name`` in the owner's class body."""
        class_def = owner_info.expanded_cd
        if class_def is None:
            for stmt in self.ast_module.body:
                if isinstance(stmt, ClassDef) and stmt.name == owner_info.name:
                    class_def = stmt
        if class_def is None:
            return None
        found = None
        for stmt in class_def.body:
            if not isinstance(stmt, FuncDef) or stmt.name != prop_name:
                continue
            for dec in stmt.decorators:
                if kind == "getter":
                    matches = isinstance(dec, Name) and dec.ident == "property"
                else:
                    matches = isinstance(dec, Attr) and isinstance(dec.obj, Name) and dec.name == kind
                if matches:
                    found = stmt
        return found

    def _resolve_class_attr_mro(self, class_name: str, attr_name: str):
        return _declared_member_owner(self.class_lowering.classes, class_name, attr_name, "attribute")

    def _class_attr_descriptor_class(self, class_name: str, attr_name: str):
        owner_info = self._resolve_class_attr_mro(class_name, attr_name)
        if owner_info is None:
            return None
        value_expr = owner_info.class_attr_values.get(attr_name)
        if not (isinstance(value_expr, Call) and isinstance(value_expr.func, Name)):
            return None
        desc_name = value_expr.func.ident
        desc_info = self.class_lowering.classes.get(desc_name)
        if desc_info is None:
            return None
        return owner_info, desc_info

    def _qualified_import_for_local_name(self, local_name: str):
        """The qualified export a module-level ``from`` import bound, if any.

        Cross-module class lookup is keyed by bare class name, so without this
        the first module in the export table that happens to define the name
        wins.  ``pcc/frontends/c/ast/c_ast.py`` alone defines ``Enum``, ``If``, ``For``,
        ``Union``, ``Struct``, ``Return``, ``While``, ``ID``, ``Constant``,
        ``Cast``, ``Decl``, ``Label``, ``Case``, ``Default``, ``Break``,
        ``Continue``, ``Switch``, ``Typename`` and ``Assignment``; once the C
        frontend joined the self-host closure, ``class DiagnosticSeverity(str,
        Enum)`` in ``pcc/diagnostics.py`` resolved its base to the C AST's
        ``Enum`` and every ``DiagnosticSeverity(value)`` call was checked
        against ``__init__(self, name, values, coord=None)``.

        A name the module imported from a specific module can only be that
        module's, so the answer here is authoritative rather than a hint.
        """
        cache = getattr(self, "_import_from_module_cache", None)
        if cache is None:
            cache = {}
            body = getattr(self.ast_module, "body", ())
            i = 0
            while i < len(body):
                stmt = body[i]
                i += 1
                if not isinstance(stmt, ImportFrom):
                    continue
                module = stmt.module or ""
                if not module:
                    continue
                j = 0
                while j < len(stmt.names):
                    pair = stmt.names[j]
                    j += 1
                    bound = pair[1] or pair[0]
                    # The alias names the binding here, not an export of the
                    # provider. It may even name a different class there.
                    cache[bound] = module + "." + pair[0]
            self._import_from_module_cache = cache
        return cache.get(local_name, None)

    def _resolve_method_mro(self, class_name: str, method_name: str):
        """Walk the declared bases of ``class_name`` looking for the
        first class that defines ``method_name``. Supports cross-module
        MRO resolution by consulting the native exports registry."""
        cache_key = (class_name, method_name)
        cache = getattr(self, "_method_mro_cache", None)
        if cache is not None:
            if cache_key in cache:
                return cache[cache_key]
        # Most hook queries start at a known local leaf. Do not allocate a
        # graph walk (or closure to publish a positive result) until an
        # actual base edge is encountered. Misses remain uncached because
        # declaration may add a class, method or field during lowering.
        visited: Optional[set[str]] = None
        queue: Optional[list[str]] = None
        cname = class_name
        native_table = self._native_module_exports or {}

        while True:
            if visited is None or cname not in visited:
                if visited is not None:
                    visited.add(cname)

                # 1. Try local registry first.
                info = self.class_lowering.classes.get(cname)
                if info is not None:
                    if method_name not in info.field_names and info.binds_attribute(method_name):
                        # Whatever value the class statement stored: only the
                        # run-time lookup can call it.
                        return None
                    if method_name in info.methods or method_name in info.field_names:
                        cache = getattr(self, "_method_mro_cache", None)
                        if cache is None:
                            cache = {}
                            self._method_mro_cache = cache
                        cache[cache_key] = info
                        return info
                    if info.dynamic_layout:
                        # Its MRO beyond itself is built from run-time base
                        # values, which may define the name ahead of any
                        # base known here.
                        return None
                    for base_expr in info.bases_ast:
                        if isinstance(base_expr, Name) and base_expr.ident != "object":
                            # A syntactic bare base refers to this module's
                            # import binding. Qualify it so a same-named
                            # export from another module cannot win the scan.
                            # Inferred bare hints still keep the wide scan.
                            qualified = self._qualified_import_for_local_name(
                                base_expr.ident
                            )
                            if queue is None:
                                queue = []
                                visited = {cname}
                            queue.append(qualified or base_expr.ident)
                else:
                    # 2. Try cross-module lookup if local fails. Handle both
                    # short names and qualified names (mod.Class).
                    if (getattr(self, "_owned_frozen_scope_input", False)
                            and "." not in cname):
                        # The worker owns this export table for one generation.
                        # The index preserves module order when a short name is
                        # exported more than once. Local declarations stay live.
                        candidates = self._native_class_export_candidates(native_table, cname, "")
                        entry = candidates[0] if candidates else None
                    else:
                        entry = _first_mro_class_export(native_table, cname)
                    if entry is not None:
                        mod_name, c_info = entry
                        if (method_name in c_info.get(CLASS_ATTRIBUTE_NAMES, ())
                                and method_name not in c_info.get("field_names", ())):
                            return None
                        m_names = [m["name"] for m in c_info.get("methods", ())]
                        if method_name in m_names or method_name in c_info.get(
                            "field_names", ()
                        ):
                            owning_module = c_info.get("owning_module", mod_name)
                            info = self.class_lowering.declare_extern_class(
                                owning_module=owning_module,
                                class_name=c_info.get(
                                    "class_name", cname.split(".")[-1],
                                ),
                                field_names=c_info.get("field_names", ()),
                                methods=c_info.get("methods", ()),
                                local_name=cname,
                                field_types=c_info.get("field_types", ()),
                            )
                            # Declaration can resolve another method and
                            # publish the cache itself. Re-read after it.
                            cache = getattr(self, "_method_mro_cache", None)
                            if cache is None:
                                cache = {}
                                self._method_mro_cache = cache
                            cache[cache_key] = info
                            return info
                        if c_info.get("runtime_layout", False):
                            return None
                        base_owner = c_info.get("owning_module", mod_name)
                        for base_name in c_info.get("base_names", ()):
                            if base_name != "object":
                                if queue is None:
                                    queue = []
                                    visited = {cname}
                                # A bare base is a name of the class's own
                                # module, not of whichever exports it first.
                                if ("." not in base_name and base_owner != (self.ast_module.name or "")
                                        and resolve_class_base_export(native_table, base_owner, base_name)):
                                    base_name = base_owner + "." + base_name
                                queue.append(base_name)
            if not queue:
                return None
            cname = queue.pop(0)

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
        }
    )
