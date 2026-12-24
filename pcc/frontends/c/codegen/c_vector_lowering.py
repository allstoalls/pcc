"""GNU vector extension lowering for the C frontend.

GCC "Using Vector Instructions through Built-in Functions": a type declared
with ``vector_size`` holds the elements of an array of the same size. The
type is stored, copied, passed and initialized as a record with that array
as its only member, at the alignment of the vector. Operators work on each
element, without promotion of the element type, and a cast between a vector
and an integer or another vector of the same size keeps the bits.

pcc passes a vector by value as that record. Only a function this
translation unit defines uses the same rule on both sides of a call, so a
use of any other function with a vector value is an error.
"""

from pcc.backend.self_backend_target_match import is_aarch64_darwin_triple, is_aarch64_linux_triple
from pcc.ir.compat import ir_c as ir

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.codegen.c_types import int8_t, int32_t, int64_t

ELEMENTS = c_ast.VectorType.ELEMENTS
COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")
_INTEGER_NAMES = {8: ["signed", "char"], 16: ["short"], 32: ["int"], 64: ["long", "long"], 128: ["__int128"]}


def is_vector_ir_type(ir_type) -> bool:
    return getattr(ir_type, "vector_element", None) is not None


class CVectorLoweringMixin:
    def _holds_vector(self, ir_type):
        if is_vector_ir_type(ir_type):
            return True
        if isinstance(ir_type, ir.ArrayType):
            return self._holds_vector(ir_type.element)
        return any(part is not None and self._holds_vector(part)
                   for part in self._initializer_subobjects(ir_type) or ())

    def _require_vector_call_abi(self, name, value_types):
        if name not in self._funcdef_names and any(map(self._holds_vector, value_types)):
            raise CodegenError(f"'{name}' passes a vector by value and is not defined in this translation unit; "
                               "the vector registers of the platform ABI are not implemented")

    def _declared_vector_type(self, node):
        """The type of one ``vector_size`` attribute."""
        if not isinstance(node.element, c_ast.IdentifierType):
            raise CodegenError("invalid vector type for attribute 'vector_size'")
        names = node.element.names
        element = self._get_ir_type(names)
        if not (isinstance(element, ir.IntType) and element.width > 1
                or isinstance(element, (ir.HalfType, ir.FloatType, ir.DoubleType))):
            raise CodegenError("invalid vector type for attribute 'vector_size'")
        size, element_size = int(self._eval_const_numeric(node.size)), self._ir_type_size(element)
        if size <= 0 or size % element_size:
            raise CodegenError("vector size is not a positive multiple of its element size")
        count = size // element_size
        if count & (count - 1):
            raise CodegenError(f"number of vector elements {count} is not a power of two")
        return self._vector_type(element, self._is_unsigned_type_names(names), count, names)

    def _vector_type(self, element, unsigned, count, names):
        spelling = ("u" if unsigned else "i") + str(element.width) if isinstance(element, ir.IntType) else str(element)
        vector = self.module.context.get_identified_type(f"pcc.c.vector.{spelling}x{count}")
        if vector.is_opaque:
            from pcc.ir.compat import set_struct_body
            set_struct_body(vector, [ir.ArrayType(element, count)])
        size, triple = count * self._ir_type_size(element), str(self.module.triple)
        vector.custom_size = size
        # AAPCS64 gives no vector more than a 16-byte alignment.
        limited = is_aarch64_linux_triple(triple) or is_aarch64_darwin_triple(triple)
        vector.custom_align = min(size, 16) if limited else size
        vector.members = [ELEMENTS]
        vector.member_decl_types = [c_ast.ArrayDecl(
            c_ast.TypeDecl(ELEMENTS, [], c_ast.IdentifierType(list(names))),
            c_ast.Constant("int", str(count)), [])]
        vector.visible_field_paths = self._compute_visible_field_paths(vector.members, list(vector.elements))
        vector.vector_element, vector.vector_unsigned, vector.vector_count = element, unsigned, count
        self._uses_vectors = True
        return vector

    def _vector_element_address(self, vector, index):
        if isinstance(index, int):
            index = ir.Constant(int64_t, index)
        address = self.builder.gep(vector, [ir.Constant(int64_t, 0), ir.Constant(int32_t, 0), index], name="vector.at")
        if vector.type.pointee.vector_unsigned:
            self._tag_unsigned_pointee(address)
        return address

    def _vector_storage(self, value):
        storage = self._alloca_in_entry(value.type, "vector.tmp")
        self.builder.store(value, storage)
        return storage

    def _vector_elements(self, value):
        storage = self._vector_storage(value)
        elements = [self.builder.load(self._vector_element_address(storage, index), name="vector.elem")
                    for index in range(value.type.vector_count)]
        if value.type.vector_unsigned:
            for element in elements:
                self._tag_unsigned(element)
        return elements

    def _vector_value(self, vector, elements):
        storage = self._alloca_in_entry(vector, "vector.new")
        for index, element in enumerate(elements):
            self.builder.store(element, self._vector_element_address(storage, index))
        return self.builder.load(storage, name="vector.val")

    def _vector_splat(self, value, vector):
        """Convert a scalar operand to the element type; a conversion that can lose its value is an error."""
        element, source = vector.vector_element, value.type
        constant = value.value if isinstance(value, ir.Constant) else None
        if isinstance(source, ir.IntType) and isinstance(element, ir.IntType):
            if isinstance(constant, int):
                exact = -(1 << (element.width - 1)) <= constant < (1 << element.width)
            else:
                exact = source.width <= element.width
        elif isinstance(source, ir.IntType):
            exact = isinstance(constant, int) or source.width <= {"half": 11, "float": 24}.get(str(element), 53)
        else:
            exact = (self._is_floating_ir_type(source) and self._is_floating_ir_type(element)
                     and (constant is not None or self._ir_type_size(source) <= self._ir_type_size(element)))
        if not exact:
            raise CodegenError(f"conversion of scalar '{source}' to vector element '{element}' involves truncation")
        value = self._implicit_convert(value, element, target_unsigned=vector.vector_unsigned or None)
        return [value] * vector.vector_count

    def _vector_result_type(self, op, lhs, rhs):
        """The type of a binary expression with a vector operand."""
        vector = lhs if is_vector_ir_type(lhs) else rhs
        if is_vector_ir_type(lhs) and is_vector_ir_type(rhs) and (
                lhs.vector_count != rhs.vector_count or str(lhs.vector_element) != str(rhs.vector_element)):
            raise CodegenError(f"invalid vector operands to binary '{op}'")
        if op in COMPARISONS:
            width = self._ir_type_size(vector.vector_element) * 8
            return self._vector_type(ir.IntType(width), False, vector.vector_count, _INTEGER_NAMES[width])
        return vector

    def _vector_binary(self, op, lhs, rhs):
        result = self._vector_result_type(op, lhs.type, rhs.type)
        vector = lhs.type if is_vector_ir_type(lhs.type) else rhs.type
        left = self._vector_elements(lhs) if is_vector_ir_type(lhs.type) else self._vector_splat(lhs, vector)
        right = self._vector_elements(rhs) if is_vector_ir_type(rhs.type) else self._vector_splat(rhs, vector)
        compute = self._vector_compare_element if op in COMPARISONS else self._vector_element_operation
        return self._vector_value(result, [
            compute(op, a, b, vector, result.vector_element) for a, b in zip(left, right)])

    def _vector_wide_element(self, value, unsigned):
        """An element in a register width the backends compute in."""
        if value.type.width >= int32_t.width:
            return value
        return self.builder.zext(value, int32_t) if unsigned else self.builder.sext(value, int32_t)

    def _vector_element_operation(self, op, lhs, rhs, vector, element):
        if self._is_floating_ir_type(element):
            operations = {"+": self._fadd, "-": self._fsub, "*": self._fmul, "/": self._fdiv}
            if op not in operations:
                raise CodegenError(f"invalid vector operands to binary '{op}'")
            return operations[op](lhs, rhs, "vector.op")
        unsigned, builder = vector.vector_unsigned, self.builder
        operations = {
            "+": builder.add, "-": builder.sub, "*": builder.mul, "&": builder.and_, "|": builder.or_,
            "^": builder.xor, "<<": builder.shl, ">>": builder.lshr if unsigned else builder.ashr,
            "/": builder.udiv if unsigned else builder.sdiv, "%": builder.urem if unsigned else builder.srem,
        }
        if op not in operations:
            raise CodegenError(f"invalid vector operands to binary '{op}'")
        value = operations[op](self._vector_wide_element(lhs, unsigned), self._vector_wide_element(rhs, unsigned),
                               "vector.op")
        return value if value.type.width == element.width else builder.trunc(value, element)

    def _vector_compare_element(self, op, lhs, rhs, vector, element):
        """Every bit of a result element is set where the comparison holds."""
        if self._is_floating_ir_type(vector.vector_element):
            holds = self._float_compare(op, lhs, rhs, "vector.cmp")
        else:
            unsigned = vector.vector_unsigned
            compare = self.builder.icmp_unsigned if unsigned else self.builder.icmp_signed
            holds = compare(op, self._vector_wide_element(lhs, unsigned), self._vector_wide_element(rhs, unsigned),
                            "vector.cmp")
        wide = element if element.width >= int32_t.width else int32_t
        mask = self.builder.neg(self.builder.zext(holds, wide), "vector.mask")
        return mask if wide.width == element.width else self.builder.trunc(mask, element)

    def _vector_unary(self, op, value):
        vector = value.type
        floating = self._is_floating_ir_type(vector.vector_element)
        if op == "+":
            return value
        if op in ("++", "--"):
            one = ir.Constant(vector.vector_element, 1.0 if floating else 1)
            return self._vector_binary(op[0], value, one)
        elements = self._vector_elements(value)
        if op == "-":
            negate = self.builder.fneg if floating else self.builder.neg
            return self._vector_value(vector, [negate(element, "vector.neg") for element in elements])
        if op == "~" and not floating:
            return self._vector_value(vector, [self.builder.not_(element, "vector.not") for element in elements])
        raise CodegenError(f"wrong type argument to unary '{op}'")

    def _vector_cast(self, value, target):
        """Reinterpret the bits between a vector and an integer or vector of its size."""
        source = value.type
        if (not (is_vector_ir_type(source) or isinstance(source, ir.IntType))
                or not (is_vector_ir_type(target) or isinstance(target, ir.IntType))
                or self._ir_type_size(source) != self._ir_type_size(target)):
            raise CodegenError(f"cannot convert between '{source}' and '{target}'")
        vector = source if is_vector_ir_type(source) else target
        storage = self._alloca_in_entry(vector, "vector.cast")

        def view(ir_type):
            return storage if ir_type is vector else self.builder.bitcast(storage, ir.PointerType(ir_type))

        self.builder.store(value, view(source))
        return self.builder.load(view(target), name="vector.bits")

    def _convert_vector(self, value, target):
        """An implicit conversion: integer vectors of one shape may differ in signedness.

        The result of a comparison is signed and is assignable to either.
        """
        source = value.type
        if (is_vector_ir_type(source) and is_vector_ir_type(target) and source.vector_count == target.vector_count
                and isinstance(source.vector_element, ir.IntType)
                and str(source.vector_element) == str(target.vector_element)):
            return self._vector_cast(value, target)
        raise CodegenError(f"incompatible types in a conversion from '{source}' to '{target}'")

    def _vector_operand_type(self, node):
        """The vector type of an expression that has one, else None. Nothing is generated."""
        if not getattr(self, "_uses_vectors", False):
            return None
        try:
            ir_type = self._infer_sizeof_operand_ir_type(node)
        except CodegenError:
            return None
        return ir_type if is_vector_ir_type(ir_type) else None

    def _vector_address(self, node):
        """The address of a vector operand; a value that is not an object gets a temporary."""
        if isinstance(node, (c_ast.ID, c_ast.ArrayRef, c_ast.StructRef, c_ast.CompoundLiteral)) or (
                isinstance(node, c_ast.UnaryOp) and node.op == "*"):
            return self._codegen_lvalue_address(node)
        return self._vector_storage(self.codegen(node)[0])

    def _codegen_vector_subscript(self, node, address_only):
        vector = self._vector_address(node.name)
        index = self._implicit_convert(self.codegen(node.subscript)[0], int64_t)
        address = self._vector_element_address(vector, index)
        node.ir_type = vector.type.pointee.vector_element
        value = address if address_only else self._safe_load(address)
        if vector.type.pointee.vector_unsigned:
            self._tag_unsigned_loaded_value(value)
        return value, address

    def _vector_shuffle_type(self, node):
        args = node.args.exprs if node.args else ()
        types = [self._vector_operand_type(arg) for arg in args]
        if len(types) not in (2, 3) or None in types:
            raise CodegenError("__builtin_shuffle arguments must be vectors")
        source, mask = types[0], types[-1]
        if (types[-2] is not source or not isinstance(mask.vector_element, ir.IntType)
                or mask.vector_count != source.vector_count
                or self._ir_type_size(mask) != self._ir_type_size(source)):
            raise CodegenError("__builtin_shuffle arguments do not match")
        return source

    def _codegen_vector_shuffle(self, node):
        """GCC __builtin_shuffle: element mask[i], modulo the element count, of one or two vectors."""
        source = self._vector_shuffle_type(node)
        values = [self.codegen(arg)[0] for arg in node.args.exprs]
        elements = [element for value in values[:-1] for element in self._vector_elements(value)]
        table = self._alloca_in_entry(ir.ArrayType(source.vector_element, len(elements)), "vector.table")
        zero = ir.Constant(int64_t, 0)
        for index, element in enumerate(elements):
            self.builder.store(element, self.builder.gep(table, [zero, ir.Constant(int64_t, index)]))
        result = []
        for index in self._vector_elements(values[-1]):
            index = self._implicit_convert(index, int64_t)
            index = self.builder.and_(index, ir.Constant(int64_t, len(elements) - 1), "vector.index")
            result.append(self.builder.load(self.builder.gep(table, [zero, index]), name="vector.pick"))
        self._set_expr_ir_type(node, source)
        return self._vector_value(source, result), None
