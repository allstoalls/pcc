"""C complex value lowering for the C frontend.

A complex value is the ``{ T, T }`` pair C11 6.2.5p13 describes, marked as
complex so that no record rule (brace elision, member access, aggregate
copies) applies to it. Conversions and the operators that need only
component arithmetic are lowered here. Complex by complex multiplication and
division by a complex value need the C11 Annex G recovery helpers, which pcc
does not own, so they are rejected rather than computed naively.
"""

import math
import struct

from pcc.ir.compat import ir_c as ir

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.codegen.c_float_constants import ConstFloatValue
from pcc.frontends.c.codegen.c_layout import complex_element_type, complex_ir_type, is_complex_ir_type
from pcc.frontends.c.codegen.c_types import int8_t, int32_t, int64_t

GAP = "C complex types are not implemented"


class ComplexInitializerError(CodegenError):
    """A static complex initializer pcc cannot fold; never a silent zero."""


class CComplexLoweringMixin:
    def _owned_complex_abi_type(self, pair):
        if not is_complex_ir_type(pair) or str(complex_element_type(pair)) != "x86_fp80":
            return pair
        from pcc.backend.self_backend_target_match import is_x86_64_linux_triple
        if not is_x86_64_linux_triple(str(self.module.triple)):
            return pair
        name = "pcc.c.sysv.complex_x87"
        # Reserve a distinct ABI identity; a C++ struct with these same two
        # elements uses the ordinary aggregate return convention.
        identified = self.module.context.get_identified_type(name)
        if identified.is_opaque:
            element = complex_element_type(pair)
            from pcc.ir.compat import set_struct_body
            set_struct_body(identified, [element, element])
            identified.is_complex = True
        return identified

    def _complex_constructor_element(self, node):
        args = node.args.exprs if node.args else ()
        if len(args) != 2:
            raise CodegenError("__builtin_complex requires two real floating arguments")
        real = self._infer_sizeof_operand_ir_type(args[0])
        imag = self._infer_sizeof_operand_ir_type(args[1])
        supported = isinstance(real, (ir.FloatType, ir.DoubleType))
        if str(real) == "x86_fp80":
            supported = str(self._owned_complex_abi_type(complex_ir_type(real))) == "%pcc.c.sysv.complex_x87"
        if not supported or real != imag:
            raise CodegenError("__builtin_complex requires matching supported floating arguments")
        return real

    def _complex_constructor_type(self, node):
        return self._owned_complex_abi_type(complex_ir_type(self._complex_constructor_element(node)))

    def _codegen_complex_constructor(self, node):
        # Construct both components directly. Multiplying the imaginary
        # operand by I would also multiply infinities by a real zero.
        result_type = self._complex_constructor_type(node)
        real, _ = self.codegen(node.args.exprs[0])
        imag, _ = self.codegen(node.args.exprs[1])
        self._set_expr_ir_type(node, result_type)
        return self._complex_value(result_type, real, imag), None

    def _complex_component_address(self, pair, index):
        zero = ir.Constant(int64_t, 0)
        return self.builder.gep(pair, [zero, ir.Constant(int32_t, index)], inbounds=True, name="complex.part")

    def _complex_parts(self, value):
        if isinstance(value, ir.Constant):
            # The backends read components only from a materialized pair.
            pair = self._alloca_in_entry(value.type, "complex.const")
            self.builder.store(value, pair)
            return (self.builder.load(self._complex_component_address(pair, 0)),
                    self.builder.load(self._complex_component_address(pair, 1)))
        return (self.builder.extract_value(value, 0, name="complex.real"),
                self.builder.extract_value(value, 1, name="complex.imag"))

    def _complex_value(self, ir_type, real, imag):
        pair = self._alloca_in_entry(ir_type, "complex.tmp")
        self.builder.store(real, self._complex_component_address(pair, 0))
        self.builder.store(imag, self._complex_component_address(pair, 1))
        return self.builder.load(pair, name="complex.val")

    def _require_complex_arithmetic(self, *ir_types):
        """Only binary32/binary64 components have complete scalar lowering."""
        for ir_type in ir_types:
            if is_complex_ir_type(ir_type):
                ir_type = complex_element_type(ir_type)
            if not (isinstance(ir_type, ir.IntType) or self._is_floating_ir_type(ir_type)):
                raise CodegenError(GAP + " for operands of type " + str(ir_type))

    def _require_complex_call_abi(self, ir_type):
        """Reject a by-value complex whose argument or return class is unowned.

        Extended components are not a plain pair: SysV x86-64 returns one in
        st(0)/st(1), and AAPCS64 uses two quad registers.
        """
        if is_complex_ir_type(ir_type) and not isinstance(
                complex_element_type(ir_type), (ir.FloatType, ir.DoubleType)):
            if str(ir_type) != "%pcc.c.sysv.complex_x87":
                raise CodegenError(GAP + " for by-value extended long double components")

    def _complex_common_type(self, lhs_type, rhs_type):
        """C11 6.3.1.8: the common real type decides the complex result type."""
        self._require_complex_arithmetic(lhs_type, rhs_type)
        lhs = complex_element_type(lhs_type) if is_complex_ir_type(lhs_type) else lhs_type
        rhs = complex_element_type(rhs_type) if is_complex_ir_type(rhs_type) else rhs_type
        return self._owned_complex_abi_type(complex_ir_type(self._usual_arithmetic_conversion_ir_type(lhs, rhs)))

    def _convert_complex(self, value, target_type, target_unsigned=None):
        """C11 6.3.1.6-7 conversions to, from and between complex types."""
        source_type = value.type
        if isinstance(target_type, ir.IntType) and target_type.width == 1:
            return self._tag_unsigned(self._complex_to_bool(value))
        self._require_complex_arithmetic(source_type, target_type)
        if not is_complex_ir_type(source_type):
            element = complex_element_type(target_type)
            real = self._implicit_convert(value, element)
            return self._complex_value(target_type, real, ir.Constant(element, 0.0))
        real, imag = self._complex_parts(value)
        if not is_complex_ir_type(target_type):
            return self._implicit_convert(real, target_type, target_unsigned=target_unsigned)
        element = complex_element_type(target_type)
        return self._complex_value(
            target_type, self._implicit_convert(real, element), self._implicit_convert(imag, element))

    def _complex_to_bool(self, value, name="cond"):
        self._require_complex_arithmetic(value.type)
        real, imag = self._complex_parts(value)
        return self.builder.or_(self._to_bool(real), self._to_bool(imag), name=name)

    def _complex_negate(self, value):
        self._require_complex_arithmetic(value.type)
        real, imag = self._complex_parts(value)
        return self._complex_value(
            value.type, self.builder.fneg(real, "complex.negre"), self.builder.fneg(imag, "complex.negim"))

    def _complex_binary(self, op, lhs, rhs):
        """Lower one binary operator with at least one complex operand.

        A real operand stays real (Annex G.5), so it never contributes an
        imaginary zero whose sign or NaN behavior would change the result.
        """
        target = self._complex_common_type(lhs.type, rhs.type)
        element = complex_element_type(target)
        lhs_imag = rhs_imag = None
        if is_complex_ir_type(lhs.type):
            lhs, lhs_imag = self._complex_parts(lhs)
            lhs_imag = self._implicit_convert(lhs_imag, element)
        if is_complex_ir_type(rhs.type):
            rhs, rhs_imag = self._complex_parts(rhs)
            rhs_imag = self._implicit_convert(rhs_imag, element)
        lhs = self._implicit_convert(lhs, element)
        rhs = self._implicit_convert(rhs, element)
        if op in ("==", "!="):
            zero = ir.Constant(element, 0.0)
            real = self._float_compare(op, lhs, rhs, "complex.cmpre")
            imag = self._float_compare(
                op, zero if lhs_imag is None else lhs_imag, zero if rhs_imag is None else rhs_imag, "complex.cmpim")
            combined = (self.builder.and_(real, imag, "complex.eq") if op == "=="
                        else self.builder.or_(real, imag, "complex.ne"))
            return self.builder.zext(combined, ir.IntType(32), "booltmp")
        if op == "+":
            if lhs_imag is None or rhs_imag is None:
                imag = rhs_imag if lhs_imag is None else lhs_imag
            else:
                imag = self._fadd(lhs_imag, rhs_imag, "complex.addim")
            return self._complex_value(target, self._fadd(lhs, rhs, "complex.addre"), imag)
        if op == "-":
            if rhs_imag is None:
                imag = lhs_imag
            elif lhs_imag is None:
                imag = self.builder.fneg(rhs_imag, "complex.negim")
            else:
                imag = self._fsub(lhs_imag, rhs_imag, "complex.subim")
            return self._complex_value(target, self._fsub(lhs, rhs, "complex.subre"), imag)
        if op == "*" and (lhs_imag is None or rhs_imag is None):
            imag = (self._fmul(lhs, rhs_imag, "complex.mulim") if lhs_imag is None
                    else self._fmul(lhs_imag, rhs, "complex.mulim"))
            return self._complex_value(target, self._fmul(lhs, rhs, "complex.mulre"), imag)
        if op == "/" and rhs_imag is None:
            return self._complex_value(
                target, self._fdiv(lhs, rhs, "complex.divre"), self._fdiv(lhs_imag, rhs, "complex.divim"))
        if op in ("*", "/"):
            raise CodegenError(GAP + (" for a product of two complex operands" if op == "*"
                                      else " for division by a complex operand"))
        raise CodegenError("invalid complex operands to binary '" + op + "'")

    def _complex_phi(self, target, incoming, name):
        """Merge converted complex values one component at a time.

        Each entry is ``(block, real, imag)``; the parts were extracted in
        their own predecessor block.
        """
        element = complex_element_type(target)
        real = self.builder.phi(element, name + ".re")
        imag = self.builder.phi(element, name + ".im")
        for block, real_part, imag_part in incoming:
            real.add_incoming(real_part, block)
            imag.add_incoming(imag_part, block)
        return self._complex_value(target, real, imag)

    def _complex_initializer_node(self, init_node):
        """C11 6.7.9p11: a scalar initializer is one expression, optionally braced."""
        while isinstance(init_node, c_ast.InitList):
            exprs = init_node.exprs or []
            if not exprs:
                return None
            if len(exprs) != 1 or isinstance(exprs[0], c_ast.NamedInitializer):
                raise ComplexInitializerError(GAP + " for a component-list initializer")
            init_node = exprs[0]
        return init_node

    def _codegen_complex_initializer(self, init_node, ir_type):
        node = self._complex_initializer_node(init_node)
        value = self._zero_initializer(ir_type) if node is None else self.codegen(node)[0]
        return self._implicit_convert(value, ir_type)

    def _const_complex_parts(self, node, element):
        """Fold a static complex initializer to Python component values."""
        if not isinstance(element, (ir.FloatType, ir.DoubleType)):
            raise ComplexInitializerError(GAP + " for extended static complex initialization")
        if (isinstance(node, c_ast.FuncCall) and isinstance(node.name, c_ast.ID)
                and node.name.name == "__builtin_complex"):
            source = self._complex_constructor_element(node)
            parts = (self._round_complex_part(float(self._eval_const_numeric(arg)), source)
                     for arg in node.args.exprs)
            return tuple(self._round_complex_part(part, element) for part in parts)
        if not is_complex_ir_type(self._infer_sizeof_operand_ir_type(node)):
            return self._round_complex_part(float(self._eval_const_numeric(node)), element), 0.0
        if isinstance(node, c_ast.Cast):
            source = complex_element_type(self._resolve_ast_type(node.to_type.type))
            parts = self._const_complex_parts(node.expr, source)
            return tuple(self._round_complex_part(part, element) for part in parts)
        if isinstance(node, c_ast.UnaryOp) and node.op in ("+", "-"):
            source = complex_element_type(self._infer_sizeof_operand_ir_type(node.expr))
            real, imag = self._const_complex_parts(node.expr, source)
            parts = (real, imag) if node.op == "+" else (-real, -imag)
            return tuple(self._round_complex_part(part, element) for part in parts)
        if isinstance(node, c_ast.BinaryOp) and node.op in ("+", "-", "*"):
            # Keep each operation at its expression precision, including
            # intermediate float products later assigned to a double pair.
            left = self._infer_sizeof_operand_ir_type(node.left)
            right = self._infer_sizeof_operand_ir_type(node.right)
            source = complex_element_type(self._complex_common_type(left, right))
            x, y = self._const_complex_parts(node.left, source)
            a, b = self._const_complex_parts(node.right, source)
            left_complex = is_complex_ir_type(left)
            right_complex = is_complex_ir_type(right)
            if node.op == "*":
                if left_complex and right_complex:
                    raise ComplexInitializerError(GAP + " for a product of two complex operands")
                parts = (x * a, y * a if left_complex else x * b)
            else:
                if node.op == "-":
                    a, b = -a, -b
                # A real operand contributes no imaginary zero that could
                # change the sign of a stored -0.0.
                imag = y if left_complex else b
                if left_complex and right_complex:
                    imag = y + b
                parts = (x + a, imag)
            return tuple(self._round_complex_part(self._round_complex_part(part, source), element)
                         for part in parts)
        raise ComplexInitializerError(GAP + " for this static complex initializer")

    @staticmethod
    def _round_complex_part(value, element):
        if not isinstance(element, ir.FloatType):
            return value
        try:
            return struct.unpack("<f", struct.pack("<f", value))[0]
        except OverflowError:
            return math.copysign(float("inf"), value)

    def _const_extended_real_component(self, node):
        # Fold at the literal's own precision before promoting to x87.
        # Never go through host binary64 for a source long-double literal.
        if isinstance(node, c_ast.UnaryOp) and node.op in ("+", "-"):
            value = self._const_extended_real_component(node.expr)
            return value if node.op == "+" else -value
        if isinstance(node, c_ast.Constant) and node.type in ("float", "double", "long double"):
            typ = self._float_literal_ir_type(node.value)
            width = 80 if isinstance(typ, ir.X86FP80Type) else 32 if isinstance(typ, ir.FloatType) else 64
            return ConstFloatValue.convert(ConstFloatValue.parse(node.value, width), 80)
        inferred = self._infer_sizeof_operand_ir_type(node)
        if isinstance(inferred, ir.IntType):
            value = self._eval_const_numeric(node)
            if isinstance(value, int):
                return ConstFloatValue.convert(value, 80)
        raise ComplexInitializerError(GAP + " for computed extended static complex components")

    def _const_extended_complex_values(self, node):
        if (isinstance(node, c_ast.FuncCall) and isinstance(node.name, c_ast.ID)
                and node.name.name == "__builtin_complex"):
            self._complex_constructor_element(node)
            return tuple(self._const_extended_real_component(arg) for arg in node.args.exprs)
        return self._const_extended_real_component(node), ConstFloatValue.parse("0.0", 80)

    def _const_complex_values(self, init_node, ir_type):
        """The folded component pair, or None for an empty initializer."""
        node = self._complex_initializer_node(init_node)
        if node is None:
            return None
        element = complex_element_type(ir_type)
        try:
            if str(ir_type) == "%pcc.c.sysv.complex_x87":
                return self._const_extended_complex_values(node)
            if not isinstance(element, (ir.FloatType, ir.DoubleType)):
                raise ComplexInitializerError(GAP + " for a static initializer with " + str(element) + " components")
            return self._const_complex_parts(node, element)
        except ComplexInitializerError:
            raise
        except (CodegenError, TypeError, ValueError, OverflowError) as exc:
            raise ComplexInitializerError("complex initializer is not a compile-time constant") from exc

    def _const_complex_initializer(self, init_node, ir_type):
        values = self._const_complex_values(init_node, ir_type)
        if values is None:
            return self._zero_initializer(ir_type)
        element = complex_element_type(ir_type)
        if str(ir_type) == "%pcc.c.sysv.complex_x87":
            from pcc.backend.wide_float import llvm_float_literal
            return ir.Constant(ir_type, [ir.Constant(element, llvm_float_literal(value.bits, 80))
                                         for value in values])
        return ir.Constant(ir_type, [self._ir_constant_from_value(element, value) for value in values])

    def _const_complex_bytes(self, init_node, ir_type):
        values = self._const_complex_values(init_node, ir_type)
        if values is None:
            return self._zero_bytes(self._ir_type_size(ir_type))
        if str(ir_type) == "%pcc.c.sysv.complex_x87":
            return [ir.Constant(int8_t, byte) for value in values for byte in value.bits.to_bytes(16, "little")]
        code = "f" if isinstance(complex_element_type(ir_type), ir.FloatType) else "d"
        packed = struct.pack(("<" if self._is_little_endian() else ">") + code + code, *values)
        return [ir.Constant(int8_t, byte) for byte in packed]
