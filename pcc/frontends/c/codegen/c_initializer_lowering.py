"""Constant and runtime aggregate initializer lowering for the C frontend.

The mixin consumes type, layout, signedness, and conversion policy through the
CCodeGenerator facade; it does not define those shared policies.
"""

from pcc.frontends.c.c_character_literals import c_string_units
from pcc.backend.wide_float import llvm_float_literal
from pcc.ir.compat import ir_c as ir

from pcc.frontends.c.codegen.c_complex_lowering import ComplexInitializerError
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.codegen.c_float_constants import ConstFloatValue
from pcc.frontends.c.codegen.c_layout import BitFieldRef
from pcc.frontends.c.codegen.c_layout import floating_ir_width
from pcc.frontends.c.codegen.c_layout import ir_body_align
from pcc.frontends.c.codegen.c_layout import is_complex_ir_type
from pcc.frontends.c.codegen.c_layout import is_struct_ir_type as _is_struct_ir_type
from pcc.frontends.c.codegen.c_types import int8_t, int64_t, voidptr_t
from pcc.frontends.c.ast import c_ast as c_ast


# The entry of a subobject that no initializer names; C zeroes it.
UNINITIALIZED = c_ast.InitList([])


_ARITHMETIC_NAMES = frozenset(("char", "short", "int", "long", "signed", "unsigned", "float", "double", "_Bool"))


def _names_basic_type(typename):
    """Whether a type-id is spelled with the keywords of an arithmetic type, and not as a pointer or a typedef."""
    named = typename.type
    return (isinstance(named, c_ast.TypeDecl) and isinstance(named.type, c_ast.IdentifierType)
            and _ARITHMETIC_NAMES.issuperset(named.type.names))


class DesignatorError(CodegenError):
    """An initializer list pcc cannot place; never a silent zero."""


class _PlacedInitList(c_ast.InitList):
    """A resolved list: entry i initializes subobject i, or the one union member it names."""


class _UnionMember(c_ast.Constant):
    """The index of the union member that a resolved initializer list sets."""


class _AddressByte:
    """One byte of an address in a static object. Only the linker knows its value."""

    def __init__(self, address, index):
        self.address = address
        self.index = index


