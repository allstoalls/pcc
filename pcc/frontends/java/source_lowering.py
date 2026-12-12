"""Typed Java source AST directly to PCC public IR, with owned target output.

No class-file construction, JVM instruction list, bytecode verifier, Java
interpreter or external compiler is on this lowering route.
"""
from pcc.ir.compat import ir

from .artifact import JavaCompilation, method_symbol
from .diagnostics import UnsupportedJava
from .integer_semantics import emit_binary, emit_narrow, emit_nonzero_division
from .source_native_arrays import NativeArrayLowering
from .source_native_statics import NativeStatics, StaticBinding, array_length
from .source_native_references import NativeReferenceLowering, reference
from .source_types import FLOATING, ArrayType
from .source_static_constructors import check_static_constructor_declarations


OPERATIONS = {"+": "add", "-": "sub", "*": "mul", "/": "sdiv", "%": "srem", "&": "and", "|": "or", "^": "xor",
              "<<": "shl", ">>": "ashr", ">>>": "lshr"}


class SourceLowerer:
    def __init__(self, program, target, programs=None):
        self.program = program
        self.programs = tuple(sorted(programs or (program,), key=lambda item: item.name))
        self.module = ir.Module(name="java_" + program.name.encode("utf-8").hex())
        self.module.triple = target
        self.functions = {}
        self.i32 = ir.IntType(32)
        self.control_blocks = {}
        self.arrays = NativeArrayLowering(self)
        self.references = NativeReferenceLowering(self)
        self.statics = NativeStatics(self)

    @staticmethod
    def scalar_type(dtype):
        # Java expression/local representation: narrow integral values are
        # canonical i32 (signed byte/short, nonnegative char), not ABI lanes.
        if dtype == "void":
            return ir.VoidType()
        if dtype in FLOATING:
            return ir.FloatType() if dtype == "float" else ir.DoubleType()
        if dtype not in {"boolean", "byte", "short", "char", "int", "long"}:
            raise UnsupportedJava("native scalar lowering has no representation for source type " + str(dtype),
                                  code="java.unsupported.declared-result-type")
        return ir.IntType(1 if dtype == "boolean" else 64 if dtype == "long" else 32)

    @classmethod
    def abi_type(cls, dtype):
        """PCC scalar native ABI, not a JVM calling convention."""
        if dtype in ("byte", "short", "char"):
            return ir.IntType(8 if dtype == "byte" else 16)
        return cls.scalar_type(dtype)

    def from_abi(self, value, dtype):
        if dtype in ("byte", "short", "char"):
            extend = self.builder.zext if dtype == "char" else self.builder.sext
            return extend(value, self.i32)
        return value

    def to_abi(self, value, dtype):
        value = self.coerce(value, dtype)
        target = self.abi_type(dtype)
        return value if value.type == target else self.builder.trunc(value, target)

    def coerce(self, value, dtype):
        floating = isinstance(value.type, (ir.FloatType, ir.DoubleType))
        target = self.scalar_type(dtype)
        if dtype in FLOATING:
            if value.type == target:
                return value
            if not floating:
                return self.builder.sitofp(value, target)
            return (self.builder.fptrunc if dtype == "float" else self.builder.fpext)(value, target)
        if floating:
            # JLS 5.1.3: NaN -> 0, truncate/saturate to int or long FIRST;
            # only then apply byte/short/char narrowing. Never feed an invalid
            # value to fptosi, even on an unselected result arm (IR poison).
            lane = ir.IntType(64 if dtype == "long" else 32)
            limit = 1 << (lane.width - 1)
            isnan = self.builder.fcmp_unordered("uno", value, value)
            low = self.builder.fcmp_ordered("<=", value, ir.Constant(value.type, -float(limit)))
            high = self.builder.fcmp_ordered(">=", value, ir.Constant(value.type, float(limit)))
            exceptional = self.builder.or_(isnan, self.builder.or_(low, high))
            safe = self.builder.select(exceptional, ir.Constant(value.type, 0.0), value)
            integer = self.builder.fptosi(safe, lane)
            integer = self.builder.select(high, ir.Constant(lane, limit - 1), integer)
            integer = self.builder.select(low, ir.Constant(lane, -limit), integer)
            value = self.builder.select(isnan, ir.Constant(lane, 0), integer)
        # Assignment/compound/conditional conversion must normalize even when
        # source and destination share the physical canonical i32 type.
        if dtype in ("byte", "short", "char"):
            return emit_narrow(self.builder, {"byte": "i2b", "short": "i2s", "char": "i2c"}[dtype], value)
        if value.type == target:
            return value
        if value.type.width > target.width:
            return self.builder.trunc(value, target)
        return self.builder.sext(value, target)

    def lower(self, entry):
        # Empty constructors have no executable body/receiver ABI. Recheck
        # every owner before IR, so mutation cannot silently discard a body.
        # Exact eligible allocation sites are rechecked in references.
        for program in self.programs:
            check_static_constructor_declarations(program)
        methods = [method for program in self.programs for method in program.methods]
        for method in methods:
            if any(reference(dtype) for dtype in (method.result, *method.parameter_types)):
                self.references.select(method.token)
            key = (method.owner, method.token.text, method.descriptor)
            def lane(dtype):
                return self.references.pointer if reference(dtype) else self.abi_type(dtype)
            signature = ir.FunctionType(lane(method.result), [lane(dtype) for dtype in method.parameter_types])
            self.functions[key] = ir.Function(self.module, signature, method_symbol(*key))
        self.statics.prepare()
        for method in methods:
            self.function = self.functions[method.owner, method.token.text, method.descriptor]
            self.result_type = method.result
            self.control_blocks = {}
            self.method = method
            self.builder = ir.IRBuilder(self.function.append_basic_block("entry"))
            self.references.begin_frame()
            self.prepare_local_slots(method)
            for argument, binding in zip(self.function.args, method.locals):
                self.builder.store(self.from_abi(argument, binding.dtype), self.slots[binding])
            self.statics.trigger(method.owner)
            self.statement(method.body)
            if not self.builder.block.is_terminated:
                if method.result == "void":
                    self.arrays.drop_all(self.array_slots)
                    self.builder.ret_void()
                else:
                    raise AssertionError("source sema admitted a missing return")
        return JavaCompilation(self.module, self.program.name, entry,
                               tuple((method.token.text, method.descriptor) for method in self.program.methods),
                               tuple(self.functions), managed_runtime=self.arrays.used)

    def prepare_local_slots(self, method):
        # Parameters borrow handles for the call. All other reference
        # locals own exactly one root (initially null) until lexical retirement.
        self.slots = {binding: (self.arrays.handle_slot(self.builder) if reference(binding.dtype)
                                else self.builder.alloca(self.scalar_type(binding.dtype),
                                                         name="local_" + str(binding.slot)))
                      for binding in method.locals}
        self.array_slots = [self.slots[binding] for binding in method.locals[len(method.parameters):]
                            if reference(binding.dtype)]

    def array_index(self, node):
        # Bounds are proved in sema, but an expression such as Other.a.length
        # still triggers the declaring class before its numerical value is used.
        if node.constant is not None:
            return ir.Constant(ir.IntType(64), int(node.constant))
        return self.coerce(self.expression(node), "long")

    def expression(self, node):
        if node.constant is not None:
            value = node.constant if node.dtype in FLOATING else int(node.constant)
            return ir.Constant(self.scalar_type(node.dtype), value)
        kind = node.kind
        if kind == "mutation":
            target = node.children[0]
            while target.kind == "group":
                target = target.children[0]
            if target.kind == "array_place":
                # JLS 15.26.1: the constant in-range place cannot fail; the
                # stored value is the converted right-hand side.
                slot = self.statics.slot(target.symbol)
                index = self.array_index(target.children[1])
                value = self.coerce(self.expression(node.children[1]), target.dtype)
                self.arrays.store(slot, target.dtype, index, value)
                return value
            return self.assignment(node, node.children[1:])
        if kind == "array_length":
            if isinstance(node.symbol, StaticBinding):
                self.statics.trigger(node.symbol.field.owner)
            return ir.Constant(self.i32, array_length(self.method, node.symbol))
        if kind == "array_access":
            return self.arrays.load(self.statics.slot(node.symbol), node.dtype, self.array_index(node.children[1]))
        if kind == "native_instance_array_length":
            return self.references.read_array_field_length(node)
        if kind == "native_instance_int":
            return self.references.read_scalar_field(node)
        if kind == "name":
            return self.builder.load(self.statics.slot(node.symbol))
        if kind == "call":
            result = self.references.call(node)
            return self.from_abi(result, node.dtype)
        if kind == "group":
            return self.expression(node.children[0])
        if kind == "conditional":
            condition, yes, no = node.children
            value = self.expression(condition)
            yes_block = self.function.append_basic_block("conditional_yes")
            no_block = self.function.append_basic_block("conditional_no")
            done = self.function.append_basic_block("conditional_done")
            self.builder.cbranch(value, yes_block, no_block)
            incoming = []
            for block, arm in ((yes_block, yes), (no_block, no)):
                self.builder.position_at_end(block)
                result = self.coerce(self.expression(arm), node.dtype)
                incoming.append((result, self.builder.block))
                self.builder.branch(done)
            self.builder.position_at_end(done)
            result = self.builder.phi(self.scalar_type(node.dtype))
            for value, block in incoming:
                result.add_incoming(value, block)
            return result
        if kind == "cast":
            value = self.expression(node.children[0])
            return self.coerce(value, node.value)
        if kind == "unary":
            value = self.expression(node.children[0])
            if node.value == "+":
                return value
            if node.value == "-":
                if node.dtype in FLOATING:
                    return self.builder.fneg(value)
                return self.builder.sub(ir.Constant(value.type, 0), value)
            return self.builder.not_(value)
        if kind == "binary":
            if node.operation_type == "reference":
                return self.references.identity(node)
            left = self.expression(node.children[0])
            if node.value in ("&&", "||"):
                origin = self.builder.block
                right_block = self.function.append_basic_block("logical_rhs")
                done = self.function.append_basic_block("logical_done")
                is_and = node.value == "&&"
                self.builder.cbranch(left, right_block if is_and else done, done if is_and else right_block)
                self.builder.position_at_end(right_block)
                right = self.expression(node.children[1])
                right_end = self.builder.block
                self.builder.branch(done)
                self.builder.position_at_end(done)
                result = self.builder.phi(ir.IntType(1))
                result.add_incoming(ir.Constant(ir.IntType(1), 0 if is_and else 1), origin)
                result.add_incoming(right, right_end)
                return result
            right = self.expression(node.children[1])
            dtype = node.operation_type or "boolean"
            left = self.coerce(left, dtype)
            if node.value not in ("<<", ">>", ">>>"):
                right = self.coerce(right, dtype)
            if node.value in ("==", "!=", "<", "<=", ">", ">="):
                if dtype in FLOATING:
                    comparison = self.builder.fcmp_unordered if node.value == "!=" else self.builder.fcmp_ordered
                    return comparison(node.value, left, right)
                return self.builder.icmp_signed(node.value, left, right)
            if dtype in FLOATING:
                operation = {"+": "fadd", "-": "fsub", "*": "fmul", "/": "fdiv"}[node.value]
                return getattr(self.builder, operation)(left, right)
            if node.value in ("/", "%"):
                return emit_nonzero_division(self.builder, OPERATIONS[node.value], left, node.children[1].constant)
            return emit_binary(self.builder, OPERATIONS[node.value], left, right)
        if kind == "system_output":
            return self.system_output(node)
        raise AssertionError("unlowered typed source expression " + kind)

    def system_output(self, node):
        """Owned System.out.print/println: each value, then a line feed for println.

        A String literal's UTF-16 units are written as UTF-8 (PrintStream's
        default charset on these hosts), an unpaired surrogate as '?', as the
        JDK encoder replaces it. Integers print as decimal, booleans as
        true/false. A failed write stops silently, as PrintStream does.
        """
        from pcc.frontends.platform_output import PlatformOutput
        writer = self.__dict__.setdefault("platform_output", PlatformOutput(self.module, "__pcc_java_out", None))
        fd = ir.Constant(ir.IntType(32), 1)
        for argument in node.children:
            if argument.dtype == "String literal":
                units = bytes(b for unit in argument.value for b in int(unit).to_bytes(2, "little"))
                self.write_literal(writer, fd, units.decode("utf-16-le", "surrogatepass").encode("utf-8", "replace"))
            elif argument.dtype == "boolean":
                value = self.expression(argument)
                true, false = self.literal_bytes(b"true"), self.literal_bytes(b"false")
                self.builder.call(writer.write_helper(), [
                    fd, self.builder.select(value, true, false),
                    self.builder.select(value, ir.Constant(ir.IntType(64), 4), ir.Constant(ir.IntType(64), 5))])
            else:
                value = self.expression(argument)
                if value.type.width < 64:
                    value = self.builder.sext(value, ir.IntType(64))
                self.builder.call(writer.integer_helper(), [fd, value, ir.Constant(ir.IntType(1), 1)])
        if node.value.endswith(".println"):
            self.write_literal(writer, fd, b"\n")
        return None

    def literal_bytes(self, data):
        cache = self.__dict__.setdefault("output_literals", {})
        if data not in cache:
            storage = ir.GlobalVariable(self.module, ir.ArrayType(ir.IntType(8), max(1, len(data))),
                                        "__pcc_java_out_text_" + str(len(cache)))
            storage.linkage = "private"
            storage.global_constant = True
            storage.initializer = ir.Constant(ir.ArrayType(ir.IntType(8), max(1, len(data))),
                                              bytearray(data or b"\0"))
            cache[data] = storage
        zero = ir.Constant(ir.IntType(32), 0)
        return self.builder.gep(cache[data], [zero, zero])

    def write_literal(self, writer, fd, data):
        if data:
            self.builder.call(writer.write_helper(), [fd, self.literal_bytes(data),
                                                      ir.Constant(ir.IntType(64), len(data))])

    def assignment(self, node, rhs):
        slot = self.statics.slot(node.symbol)
        old = None
        if node.value == "=":
            value = self.coerce(self.expression(rhs[0]), node.symbol.dtype)
        else:
            # Save the value BEFORE evaluating the RHS, including RHS stores to
            # this same local. No expression/variable evaluation is duplicated.
            old = self.builder.load(slot)
            left = self.coerce(old, node.operation_type)
            if node.value in ("++", "--", "post++", "post--"):
                right = ir.Constant(left.type, 1)
                operation = "add" if node.value.endswith("++") else "sub"
            else:
                right, operation = self.expression(rhs[0]), OPERATIONS[node.value[:-1]]
            if operation not in ("shl", "ashr", "lshr"):
                right = self.coerce(right, node.operation_type)
            if node.operation_type in FLOATING:
                fp_operation = {"add": "fadd", "sub": "fsub", "mul": "fmul", "sdiv": "fdiv"}[operation]
                value = getattr(self.builder, fp_operation)(left, right)
            else:
                value = (emit_nonzero_division(self.builder, operation, left, rhs[0].constant)
                         if operation in ("sdiv", "srem") else emit_binary(self.builder, operation, left, right))
            value = self.coerce(value, node.symbol.dtype)
        self.builder.store(value, slot)
        return old if node.value in ("post++", "post--") else value

    def statement(self, node):
        kind = node.kind
        if kind == "label":
            done = self.function.append_basic_block("label_done")
            self.control_blocks[id(node)] = (None, done)
            self.statement(node.children[0])
            del self.control_blocks[id(node)]
            if not self.builder.block.is_terminated:
                self.builder.branch(done)
            self.builder.position_at_end(done)
            if not node.completes:
                self.builder.unreachable()
            return
        if kind in ("block", "sequence"):
            for child in node.children:
                self.statement(child)
            return
        if kind == "empty":
            return
        if kind == "var" and reference(node.value):
            if node.children[0].kind in {"array_new", "array_initializer"}:
                self.arrays.allocate(node, self.slots[node.symbol])
            else:
                self.builder.store(self.references.own(node.children[0]), self.slots[node.symbol])
            return
        if kind == "enhanced_for":
            self.enhanced_for(node)
            return
        if kind == "var":
            if node.children:
                self.builder.store(self.coerce(self.expression(node.children[0]), node.symbol.dtype), self.slots[node.symbol])
            return
        if kind == "assign":
            if isinstance(node.symbol, StaticBinding) and isinstance(node.symbol.dtype, ArrayType):
                self.statics.store_reference(node.symbol, node.children[0])
            else:
                self.assignment(node, node.children)
            return
        if kind == "expression":
            child, = node.children
            if reference(child.dtype):
                value, owns = self.references.value(child)
                if owns:
                    self.references.drop(value)
            else:
                self.expression(child)
            return
        if kind == "return":
            # A returned reference owns a distinct root before frame retirement.
            value = (self.references.own(node.children[0]) if reference(self.result_type) else
                     self.to_abi(self.expression(node.children[0]), self.result_type) if node.children else None)
            self.arrays.drop_all(self.array_slots)
            if value is not None:
                self.builder.ret(value)
            else:
                self.builder.ret_void()
            return
        if kind in ("break", "continue"):
            target = self.control_blocks[id(node.control_target)][1 if kind == "break" else 0]
            assert target is not None
            self.builder.branch(target)
            return
        if kind == "if":
            condition, yes, no = node.children
            value = self.expression(condition)
            yes_block = self.function.append_basic_block("if_yes")
            no_block = self.function.append_basic_block("if_no")
            done = self.function.append_basic_block("if_done")
            self.builder.cbranch(value, yes_block, no_block)
            self.builder.position_at_end(yes_block)
            self.statement(yes)
            if not self.builder.block.is_terminated:
                self.builder.branch(done)
            self.builder.position_at_end(no_block)
            self.statement(no)
            if not self.builder.block.is_terminated:
                self.builder.branch(done)
            self.builder.position_at_end(done)
            if not node.completes:
                self.builder.unreachable()
            return
        if kind == "switch":
            selector, *groups = node.children
            value = self.expression(selector)
            done = self.function.append_basic_block("switch_done")
            blocks = [self.function.append_basic_block("switch_group") for group in groups]
            default = next((block for group, block in zip(groups, blocks)
                            if any(label.kind == "default" for label in group.value)), done)
            dispatch = self.builder.switch(value, default)
            for group, block in zip(groups, blocks):
                for label in group.value:
                    if label.kind == "case":
                        dispatch.add_case(ir.Constant(value.type, label.constant), block)
            self.control_blocks[id(node)] = (None, done)
            for index, (group, block) in enumerate(zip(groups, blocks)):
                self.builder.position_at_end(block)
                for child in group.children:
                    self.statement(child)
                if not self.builder.block.is_terminated:
                    target = blocks[index + 1] if node.value == "colon" and index + 1 < len(blocks) else done
                    self.builder.branch(target)
            del self.control_blocks[id(node)]
            self.builder.position_at_end(done)
            if not node.completes:
                self.builder.unreachable()
            return
        if kind == "do":
            condition, body = node.children
            body_block = self.function.append_basic_block("do_body")
            check = self.function.append_basic_block("do_check")
            done = self.function.append_basic_block("do_done")
            self.builder.branch(body_block)
            self.builder.position_at_end(body_block)
            self.control_blocks[id(node)] = (check, done)
            self.statement(body)
            del self.control_blocks[id(node)]
            if not self.builder.block.is_terminated:
                self.builder.branch(check)
            self.builder.position_at_end(check)
            self.builder.cbranch(self.expression(condition), body_block, done)
            self.builder.position_at_end(done)
            if not node.completes:
                self.builder.unreachable()
            return
        if kind in ("while", "for"):
            if kind == "for":
                initial, condition, update, body = node.children
                self.statement(initial)
            else:
                condition, body = node.children
                update = None
            check = self.function.append_basic_block("loop_check")
            body_block = self.function.append_basic_block("loop_body")
            update_block = self.function.append_basic_block("loop_update") if update is not None else check
            done = self.function.append_basic_block("loop_done")
            self.builder.branch(check)
            self.builder.position_at_end(check)
            self.builder.cbranch(self.expression(condition), body_block, done)
            self.builder.position_at_end(body_block)
            self.control_blocks[id(node)] = (update_block, done)
            self.statement(body)
            del self.control_blocks[id(node)]
            if not self.builder.block.is_terminated:
                self.builder.branch(update_block)
            if update is not None:
                self.builder.position_at_end(update_block)
                self.statement(update)
                self.builder.branch(check)
            self.builder.position_at_end(done)
            if not node.completes:
                self.builder.unreachable()
            return
        raise AssertionError("unlowered source statement " + kind)

    def enhanced_for(self, node):
        """JLS 14.14.2 over a non-null top-level array local of constant length."""
        variable, _, body = node.children
        slot = self.statics.slot(node.symbol)
        length = array_length(self.method, node.symbol)
        component = node.symbol.dtype.component
        i64 = ir.IntType(64)
        # Frame storage belongs in the entry block, so a nested loop does not
        # grow the stack per outer iteration.
        entry = ir.IRBuilder(self.function.entry_basic_block)
        entry.position_at_start(self.function.entry_basic_block)
        index = entry.alloca(i64, name="java_array_index")
        self.builder.store(ir.Constant(i64, 0), index)
        check = self.function.append_basic_block("array_for_check")
        body_block = self.function.append_basic_block("array_for_body")
        update = self.function.append_basic_block("array_for_update")
        done = self.function.append_basic_block("array_for_done")
        self.builder.branch(check)
        self.builder.position_at_end(check)
        current = self.builder.load(index)
        self.builder.cbranch(self.builder.icmp_signed("<", current, ir.Constant(i64, length)), body_block, done)
        self.builder.position_at_end(body_block)
        element = self.arrays.load(slot, component, self.builder.load(index))
        self.builder.store(self.coerce(element, variable.symbol.dtype), self.slots[variable.symbol])
        self.control_blocks[id(node)] = (update, done)
        self.statement(body)
        del self.control_blocks[id(node)]
        if not self.builder.block.is_terminated:
            self.builder.branch(update)
        self.builder.position_at_end(update)
        self.builder.store(self.builder.add(self.builder.load(index), ir.Constant(i64, 1)), index)
        self.builder.branch(check)
        self.builder.position_at_end(done)
        if not node.completes:
            self.builder.unreachable()
