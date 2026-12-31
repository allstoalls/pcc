"""Declaration lowering for the C frontend."""

import re

from pcc.ir.compat import ir_c as ir

from pcc.frontends.c.codegen.c_declaration_state import CodegenError, is_thread_local_storage
from pcc.frontends.c.codegen.c_layout import is_complex_ir_type
from pcc.frontends.c.codegen.c_layout import is_struct_ir_type as _is_struct_ir_type
from pcc.frontends.c.codegen.c_types import int8_t, int32_t, int64_t
from pcc.frontends.c.ast import c_ast as c_ast


_COUNTED_ALLOCA = re.compile(r"= alloca .+, i\d+ %")


def _vla_tree_has(node, kinds):
    pending = [node] if node is not None else []
    while pending:
        current = pending.pop()
        if isinstance(current, kinds):
            return True
        for _name, child in current.children():
            if isinstance(child, (tuple, list)):
                pending.extend(child)
            elif child is not None:
                pending.append(child)
    return False


class VLAPlan:
    """How one function definition bounds the storage of its variable length arrays.

    ``lifetime`` holds the body-level declarations that run at most once: their
    storage lasts until return. Any other one may run again, after control
    left its scope or went back across it, so the stack is first restored to
    where it was with only the arrays that are in scope there (C17 6.2.4p7).
    ``alloca`` storage lasts until return even when it was allocated in such a
    scope, so a function that calls it keeps all its storage instead.
    """

    def __init__(self, definition) -> None:
        self.lifetime = _function_lifetime_vla_declarations(definition)
        self.restores = not _calls_alloca(definition)
        self.has_scoped = self.restores and _has_scoped_array(definition, self.lifetime)


def _calls_alloca(definition):
    pending = [definition.body]
    while pending:
        current = pending.pop()
        if (isinstance(current, c_ast.FuncCall) and isinstance(current.name, c_ast.ID)
                and current.name.name in ("alloca", "__builtin_alloca")):
            return True
        pending.extend(child for _name, child in current.children())
    return False


def _has_scoped_array(definition, lifetime):
    """Whether some declaration outside ``lifetime`` may be a variable length array."""
    pending = [definition.body]
    while pending:
        current = pending.pop()
        if (isinstance(current, c_ast.Decl) and isinstance(current.type, c_ast.ArrayDecl)
                and current.type.dim is not None and not isinstance(current.type.dim, c_ast.Constant)
                and id(current) not in lifetime):
            return True
        pending.extend(child for _name, child in current.children())
    return False


def _function_lifetime_vla_declarations(definition):
    # A body-level declaration lasts until return unless control can go
    # back across it: to a label, or into an earlier call that returns twice.
    # Labels and calls after (rather than before or in) the declaration are
    # harmless, since resuming there does not reexecute the allocation. Walk
    # through switches and GNU statement expressions, not just the code
    # generator's dispatchable-label inventory.
    if _vla_tree_has(definition, (c_ast.AsmStatement,)):
        return {}
    reentered = (c_ast.FuncCall, c_ast.Label)
    if _vla_tree_has(definition.decl, reentered):
        return {}
    for parameter in definition.param_decls or ():
        if _vla_tree_has(parameter, reentered):
            return {}
    candidates = {}
    for item in definition.body.block_items or ():
        if _vla_tree_has(item, reentered):
            break
        if isinstance(item, c_ast.Decl) and isinstance(item.type, c_ast.ArrayDecl):
            candidates[id(item)] = item
    return candidates