class CInitializerLoweringMixin:

    def _zero_initializer(self, ir_type):
        if isinstance(ir_type, ir.PointerType):
            return ir.Constant(ir_type, None)
        if self._is_floating_ir_type(ir_type):
            return ir.Constant(ir_type, 0.0)
        if isinstance(ir_type, ir.IntType):
            return ir.Constant(ir_type, 0)
        return ir.Constant(ir_type, None)

    def _make_global_string_constant(self, raw, name_hint="str"):
        data = bytearray(c_string_units(raw) + [0])
        arr_type = ir.ArrayType(int8_t, len(data))
        gv = ir.GlobalVariable(
            self.module, arr_type, self.module.get_unique_name(name_hint)
        )
        gv.initializer = ir.Constant(arr_type, data)
        gv.global_constant = True
        gv.linkage = "internal"
        return gv

    def _make_global_string_literal_constant(self, node, name_hint="str"):
        data = self._string_literal_data(node)
        is_wide = self._is_wide_string_constant(node)
        # Deduplicate identical string literals so that `foo(s)` and
        # `s + 2` — which both reference the same source-level
        # `const char *s = "...";` — compare equal at runtime. Without
        # dedup each reference created a fresh `@ssastr.N` and pointer
        # equality failed (gcc_torture pr34415.c).
        cache = getattr(self, "_string_literal_cache", None)
        if cache is None:
            cache = {}
            self._string_literal_cache = cache
        cache_key = (is_wide, tuple(data))
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        if is_wide:
            elem_type = self._wide_string_element_type()
            values = [ir.Constant(elem_type, cp) for cp in data]
            arr_type = ir.ArrayType(elem_type, len(values))
            initializer = ir.Constant(arr_type, values)
        else:
            elem_type = int8_t
            arr_type = ir.ArrayType(elem_type, len(data))
            initializer = ir.Constant(arr_type, data)
        gv = ir.GlobalVariable(
            self.module, arr_type, self.module.get_unique_name(name_hint)
        )
        gv.initializer = initializer
        gv.global_constant = True
        gv.linkage = "internal"
        cache[cache_key] = gv
        return gv

    def _compound_literal_ir_type(self, ast_type, init_node=None):
        if isinstance(ast_type, c_ast.ArrayDecl):
            return self._build_array_ir_type(ast_type, init_node=init_node)
        return self._resolve_ast_type(ast_type)

    def _materialize_global_compound_literal(self, ast_type, init_node):
        cache_key = id(init_node)
        cached = self._global_compound_literal_cache.get(cache_key)
        if cached is not None:
            return cached

        ir_type = self._compound_literal_ir_type(ast_type, init_node)
        gv = ir.GlobalVariable(
            self.module,
            ir_type,
            self.module.get_unique_name("compoundlit"),
        )
        self._define_static_initializer(gv, init_node, ir_type)
        gv.linkage = "internal"
        self._global_compound_literal_cache[cache_key] = gv
        return gv

    def _const_pointer_to_first_elem(self, gv, target_type):
        idx0 = ir.Constant(int64_t, 0)
        ptr = gv.gep([idx0, idx0])
        return ptr if ptr.type == target_type else ptr.bitcast(target_type)

    def _is_little_endian(self):
        return not str(self.module.data_layout).startswith("E")

    def _zero_bytes(self, size):
        return [ir.Constant(int8_t, 0) for _ in range(size)]

    def _scalar_init_node(self, init_node):
        if not isinstance(init_node, c_ast.InitList):
            return init_node
        if not init_node.exprs:
            return None
        return self._scalar_init_node(init_node.exprs[0])

    def _initializer_slot_count(self, ir_type):
        if getattr(ir_type, "is_union", False):
            member_names = self._aggregate_member_names(ir_type)
            if not member_names:
                return 1
            return self._initializer_slot_count(
                self._aggregate_member_ir_type(ir_type, 0)
            )

        if isinstance(ir_type, ir.ArrayType):
            return ir_type.count * self._initializer_slot_count(ir_type.element)

        if _is_struct_ir_type(ir_type):
            if getattr(ir_type, "has_custom_layout", False):
                layouts = getattr(ir_type, "field_layouts_by_index", None) or []
                if layouts:
                    return sum(
                        self._initializer_slot_count(layout.semantic_ir_type)
                        for layout in layouts
                    )
            return sum(
                self._initializer_slot_count(member_type)
                for member_type in getattr(ir_type, "elements", ())
            )

        return 1

    def _initializer_expr_consumption(self, exprs, ir_type):
        if not exprs:
            return 0

        first_expr = exprs[0]
        if (
            isinstance(first_expr, c_ast.InitList)
            or self._is_array_string_initializer(first_expr, ir_type)
            or self._initializer_expr_matches_type(first_expr, ir_type)
        ):
            return 1

        if getattr(ir_type, "is_union", False):
            return 1

        if isinstance(ir_type, ir.ArrayType):
            consumed = 0
            remaining = list(exprs)
            for _ in range(ir_type.count):
                if not remaining:
                    break
                step = self._initializer_expr_consumption(remaining, ir_type.element)
                if step <= 0:
                    break
                consumed += step
                remaining = remaining[step:]
            return max(consumed, 1)

        if _is_struct_ir_type(ir_type):
            consumed = 0
            remaining = list(exprs)
            for member_type in self._aggregate_member_ir_types(ir_type):
                if not remaining:
                    break
                step = self._initializer_expr_consumption(remaining, member_type)
                if step <= 0:
                    break
                consumed += step
                remaining = remaining[step:]
            return max(consumed, 1)

        return 1

    def _is_char_array_string_initializer(self, init_node, ir_type):
        return (
            self._is_string_constant(init_node)
            and not self._is_wide_string_constant(init_node)
            and isinstance(ir_type, ir.ArrayType)
            and isinstance(ir_type.element, ir.IntType)
            and ir_type.element.width == 8
        )

    def _is_wchar_array_string_initializer(self, init_node, ir_type):
        return (
            self._is_wide_string_constant(init_node)
            and isinstance(ir_type, ir.ArrayType)
            and isinstance(ir_type.element, ir.IntType)
            and ir_type.element.width == self._wide_string_element_type().width
        )

    def _is_array_string_initializer(self, init_node, ir_type):
        return self._is_char_array_string_initializer(
            init_node, ir_type
        ) or self._is_wchar_array_string_initializer(init_node, ir_type)

    def _normalize_array_init_list(self, init_node, elem_ir_type):
        if not isinstance(init_node, c_ast.InitList):
            return init_node

        exprs = list(getattr(init_node, "exprs", None) or [])
        if not exprs:
            return init_node

        if any(
            isinstance(expr, (c_ast.InitList, c_ast.NamedInitializer))
            or self._is_array_string_initializer(expr, elem_ir_type)
            for expr in exprs
        ):
            return init_node

        slots = self._initializer_slot_count(elem_ir_type)
        if slots <= 1:
            return init_node

        grouped_exprs = []
        cursor = 0
        while cursor < len(exprs):
            consumed = self._initializer_expr_consumption(exprs[cursor:], elem_ir_type)
            if consumed <= 1:
                grouped_exprs.append(exprs[cursor])
                cursor += 1
                continue
            grouped_exprs.append(
                c_ast.InitList(exprs[cursor : cursor + consumed], init_node.coord)
            )
            cursor += consumed
        return c_ast.InitList(grouped_exprs, init_node.coord)

    def _designator_index_bounds(self, designator):
        if isinstance(designator, c_ast.RangeDesignator):
            try:
                start = int(self._eval_const_numeric(designator.start))
                end = int(self._eval_const_numeric(designator.end))
            except Exception:
                return None
            if end < start:
                start, end = end, start
            return start, end
        try:
            index = int(self._eval_const_numeric(designator))
        except Exception:
            return None
        return index, index

    def _ordered_array_init_exprs(self, init_node, ir_type):
        """One initializer or None for each element, in order."""
        exprs = self._resolve_designators(init_node, ir_type).exprs or []
        return [None if expr is UNINITIALIZED else expr for expr in exprs]

    def _initializer_subobjects(self, ir_type):
        """The types an initializer list of this aggregate fills in order; None for a type without parts.

        An unnamed bit-field takes no initializer (C11 6.7.9p9), so its entry is None.
        """
        if getattr(ir_type, "is_union", False):
            return [None if name is None and index in ir_type.bitfield_layouts
                    else self._refine_member_ir_type(ir_type, index, self._aggregate_member_ir_type(ir_type, index))
                    for index, name in enumerate(self._aggregate_member_names(ir_type))]
        if not _is_struct_ir_type(ir_type):
            return None
        layouts = getattr(ir_type, "field_layouts_by_index", None) or ()
        if getattr(ir_type, "has_custom_layout", False) and layouts:
            return [None if layout.is_bitfield and layout.name is None else layout.semantic_ir_type
                    for layout in layouts]
        return [self._refine_member_ir_type(ir_type, index, element) for index, element in enumerate(ir_type.elements)]

    def _subobject_type(self, ir_type, path):
        for index in path:
            ir_type = (ir_type.element if isinstance(ir_type, ir.ArrayType)
                       else self._initializer_subobjects(ir_type)[index])
        return ir_type

    def _next_subobject(self, ir_type, path):
        """The path of the subobject after ``path`` in the order of C11 6.7.9p17, or None at the end."""
        while path:
            path, index = path[:-1], path[-1] + 1
            parent = self._subobject_type(ir_type, path)
            if isinstance(parent, ir.ArrayType):
                if parent.count == 0 or index < parent.count:
                    return (*path, index)
            elif index == 0 or not getattr(parent, "is_union", False):
                parts = self._initializer_subobjects(parent)
                while index < len(parts) and parts[index] is None:
                    index += 1
                if index < len(parts):
                    return (*path, index)
        return None

    def _elided_brace_path(self, ir_type, path, expr):
        """C11 6.7.9p20: an expression that is no initializer of an aggregate starts at its first part."""
        while True:
            current = self._subobject_type(ir_type, path)
            if (isinstance(expr, c_ast.InitList) or self._is_array_string_initializer(expr, current)):
                return path
            if isinstance(current, ir.ArrayType):
                first = 0 if current.count else None
            else:
                parts = self._initializer_subobjects(current)
                if parts is None:
                    return path
                first = next((index for index, part in enumerate(parts) if part is not None), None)
            if first is None or self._initializer_expr_matches_type(expr, current):
                return path
            path = (*path, first)

    def _designated_paths(self, ir_type, designators):
        """The subobjects a designator list names; a GNU range names several."""
        paths = [()]
        for designator in designators:
            current = self._subobject_type(ir_type, paths[0])
            if isinstance(current, ir.ArrayType):
                bounds = self._designator_index_bounds(designator)
                if bounds is None or bounds[0] < 0 or current.count and bounds[1] >= current.count:
                    raise DesignatorError("array designator does not name an element")
                paths = [(*path, index) for path in paths for index in range(bounds[0], bounds[1] + 1)]
                continue
            name = designator.name if isinstance(designator, c_ast.ID) else None
            member = (self._aggregate_field_path(current, name)
                      if name is not None and self._initializer_subobjects(current) is not None else None)
            if member is None:
                raise DesignatorError(f"designator '{name}' does not name a member")
            paths = [(*path, *member) for path in paths]
        return paths

    def _resolve_designators(self, init_node, ir_type):
        """Rewrite a list with designators as one initializer for each subobject.

        C11 6.7.9p17-20: a designator starts at the subobject it names, and
        the expressions after it continue with the next subobject, also inside
        a member. A later initializer replaces an earlier one of the same part.
        """
        if isinstance(init_node, _PlacedInitList) or not init_node.exprs or not (
                any(isinstance(expr, c_ast.NamedInitializer) for expr in init_node.exprs)
                or self._has_unnamed_bitfield(ir_type)):
            return init_node
        return self._initializer_from_parts(self._initializer_parts(init_node, ir_type), ir_type, init_node.coord)

    def _has_unnamed_bitfield(self, ir_type):
        if isinstance(ir_type, ir.ArrayType):
            return self._has_unnamed_bitfield(ir_type.element)
        parts = self._initializer_subobjects(ir_type) or ()
        return any(part is None or self._has_unnamed_bitfield(part) for part in parts)

    def _initializer_parts(self, init_node, ir_type):
        parts, path = {}, self._next_subobject(ir_type, (-1,))
        for expr in init_node.exprs or []:
            if isinstance(expr, c_ast.NamedInitializer):
                paths, expr = self._designated_paths(ir_type, expr.name), expr.expr
            elif path is None:
                break  # An excess initializer has no object.
            else:
                paths = [self._elided_brace_path(ir_type, path, expr)]
            for path in paths:
                self._set_initializer_part(parts, ir_type, path, expr)
            path = self._next_subobject(ir_type, path)
        return parts

    def _set_initializer_part(self, parts, ir_type, path, expr):
        for depth, index in enumerate(path):
            if index not in parts and getattr(self._subobject_type(ir_type, path[:depth]), "is_union", False):
                parts.clear()  # The union now holds another member.
            if depth == len(path) - 1:
                parts[index] = expr
                return
            inner = parts.get(index, {})
            if isinstance(inner, c_ast.InitList):
                inner = self._initializer_parts(inner, self._subobject_type(ir_type, path[:depth + 1]))
            elif not isinstance(inner, dict):
                raise DesignatorError("a designator for a part of an object that an expression initializes "
                                      "is not implemented")
            parts[index] = inner
            parts = inner

    def _initializer_from_parts(self, parts, ir_type, coord):
        if not isinstance(parts, dict):
            return parts
        if getattr(ir_type, "is_union", False):
            (index, part), = parts.items()
            part = self._initializer_from_parts(part, self._subobject_type(ir_type, (index,)), coord)
            return _PlacedInitList([c_ast.NamedInitializer([_UnionMember("int", str(index))], part, coord)], coord)
        return _PlacedInitList([
            self._initializer_from_parts(parts[index], self._subobject_type(ir_type, (index,)), coord)
            if index in parts else UNINITIALIZED for index in range(max(parts) + 1)], coord)

    def _aggregate_member_ir_types(self, ir_type):
        if getattr(ir_type, "is_union", False):
            if getattr(ir_type, "elements", None):
                return [self._aggregate_member_ir_type(ir_type, 0)]
            return []

        if getattr(ir_type, "has_custom_layout", False):
            layouts = getattr(ir_type, "field_layouts_by_index", None) or []
            if layouts:
                return [layout.semantic_ir_type for layout in layouts]

        if _is_struct_ir_type(ir_type):
            return list(getattr(ir_type, "elements", ()) or [])

        return []

    def _normalize_struct_init_list(self, init_node, ir_type, *, recursive=True):
        if not isinstance(init_node, c_ast.InitList):
            return init_node

        exprs = list(getattr(init_node, "exprs", None) or [])
        if not exprs:
            return init_node

        if any(isinstance(expr, c_ast.NamedInitializer) for expr in exprs):
            return init_node

        member_types = self._aggregate_member_ir_types(ir_type)
        if not member_types:
            return init_node

        normalized = []
        cursor = 0
        for member_type in member_types:
            if cursor >= len(exprs):
                break

            expr = exprs[cursor]
            if isinstance(expr, c_ast.InitList):
                normalized.append(self._normalize_initializer_for_type(expr, member_type) if recursive else expr)
                cursor += 1
                continue

            if self._is_array_string_initializer(expr, member_type):
                normalized.append(expr)
                cursor += 1
                continue

            if self._initializer_expr_matches_type(expr, member_type):
                normalized.append(expr)
                cursor += 1
                continue

            consumed = self._initializer_expr_consumption(exprs[cursor:], member_type)
            if consumed <= 1:
                normalized.append(expr)
                cursor += 1
                continue

            member_init = c_ast.InitList(
                exprs[cursor : cursor + consumed], init_node.coord
            )
            normalized.append(self._normalize_initializer_for_type(member_init, member_type) if recursive else member_init)
            cursor += consumed

        if cursor < len(exprs):
            normalized.extend(exprs[cursor:])

        return c_ast.InitList(normalized, init_node.coord)

    def _normalize_union_init_list(self, init_node, ir_type):
        if not isinstance(init_node, c_ast.InitList):
            return init_node

        exprs = list(getattr(init_node, "exprs", None) or [])
        if not exprs:
            return init_node

        field_index, field_type, member_init = self._select_union_initializer(
            init_node, ir_type
        )
        if field_index is None or member_init is None:
            return init_node

        normalized_member = self._normalize_initializer_for_type(member_init, field_type)
        if normalized_member is member_init:
            return init_node

        if isinstance(exprs[0], c_ast.NamedInitializer):
            return _PlacedInitList([c_ast.NamedInitializer(
                exprs[0].name, normalized_member, exprs[0].coord)], init_node.coord)

        return normalized_member

    def _initializer_expr_matches_type(self, expr, ir_type):
        if expr is None:
            return False
        try:
            expr_ir_type = self._infer_sizeof_operand_ir_type(expr)
        except Exception:
            return False

        if str(expr_ir_type) == str(ir_type):
            return True

        if isinstance(expr_ir_type, ir.ArrayType) and isinstance(ir_type, ir.ArrayType):
            return self._are_compatible_object_ir_types(expr_ir_type, ir_type)

        return False

    def _compound_literal_operand(self, node, ir_type):
        """What a compound literal gives an object of ``ir_type`` that it initializes.

        An aggregate takes over its list. A scalar takes the literal's value:
        the address of an array's first element, or the converted initializer
        of a scalar (C11 6.5.2.5, 6.3.2.1p3).
        """
        if not isinstance(node, c_ast.CompoundLiteral):
            return node
        if not isinstance(ir_type, (ir.IntType, ir.PointerType)) and not self._is_floating_ir_type(ir_type):
            return node.init
        if isinstance(self._compound_literal_ir_type(node.type.type, node.init), ir.ArrayType):
            return node
        scalar = self._scalar_init_node(node.init)
        return node.init if scalar is None else c_ast.Cast(node.type, scalar, node.coord)

    def _normalize_initializer_for_type(self, init_node, ir_type):
        if self._is_array_string_initializer(init_node, ir_type):
            return init_node

        if isinstance(init_node, c_ast.CompoundLiteral):
            if self._initializer_expr_matches_type(init_node, ir_type):
                return init_node
            init_node = self._compound_literal_operand(init_node, ir_type)

        if not isinstance(init_node, c_ast.InitList):
            if (
                isinstance(ir_type, ir.ArrayType)
                and not self._initializer_expr_matches_type(init_node, ir_type)
            ):
                return c_ast.InitList([init_node], getattr(init_node, "coord", None))
            if (
                (_is_struct_ir_type(ir_type) or getattr(ir_type, "is_union", False))
                and not self._initializer_expr_matches_type(init_node, ir_type)
            ):
                return c_ast.InitList([init_node], getattr(init_node, "coord", None))
            return init_node

        exprs = list(getattr(init_node, "exprs", None) or [])
        if (
            len(exprs) == 1
            and self._is_array_string_initializer(exprs[0], ir_type)
        ):
            return exprs[0]

        if isinstance(ir_type, ir.ArrayType) or self._initializer_subobjects(ir_type) is not None:
            init_node = self._resolve_designators(init_node, ir_type)
            if isinstance(init_node, _PlacedInitList) and not getattr(ir_type, "is_union", False):
                return _PlacedInitList([
                    expr if expr is UNINITIALIZED
                    else self._normalize_initializer_for_type(expr, self._subobject_type(ir_type, (index,)))
                    for index, expr in enumerate(init_node.exprs)], init_node.coord)

        if isinstance(ir_type, ir.ArrayType):
            grouped = self._normalize_array_init_list(init_node, ir_type.element)
            exprs = list(getattr(grouped, "exprs", None) or [])
            normalized = []
            for expr in exprs:
                normalized.append(self._normalize_initializer_for_type(expr, ir_type.element))
            return c_ast.InitList(normalized, grouped.coord)

        if getattr(ir_type, "is_union", False):
            return self._normalize_union_init_list(init_node, ir_type)

        if _is_struct_ir_type(ir_type):
            grouped = self._normalize_struct_init_list(init_node, ir_type)
            exprs = list(getattr(grouped, "exprs", None) or [])
            member_types = self._aggregate_member_ir_types(ir_type)
            normalized = []
            for index, expr in enumerate(exprs):
                if index < len(member_types):
                    normalized.append(
                        self._normalize_initializer_for_type(expr, member_types[index])
                    )
                else:
                    normalized.append(expr)
            return c_ast.InitList(normalized, grouped.coord)

        return init_node

    def _ordered_struct_init_exprs(self, init_node, ir_type):
        """One initializer or None for each member, in order."""
        exprs = self._resolve_designators(init_node, ir_type).exprs or []
        return [None if expr is UNINITIALIZED else expr for expr in exprs]

    def _build_const_address(self, init_node):
        """The address constant of the object or function ``init_node`` names.

        None when ``init_node`` is not an lvalue with a constant address.
        """
        if isinstance(init_node, c_ast.ID):
            try:
                _, sym = self.lookup(init_node.name)
            except Exception:
                return None
            if isinstance(sym, (ir.Function, ir.GlobalVariable)):
                return sym
            return None

        if isinstance(init_node, c_ast.CompoundLiteral):
            return self._materialize_global_compound_literal(
                init_node.type.type,
                init_node.init,
            )

        # Plain string / wstring literal used as a const address base
        # (e.g. `void *foo[] = {(void *)&("X"[0])};` in gcc_torture
        # 921019-1.c). Return a pointer to the materialized global.
        if isinstance(init_node, c_ast.Constant) and init_node.type in ("string", "wstring"):
            gv = self._make_global_string_literal_constant(init_node, name_hint="ssastr")
            return gv

        if isinstance(init_node, c_ast.UnaryOp) and init_node.op == "*":
            return self._constant_pointer_value(init_node.expr)

        if isinstance(init_node, c_ast.ArrayRef):
            # C11 6.5.2.1p2: a[i] and i[a] are the same element.
            address = self._constant_element_address(init_node.name, init_node.subscript)
            return address or self._constant_element_address(init_node.subscript, init_node.name)

        if isinstance(init_node, c_ast.StructRef):
            if init_node.type == "->":
                base_addr = self._constant_pointer_value(init_node.name)
            else:
                base_addr = self._build_const_address(init_node.name)
            if base_addr is None or not isinstance(
                getattr(base_addr, "type", None), ir.PointerType
            ):
                return None
            aggregate_type = base_addr.type.pointee
            try:
                offset, field_type = self._get_aggregate_field_info(
                    aggregate_type, init_node.field.name
                )
            except Exception:
                return None

            if (
                hasattr(aggregate_type, "members")
                and init_node.field.name in aggregate_type.members
                and not getattr(aggregate_type, "has_custom_layout", False)
                and not getattr(aggregate_type, "is_union", False)
            ):
                idx0 = ir.Constant(int64_t, 0)
                field_index = aggregate_type.members.index(init_node.field.name)
                try:
                    return base_addr.gep(
                        [idx0, ir.Constant(ir.IntType(32), field_index)]
                    )
                except Exception:
                    return None

            try:
                byte_base = base_addr.bitcast(ir.PointerType(int8_t))
                byte_addr = byte_base.gep([ir.Constant(int64_t, offset)])
                return byte_addr.bitcast(ir.PointerType(field_type))
            except Exception:
                return None

        return None

    def _constant_pointer_value(self, node):
        """The value of a pointer expression made from an address constant.

        An array has the value of a pointer to its first element. None when the
        value is not an address constant (C11 6.6p9), for example because it
        must be read from a variable.
        """
        if isinstance(node, c_ast.Cast):
            cast_type = self._resolve_ast_type(node.to_type.type)
            if not isinstance(cast_type, ir.PointerType):
                return None
            value = self._constant_pointer_value(node.expr)
            if value is None or isinstance(value, ir.Function) or value.type == cast_type:
                return value
            return value.bitcast(cast_type)
        if isinstance(node, c_ast.TernaryOp):
            chosen = node.iftrue if self._eval_const_numeric(node.cond) else node.iffalse
            return self._constant_pointer_value(chosen)
        if isinstance(node, c_ast.UnaryOp) and node.op == "&":
            return self._build_const_address(node.expr)
        if isinstance(node, c_ast.BinaryOp):
            if node.op not in ("+", "-"):
                return None
            address = self._constant_element_address(node.left, node.right, negative=node.op == "-")
            if address is None and node.op == "+":
                address = self._constant_element_address(node.right, node.left)
            return address
        address = self._build_const_address(node)
        if address is None or isinstance(address, ir.Function):
            return address
        array_type = address.type.pointee
        if not isinstance(array_type, ir.ArrayType):
            return None
        if isinstance(address, ir.GlobalVariable):
            return self._const_pointer_to_first_elem(address, ir.PointerType(array_type.element))
        return address.bitcast(ir.PointerType(array_type.element))

    def _constant_element_address(self, base, subscript, *, negative=False):
        """The address ``base + subscript`` for a constant array or pointer."""
        address = None
        if not isinstance(base, (c_ast.Cast, c_ast.BinaryOp)):
            address = self._build_const_address(base)
        in_array = (address is not None and not isinstance(address, ir.Function)
                    and isinstance(address.type.pointee, ir.ArrayType))
        if not in_array:
            address = self._constant_pointer_value(base)
        if address is None or isinstance(address, ir.Function):
            return None
        try:
            index = int(self._eval_const_numeric(subscript))
        except Exception:
            return None
        offset = ir.Constant(int64_t, -index if negative else index)
        try:
            return address.gep([ir.Constant(int64_t, 0), offset] if in_array else [offset])
        except Exception:
            return None

    def _build_pointer_const(self, init_node, ir_type):
        init_node = self._compound_literal_operand(init_node, ir_type)
        if isinstance(init_node, c_ast.InitList):
            if init_node.exprs:
                return self._build_pointer_const(init_node.exprs[0], ir_type)
            return ir.Constant(ir_type, None)
        if isinstance(init_node, c_ast.TernaryOp):
            condition = self._eval_const_numeric(init_node.cond)
            chosen = init_node.iftrue if condition else init_node.iffalse
            return self._build_pointer_const(chosen, ir_type)
        if isinstance(init_node, c_ast.Cast):
            cast_type = self._resolve_ast_type(init_node.to_type.type)
            if isinstance(cast_type, ir.PointerType):
                return self._build_pointer_const(init_node.expr, ir_type)
            # Arithmetic casts carry width/sign semantics; let the typed
            # evaluator apply them before converting the integer to an address.
        if self._is_string_constant(init_node):
            gv = self._make_global_string_literal_constant(init_node)
            return self._const_pointer_to_first_elem(gv, ir_type)
        if isinstance(init_node, c_ast.ID):
            try:
                _, sym = self.lookup(init_node.name)
            except Exception:
                sym = None
            if isinstance(sym, ir.Function):
                if sym.type == ir_type:
                    return sym
                try:
                    return sym.bitcast(ir_type)
                except AttributeError:
                    # llvmlite Function values do not expose bitcast().
                    # With opaque pointers, a function symbol is already a
                    # valid ptr constant for object-pointer initializers such
                    # as `void *p = fn` or `{ (void *)fn }`.
                    if isinstance(ir_type, ir.PointerType):
                        return sym
                    return None
            if isinstance(sym, ir.GlobalVariable):
                if isinstance(sym.type.pointee, ir.ArrayType):
                    return self._const_pointer_to_first_elem(sym, ir_type)
                if sym.type == ir_type:
                    return sym
                if isinstance(sym.type, ir.PointerType):
                    return sym.bitcast(ir_type)
        if (
            isinstance(init_node, c_ast.UnaryOp)
            and init_node.op == "&&"
            and isinstance(init_node.expr, c_ast.ID)
        ):
            return self._label_address_constant(init_node.expr.name, ir_type)
        if (
            isinstance(init_node, c_ast.UnaryOp)
            and init_node.op == "&"
            and isinstance(init_node.expr, c_ast.UnaryOp)
            and init_node.expr.op == "*"
        ):
            # C11 6.5.3.2p3: ``&*E`` is E; neither operator is evaluated.
            return self._build_pointer_const(init_node.expr.expr, ir_type)
        address = self._constant_pointer_value(init_node)
        if address is not None:
            if address.type == ir_type or isinstance(address, ir.Function):
                return address
            return address.bitcast(ir_type)
        try:
            val = self._eval_const_numeric(init_node)
        except Exception:
            return None
        if isinstance(val, bool) or not isinstance(val, int):
            return None
        if val == 0:
            return ir.Constant(ir_type, None)
        # An integer constant converted to a pointer, e.g. ``(void *)(long)5``
        # through a cast chain: GCC and Clang accept it as a static
        # initializer and so does the LLVM lowering, as an ``inttoptr``
        # constant.  Only the null pointer constant used to be handled.
        return ir.Constant(int64_t, val).inttoptr(ir_type)

    def _const_int_to_bytes(self, value, byte_width):
        if byte_width <= 0:
            return []
        mask = (1 << (byte_width * 8)) - 1
        raw = int(value) & mask
        return [
            ir.Constant(int8_t, b)
            for b in raw.to_bytes(
                byte_width,
                byteorder="little" if self._is_little_endian() else "big",
                signed=False,
            )
        ]

    def _address_bytes(self, value):
        """The bytes of a static pointer, or of an integer that holds an address."""
        size = self._ir_type_size(value.type)
        if isinstance(value, ir.Constant):
            return self._zero_bytes(size)
        if str(value).startswith("inttoptr (i64 "):
            return self._const_int_to_bytes(int(str(value).split()[2]), size)
        return [_AddressByte(value, index) for index in range(size)]

    def _whole_address(self, piece):
        """The address these bytes are, or None when they are not exactly one address."""
        first = piece[0] if piece else None
        if not isinstance(first, _AddressByte) or len(piece) != self._ir_type_size(first.address.type):
            return None
        for index, byte in enumerate(piece):
            if not isinstance(byte, _AddressByte) or byte.address is not first.address or byte.index != index:
                return None
        return first.address

    def _bytes_constant(self, raw, ir_type):
        """The constant of a union or byte-backed record that has these bytes.

        An address that fills a pointer-wide integer of the IR type is a
        ``ptrtoint`` there. Any other address and the bytes of a floating member
        have no place in the type, so that the constant gets a struct type of
        its own with the same layout.
        """
        values = []
        offset = 0
        for member_type in ir_type.elements:
            size = self._ir_type_size(member_type)
            piece = raw[offset : offset + size]
            offset += size
            if isinstance(member_type, ir.IntType):
                address = self._whole_address(piece)
                if address is not None:
                    values.append(self._address_as_integer(address, member_type))
                elif any(isinstance(byte, _AddressByte) for byte in piece):
                    return self._address_image(raw)
                else:
                    values.append(self._bytes_to_int_constant(piece, member_type))
                continue
            if (any(isinstance(byte, _AddressByte) for byte in piece)
                    or not isinstance(member_type, ir.ArrayType) or member_type.element != int8_t):
                return self._address_image(raw)
            values.append(ir.Constant(member_type, piece))
        return ir.Constant(ir_type, values)

    def _address_as_integer(self, address, int_type):
        if address.type == int_type:
            return address
        return ir.Value(
            int_type,
            "ptrtoint (" + str(address.type) + " " + str(address) + " to " + str(int_type) + ")",
        )

    def _address_image(self, raw):
        """These bytes as a packed struct, with an element for every address in them."""
        types, values = [], []
        offset = 0
        while offset < len(raw):
            end = offset
            while end < len(raw) and not isinstance(raw[end], _AddressByte):
                end += 1
            if end > offset:
                data = bytearray(self._raw_bytes_to_unsigned_int([byte]) for byte in raw[offset:end])
                types.append(ir.ArrayType(int8_t, end - offset))
                values.append(ir.Constant(types[-1], data))
                offset = end
                continue
            end = offset + self._ir_type_size(raw[offset].address.type)
            address = self._whole_address(raw[offset:end])
            if address is None:
                raise ValueError("a static initializer holds a part of an address")
            types.append(address.type)
            values.append(address)
            offset = end
        return self._static_image(types, values)

    def _static_image(self, types, values):
        """A constant whose packed struct type states every offset and replaces a declared type."""
        image_type = ir.LiteralStructType(types, packed=True)
        image_type.static_image = True
        return ir.Constant(image_type, values)

    def _aggregate_constant(self, ir_type, values):
        """The constant of an array or struct type with these element values.

        An element that is an address image does not have its declared type.
        The constant is then an image too, with the declared offsets.
        """
        if not any(getattr(value.type, "static_image", False) for value in values):
            return ir.Constant(ir_type, values)
        if isinstance(ir_type, ir.ArrayType):
            element_types = [ir_type.element] * len(values)
            shape = str(values[0].type)
            if all(str(value.type) == shape for value in values):
                image_type = ir.ArrayType(values[0].type, len(values))
                image_type.static_image = True
                return ir.Constant(image_type, values)
        else:
            element_types = ir_type.elements
        types, placed = [], []
        offset = 0
        for element_type, value in zip(element_types, values):
            start = self._align_up(offset, ir_body_align(element_type))
            if start > offset:
                types.append(ir.ArrayType(int8_t, start - offset))
                placed.append(self._zero_initializer(types[-1]))
            types.append(value.type)
            placed.append(value)
            offset = start + self._ir_type_size(element_type)
        size = self._ir_type_size(ir_type)
        if size > offset:
            types.append(ir.ArrayType(int8_t, size - offset))
            placed.append(self._zero_initializer(types[-1]))
        return self._static_image(types, placed)

    def _bytes_to_int_constant(self, byte_values, int_type):
        byte_width = int_type.width // 8
        values = list(byte_values[:byte_width])
        if len(values) < byte_width:
            values.extend(self._zero_bytes(byte_width - len(values)))

        result = 0
        for i, byte_val in enumerate(values):
            shift_bits = 8 * (i if self._is_little_endian() else (byte_width - 1 - i))
            raw = getattr(byte_val, "constant", getattr(byte_val, "value", None))
            if not isinstance(raw, int):
                raise ValueError("a static initializer holds a part of an address")
            result |= (raw & 0xFF) << shift_bits

        bits = int_type.width
        mask = (1 << bits) - 1
        result &= mask
        sign_bit = 1 << (bits - 1)
        if result & sign_bit:
            result -= 1 << bits
        return ir.Constant(int_type, result)

    def _raw_bytes_to_unsigned_int(self, byte_values):
        result = 0
        width = len(byte_values)
        for i, byte_val in enumerate(byte_values):
            shift_bits = 8 * (i if self._is_little_endian() else (width - 1 - i))
            raw = getattr(byte_val, "constant", getattr(byte_val, "value", None))
            if not isinstance(raw, int):
                raise ValueError("a static initializer holds a part of an address")
            result |= (raw & 0xFF) << shift_bits
        return result

    def _integer_constant_value(self, node, ir_type):
        """A constant converted to an integer type; to ``_Bool`` it is 0 or 1 (C17 6.3.1.2)."""
        value = self._eval_const_numeric(node)
        return int(value != 0 if ir_type.width == 1 else value)

    def _exact_arithmetic_constant(self, node):
        """An arithmetic constant at the precision of its own C type: an int or a ``ConstFloatValue``."""
        if isinstance(node, c_ast.Constant) and node.type in ("float", "double", "long double"):
            return ConstFloatValue.parse(
                node.value.rstrip("fFlL"), floating_ir_width(self._float_literal_ir_type(node.value)))
        if isinstance(node, c_ast.UnaryOp) and node.op in ("+", "-"):
            value = self._exact_arithmetic_constant(node.expr)
            if isinstance(value, ConstFloatValue):
                return value if node.op == "+" else -value
        elif isinstance(node, c_ast.BinaryOp) and node.op in ("+", "-", "*", "/"):
            left = self._exact_arithmetic_constant(node.left)
            right = self._exact_arithmetic_constant(node.right)
            if isinstance(left, ConstFloatValue):
                return left.binary(node.op, right)
            if isinstance(right, ConstFloatValue):
                return ConstFloatValue.convert(left, right.width).binary(node.op, right)
        elif isinstance(node, c_ast.TernaryOp):
            return self._exact_arithmetic_constant(
                node.iftrue if self._eval_const_numeric(node.cond) else node.iffalse)
        elif isinstance(node, c_ast.Cast):
            target = self._resolve_ast_type(node.to_type.type)
            if self._is_wide_floating_type(target):
                return ConstFloatValue.convert(
                    self._exact_arithmetic_constant(node.expr), floating_ir_width(target))
        value = self._eval_const_numeric(node)
        return ConstFloatValue.convert(value, 64) if isinstance(value, float) else value

    @staticmethod
    def _is_wide_floating_type(ir_type):
        return str(ir_type) in ("x86_fp80", "fp128")

    def _floating_constant_number(self, scalar_node, ir_type):
        """A scalar initializer converted to the floating type it initializes."""
        return ConstFloatValue.convert(self._exact_arithmetic_constant(scalar_node), floating_ir_width(ir_type))

    def _const_init_bytes(self, init_node, ir_type):
        init_node = self._compound_literal_operand(init_node, ir_type)
        size = self._ir_type_size(ir_type)
        if init_node is None:
            return self._zero_bytes(size)

        if getattr(ir_type, "is_union", False):
            init_node = self._normalize_initializer_for_type(init_node, ir_type)
            raw = self._zero_bytes(size)
            field_index, member_type, member_init = self._select_union_initializer(
                init_node, ir_type
            )
            if field_index is None:
                return raw

            member_bytes = self._const_init_bytes(member_init, member_type)
            if field_index in ir_type.bitfield_layouts:
                value = self._raw_bytes_to_unsigned_int(member_bytes)
                member_bytes = self._const_int_to_bytes(
                    value & self._bitfield_mask(ir_type.bitfield_layouts[field_index].bit_width), len(member_bytes))
            raw[: min(size, len(member_bytes))] = member_bytes[:size]
            return raw

        if isinstance(ir_type, ir.PointerType):
            ptr_const = self._build_pointer_const(init_node, ir_type)
            if ptr_const is None:
                raise ValueError("pointer initializer is not a compile-time constant")
            return self._address_bytes(ptr_const)

        if is_complex_ir_type(ir_type):
            return self._const_complex_bytes(init_node, ir_type)

        if self._is_floating_ir_type(ir_type) or self._is_wide_floating_type(ir_type):
            scalar_node = self._scalar_init_node(init_node)
            if scalar_node is None:
                return self._zero_bytes(size)
            number = self._floating_constant_number(scalar_node, ir_type)
            return self._const_int_to_bytes(number.bits, size)

        if isinstance(ir_type, ir.IntType):
            scalar_node = self._scalar_init_node(init_node)
            if scalar_node is None:
                return self._zero_bytes(size)
            try:
                value = self._integer_constant_value(scalar_node, ir_type)
            except Exception:
                address = self._int_address_const_init(scalar_node, ir_type)
                if address is None:
                    raise
                return self._address_bytes(address)
            return self._const_int_to_bytes(value, size)

        if isinstance(ir_type, ir.ArrayType):
            if isinstance(init_node, c_ast.InitList):
                init_node = self._normalize_initializer_for_type(init_node, ir_type)
            if self._is_array_string_initializer(init_node, ir_type):
                data = self._string_literal_data(init_node)
                if len(data) < ir_type.count:
                    data.extend([0] * (ir_type.count - len(data)))
                else:
                    data = data[: ir_type.count]
                width = self._ir_type_size(ir_type.element)
                return [byte for unit in data for byte in self._const_int_to_bytes(unit, width)]

            if isinstance(init_node, c_ast.InitList):
                values = []
                ordered_exprs = self._ordered_array_init_exprs(init_node, ir_type)
                for i in range(ir_type.count):
                    expr = ordered_exprs[i] if i < len(ordered_exprs) else None
                    values.extend(self._const_init_bytes(expr, ir_type.element))
                return values

            raise ValueError("array initializer is not a compile-time constant")

        if _is_struct_ir_type(ir_type):
            if getattr(ir_type, "has_custom_layout", False):
                raw = self._zero_bytes(size)
                if not isinstance(init_node, c_ast.InitList):
                    raise ValueError("record initializer is not a compile-time constant")
                init_node = self._normalize_initializer_for_type(init_node, ir_type)

                exprs = self._ordered_struct_init_exprs(init_node, ir_type)
                for i, expr in enumerate(exprs):
                    layout = self._aggregate_layout_by_index(ir_type, i)
                    if layout is None:
                        continue

                    if layout.is_bitfield:
                        scalar_node = self._scalar_init_node(expr)
                        if scalar_node is None:
                            continue
                        field_value = self._integer_constant_value(scalar_node, layout.semantic_ir_type)
                        storage_size = layout.storage_span or self._ir_type_size(layout.storage_ir_type)
                        start = layout.storage_byte_offset
                        current = self._raw_bytes_to_unsigned_int(
                            raw[start : start + storage_size]
                        )
                        field_mask = self._bitfield_mask(layout.bit_width)
                        clear_mask = ((1 << (storage_size * 8)) - 1) ^ (
                            field_mask << layout.bit_offset
                        )
                        current = (current & clear_mask) | (
                            (field_value & field_mask) << layout.bit_offset
                        )
                        raw[start : start + storage_size] = self._const_int_to_bytes(
                            current, storage_size
                        )
                        continue

                    field_size = self._ir_type_size(layout.semantic_ir_type)
                    field_bytes = self._const_init_bytes(expr, layout.semantic_ir_type)
                    start = layout.byte_offset
                    raw[start : start + field_size] = field_bytes[:field_size]
                return raw

            raw = self._zero_bytes(size)
            if not isinstance(init_node, c_ast.InitList):
                raise ValueError("record initializer is not a compile-time constant")
            init_node = self._normalize_initializer_for_type(init_node, ir_type)

            exprs = self._ordered_struct_init_exprs(init_node, ir_type)
            offset = 0
            for i, member_type in enumerate(ir_type.elements):
                align = self._ir_type_align(member_type)
                offset = (offset + align - 1) & ~(align - 1)
                expr = exprs[i] if i < len(exprs) else None
                field_bytes = self._const_init_bytes(expr, member_type)
                field_size = self._ir_type_size(member_type)
                raw[offset : offset + field_size] = field_bytes[:field_size]
                offset += field_size
            return raw

        raise ValueError("a static object of type " + str(ir_type) + " has no byte form")

    def _int_address_operand(self, node):
        """(address, byte offset) for an integer expression made from an
        address constant: ``(long)&x``, ``(long)arr + 8`` or ``8 + (long)fn``.
        None when the expression is not one."""
        node = self._scalar_init_node(node)
        if isinstance(node, c_ast.Cast):
            cast_type = self._resolve_ast_type(node.to_type.type)
            if not isinstance(cast_type, ir.IntType) or cast_type.width != 64:
                # A narrower integer cannot hold an address.
                return None
            inner = self._int_address_operand(node.expr)
            if inner is not None:
                return inner
            try:
                address = self._build_pointer_const(node.expr, int8_t.as_pointer())
            except Exception:
                return None
            if address is None or isinstance(address, ir.Constant):
                # NULL, or an integer made a pointer: not an address.
                return None
            return address, 0
        if isinstance(node, c_ast.BinaryOp) and node.op in ("+", "-"):
            left = self._int_address_operand(node.left)
            if left is not None:
                try:
                    delta = self._eval_const_numeric(node.right)
                except Exception:
                    return None
                if isinstance(delta, bool) or not isinstance(delta, int):
                    return None
                return left[0], left[1] + (delta if node.op == "+" else -delta)
            if node.op == "+":
                right = self._int_address_operand(node.right)
                if right is not None:
                    try:
                        delta = self._eval_const_numeric(node.left)
                    except Exception:
                        return None
                    if isinstance(delta, bool) or not isinstance(delta, int):
                        return None
                    return right[0], right[1] + delta
        return None

    def _int_address_const_init(self, init_node, ir_type):
        """A pointer-wide integer initialized from an address constant,
        ``static long g = (long)&x;`` (C11 6.6p9 address constants; GCC and
        Clang accept the cast to a pointer-wide integer).  The value is
        ``ptrtoint`` of the address, moved by a byte offset when one is
        added.  None for every other initializer."""
        if not isinstance(ir_type, ir.IntType) or ir_type.width != 64:
            return None
        operand = self._int_address_operand(init_node)
        if operand is None:
            return None
        address, offset = operand
        if not str(address).startswith(("@", "getelementptr", "bitcast")):
            return None
        if offset:
            byte_pointer = int8_t.as_pointer()
            if address.type != byte_pointer:
                address = address.bitcast(byte_pointer)
            # Integer arithmetic on the address counts bytes, and the result
            # may point past the object, so the byte step is not inbounds.
            address = address.gep([ir.Constant(int64_t, offset)], inbounds=False)
        return ir.Value(
            ir_type,
            "ptrtoint (" + str(address.type) + " " + str(address) + " to "
            + str(ir_type) + ")",
        )

    def _initializer_address(self, storage, path, ir_type, node):
        """The relocated address of this integer slot, including array strides.

        Static headers can authenticate their storage after relocation. A
        byte copy still names the original slot. Use the same layout as
        offsetof, after brace elision and designators have been resolved.
        """
        if storage is None or not isinstance(ir_type, ir.IntType) or ir_type.width != 64 or node.args:
            raise DesignatorError("__builtin_pcc_initializer_address requires a static 64-bit integer slot and no arguments")
        offset = 0
        ty = storage.value_type
        for index in path:
            if isinstance(ty, ir.ArrayType):
                ty = ty.element
                offset += index * self._ir_type_size(ty)
            else:
                delta, ty = self._get_aggregate_field_info_by_path(ty, [index])
                offset += delta
        address = storage
        if offset:
            address = address.bitcast(int8_t.as_pointer()).gep([ir.Constant(int64_t, offset)])
        return ir.Value(ir_type, "ptrtoint (" + str(address.type) + " " + str(address) + " to i64)")

    def _build_const_init(self, init_node, ir_type, storage=None, path=()):
        """The constant that initializes static storage, where the name of a const object has its value."""
        self._initializer_depth += 1
        try:
            return self._const_init_value(init_node, ir_type, storage, path)
        finally:
            self._initializer_depth -= 1

    def _const_init_value(self, init_node, ir_type, storage, path):
        if init_node is None:
            return self._zero_initializer(ir_type)

        init_node = self._compound_literal_operand(init_node, ir_type)
        if (isinstance(init_node, c_ast.FuncCall) and isinstance(init_node.name, c_ast.ID)
                and init_node.name.name == "__builtin_pcc_initializer_address"):
            return self._initializer_address(storage, path, ir_type, init_node)

        if is_complex_ir_type(ir_type):
            return self._const_complex_initializer(init_node, ir_type)

        if getattr(ir_type, "is_union", False):
            return self._bytes_constant(self._const_init_bytes(init_node, ir_type), ir_type)

        if isinstance(ir_type, ir.PointerType):
            ptr_const = self._build_pointer_const(init_node, ir_type)
            if ptr_const is not None:
                return ptr_const
            raise ValueError("pointer initializer is not a compile-time constant")

        if self._is_floating_ir_type(ir_type) or self._is_wide_floating_type(ir_type):
            try:
                scalar_node = self._scalar_init_node(init_node)
                if scalar_node is None:
                    return self._zero_initializer(ir_type)
                if self._is_wide_floating_type(ir_type):
                    number = self._floating_constant_number(scalar_node, ir_type)
                    return ir.Constant(ir_type, llvm_float_literal(number.bits, number.width))
                if isinstance(scalar_node, c_ast.Constant):
                    try:
                        value = self._parse_float_constant(scalar_node.value)
                    except ValueError:
                        value = float(self._eval_const_numeric(scalar_node))
                else:
                    value = float(self._eval_const_numeric(scalar_node))
                return self._ir_constant_from_value(ir_type, value)
            except Exception as exc:
                raise ValueError(
                    "floating initializer is not a compile-time constant"
                ) from exc

        if isinstance(ir_type, ir.ArrayType):
            if isinstance(init_node, c_ast.InitList):
                init_node = self._normalize_initializer_for_type(init_node, ir_type)
            if self._is_array_string_initializer(init_node, ir_type):
                data = self._string_literal_data(init_node)
                if len(data) < ir_type.count:
                    data.extend([0] * (ir_type.count - len(data)))
                else:
                    data = data[: ir_type.count]
                if self._is_wide_string_constant(init_node):
                    return ir.Constant(
                        ir_type, [ir.Constant(ir_type.element, v) for v in data]
                    )
                return ir.Constant(ir_type, data)

            if isinstance(init_node, c_ast.InitList):
                values = []
                ordered_exprs = self._ordered_array_init_exprs(init_node, ir_type)
                for i in range(ir_type.count):
                    expr = ordered_exprs[i] if i < len(ordered_exprs) else None
                    values.append(self._build_const_init(expr, ir_type.element, storage, path + (i,)))
                return self._aggregate_constant(ir_type, values)

            raise ValueError("array initializer is not a compile-time constant")

        if _is_struct_ir_type(ir_type):
            if not isinstance(init_node, c_ast.InitList):
                raise ValueError("record initializer is not a compile-time constant")
            segments = getattr(ir_type, "storage_segments", None)
            if segments is None and getattr(ir_type, "has_custom_layout", False):
                return self._bytes_constant(self._const_init_bytes(init_node, ir_type), ir_type)
            init_node = self._normalize_initializer_for_type(init_node, ir_type)
            exprs = self._ordered_struct_init_exprs(init_node, ir_type)
            if segments is not None:
                values = [self._segment_constant(segment, exprs, ir_type, storage, path) for segment in segments]
                return self._aggregate_constant(ir_type, values)
            values = []
            for i, member_type in enumerate(ir_type.elements):
                expr = exprs[i] if i < len(exprs) else None
                values.append(self._build_const_init(expr, member_type, storage, path + (i,)))
            return self._aggregate_constant(ir_type, values)

        if isinstance(init_node, c_ast.InitList):
            if init_node.exprs:
                return self._build_const_init(init_node.exprs[0], ir_type, storage, path)
            return self._zero_initializer(ir_type)

        try:
            val = self._eval_const_numeric(init_node)
            result = self._ir_constant_from_value(ir_type, val)
            str(result)
            return result
        except Exception as exc:
            address_init = self._int_address_const_init(init_node, ir_type)
            if address_init is not None:
                return address_init
            raise ValueError(
                "initializer is not a compile-time constant"
            ) from exc

    def _segment_constant(self, segment, exprs, ir_type, storage, path):
        """One storage segment of a record: padding, a field or a unit of bit-fields."""
        if segment.kind == "padding":
            return self._zero_initializer(segment.ir_type)
        if segment.kind == "field":
            index = segment.field_index
            expr = exprs[index] if index < len(exprs) else None
            return self._build_const_init(expr, segment.ir_type, storage, path + (index,))
        unit = 0
        for index in segment.bitfield_indices:
            scalar_node = self._scalar_init_node(exprs[index]) if index < len(exprs) else None
            if scalar_node is None:
                continue
            layout = ir_type.field_layouts_by_index[index]
            value = self._integer_constant_value(scalar_node, layout.semantic_ir_type)
            # The field's own unit may start inside the segment.
            shift = (layout.storage_byte_offset - segment.byte_offset) * 8 + layout.bit_offset
            unit |= (value & self._bitfield_mask(layout.bit_width)) << shift
        size = self._ir_type_size(segment.ir_type)
        return self._bytes_to_int_constant(self._const_int_to_bytes(unit, size), segment.ir_type)

    def _flexible_array_initializer(self, init_node, ir_type, storage):
        """A static object's initializer when it fills a flexible array member.

        A struct ending in ``T name[]`` lowers that member to ``[0 x T]``, so
        an initializer built for the struct type drops the member's elements.
        GCC and Clang accept them for an object of static storage duration and
        place them after the struct's other members, as for a complete array
        member of that extent.  Returns that constant, typed as a literal
        struct with the member widened to ``[n x T]``, or None when
        ``ir_type`` is not a plain struct ending in a flexible array member or
        the initializer leaves the member empty.
        """
        if (not _is_struct_ir_type(ir_type)
                or getattr(ir_type, "is_union", False)
                or getattr(ir_type, "has_custom_layout", False)
                or not isinstance(init_node, c_ast.InitList)):
            return None
        members = list(getattr(ir_type, "elements", ()) or ())
        if not members:
            return None
        tail = members[-1]
        if not isinstance(tail, ir.ArrayType) or tail.count != 0:
            return None
        init_node = self._normalize_initializer_for_type(init_node, ir_type)
        exprs = self._ordered_struct_init_exprs(init_node, ir_type)
        if len(exprs) < len(members) or exprs[len(members) - 1] is None:
            return None
        tail_init = exprs[len(members) - 1]
        count = self._infer_array_count_from_initializer(tail_init, tail.element)
        if not count:
            return None
        tail_type = ir.ArrayType(tail.element, count)
        values = [
            self._build_const_init(exprs[index], member_type, storage, (index,))
            for index, member_type in enumerate(members[:-1])
        ]
        values.append(self._build_const_init(tail_init, tail_type, storage, (len(members) - 1,)))
        widened = ir.LiteralStructType(
            members[:-1] + [tail_type], packed=getattr(ir_type, "packed", False)
        )
        return self._aggregate_constant(widened, values)

    def _define_static_initializer(self, gv, init_node, ir_type):
        """Set a static object's constant initializer.

        An initializer that fills a flexible array member widens the object,
        and one with an address inside a union or byte-backed record is an
        image of it: the global's storage type becomes the type of the
        constant.  Its pointer type and the name's binding keep the declared
        type, whose members sit at the same offsets.
        """
        constant = self._flexible_array_initializer(init_node, ir_type, gv)
        if constant is not None:
            gv.value_type = constant.type
        else:
            constant = self._build_const_init(init_node, ir_type, gv)
        if getattr(constant.type, "static_image", False):
            gv.value_type = constant.type
            gv.align = max(gv.align or 1, self._ir_type_align(ir_type))
        gv.initializer = constant

    def _is_constant_table(self, init_node):
        """Whether a local array's initializer is a list of at least 16
        elements, all of them number or character literals. C++ writes the
        conversion of a literal to the element type as a cast."""
        if not isinstance(init_node, c_ast.InitList) or len(init_node.exprs or ()) < 16:
            return False
        pending = list(init_node.exprs)
        while pending:
            expr = pending.pop()
            if isinstance(expr, c_ast.InitList):
                pending.extend(expr.exprs or ())
                continue
            while True:
                if isinstance(expr, c_ast.UnaryOp) and expr.op == "-":
                    expr = expr.expr
                elif isinstance(expr, c_ast.Cast) and _names_basic_type(expr.to_type):
                    expr = expr.expr
                else:
                    break
            if not isinstance(expr, c_ast.Constant) or expr.type == "string":
                return False
        return True

    def _copy_constant_table(self, dest_ptr, ir_type, init_node):
        """Initialize a local array from a read-only copy of its values: one
        copy instead of a store for each element."""
        table = ir.GlobalVariable(self.module, ir_type, self.module.get_unique_name("localtable"))
        table.initializer = self._build_const_init(init_node, ir_type)
        table.global_constant = True
        table.linkage = "internal"
        memcpy = self._get_or_declare_intrinsic(
            "llvm.memcpy.p0.p0.i64",
            ir.VoidType(),
            [voidptr_t, voidptr_t, int64_t, ir.IntType(1)],
        )
        self.builder.call(memcpy, [
            self.builder.bitcast(dest_ptr, voidptr_t),
            self.builder.bitcast(table, voidptr_t),
            ir.Constant(int64_t, self._ir_type_size(ir_type)),
            ir.Constant(ir.IntType(1), 0),
        ])

    def _init_array(self, base_addr, init_list, elem_ir_type, prefix_idx):
        """Recursively initialize array elements from an InitList."""
        for i, expr in enumerate(init_list.exprs):
            idx = prefix_idx + [ir.Constant(int64_t, i)]
            if isinstance(expr, c_ast.InitList) and isinstance(elem_ir_type, ir.ArrayType):
                self._init_array(base_addr, expr, elem_ir_type.element, idx)
                continue
            elem_ptr = self.builder.gep(base_addr, idx, inbounds=True)
            self._init_runtime_value(elem_ptr, elem_ir_type, expr)

    def _init_runtime_value(self, dest_ptr, target_type, init_node):
        if dest_ptr is None or init_node is None:
            return

        init_node = self._compound_literal_operand(init_node, target_type)

        if isinstance(target_type, ir.ArrayType):
            if isinstance(init_node, c_ast.InitList):
                init_node = self._normalize_initializer_for_type(init_node, target_type)
            if self._is_array_string_initializer(init_node, target_type):
                data = self._string_literal_data(init_node)
                idx0 = ir.Constant(int64_t, 0)
                for i, value in enumerate(data[: target_type.count]):
                    elem_ptr = self.builder.gep(
                        dest_ptr,
                        [idx0, ir.Constant(int64_t, i)],
                        inbounds=True,
                    )
                    self.builder.store(ir.Constant(target_type.element, value), elem_ptr)
                return
            if isinstance(init_node, c_ast.InitList):
                ordered_exprs = self._ordered_array_init_exprs(init_node, target_type)
                self._init_array(
                    dest_ptr,
                    c_ast.InitList(ordered_exprs, init_node.coord),
                    target_type.element,
                    [ir.Constant(int64_t, 0)],
                )
                return

        if getattr(target_type, "is_union", False) or _is_struct_ir_type(target_type):
            if isinstance(init_node, c_ast.InitList):
                self._init_runtime_aggregate(dest_ptr, init_node, target_type)
                return
            init_val, _ = self.codegen(init_node)
            if init_val is not None:
                if init_val.type != target_type:
                    if getattr(target_type, "is_union", False):
                        # A non-list scalar initializer for a union targets
                        # its FIRST member (C99 6.7.9p17), not the whole
                        # aggregate. Storing the scalar as the union type
                        # emits invalid IR (`store <union> <int>`). Route the
                        # already-evaluated value into the first member via a
                        # bitcast, mirroring the InitList path's
                        # _select_union_initializer behavior.
                        first_type = target_type.elements[0]
                        member_ptr = self.builder.bitcast(
                            dest_ptr,
                            ir.PointerType(first_type),
                            name="unioninit",
                        )
                        if init_val.type != first_type:
                            init_val = self._implicit_convert(init_val, first_type)
                        self._safe_store(init_val, member_ptr)
                        return
                    init_val = self._implicit_convert(init_val, target_type)
                self._safe_store(init_val, dest_ptr)
            return

        scalar_node = (self._complex_initializer_node(init_node) if is_complex_ir_type(target_type)
                       else self._scalar_init_node(init_node))
        if scalar_node is None:
            return
        init_val, _ = self.codegen(scalar_node)
        if init_val is None:
            return
        if init_val.type != target_type:
            init_val = self._implicit_convert(init_val, target_type)
        self._safe_store(init_val, dest_ptr)

    def _init_runtime_bitfield(self, base_addr, layout, init_node):
        scalar_node = self._scalar_init_node(init_node)
        value = None if scalar_node is None else self.codegen(scalar_node)[0]
        if value is not None:
            self._store_bitfield(
                self._implicit_convert(value, layout.semantic_ir_type),
                BitFieldRef.for_layout(self._byte_offset_ptr(
                    base_addr, layout.storage_byte_offset, ir.PointerType(layout.storage_ir_type), name="bitfieldptr",
                ), layout))

    def _init_runtime_aggregate(self, base_addr, init_node, ir_type):
        init_node = self._normalize_initializer_for_type(init_node, ir_type)
        exprs = list(getattr(init_node, "exprs", None) or [])
        if getattr(ir_type, "is_union", False):
            field_index, field_type, member_init = self._select_union_initializer(
                init_node, ir_type
            )
            if field_index is None or member_init is None:
                return
            if field_index in ir_type.bitfield_layouts:
                self._init_runtime_bitfield(base_addr, ir_type.bitfield_layouts[field_index], member_init)
                return
            field_ptr = self.builder.bitcast(
                base_addr,
                ir.PointerType(field_type),
                name="unioninit",
            )
            self._init_runtime_value(field_ptr, field_type, member_init)
            return

        if getattr(ir_type, "has_custom_layout", False):
            exprs = self._ordered_struct_init_exprs(init_node, ir_type)
            for i, expr in enumerate(exprs):
                layout = self._aggregate_layout_by_index(ir_type, i)
                if layout is None:
                    continue
                if layout.is_bitfield:
                    self._init_runtime_bitfield(base_addr, layout, expr)
                    continue

                field_ptr = self._byte_offset_ptr(
                    base_addr,
                    layout.byte_offset,
                    ir.PointerType(layout.semantic_ir_type),
                    name="fieldptr",
                )
                self._init_runtime_value(field_ptr, layout.semantic_ir_type, expr)
            return

        exprs = self._ordered_struct_init_exprs(init_node, ir_type)
        for i, field_type in enumerate(ir_type.elements):
            if i >= len(exprs):
                break
            expr = exprs[i]
            field_addr = self.builder.gep(
                base_addr,
                [ir.Constant(int64_t, 0), ir.Constant(ir.IntType(32), i)],
                inbounds=True,
            )
            semantic_field_type = self._refine_member_ir_type(ir_type, i, field_type)
            typed_field_addr = field_addr
            target_ptr_type = ir.PointerType(semantic_field_type)
            if field_addr.type != target_ptr_type:
                try:
                    typed_field_addr = self.builder.bitcast(
                        field_addr,
                        target_ptr_type,
                    )
                except Exception:
                    typed_field_addr = field_addr
            self._init_runtime_value(typed_field_addr, semantic_field_type, expr)

    def _select_union_initializer(self, init_node, ir_type):
        member_names = self._aggregate_member_names(ir_type)
        if not member_names:
            return None, None, None

        field_index = 0
        field_type = self._refine_member_ir_type(
            ir_type,
            field_index,
            self._aggregate_member_ir_type(ir_type, field_index),
        )
        member_init = init_node

        if isinstance(init_node, c_ast.InitList):
            exprs = init_node.exprs or []
            if not exprs:
                return field_index, field_type, None

            init_node = self._resolve_designators(init_node, ir_type)
            first_expr = init_node.exprs[0]
            if isinstance(first_expr, c_ast.NamedInitializer):
                field_index = int(first_expr.name[0].value)
                return field_index, self._subobject_type(ir_type, (field_index,)), first_expr.expr

            if isinstance(field_type, ir.ArrayType) or _is_struct_ir_type(field_type):
                # C11 6.7.9p13: one expression can also give the value of the whole structure.
                member_init = (
                    first_expr
                    if len(exprs) == 1 and (isinstance(first_expr, c_ast.InitList)
                                            or self._initializer_expr_matches_type(first_expr, field_type))
                    else init_node
                )
            else:
                member_init = first_expr

        return field_index, field_type, member_init

    def _build_array_ir_type(self, array_decl, init_node=None):
        dims = []
        node = array_decl
        top_elem_ir_type = None
        try:
            if isinstance(node.type, c_ast.ArrayDecl):
                top_elem_ir_type = self._build_array_ir_type(node.type)
            else:
                top_elem_ir_type = self._resolve_ast_type(node.type)
        except Exception:
            top_elem_ir_type = None
        inferred_top_dim = self._infer_array_count_from_initializer(
            init_node, top_elem_ir_type
        )
        is_top_level = True
        while isinstance(node, c_ast.ArrayDecl):
            dim = self._eval_dim(node.dim) if node.dim else 0
            if dim == 0 and is_top_level and inferred_top_dim is not None:
                dim = inferred_top_dim
            dims.append(dim)
            node = node.type
            is_top_level = False
        elem_ir_type = self._resolve_ast_type(node)
        if isinstance(elem_ir_type, ir.VoidType):
            elem_ir_type = int8_t
        arr_ir_type = elem_ir_type
        for dim in reversed(dims):
            arr_ir_type = self._checked_array_ir_type(arr_ir_type, dim)
        arr_ir_type.dim_array = dims
        return arr_ir_type