class CDeclarationLoweringMixin:
    def _variable_length_array_plan(self):
        if self._vla_plan is None:
            self._vla_plan = VLAPlan(self._vla_definition)
        return self._vla_plan

    def _save_vla_stack(self, builder):
        save = self._get_or_declare_intrinsic("llvm.stacksave", ir.PointerType(int8_t), [])
        return builder.call(save, [], name="vlastack")

    def _restore_vla_stack(self, base):
        """Release every array above ``base``, or all of them when it is None."""
        if base is None:
            base = self._vla_entry_stack
            if base is None:
                entry = self.function.entry_basic_block
                builder = ir.IRBuilder(entry)
                first = next((inst for inst in entry.instructions if inst.opname not in ("phi", "alloca")
                              or _COUNTED_ALLOCA.search(str(inst))), None)
                if first is None:
                    builder.position_at_end(entry)
                else:
                    builder.position_before(first)
                base = self._vla_entry_stack = self._save_vla_stack(builder)
        restore = self._get_or_declare_intrinsic("llvm.stackrestore", ir.VoidType(), [ir.PointerType(int8_t)])
        self.builder.call(restore, [base])

    def codegen_Decl(self, node):
        """Lower a declaration, then apply C17 6.7.5 object alignment to its storage.

        A GNU ``section`` places the object's storage; an asm label on a
        file-scope extern object renames the symbol it refers to.
        """
        from pcc.frontends.c.codegen.c_gnu_attributes import asm_label, attributes_named, gnu_section
        section = gnu_section(node.attributes)
        label = asm_label(node.attributes)
        if label is not None:
            self._bind_asm_label(node, label)
        odr_data = node.definition_linkage == "external_odr_data"
        if odr_data:
            from pcc.backend.definition_linkage import supports_external_odr_data_definitions
            if not supports_external_odr_data_definitions(str(self.module.triple)):
                raise CodegenError("external_odr data definitions unavailable for target: " + str(self.module.triple))
            element = node.type
            while isinstance(element, c_ast.ArrayDecl):
                element = element.type
            odr_thread_data = node.storage == ["thread_local"]
            pointer = isinstance(element, c_ast.PtrDecl)
            writable = pointer or odr_thread_data or element.quals != ["const"]
            if (not self.in_global or not node.name or node.storage and not odr_thread_data or node.funcspec or
                    node.attributes or node.init is None or
                    not pointer and (
                        not isinstance(element, c_ast.TypeDecl) or
                        not isinstance(element.type, (c_ast.IdentifierType, c_ast.Struct, c_ast.Union)) or
                        "volatile" in element.quals)):
                raise CodegenError("external_odr data requires a public initialized scalar, pointer, "
                                   "array, structure or union")
        if isinstance(node.type, c_ast.FuncDecl):
            self._check_function_alignment(node)
        requested = self._declared_alignment(node)
        is_local = (not self.in_global and node.name is not None
                    and not (node.storage and any(word in node.storage for word in ("static", "extern", "typedef"))))
        if requested is not None and is_local:
            pending = getattr(self, "_pending_local_alignment", None)
            if pending is None:
                pending = self._pending_local_alignment = {}
            pending[node.name] = requested
        if self._volatile_function and is_local and self._unaliased_type(node.type)[1]:
            self._pending_volatile_local = node.name
        try:
            result = self._codegen_Decl_impl(node)
        finally:
            self._pending_volatile_local = None
            if requested is not None and is_local:
                self._pending_local_alignment.pop(node.name, None)
        if node.name is None or isinstance(node.type, c_ast.FuncDecl) or (node.storage and "typedef" in node.storage):
            return result
        binding = self.env.get(node.name)
        storage = binding[1] if isinstance(binding, tuple) and len(binding) > 1 else None
        ir_type = binding[0] if isinstance(binding, tuple) else None
        if node.init is not None and isinstance(storage, ir.GlobalVariable):
            self._record_constant_object(node, storage)
        if odr_data:
            aggregate = writable or isinstance(node.type, c_ast.ArrayDecl) or isinstance(node.type.type, c_ast.Struct)
            aggregate = aggregate or isinstance(ir_type, (ir.FloatType, ir.DoubleType))
            initializer = storage.initializer if isinstance(storage, ir.GlobalVariable) else None
            # The address of an object, a function or an element is no ir.Constant.
            if (initializer is None or not pointer and not isinstance(initializer, ir.Constant) or
                    not aggregate and (not isinstance(ir_type, ir.IntType) or
                                    ir_type.width not in (1, 8, 16, 32, 64) or
                                    not isinstance(initializer.value, int))):
                raise CodegenError("external_odr data requires concrete integer storage or a constant aggregate")
            storage.linkage = "weak_odr"
            storage.global_constant = not writable
        if attributes_named(node.attributes, "weak") and self.in_global and (
                node.init is not None or "extern" not in (node.storage or ())):
            from pcc.backend.definition_linkage import supports_external_odr_data_definitions
            if not supports_external_odr_data_definitions(str(self.module.triple)):
                raise CodegenError("weak object definitions are not implemented for target " + str(self.module.triple))
            storage.linkage = "weak"  # Another definition may win, so no use can read this initializer.
        if section is not None:
            if (not isinstance(storage, ir.GlobalVariable) or isinstance(ir_type, ir.FunctionType)
                    or storage.linkage == "external"):
                raise CodegenError(f"GNU section on '{node.name}' requires an object with static storage "
                                   "duration that this declaration defines")
            if storage.section and storage.section != section:
                raise CodegenError(f"conflicting GNU sections for '{node.name}': "
                                   f"{storage.section!r} and {section!r}")
            storage.section = section
        if storage is None or ir_type is None or isinstance(ir_type, ir.FunctionType):
            return result
        natural = self._ir_type_align(ir_type)
        c11 = self._c11_alignment(node)
        if c11 is not None and c11 < natural:
            from pcc.frontends.c.codegen.c_codegen import SemanticError
            raise SemanticError(f"alignment {c11} of '{node.name}' is less strict than its type's {natural}")
        strictest = max(natural, requested or 1)
        if isinstance(storage, ir.GlobalVariable):
            if strictest > 1 and (requested is not None or getattr(ir_type, "custom_align", None) is not None
                                  or self._ir_type_align(ir_type) > 8):
                storage.align = max(storage.align or 0, strictest)
        elif (is_local and strictest > self._backend_frame_alignment(ir_type)
              and storage.type != ir_type  # A promoted object is a value, whose address nothing takes.
              and id(storage) not in getattr(self, "_aligned_local_slots", ())):
            raise CodegenError(f"over-aligned automatic object '{node.name}' ({strictest} bytes) requires "
                               "frame realignment, which is not implemented")
        return result

    def _codegen_Decl_impl(self, node):

        type_str = ""

        # Skip anonymous/unnamed declarations
        if node.name is None and not isinstance(
            node.type, (c_ast.Struct, c_ast.Union, c_ast.Enum, c_ast.FuncDecl)
        ):
            if not (
                isinstance(node.type, c_ast.TypeDecl)
                and isinstance(node.type.type, (c_ast.Struct, c_ast.Union, c_ast.Enum))
            ):
                return None, None

        if node.name is not None:
            self._record_decl_ast_type(node.name, node.type)

        thread_local = is_thread_local_storage(node.storage)
        if thread_local and (
            isinstance(node.type, c_ast.FuncDecl)
            or (node.storage and any(word in node.storage for word in ("auto", "register", "typedef")))
            or (not self.in_global and not any(word in node.storage for word in ("static", "extern")))
        ):
            raise CodegenError("invalid thread-local storage declaration for " + str(node.name))

        # Standalone tag definitions such as:
        #   struct S { ... };
        #   union U { ... };
        #   enum E { ... };
        # do not declare objects. Register the aggregate/enum type and stop.
        if node.name is None and isinstance(node.type, c_ast.TypeDecl):
            inner = node.type.type
            if isinstance(inner, c_ast.Struct):
                self.codegen_Struct(inner)
                return None, None
            if isinstance(inner, c_ast.Union):
                self.codegen_Union(inner)
                return None, None
            if isinstance(inner, c_ast.Enum):
                self.codegen_Enum(inner)
                return None, None

        # `extern T name;` inside a function body refers to the file-scope
        # `name` (C11 6.2.2p4). Rebind the local scope so the declared name
        # resolves to the global's storage rather than creating a fresh
        # alloca that shadows the outer declaration (gcc_torture scope-1.c).
        is_extern_local = (
            not self.in_global
            and node.storage and "extern" in node.storage
            and node.name is not None
            and not isinstance(node.type, c_ast.FuncDecl)
            and node.init is None
        )
        if is_extern_local:
            ir_type = self._extern_decl_ir_type(node.name, node.type)
            self._bind_local_extern_object(node.name, ir_type, storage=node.storage)
            return None, None

        # Static local objects: stored as internal globals with function-scoped names
        is_static = node.storage and "static" in node.storage
        if is_static and not self.in_global and not isinstance(node.type, c_ast.FuncDecl):
            ir_type = self._static_local_ir_type(node.type, init_node=node.init)
            # Create unique global name
            global_name = self._static_local_symbol_name(node)
            gv = self._create_bound_global(node.name, ir_type, symbol_name=global_name, storage=node.storage)
            gv.linkage = "internal"
            self._mark_declared_signedness(gv, node.type)
            if node.init:
                self._define_static_initializer(gv, node.init, ir_type)
            else:
                gv.initializer = self._zero_initializer(ir_type)
            return None, None

        if self._is_global_extern_decl(node):
            ir_type = self._extern_decl_ir_type(node.name, node.type)
            self._prepare_file_scope_object(
                node.name,
                ir_type,
                storage=node.storage,
                has_initializer=False,
            )
            return None, None

        if isinstance(node.type, c_ast.Enum):
            return self.codegen_Enum(node.type)

        # Forward function declaration: int foo(int x);
        if isinstance(node.type, c_ast.FuncDecl):
            funcname = node.name
            function_type, ir_type = self._build_function_ir_type(node.type)
            symbol_name = funcname
            if self.in_global:
                function_type = self._preferred_file_scope_function_ir_type(
                    funcname,
                    function_type,
                    getattr(node.type, "args", None) is not None,
                )
                symbol_name = self._register_file_scope_function(
                    funcname,
                    function_type,
                    storage=node.storage,
                    funcspec=node.funcspec,
                    is_definition=False,
                )
            # Skip if already exists (module globals, libc, or env)
            existing = self.module.globals.get(symbol_name)
            if existing:
                self._mark_nonlocal_jump_contract(existing, symbol_name)
                if self._func_decl_returns_unsigned(node.type):
                    self._mark_unsigned_return(existing)
                self.define(funcname, (None, existing))
                return None, None
            try:
                func = ir.Function(
                    self.module,
                    function_type,
                    name=symbol_name,
                )
                self._mark_nonlocal_jump_contract(func, symbol_name)
                if self._func_decl_returns_unsigned(node.type):
                    self._mark_unsigned_return(func)
                self.define(funcname, (ir_type, func))
            except Exception:
                # Already exists (libc or previous decl)
                existing = self.module.globals.get(symbol_name)
                if existing:
                    self._mark_nonlocal_jump_contract(existing, symbol_name)
                    if self._func_decl_returns_unsigned(node.type):
                        self._mark_unsigned_return(existing)
                    self.define(funcname, (ir_type, existing))
            return None, None

        # Bare struct/union/type definition
        if isinstance(node.type, c_ast.Union):
            if node.name is None:
                self.codegen_Union(node.type)
            return None, None

        if isinstance(node.type, c_ast.Struct) and node.name is None:
            self.codegen_Struct(node.type)
            return None, None

        if isinstance(node.type, c_ast.TypeDecl):
            if isinstance(node.type.type, c_ast.IdentifierType):
                # Check if the type resolves to a struct or pointer via typedef
                resolved = self._resolve_type_str(node.type.type.names)
                if isinstance(resolved, ir.FunctionType):
                    funcname = node.type.declname
                    symbol_name = funcname
                    if self.in_global:
                        symbol_name = self._register_file_scope_function(
                            funcname,
                            resolved,
                            storage=node.storage,
                            funcspec=node.funcspec,
                            is_definition=False,
                        )
                    existing = self.module.globals.get(symbol_name)
                    if existing:
                        self.define(funcname, (resolved.return_type, existing))
                        return None, None
                    try:
                        func = ir.Function(self.module, resolved, name=symbol_name)
                        self.define(funcname, (resolved.return_type, func))
                    except Exception:
                        existing = self.module.globals.get(symbol_name)
                        if existing:
                            self.define(funcname, (resolved.return_type, existing))
                    return None, None
                if (
                    isinstance(resolved, (ir.PointerType, ir.ArrayType))
                    or _is_struct_ir_type(resolved)
                    or getattr(resolved, "is_union", False)
                ):
                    name = node.type.declname
                    ir_type = resolved
                    if isinstance(ir_type, ir.ArrayType) and ir_type.count == 0 and node.init is not None:
                        # `typedef int A[]; A a = {1, 2};` completes the type of `a`.
                        count = self._infer_array_count_from_initializer(node.init, ir_type.element)
                        ir_type = self._checked_array_ir_type(ir_type.element, count or 0)
                        ir_type.dim_array = [count or 0] + list(getattr(resolved, "dim_array", [0]))[1:]
                    if not self.in_global:
                        ret = self._alloca_in_entry(ir_type, name)
                        self.define(name, (ir_type, ret))
                    else:
                        ret, write_initializer = self._prepare_file_scope_object(
                            name,
                            ir_type,
                            storage=node.storage,
                            has_initializer=node.init is not None,
                        )
                        if ret is None:
                            return None, None
                    if self._has_unsigned_scalar_pointee(node.type):
                        self._mark_unsigned_pointee(ret)
                    if node.init is not None:
                        if self.in_global:
                            if write_initializer:
                                self._define_static_initializer(
                                    ret, node.init, ir_type
                                )
                        else:
                            if getattr(ir_type, "is_union", False) or isinstance(ir_type, ir.ArrayType):
                                self._safe_store(self._zero_initializer(ir_type), ret)
                                self._init_runtime_value(ret, ir_type, node.init)
                            elif isinstance(node.init, c_ast.InitList) and _is_struct_ir_type(
                                ir_type
                            ):
                                self._safe_store(self._zero_initializer(ir_type), ret)
                                self._init_runtime_aggregate(ret, node.init, ir_type)
                            else:
                                init_val, _ = self.codegen(node.init)
                                if init_val is not None:
                                    if init_val.type != ir_type:
                                        init_val = self._implicit_convert(
                                            init_val, ir_type
                                        )
                                    self._safe_store(init_val, ret)
                    elif self.in_global and write_initializer:
                        ret.initializer = self._zero_initializer(ir_type)
                    return None, None

            if isinstance(node.type.type, (c_ast.Struct, c_ast.Union)):
                name = node.type.declname
                codegen_fn = (
                    self.codegen_Union
                    if isinstance(node.type.type, c_ast.Union)
                    else self.codegen_Struct
                )
                if node.type.type.name is None or getattr(node.type.type, "decls", None) is not None:
                    struct_type = codegen_fn(node.type.type)
                    if self.in_global and node.name and node.type.type.name is None:
                        # Preserve the repository's legacy behavior for
                        # file-scope anonymous aggregates declared as:
                        #   struct { ... } Name;
                        # Existing tests rely on a later `struct Name`
                        # resolving to the same aggregate type.
                        self.define(self._tag_type_key(node.name), (struct_type, None))
                    if not self.in_global:
                        ret = self._alloca_in_entry(struct_type, name)
                        self.define(name, (struct_type, ret))
                    else:
                        ret, write_initializer = self._prepare_file_scope_object(
                            name,
                            struct_type,
                            storage=node.storage,
                            has_initializer=node.init is not None,
                        )
                        if ret is None:
                            return None, None
                    if node.init is not None:
                        if self.in_global:
                            if write_initializer:
                                self._define_static_initializer(
                                    ret, node.init, struct_type
                                )
                        else:
                            if getattr(struct_type, "is_union", False):
                                self._safe_store(
                                    self._zero_initializer(struct_type), ret
                                )
                                self._init_runtime_value(ret, struct_type, node.init)
                            elif isinstance(node.init, c_ast.InitList):
                                self._safe_store(
                                    self._zero_initializer(struct_type), ret
                                )
                                self._init_runtime_aggregate(
                                    ret, node.init, struct_type
                                )
                            else:
                                init_val, _ = self.codegen(node.init)
                                if init_val is not None:
                                    if init_val.type != struct_type:
                                        init_val = self._implicit_convert(
                                            init_val, struct_type
                                        )
                                    self._safe_store(init_val, ret)
                    elif self.in_global and write_initializer:
                        ret.initializer = self._zero_initializer(struct_type)
                    return None, None
                else:
                    struct_type = self.env[
                        self._tag_type_key(node.type.type.name)
                    ][0]
                    if not self.in_global:
                        ret = self._alloca_in_entry(struct_type, name)
                        self.define(name, (struct_type, ret))
                    else:
                        ret, write_initializer = self._prepare_file_scope_object(
                            name,
                            struct_type,
                            storage=node.storage,
                            has_initializer=node.init is not None,
                        )
                        if ret is None:
                            return None, None
                    if node.init is not None:
                        if self.in_global:
                            if write_initializer:
                                self._define_static_initializer(
                                    ret, node.init, struct_type
                                )
                        else:
                            if getattr(struct_type, "is_union", False):
                                self._safe_store(
                                    self._zero_initializer(struct_type), ret
                                )
                                self._init_runtime_value(ret, struct_type, node.init)
                            elif isinstance(node.init, c_ast.InitList):
                                self._safe_store(
                                    self._zero_initializer(struct_type), ret
                                )
                                self._init_runtime_aggregate(
                                    ret, node.init, struct_type
                                )
                            else:
                                init_val, _ = self.codegen(node.init)
                                if init_val is not None:
                                    if init_val.type != struct_type:
                                        init_val = self._implicit_convert(
                                            init_val, struct_type
                                        )
                                    self._safe_store(init_val, ret)
                    elif self.in_global and write_initializer:
                        ret.initializer = self._zero_initializer(struct_type)
                    return None, None
            else:
                if isinstance(node.type.type, c_ast.IdentifierType):
                    type_str = node.type.type.names
                    is_unsigned = self._is_unsigned_type_names(type_str)
                    ir_type = self._get_ir_type(type_str)
                    type_str = self._resolve_type_str(type_str)
                    if isinstance(type_str, ir.Type):
                        type_str = "int"  # fallback for alloca name
                else:
                    if isinstance(node.type.type, c_ast.Enum):
                        self.codegen_Enum(node.type.type)
                    type_str = "int"
                    is_unsigned = False
                    ir_type = self._resolve_ast_type(node.type)
                volatile_local = self._pending_volatile_local == node.name
                if self._is_floating_ir_type(ir_type):
                    init = 0.0
                else:
                    init = 0

                if self.in_global:
                    var_addr, write_initializer = self._prepare_file_scope_object(
                        node.name,
                        ir_type,
                        storage=node.storage,
                        has_initializer=node.init is not None,
                    )
                    if var_addr is None:
                        return None, None
                    var_ir_type = ir_type
                    if write_initializer:
                        self._define_static_initializer(var_addr, node.init, ir_type)
                else:
                    if node.init is not None:
                        # SSA promotion: skip alloca for single-def non-escaping scalars.
                        # Inspired by clang's EmitAutoVarAlloca + Graal's PEA.
                        _ssa_promote = not volatile_local and self._should_ssa_promote(node.name)
                        if not _ssa_promote:
                            var_addr, var_ir_type = self.create_entry_block_alloca(
                                node.name, type_str, 1, storage=node.storage
                            )
                            if is_unsigned:
                                self._mark_unsigned(var_addr)
                        if is_complex_ir_type(ir_type):
                            init_val = self._codegen_complex_initializer(node.init, ir_type)
                        else:
                            init_val, _ = self.codegen(node.init)
                    else:
                        init_val = self._zero_initializer(ir_type)
                        _ssa_promote = False
                    if _ssa_promote:
                        # Direct SSA: define as value, no alloca/store
                        init_val = self._implicit_convert(
                            init_val,
                            ir_type,
                            target_unsigned=is_unsigned,
                        )
                        init_val = self._tag_value_from_decl_type(init_val, node.type)
                        self.define(node.name, (ir_type, init_val))
                        if is_unsigned:
                            self._mark_unsigned(init_val)
                        return None, None
                    else:
                        if node.init is None:
                            var_addr, var_ir_type = self.create_entry_block_alloca(
                                node.name, type_str, 1, storage=node.storage
                            )
                            if is_unsigned:
                                self._mark_unsigned(var_addr)
                            if volatile_local:
                                # An uninitialized automatic object has no C
                                # initialization side effect.
                                return None, var_addr
                        init_val = self._implicit_convert(
                            init_val,
                            ir_type,
                            target_unsigned=is_unsigned,
                        )
                        init_val = self._tag_value_from_decl_type(init_val, node.type)
                        self._safe_store(init_val, var_addr)
                if self.in_global and is_unsigned:
                    self._mark_unsigned(var_addr)

        elif isinstance(node.type, c_ast.ArrayDecl):
            array_list = []
            array_node = node.type
            var_addr = None
            var_ir_type = None
            elem_ir_type = None
            write_initializer = True
            inferred_elem_type = None
            try:
                if isinstance(node.type.type, c_ast.ArrayDecl):
                    inferred_elem_type = self._build_array_ir_type(node.type.type)
                else:
                    inferred_elem_type = self._resolve_ast_type(node.type.type)
            except Exception:
                inferred_elem_type = None
            inferred_top_dim = self._infer_array_count_from_initializer(
                node.init, inferred_elem_type
            )
            while True:
                array_next_type = array_node.type
                if isinstance(array_next_type, c_ast.TypeDecl):
                    dynamic_dim_val = None
                    if array_node.dim:
                        try:
                            dim_val = self._eval_dim(array_node.dim)
                        except CodegenError:
                            dim_val = None
                            dynamic_dim_val, _ = self.codegen(array_node.dim)
                    else:
                        dim_val = 0
                    if (
                        dim_val == 0
                        and array_node is node.type
                        and inferred_top_dim is not None
                    ):
                        dim_val = inferred_top_dim
                    if dynamic_dim_val is not None:
                        if self.in_global or array_node is not node.type:
                            raise CodegenError(
                                "only one-dimensional local VLAs are supported"
                            )
                        elem_ir_type = self._resolve_ast_type(array_next_type)
                        if not isinstance(dynamic_dim_val.type, ir.IntType):
                            dynamic_dim_val = self.builder.fptoui(
                                dynamic_dim_val, ir.IntType(64)
                            )
                        elif dynamic_dim_val.type.width != 64:
                            dynamic_dim_val = self._implicit_convert(
                                dynamic_dim_val, ir.IntType(64)
                            )
                        from pcc.backend.self_backend_target_match import is_x86_64_linux_triple
                        plan = self._variable_length_array_plan()
                        lifetime = id(node) in plan.lifetime
                        if plan.restores and not lifetime:
                            self._restore_vla_stack(self._vla_stack_base)
                        # A known length needs one fixed slot: the array is
                        # never alive twice in one activation. Any other array
                        # is bounded by a restore, runs once, or lasts until
                        # return because the function calls alloca.
                        if (not isinstance(dynamic_dim_val, ir.Constant)
                                and is_x86_64_linux_triple(self.module.triple)):
                            var_addr = self.builder.alloca_function_lifetime(
                                elem_ir_type, dynamic_dim_val, node.name,
                            )
                        else:
                            var_addr = self.builder.alloca(
                                elem_ir_type, size=dynamic_dim_val, name=node.name,
                            )
                        if plan.has_scoped:
                            self._vla_stack_base = self._save_vla_stack(self.builder)
                        self.define(node.name, (ir.PointerType(elem_ir_type), var_addr))
                        self._mark_vla_binding(var_addr, dynamic_dim_val)
                        if self._has_unsigned_scalar_pointee(node.type):
                            self._mark_unsigned_pointee(var_addr)
                        return None, var_addr
                    array_list.append(dim_val)
                    elem_ir_type = self._resolve_ast_type(array_next_type)
                    break

                elif isinstance(array_next_type, c_ast.ArrayDecl):
                    dim_val = self._eval_dim(array_node.dim)
                    if (
                        dim_val == 0
                        and array_node is node.type
                        and inferred_top_dim is not None
                    ):
                        dim_val = inferred_top_dim
                    array_list.append(dim_val)
                    array_node = array_next_type
                    continue
                elif isinstance(array_next_type, c_ast.PtrDecl):
                    # Array of pointers: int *arr[3]
                    dim = self._eval_dim(array_node.dim)
                    if (
                        dim == 0
                        and array_node is node.type
                        and inferred_top_dim is not None
                    ):
                        dim = inferred_top_dim
                    elem_ir = self._resolve_ast_type(array_next_type)
                    elem_ir_type = elem_ir
                    dims = array_list + [dim]
                    arr_ir = elem_ir
                    for current_dim in reversed(dims):
                        arr_ir = self._checked_array_ir_type(arr_ir, current_dim)
                    arr_ir.dim_array = dims
                    if not self.in_global:
                        var_addr = self._alloca_in_entry(arr_ir, node.name)
                        self.define(node.name, (arr_ir, var_addr))
                    else:
                        var_addr, write_initializer = self._prepare_file_scope_object(
                            node.name,
                            arr_ir,
                            storage=node.storage,
                            has_initializer=node.init is not None,
                        )
                        if var_addr is None:
                            return None, None
                    var_ir_type = arr_ir
                    break
                else:
                    raise Exception("TODO implement")

            if var_addr is None:
                var_ir_type = elem_ir_type
                for dim in reversed(array_list):
                    var_ir_type = self._checked_array_ir_type(var_ir_type, dim)
                var_ir_type.dim_array = array_list
                if not self.in_global:
                    var_addr = self._alloca_in_entry(var_ir_type, node.name)
                else:
                    var_addr, write_initializer = self._prepare_file_scope_object(
                        node.name,
                        var_ir_type,
                        storage=node.storage,
                        has_initializer=node.init is not None,
                    )
                    if var_addr is None:
                        return None, None
                self.define(node.name, (var_ir_type, var_addr))

            if self._has_unsigned_scalar_pointee(node.type):
                self._mark_unsigned_pointee(var_addr)

            # Handle array initialization: int a[3] = {1, 2, 3}; or
            # char s[] = "hi"; or const char *names[] = {"a", helper};
            if node.init is not None:
                if self.in_global:
                    if write_initializer:
                        try:
                            const_init = self._build_const_init(node.init, var_ir_type, var_addr)
                            str(const_init)
                            var_addr.initializer = const_init
                        except CodegenError:
                            raise
                        except Exception as exc:
                            raise ValueError(
                                "global array initializer could not be lowered as "
                                "a compile-time constant"
                            ) from exc
                elif self._is_constant_table(node.init) and "volatile" not in (node.quals or ()):
                    self._copy_constant_table(var_addr, var_ir_type, node.init)
                elif isinstance(node.init, c_ast.InitList):
                    self._safe_store(self._zero_initializer(var_ir_type), var_addr)
                    self._init_runtime_value(var_addr, var_ir_type, node.init)
                elif self._is_array_string_initializer(node.init, var_ir_type):
                    self._safe_store(self._zero_initializer(var_ir_type), var_addr)
                    data = self._string_literal_data(node.init)
                    idx0 = ir.Constant(int64_t, 0)
                    for i, value in enumerate(data[: var_ir_type.count]):
                        elem_ptr = self.builder.gep(
                            var_addr,
                            [idx0, ir.Constant(int64_t, i)],
                            inbounds=True,
                        )
                        self.builder.store(ir.Constant(elem_ir_type, value), elem_ptr)
            elif self.in_global and write_initializer:
                var_addr.initializer = self._zero_initializer(var_ir_type)

        elif isinstance(node.type, c_ast.PtrDecl):

            point_level = 1
            sub_node = node.type
            resolved_pointee_type = None
            write_initializer = True

            while True:
                sub_next_type = sub_node.type
                if isinstance(sub_next_type, c_ast.TypeDecl):
                    if isinstance(sub_next_type.type, c_ast.Struct):
                        # pointer to struct: struct { int x; } *p
                        resolved_pointee_type = self.codegen_Struct(sub_next_type.type)
                        type_str = "struct"
                    elif isinstance(sub_next_type.type, c_ast.Union):
                        resolved_pointee_type = self.codegen_Union(sub_next_type.type)
                        type_str = "union"
                    elif isinstance(sub_next_type.type, c_ast.Enum):
                        self.codegen_Enum(sub_next_type.type)
                        resolved_pointee_type = int32_t
                        type_str = "int"
                    else:
                        type_str = sub_next_type.type.names
                        resolved = self._get_ir_type(type_str)
                        if isinstance(resolved, ir.Type):
                            resolved_pointee_type = resolved
                        if _is_struct_ir_type(resolved):
                            type_str = "struct"
                    break
                elif isinstance(sub_next_type, c_ast.PtrDecl):
                    point_level += 1
                    sub_node = sub_next_type
                    continue
                elif isinstance(sub_next_type, c_ast.ArrayDecl):
                    resolved_pointee_type = self._build_array_ir_type(sub_next_type)
                    type_str = "array"
                    break
                elif isinstance(sub_next_type, c_ast.FuncDecl) and point_level > 1:
                    # A pointer to a function pointer: int (**fp)(int, int)
                    resolved_pointee_type = self._build_func_ptr_type(sub_next_type)
                    type_str = "function pointer"
                    point_level -= 1
                    break
                elif isinstance(sub_next_type, c_ast.FuncDecl):
                    # Function pointer: int (*fp)(int, int)
                    func_ir_type = self._build_func_ptr_type(sub_next_type)
                    if not self.in_global:
                        var_addr = self._alloca_in_entry(func_ir_type, node.name)
                        self.define(node.name, (func_ir_type, var_addr))
                    else:
                        var_addr, write_initializer = self._prepare_file_scope_object(
                            node.name,
                            func_ir_type,
                            storage=node.storage,
                            has_initializer=node.init is not None,
                        )
                        if var_addr is None:
                            return None, None
                    if self._func_decl_returns_unsigned(sub_next_type):
                        self._mark_unsigned_return(var_addr)
                    if node.init is not None:
                        if self.in_global and isinstance(node.init, c_ast.Cast):
                            # There is no builder to emit the conversion.
                            init_val = self._build_const_init(node.init, func_ir_type)
                        else:
                            init_val, _ = self.codegen(node.init)
                        # For global scope, set as initializer directly
                        if self.in_global and isinstance(var_addr, ir.GlobalVariable):
                            # NULL (i64 0) → null pointer of correct type
                            if (isinstance(init_val.type, ir.IntType)
                                    and isinstance(init_val, ir.Constant)
                                    and self._constant_raw_value(init_val) == 0):
                                init_val = ir.Constant(
                                    var_addr.value_type, None
                                )
                            var_addr.initializer = init_val
                        else:
                            if (
                                isinstance(init_val, ir.Constant)
                                and isinstance(init_val.type, ir.IntType)
                                and self._constant_raw_value(init_val) == 0
                            ):
                                init_val = ir.Constant(func_ir_type, None)
                            elif init_val.type != func_ir_type:
                                init_val = self._implicit_convert(
                                    init_val, func_ir_type
                                )
                            self._safe_store(init_val, var_addr)
                    return None, var_addr
                pass

            if resolved_pointee_type is not None:
                ir_type = resolved_pointee_type
                if isinstance(ir_type, ir.VoidType):
                    ir_type = int8_t
                for _ in range(point_level):
                    ir_type = ir.PointerType(ir_type)
                if not self.in_global:
                    var_addr = self._alloca_in_entry(ir_type, node.name)
                    self.define(node.name, (ir_type, var_addr))
                else:
                    var_addr, write_initializer = self._prepare_file_scope_object(
                        node.name,
                        ir_type,
                        storage=node.storage,
                        has_initializer=node.init is not None,
                    )
                    if var_addr is None:
                        return None, None
                var_ir_type = ir_type
            else:
                if self.in_global:
                    pointee_ir_type = self._get_ir_type(type_str)
                    if isinstance(pointee_ir_type, ir.VoidType):
                        pointee_ir_type = int8_t
                    for _ in range(point_level):
                        pointee_ir_type = ir.PointerType(pointee_ir_type)
                    var_ir_type = pointee_ir_type
                    var_addr, write_initializer = self._prepare_file_scope_object(
                        node.name,
                        var_ir_type,
                        storage=node.storage,
                        has_initializer=node.init is not None,
                    )
                    if var_addr is None:
                        return None, None
                else:
                    var_addr, var_ir_type = self.create_entry_block_alloca(
                        node.name,
                        type_str,
                        1,
                        point_level=point_level,
                        storage=node.storage,
                    )

            if self._has_unsigned_scalar_pointee(node.type):
                self._mark_unsigned_pointee(var_addr)

            if node.init is not None:
                if self.in_global:
                    if write_initializer:
                        try:
                            const_init = self._build_const_init(node.init, var_ir_type, var_addr)
                            str(const_init)
                            var_addr.initializer = const_init
                        except Exception as exc:
                            # A null pointer here would be silently wrong code.
                            raise ValueError(
                                "global pointer initializer could not be lowered as "
                                "a compile-time constant"
                            ) from exc
                else:
                    init_val, _ = self.codegen(node.init)
                    init_val = self._decay_array_expr_to_pointer(
                        node.init, init_val, f"{node.name}.initdecay"
                    )
                    if isinstance(init_val.type, ir.ArrayType) and isinstance(
                        var_ir_type, ir.PointerType
                    ):
                        init_val = self._implicit_convert(init_val, var_ir_type)
                    elif init_val.type != var_ir_type:
                        init_val = self._implicit_convert(init_val, var_ir_type)
                    self._safe_store(init_val, var_addr)
        else:
            return None, None

        return None, var_addr
