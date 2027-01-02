"""Lower typed Go scalar AST directly into PCC's public, owned IR.

No C/Python source translation, external compiler, distinct GC or scheduler.
Each symbol has a semantic Go type; int and int64 share an i64 representation
without becoming assignable to one another. Loads/stores and control edges are
ordinary public IR, handled by the existing optimizer and self backend.
"""

from pcc.ir.compat import ir
from pcc.frontends.go.branches import walk
from pcc.frontends.go.diagnostics import UnsupportedGo
from pcc.frontends.go.callables import CallableType
from pcc.frontends.go.managed_objects import static_string_plan
from pcc.frontends.go.records import StructType, underlying
from pcc.frontends.go.types import (
    ArrayType, PointerType, SliceType, Results, integer_bits, integer_signed, is_string,
    is_error_interface, is_float, is_pointer, is_unsafe_pointer, float_bits,
)
from pcc.frontends.go.unsafe_ops import (
    lower_expression as lower_unsafe, lower_pointer_conversion, lower_slice_view,
    panic_unless, require_panic_target, word_operand,
)


def function_symbol(name, package_path=None):
    """Collision-free ASCII ABI-internal name, including Unicode identifiers."""
    prefix = "__pcc_go_main_" if package_path is None else "__pcc_go_pkg_" + package_path.encode("utf-8").hex() + "_"
    return prefix + name.encode("utf-8").hex()


GO_MAIN_SYMBOL = function_symbol("main")


def zero_sized(dtype):
    dtype = underlying(dtype)
    if isinstance(dtype, ArrayType):
        return dtype.count == 0 or zero_sized(dtype.element)
    return isinstance(dtype, StructType) and all(zero_sized(field.type) for field in dtype.fields)


def ir_type(dtype):
    dtype = underlying(dtype)
    if is_error_interface(dtype):
        # Only nil values inhabit this private transport. This is neither a
        # concrete interface box nor the official Go interface ABI.
        return ir.IntType(8).as_pointer()
    if isinstance(dtype, CallableType):
        return ir.FunctionType(ir_type(dtype.result), [ir_type(t) for t in dtype.parameters]).as_pointer()
    if isinstance(dtype, SliceType):
        return ir.LiteralStructType([ir_type(dtype.element).as_pointer(), ir.IntType(64), ir.IntType(64)])
    if isinstance(dtype, PointerType):
        return ir_type(dtype.element).as_pointer()
    if is_unsafe_pointer(dtype):
        return ir.IntType(8).as_pointer()
    if isinstance(dtype, StructType):
        return ir.LiteralStructType([ir_type(field.type) for field in dtype.fields])
    if isinstance(dtype, Results):
        return ir.LiteralStructType([ir_type(item) for item in dtype.elements])
    if isinstance(dtype, ArrayType):
        return ir.ArrayType(ir_type(dtype.element), dtype.count)
    if is_string(dtype):
        return ir.LiteralStructType([ir.IntType(8).as_pointer(), ir.IntType(64)])
    if dtype == "void":
        return ir.VoidType()
    if dtype in ("bool", "untyped bool"):
        return ir.IntType(1)
    if is_float(dtype):
        return ir.FloatType() if float_bits(dtype) == 32 else ir.DoubleType()
    return ir.IntType(integer_bits(dtype))


def indexes_slice(target):
    """Whether storing to target needs a run-time slice bounds check."""
    while target.kind in ("field", "index", "slice_index"):
        if target.kind == "slice_index":
            return True
        target = target.args[0]
    return False


def scalar_constant(dtype, value):
    """Typed constants are already rounded to their format (sema)."""
    if is_float(dtype):
        return ir.Constant(ir_type(dtype), float(value))
    return ir.Constant(ir_type(dtype), int(value))


class Lowerer:
    def __init__(self, program, target_triple, module_name, *, init_functions=(), main_function=None):
        self.program = program
        # Go specification, Program initialization: package-level variables
        # are static initializers; init functions, in program initialization
        # order, then run before main.main from the program entry.
        if init_functions and main_function is None:
            raise ValueError("Go init functions require the main function they precede")
        self.init_functions = tuple(init_functions)
        self.main_function = main_function
        self.module = ir.Module(name="go_" + module_name.encode("utf-8", "surrogatepass").hex())
        self.module.triple = target_triple
        self.functions = {}
        self.slots = {}
        self.globals = {}
        self.temps = {}
        self.saved_values = {}
        self.loops = []
        self.breaks = []
        self.fallthrough = None
        self.builder = None
        self.function = None
        self.string_literals = {}
        self.string_descriptors = {}
        from pcc.frontends.go.builtin_io import BuiltinIO
        self.builtin_io = BuiltinIO(self)

    def string_constant(self, data):
        span = static_string_plan(data)
        if span.length == 0:
            pointer = ir.Constant(ir.IntType(8).as_pointer(), None)
        else:
            if data not in self.string_literals:
                storage = ir.GlobalVariable(self.module, ir.ArrayType(ir.IntType(8), span.length),
                                            "__pcc_go_string_" + str(len(self.string_literals)))
                storage.linkage = "private"
                storage.global_constant = True
                storage.initializer = ir.Constant(storage.value_type, bytearray(data))
                self.string_literals[data] = storage
            pointer = self.string_literals[data].gep([ir.Constant(ir.IntType(32), 0), ir.Constant(ir.IntType(32), 0)])
        return ir.Constant(ir_type("string"), [pointer, ir.Constant(ir.IntType(64), span.length)])

    def string_value(self, data):
        # The shared backend supports pointer relocations in static aggregate
        # initializers, but not inline aggregate literals in instructions.
        # Load the immutable descriptor as a value; its pointer still denotes
        # the same private readonly backing, with no runtime allocation/init.
        if data not in self.string_descriptors:
            descriptor = ir.GlobalVariable(self.module, ir_type("string"),
                                           "__pcc_go_string_value_" + str(len(self.string_descriptors)))
            descriptor.linkage = "private"
            descriptor.global_constant = True
            descriptor.initializer = self.string_constant(data)
            self.string_descriptors[data] = descriptor
        return self.builder.load(self.string_descriptors[data])

    def zero(self, dtype):
        null_zero = (is_error_interface(dtype) or is_pointer(dtype) or
                     isinstance(underlying(dtype), (ArrayType, StructType, CallableType)))
        if is_string(dtype):
            return self.string_constant(b"")
        return ir.Constant(ir_type(dtype), None) if null_zero else scalar_constant(dtype, 0)

    def static_initializer(self, dtype, value):
        if value is None:
            return self.zero(dtype)
        base = underlying(dtype)
        if is_string(dtype):
            return self.string_constant(value)
        if isinstance(base, ArrayType):
            return ir.Constant(ir_type(dtype), [self.static_initializer(base.element, item) for item in value])
        if isinstance(base, StructType):
            return ir.Constant(ir_type(dtype), [self.static_initializer(field.type, item)
                                                for field, item in zip(base.fields, value)])
        return scalar_constant(dtype, value)

    def lower(self):
        for declaration in self.program.variables:
            for symbol in declaration.symbols:
                if symbol.linkname is not None:
                    # Runtime-owned (//go:linkname): sema admits no value use.
                    continue
                if symbol.link_storage is not None:
                    continue
                storage = ir.GlobalVariable(self.module, ir_type(symbol.type), symbol.abi_symbol)
                storage.initializer = self.static_initializer(symbol.type, symbol.initializer)
                self.globals[symbol] = storage
        for declaration in self.program.variables:
            for symbol in declaration.symbols:
                if symbol.link_storage is not None:
                    # //go:linkname: the definition's storage, one global.
                    self.globals[symbol] = self.globals[symbol.link_storage]
        for source in self.program.functions:
            if source.managed_count_fallback is not None:
                ftype = ir.FunctionType(ir_type(source.result), [ir.IntType(8).as_pointer(), ir_type(source.params[1][1])])
            else:
                ftype = ir.FunctionType(ir_type(source.result), [ir_type(dtype) for _, dtype in source.params])
            self.functions[source.abi_symbol] = ir.Function(self.module, ftype, source.abi_symbol)
            if source.token.text == "_" or (source.receiver is None and source.token.text == "init"):
                self.functions[source.abi_symbol].linkage = "internal"
        if self.init_functions:
            self.program_entry()
        for source in self.program.functions:
            self.function = self.functions[source.abi_symbol]
            if source.native_count_binding is not None:
                from pcc.frontends.go.native_byte_count import emit_count_string_body
                if source.token.text != "CountString":
                    raise ValueError("managed Count requires the checked full byte owner component")
                emit_count_string_body(self.function)
                continue
            if source.native_cmpstring_binding is not None:
                self.emit_cmpstring_body(self.function)
                continue
            if source.library_binding is not None:
                from .standard_library import emit_body
                emit_body(self.function, source.library_binding)
                continue
            entry = self.function.append_basic_block("entry")
            self.builder = ir.IRBuilder(entry)
            self.labels = {id(statement): self.function.append_basic_block("source_label")
                           for statement in walk(source.body) if statement.kind == "label"}
            self.branch_targets = {}
            self.slots = dict(self.globals)
            self.temps = {}
            self.text_owners = {}
            from .variadics import entry_storage
            self.pack_slots = entry_storage(self, source, ir, ir_type)
            for index, expr in enumerate(source.temporaries):
                if expr.kind == "owned_text":
                    from .owned_text import register
                    register(self, expr)
                if id(expr) not in self.temps:
                    self.temps[id(expr)] = self.builder.alloca(ir_type(expr.type), name="array_temp_" + str(index))
            for index, symbol in enumerate(source.locals):
                dtype = (ir.IntType(8).as_pointer() if source.managed_count_fallback is not None
                         and symbol is source.parameters[0] else ir_type(symbol.type))
                self.slots[symbol] = self.builder.alloca(dtype, name="local_" + str(index))
            for symbol, argument in zip(source.parameters, self.function.args):
                self.builder.store(argument, self.slots[symbol])
            self.source_function = source
            self.result_storage = self.builder.alloca(ir_type(source.result), name="multiple_results") if isinstance(source.result, Results) else None
            for symbol in source.result_symbols:
                self.builder.store(self.zero(symbol.type), self.slots[symbol])
            self.statements(source.body)
            if not self.builder.block.is_terminated:
                if source.result == "void":
                    self.release_text()
                    self.builder.ret_void()
                else:
                    # Sema proved the source ends in a terminating statement;
                    # only a CFG merge without incoming edges can remain here.
                    self.builder.unreachable()
        return self.module

    def release_text(self):
        for slot in reversed(tuple(self.text_owners.values())):
            self.text_runtime.drop(self.builder, self.builder.load(slot))

    def program_entry(self):
        """The startup's GO_MAIN_SYMBOL: every init function, then main.main."""
        body = self.functions[self.main_function.abi_symbol]
        if body.name == GO_MAIN_SYMBOL or GO_MAIN_SYMBOL in self.functions:
            raise ValueError("Go program entry symbol is already defined")
        body.linkage = "internal"
        entry = ir.Function(self.module, ir.FunctionType(ir.VoidType(), []), GO_MAIN_SYMBOL)
        builder = ir.IRBuilder(entry.append_basic_block("entry"))
        for function in self.init_functions:
            builder.call(self.functions[function.abi_symbol], [])
        builder.call(body, [])
        builder.ret_void()

    def statements(self, statements):
        for statement in statements:
            if statement.kind != "label":
                self.continue_unreachable_source()
            self.statement(statement)

    def continue_unreachable_source(self):
        # A terminal source operation has no successor. Keep later source in
        # a disconnected block, including a control body whose init panics,
        # so every preallocated label receives its own complete CFG. Never
        # attach this block to the terminal operation or invent a return edge.
        if self.builder.block.is_terminated:
            dead = self.function.append_basic_block("unreachable_source")
            self.builder.position_at_end(dead)

    def statement(self, statement):
        kind = statement.kind
        if kind in ("const", "empty", "type"):
            return
        if kind == "label":
            target = self.labels[id(statement)]
            if not self.builder.block.is_terminated:
                self.builder.branch(target)
            self.builder.position_at_end(target)
            self.statements(statement.body)
            return
        if kind == "goto":
            self.builder.branch(self.labels[id(statement.control_target)])
            return
        if kind == "=":
            # Phase one evaluates LHS index operands and every RHS, left to
            # right; phase two commits stores left to right. Array SSA loads
            # are value snapshots, never an implicit pointer/decay alias.
            targets, captured = [], []
            for target in statement.targets:
                if target.kind == "name" and target.value == "_":
                    targets.append(None)
                elif indexes_slice(target):
                    self.capture_target(target, captured)
                    targets.append(target)
                else:
                    targets.append(self.address(target))
            values = self.values(statement.exprs)
            for source, target, value in zip(statement.targets, targets, values):
                if target is not None:
                    self.builder.store(value, self.address(target) if target is source else target)
            for operand in captured:
                del self.saved_values[id(operand)]
            return
        if kind in ("++", "--", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "&^=", "<<=", ">>="):
            target = statement.targets[0]
            address = self.address(target)
            self.saved_values[id(target)] = self.builder.load(address)
            value = self.expression(statement.exprs[0])
            del self.saved_values[id(target)]
            self.builder.store(value, address)
            return
        if kind in ("var", ":="):
            values = self.values(statement.exprs)
            for index, symbol in enumerate(statement.symbols):
                if symbol is not None and symbol.token.text != "_":
                    value = values[index] if values else self.zero(symbol.type)
                    self.builder.store(value, self.slots[symbol])
            return
        if kind == "expression":
            self.expression(statement.exprs[0])
            return
        if kind == "return":
            source = self.source_function
            if statement.exprs:
                values = self.values(statement.exprs)
                for symbol, value in zip(source.result_symbols, values):
                    self.builder.store(value, self.slots[symbol])
            else:
                values = [self.builder.load(self.slots[symbol]) for symbol in source.result_symbols]
            self.release_text()
            if not values:
                self.builder.ret_void()
            elif len(values) == 1:
                self.builder.ret(values[0])
            else:
                for index, value in enumerate(values):
                    field = self.builder.gep(self.result_storage, [ir.Constant(ir.IntType(32), 0), ir.Constant(ir.IntType(32), index)])
                    self.builder.store(value, field)
                self.builder.ret(self.builder.load(self.result_storage))
            return
        if kind == "block":
            self.statements(statement.body)
            return
        if kind == "break":
            self.builder.branch(self.branch_targets[id(statement.control_target)][0])
            return
        if kind == "continue":
            self.builder.branch(self.branch_targets[id(statement.control_target)][1])
            return
        if kind == "fallthrough":
            self.builder.branch(self.fallthrough)
            return
        if kind == "switch":
            if statement.init is not None:
                self.statement(statement.init)
                self.continue_unreachable_source()
            selector = statement.exprs[0]
            self.saved_values[id(selector)] = self.expression(selector)
            bodies = [self.function.append_basic_block("switch_case") for _ in statement.cases]
            done = self.function.append_basic_block("switch_done")
            self.branch_targets[id(statement)] = done, None
            default = done
            # Only dispatch evaluates case expressions. Fallthrough goes
            # directly to the next clause body, including a middle default.
            for clause, body in zip(statement.cases, bodies):
                if clause.kind == "default":
                    default = body
                for comparison in clause.exprs:
                    next_test = self.function.append_basic_block("switch_test")
                    self.builder.cbranch(self.expression(comparison), body, next_test)
                    self.builder.position_at_end(next_test)
            self.builder.branch(default)
            del self.saved_values[id(selector)]
            self.breaks.append(done)
            previous = self.fallthrough
            for index, (clause, body) in enumerate(zip(statement.cases, bodies)):
                self.builder.position_at_end(body)
                self.fallthrough = bodies[index + 1] if index + 1 < len(bodies) else None
                self.statements(clause.body)
                if not self.builder.block.is_terminated:
                    self.builder.branch(done)
            self.fallthrough = previous
            self.breaks.pop()
            self.builder.position_at_end(done)
            if statement.terminates:
                self.builder.unreachable()
            return
        if kind == "if":
            if statement.init is not None:
                self.statement(statement.init)
                self.continue_unreachable_source()
            condition = self.expression(statement.exprs[0])
            yes = self.function.append_basic_block("if_yes")
            no = self.function.append_basic_block("if_no")
            done = self.function.append_basic_block("if_done")
            self.builder.cbranch(condition, yes, no)
            self.builder.position_at_end(yes)
            self.statements(statement.body)
            if not self.builder.block.is_terminated:
                self.builder.branch(done)
            self.builder.position_at_end(no)
            self.statements(statement.otherwise or [])
            if not self.builder.block.is_terminated:
                self.builder.branch(done)
            self.builder.position_at_end(done)
            if statement.terminates:
                self.builder.unreachable()
            return
        if kind == "range":
            ranged = statement.exprs[0]
            if is_string(ranged.type):
                self.string_range(statement)
                return
            dtype = underlying(ranged.type)
            pointer_range = isinstance(dtype, PointerType)
            if pointer_range:
                dtype = underlying(dtype.element)
            array_range = isinstance(dtype, ArrayType)
            span_range = isinstance(dtype, SliceType)
            uses_element = len(statement.targets) == 2 and not (
                statement.targets[-1].kind == "name" and statement.targets[-1].value == "_")
            managed_count = ranged.kind == "managed_count_range"
            if managed_count:
                limit, data = self.managed_count_range_inputs(ranged)
            elif statement.evaluate_range or not array_range:
                # Integer bounds are captured once, before any target address
                # or body effects. Constants merely materialize a typed value.
                value = self.expression(ranged)
                if uses_element and not span_range:
                    # Array values snapshot the entire array; pointer ranges
                    # capture only the pointer. Body rebinding of the source
                    # variable cannot redirect subsequent element reads.
                    self.builder.store(value, self.temps[id(ranged)])
            index_slot = self.temps[id(statement.range_index)]
            index_type = ir_type(statement.range_index.type)
            if span_range and not managed_count:
                # Capture the original span before the first iteration.
                limit = self.builder.extract_value(value,1)
                data = self.builder.extract_value(value,0) if uses_element else None
            elif not span_range:
                limit = ir.Constant(index_type, dtype.count) if array_range else value
            self.builder.store(ir.Constant(index_type, 0), index_slot)
            check = self.function.append_basic_block("range_check")
            body = self.function.append_basic_block("range_body")
            post = self.function.append_basic_block("range_post")
            done = self.function.append_basic_block("range_done")
            self.branch_targets[id(statement)] = done, post
            self.builder.branch(check)
            self.builder.position_at_end(check)
            index = self.builder.load(index_slot)
            compare = (self.builder.icmp_signed if not (span_range or array_range) and integer_signed(ranged.type)
                       else self.builder.icmp_unsigned)
            self.builder.cbranch(compare("<", index, limit), body, done)
            self.builder.position_at_end(body)
            if statement.init is not None:
                values = [index]
                if len(statement.targets) == 2:
                    if uses_element:
                        # The hidden induction value was checked above and is
                        # never exposed for user mutation. No panic shortcut.
                        if span_range:
                            # index is strictly below the captured length.
                            address = self.span_element_address(data, dtype.element, index)
                        else:
                            storage = self.temps[id(ranged)]
                            if pointer_range:
                                storage = self.builder.load(storage)
                            address = self.array_element_address(storage, dtype.element, index)
                        values.append(self.builder.load(address))
                    else:
                        values.append(self.zero(dtype.element))
                for expr, value in zip(statement.init.exprs, values):
                    self.saved_values[id(expr)] = value
                self.statement(statement.init)
                for expr in statement.init.exprs:
                    del self.saved_values[id(expr)]
            self.loops.append((post, done))
            self.breaks.append(done)
            self.statements(statement.body)
            self.breaks.pop()
            self.loops.pop()
            if not self.builder.block.is_terminated:
                self.builder.branch(post)
            self.builder.position_at_end(post)
            # The final executed index is at most limit-1: incrementing to
            # limit is representable even at the signed/unsigned type maximum.
            self.builder.store(self.builder.add(index, ir.Constant(index_type, 1)), index_slot)
            self.builder.branch(check)
            self.builder.position_at_end(done)
            return
        if kind == "for":
            if statement.init is not None:
                self.statement(statement.init)
                self.continue_unreachable_source()
            check = self.function.append_basic_block("for_check")
            body = self.function.append_basic_block("for_body")
            post = self.function.append_basic_block("for_post")
            done = self.function.append_basic_block("for_done")
            self.branch_targets[id(statement)] = done, post
            self.builder.branch(check)
            self.builder.position_at_end(check)
            if statement.exprs:
                self.builder.cbranch(self.expression(statement.exprs[0]), body, done)
            else:
                self.builder.branch(body)
            self.builder.position_at_end(body)
            self.loops.append((post, done))
            self.breaks.append(done)
            self.statements(statement.body)
            self.breaks.pop()
            self.loops.pop()
            if not self.builder.block.is_terminated:
                self.builder.branch(post)
            self.builder.position_at_end(post)
            if statement.post is not None:
                self.statement(statement.post)
            if not self.builder.block.is_terminated:
                self.builder.branch(check)
            self.builder.position_at_end(done)
            if statement.terminates:
                self.builder.unreachable()
            return
        raise AssertionError("unlowered typed statement: " + kind)

    def values(self, expressions):
        if len(expressions) == 1 and isinstance(expressions[0].type, Results):
            call = expressions[0]
            result = self.expression(call)
            return [self.builder.extract_value(result, index) for index in range(len(call.type.elements))]
        return [self.expression(expr) for expr in expressions]

    def address(self, expr):
        if expr.kind == "dereference":
            return self.expression(expr.args[0])
        if expr.kind in ("name", "selector"):
            return self.slots[expr.symbol]
        if expr.kind == "field":
            return self.builder.gep(self.address(expr.args[0]),
                                    [ir.Constant(ir.IntType(32), 0), ir.Constant(ir.IntType(32), expr.indices[0])])
        if expr.kind == "index":
            base, index = expr.args
            if base.addressable:
                storage = self.address(base)
            else:
                value = self.expression(base)
                storage = self.temps[id(base)]
                self.builder.store(value, storage)
            # Sema either checked a constant or proved a type/range bound;
            # unchecked runtime indices never reach this GEP.
            offset = self.expression(index)
            if offset.type.width < 64:
                extend = self.builder.sext if integer_signed(index.type) else self.builder.zext
                offset = extend(offset, ir.IntType(64))
            return self.array_element_address(storage, expr.type, offset)
        if expr.kind == "slice_index":
            base, index = expr.args
            span = self.expression(base)
            offset = word_operand(self, index, ir)
            length = self.builder.extract_value(span, 1)
            require_panic_target(self, expr)
            panic_unless(self, self.builder.icmp_unsigned("<", offset, length), "slice_index",
                         lambda: self.builtin_io.string_bounds_panic(
                             offset, length, signed=integer_signed(index.type), mode="index"))
            return self.span_element_address(self.builder.extract_value(span, 0), expr.type, offset)
        raise AssertionError("unlowered address: " + expr.kind)

    def capture_target(self, expr, captured):
        """Evaluate the operands of an assignment target that indexes a slice.

        https://go.dev/ref/spec#Assignment_statements: operands on both sides
        are evaluated first; the store, and so the bounds panic, comes later.
        """
        if expr.kind == "slice_index" or expr.kind == "index":
            operands = expr.args
        elif expr.kind == "dereference":
            operands = expr.args[:1]
        else:
            operands = []
        for position, operand in enumerate(operands):
            if expr.kind == "index" and position == 0:
                self.capture_target(operand, captured)
            else:
                self.saved_values[id(operand)] = self.expression(operand)
                captured.append(operand)
        if expr.kind == "field":
            self.capture_target(expr.args[0], captured)

    def span_element_address(self, data, element_type, index):
        """The same rule for a slice's data pointer, already checked by its length."""
        return data if zero_sized(element_type) else self.builder.gep(data, [index])

    def array_element_address(self, storage, element_type, index):
        # The caller has already evaluated the index and Sema has proved its
        # bounds. Zero-sized Go values have no byte displacement; distinct
        # zero-sized variables may share an address. Preserve operand effects
        # without asking the shared backend for a zero-stride dynamic GEP.
        if zero_sized(element_type):
            return self.builder.bitcast(storage, ir_type(element_type).as_pointer())
        return self.builder.gep(storage, [ir.Constant(ir.IntType(32), 0), index])

    def expression(self, expr):
        if id(expr) in self.saved_values:
            return self.saved_values[id(expr)]
        if expr.kind == "owned_text":
            from .owned_text import emit
            return emit(self, expr)
        if expr.kind == "address":
            return self.address(expr.args[0])
        if expr.kind == "nil":
            return ir.Constant(ir_type(expr.type), None)
        if expr.kind == 'function_ref':
            return self.functions[expr.symbol.abi_symbol]
        if expr.kind == 'indirect_call':
            if not self.builtin_io.owned:
                raise UnsupportedGo(expr.token, 'go.unsupported.builtin-io',
                                    'nil function calls require the owned terminal-panic provider')
            from pcc.frontends.go.runtime_provider import NIL_FUNCTION_ERROR
            function = self.expression(expr.callee)
            arguments = self.values(expr.args)
            failed = self.function.append_basic_block('go.func.nil')
            ready = self.function.append_basic_block('go.func.call')
            nil = self.builder.icmp_unsigned('==', function, ir.Constant(function.type, None))
            self.builder.cbranch(nil, failed, ready)
            self.builder.position_at_end(failed)
            self.builtin_io.runtime_panic(NIL_FUNCTION_ERROR)
            self.builder.position_at_end(ready)
            return self.builder.call(function, arguments)
        if expr.kind == 'variadic_view':
            base,*bounds=expr.args
            span=self.expression(base)
            for bound in bounds:
                self.expression(bound)
            if not expr.slice_bounds[1]:
                return span
            slot=self.temps[id(expr)]
            self.builder.store(span,slot)
            word=ir.IntType(32)
            length=self.builder.gep(slot,[ir.Constant(word,0),ir.Constant(word,1)])
            self.builder.store(ir.Constant(ir.IntType(64),0),length)
            return self.builder.load(slot)
        if expr.kind == "buffer_copy":
            from pcc.ir import stdlib_bindings
            args = []
            for operand in expr.args:
                args.extend(stdlib_bindings.span_values(self.builder, self.expression(operand)))
            return stdlib_bindings.call(self.module, self.builder, "pcc_buffer_move", args)
        if expr.kind == 'variadic_clear':
            if expr.args[0].borrowed_slice and expr.args[0].type == SliceType("uint8"):
                from pcc.ir import stdlib_bindings
                args = stdlib_bindings.span_values(self.builder, self.expression(expr.args[0]))
                return stdlib_bindings.call(self.module, self.builder, "pcc_buffer_fill",
                                            [*args, ir.Constant(ir.IntType(64), 0)])
            from .variadics import clear_span
            return clear_span(self, expr.args[0], ir, ir_type)
        if expr.kind in ('variadic_len','variadic_cap'):
            return self.builder.extract_value(self.expression(expr.args[0]),1 if expr.kind=='variadic_len' else 2)
        if expr.kind == 'variadic_nil_compare':
            view=next(a for a in expr.args if a.type!='untyped nil')
            ptr=self.builder.extract_value(self.expression(view),0)
            return self.builder.icmp_unsigned(expr.value,ptr,ir.Constant(ptr.type,None))
        if expr.kind in ("error_nil_compare", "func_nil_compare"):
            left, right = [self.expression(item) for item in expr.args]
            return self.builder.icmp_unsigned(expr.value, left, right)
        if expr.kind == "dereference":
            return self.builder.load(self.address(expr))
        if expr.kind in ("array", "struct"):
            values = [self.expression(item) for item in expr.args]
            storage = self.temps[id(expr)]
            self.builder.store(ir.Constant(ir_type(expr.type), None), storage)
            dtype = underlying(expr.type)
            for index, value in zip(expr.indices, values):
                if isinstance(dtype, StructType) and dtype.fields[index].name == "_":
                    continue  # The positional operand was still evaluated in order.
                index_type = ir.IntType(32 if expr.kind == "struct" else 64)
                element = self.builder.gep(storage, [ir.Constant(ir.IntType(32), 0), ir.Constant(index_type, index)])
                self.builder.store(value, element)
            return self.builder.load(storage)
        if expr.constant is not None:
            return self.string_value(expr.constant) if is_string(expr.type) else scalar_constant(expr.type, expr.constant)
        if expr.kind == "string_compare":
            return self.string_compare(expr)
        if expr.kind == "minmax":
            return self.minmax(expr)
        if expr.kind == "aggregate_compare":
            # Capture both source values before examining any component.
            # No operand is reloaded or re-evaluated by the comparison walk.
            left, right = [self.expression(item) for item in expr.args]
            left_copy, right_copy = [self.temps[id(item)] for item in expr.args]
            self.builder.store(left, left_copy)
            self.builder.store(right, right_copy)
            equal = self.aggregate_equal(expr.args[0].type, left_copy, right_copy)
            return self.builder.not_(equal) if expr.value == "!=" else equal
        if expr.kind in ("string_slice", "checked_string_slice"):
            checked = expr.kind == "checked_string_slice"
            if checked and not self.builtin_io.owned:
                raise UnsupportedGo(expr.token, "go.unsupported.string-bounds-panic",
                                    "checked string slices currently require owned Linux, Apple arm64, Windows or wasm64 terminal panic support")
            base, *provided = expr.args
            header = self.expression(base)
            values = iter(provided)
            bounds, signedness = [], []
            for present in expr.slice_bounds[:2]:
                if not present:
                    bounds.append(None)
                    signedness.append(False)
                    continue
                operand = next(values)
                number = self.expression(operand)
                if number.type.width < 64:
                    extend = self.builder.sext if integer_signed(operand.type) else self.builder.zext
                    number = extend(number, ir.IntType(64))
                bounds.append(number)
                signedness.append(integer_signed(operand.type))
            low, high = bounds
            if low is None and high is None:
                return header
            extent = self.builder.extract_value(header, 1)
            if checked and high is not None:
                check_low = self.function.append_basic_block("string_slice_check_low")
                panic_high = self.function.append_basic_block("string_slice_bad_high")
                self.builder.cbranch(self.builder.icmp_unsigned("<=", high, extent), check_low, panic_high)
                self.builder.position_at_end(panic_high)
                self.builtin_io.string_bounds_panic(high, extent, signed=signedness[1], mode="slice_high")
                self.builder.position_at_end(check_low)
            if high is None:
                high = extent
            if checked and low is not None:
                ready = self.function.append_basic_block("string_slice_ready")
                panic_low = self.function.append_basic_block("string_slice_bad_low")
                self.builder.cbranch(self.builder.icmp_unsigned("<=", low, high), ready, panic_low)
                self.builder.position_at_end(panic_low)
                self.builtin_io.string_bounds_panic(low, high, signed=signedness[0], mode="slice_low")
                self.builder.position_at_end(ready)
            data = self.builder.extract_value(header, 0)
            length = high
            if low is not None:
                data = self.builder.gep(data, [low])
                length = self.builder.sub(high, low)
            tmp = self.temps[id(expr)]
            zero = ir.Constant(ir.IntType(32), 0)
            self.builder.store(data, self.builder.gep(tmp, [zero, zero]))
            self.builder.store(length, self.builder.gep(tmp, [zero, ir.Constant(ir.IntType(32), 1)]))
            return self.builder.load(tmp)
        if expr.kind == "string_len":
            return self.builder.extract_value(self.expression(expr.args[0]), 1)
        if expr.kind == "array_len":
            self.expression(expr.args[0])
            dtype = underlying(expr.args[0].type)
            if isinstance(dtype, PointerType):
                dtype = underlying(dtype.element)
            return ir.Constant(ir_type(expr.type), dtype.count)
        if expr.kind in ("index", "checked_string_index") and is_string(expr.args[0].type):
            checked = expr.kind == "checked_string_index"
            if checked and not self.builtin_io.owned:
                raise UnsupportedGo(expr.token, "go.unsupported.string-bounds-panic",
                                    "checked string index currently requires owned Linux, Apple arm64, Windows or wasm64 terminal panic support")
            base, index = expr.args
            value = self.expression(base)
            signed = integer_signed(index.type)
            offset = self.expression(index)
            if offset.type.width < 64:
                extend = self.builder.sext if signed else self.builder.zext
                offset = extend(offset, ir.IntType(64))
            if checked:
                length = self.builder.extract_value(value, 1)
                ready = self.function.append_basic_block("string_index_ready")
                failed = self.function.append_basic_block("string_index_bad")
                self.builder.cbranch(self.builder.icmp_unsigned("<", offset, length), ready, failed)
                self.builder.position_at_end(failed)
                self.builtin_io.string_bounds_panic(offset, length, signed=signed, mode="index")
                self.builder.position_at_end(ready)
            pointer = self.builder.extract_value(value, 0)
            return self.builder.load(self.builder.gep(pointer, [offset]))
        if expr.kind == "field":
            if expr.addressable:
                return self.builder.load(self.address(expr))
            return self.builder.extract_value(self.expression(expr.args[0]), expr.indices[0])
        if expr.kind in ("name", "selector", "index", "slice_index"):
            return self.builder.load(self.address(expr))
        if expr.kind == "slice_view":
            return lower_slice_view(self, expr, ir)
        if expr.kind in ("library_string_bytes", "library_array_bytes"):
            from .standard_library import byte_view
            return byte_view(self, expr)
        if expr.kind.startswith("unsafe_") or expr.kind == "generic_layout":
            return lower_unsafe(self, expr, ir)
        if expr.kind == "builtin_io":
            return self.builtin_io.emit(expr)
        if expr.kind == "call":
            receiver = [self.expression(expr.receiver)] if expr.receiver is not None else []
            inputs=expr.args[:-1] if getattr(expr,'variadic_mode',None)=='nil-spread' else expr.args
            arguments = receiver + self.values(inputs)
            if getattr(expr, 'variadic_mode', None):
                from .variadics import packed
                arguments=packed(self, expr, arguments, ir, ir_type)
            if expr.indirect_receiver:
                # (*T).M is a derived function: capture the pointer and all
                # other argument values before its wrapper dereferences T.
                # Ordinary p.M calls instead snapshot the value receiver above.
                arguments[0] = self.builder.load(arguments[0])
            if expr.symbol is None:
                value = arguments[0]
                target = ir_type(expr.type)
                if value.type == target:
                    return value
                if is_pointer(expr.type) or is_pointer(expr.args[0].type):
                    return lower_pointer_conversion(self, value, target, ir)
                if is_float(expr.type) or is_float(expr.args[0].type):
                    return self.numeric_conversion(value, expr.args[0].type, expr.type)
                if value.type.width > target.width:
                    return self.builder.trunc(value, target)
                if value.type.width < target.width:
                    extend = self.builder.sext if integer_signed(expr.args[0].type) else self.builder.zext
                    return extend(value, target)
                return value
            return self.builder.call(self.functions[expr.symbol.abi_symbol], arguments)
        if expr.kind == "unary":
            value = self.expression(expr.args[0])
            if expr.value == "+":
                return value
            if expr.value == "-":
                return self.builder.fneg(value) if is_float(expr.type) else self.builder.neg(value)
            return self.builder.not_(value)
        if expr.kind == "binary":
            op = expr.value
            if op in ("&&", "||"):
                return self.short_circuit(expr)
            left = self.expression(expr.args[0])
            if op in ("<<", ">>"):
                return self.shift(expr, left)
            right = self.expression(expr.args[1])
            if is_float(expr.args[0].type):
                # IEEE 754: every ordered comparison with NaN is false and
                # NaN != NaN (https://go.dev/ref/spec#Comparison_operators).
                if op == "!=":
                    return self.builder.fcmp_unordered("!=", left, right)
                if op in ("==", "<", "<=", ">", ">="):
                    return self.builder.fcmp_ordered(op, left, right)
                return {"+": self.builder.fadd, "-": self.builder.fsub,
                        "*": self.builder.fmul, "/": self.builder.fdiv}[op](left, right)
            if op in ("==", "!=", "<", "<=", ">", ">="):
                dtype = underlying(expr.args[0].type)
                compare = (self.builder.icmp_unsigned if is_pointer(dtype) else
                           self.builder.icmp_signed if dtype in ("bool", "untyped bool") or integer_signed(dtype)
                           else self.builder.icmp_unsigned)
                return compare(op, left, right)
            if op in ("/", "%") and expr.args[1].constant == -1:
                # Go defines MIN_INT / -1 == MIN_INT, unlike LLVM sdiv.
                return self.builder.neg(left) if op == "/" else ir.Constant(left.type, 0)
            if op in ("/", "%") and expr.args[1].constant is None:
                return self.checked_division(expr, op, left, right)
            if op == "&^":
                return self.builder.and_(left, self.builder.not_(right))
            # The shared machine emitter's scalar multiply/divide lane is at
            # least i32. Widen narrow operands according to their Go type, then
            # truncate the result; this preserves Go's narrow wrap/remainder
            # semantics without changing the semantic type or shared backend.
            narrow = op in ("*", "/", "%") and integer_bits(expr.type) < 32
            if narrow:
                extend = self.builder.sext if integer_signed(expr.type) else self.builder.zext
                left = extend(left, ir.IntType(32))
                right = extend(right, ir.IntType(32))
            methods = {
                "+": self.builder.add, "-": self.builder.sub, "*": self.builder.mul,
                "/": self.builder.sdiv if integer_signed(expr.type) else self.builder.udiv,
                "%": self.builder.srem if integer_signed(expr.type) else self.builder.urem,
                "&": self.builder.and_, "|": self.builder.or_, "^": self.builder.xor,
            }
            value = methods[op](left, right)
            return self.builder.trunc(value, ir_type(expr.type)) if narrow else value
        raise AssertionError("unlowered typed expression: " + expr.kind)

    def numeric_conversion(self, value, source, target):
        """Integer/floating conversions (https://go.dev/ref/spec#Conversions).

        Float-to-integer conversion truncates toward zero; Go leaves an
        out-of-range result implementation-defined, never a panic.
        """
        destination = ir_type(target)
        if is_float(source) and is_float(target):
            widen = float_bits(target) > float_bits(source)
            return (self.builder.fpext if widen else self.builder.fptrunc)(value, destination)
        if is_float(target):
            return (self.builder.sitofp if integer_signed(source) else self.builder.uitofp)(value, destination)
        return (self.builder.fptosi if integer_signed(target) else self.builder.fptoui)(value, destination)

    def minmax(self, expr):
        # Evaluate every argument exactly once before comparison/selection.
        # This also expands a sole multi-result call without calling it twice.
        values = self.values(expr.args)
        result = values[0]
        operation = "<" if expr.value == "min" else ">"
        if is_string(expr.type):
            storage = self.temps[id(expr)]
            self.builder.store(result, storage)
            for value in values[1:]:
                better = self.string_compare_values(operation, value, result)
                choose = self.function.append_basic_block("minmax.choose")
                done = self.function.append_basic_block("minmax.done")
                self.builder.cbranch(better, choose, done)
                self.builder.position_at_end(choose)
                self.builder.store(value, storage)
                self.builder.branch(done)
                self.builder.position_at_end(done)
                result = self.builder.load(storage)
            # Strict comparison keeps the first equal string descriptor.
            return result
        compare = self.builder.icmp_signed if integer_signed(expr.type) else self.builder.icmp_unsigned
        for value in values[1:]:
            result = self.builder.select(compare(operation, value, result), value, result)
        return result

    def shift(self, expr, left):
        width = integer_bits(expr.type)
        signed = integer_signed(expr.type)
        emitter = self.builder.shl if expr.value == "<<" else self.builder.ashr if signed else self.builder.lshr
        overflow = (self.builder.ashr(left, ir.Constant(left.type, width - 1))
                    if expr.value == ">>" and signed else ir.Constant(left.type, 0))
        count = expr.args[1].constant
        if count is not None:
            return overflow if count >= width else emitter(left, ir.Constant(left.type, count))
        # Counts are evaluated once after the already captured left operand.
        amount = self.expression(expr.args[1])
        if integer_signed(expr.args[1].type):
            from pcc.frontends.go.runtime_provider import NEGATIVE_SHIFT_ERROR
            panic = self.function.append_basic_block("negative_shift_count")
            shift = self.function.append_basic_block("nonnegative_shift_count")
            self.builder.cbranch(self.builder.icmp_signed("<", amount, ir.Constant(amount.type, 0)),
                                 panic, shift)
            self.builder.position_at_end(panic)
            self.builtin_io.runtime_panic(NEGATIVE_SHIFT_ERROR)
            self.builder.position_at_end(shift)
        # Clamp before the IR shift: a large count has Go's saturation result,
        # not the ISA mask or LLVM poison.
        in_range = self.builder.icmp_unsigned("<", amount, ir.Constant(amount.type, width))
        safe = self.builder.select(in_range, amount, ir.Constant(amount.type, 0))
        if safe.type.width < width:
            safe = self.builder.zext(safe, left.type)
        elif safe.type.width > width:
            safe = self.builder.trunc(safe, left.type)
        value = emitter(left, safe)
        return self.builder.select(in_range, value, overflow)

    def checked_division(self, expr, op, left, right):
        """Go spec Integer operators/Run-time panics for a dynamic divisor.

        Both operands are already evaluated. A zero divisor causes the
        runtime.divideError panic; for signed types MIN / -1 == MIN and
        MIN % -1 == 0, so -1 never reaches a trapping machine division.
        """
        if not self.builtin_io.owned:
            raise UnsupportedGo(expr.token, 'go.unsupported.builtin-io',
                                'the dynamic division-by-zero panic currently requires owned Linux, Apple arm64, Windows or wasm64 I/O')
        from pcc.frontends.go.runtime_provider import runtime_object
        panic_block = self.function.append_basic_block("division_by_zero")
        divide_block = self.function.append_basic_block("division")
        self.builder.cbranch(self.builder.icmp_unsigned("==", right, ir.Constant(right.type, 0)),
                             panic_block, divide_block)
        self.builder.position_at_end(panic_block)
        self.builtin_io.runtime_panic(runtime_object("runtime.divideError"))
        self.builder.position_at_end(divide_block)
        # The shared emitter's divide lane is at least i32 (see binary).
        narrow = integer_bits(expr.type) < 32
        signed = integer_signed(expr.type)
        if narrow:
            extend = self.builder.sext if signed else self.builder.zext
            left, right = extend(left, ir.IntType(32)), extend(right, ir.IntType(32))
        if signed:
            minus_one = self.builder.icmp_signed("==", right, ir.Constant(right.type, -1))
            divisor = self.builder.select(minus_one, ir.Constant(right.type, 1), right)
            if op == "/":
                value = self.builder.select(minus_one, self.builder.neg(left), self.builder.sdiv(left, divisor))
            else:
                value = self.builder.srem(left, divisor)
        else:
            value = (self.builder.udiv if op == "/" else self.builder.urem)(left, right)
        return self.builder.trunc(value, ir_type(expr.type)) if narrow else value

    def short_circuit(self, expr):
        left = self.expression(expr.args[0])
        left_block = self.builder.block
        right_block = self.function.append_basic_block("logical_rhs")
        done = self.function.append_basic_block("logical_done")
        is_and = expr.value == "&&"
        self.builder.cbranch(left, right_block if is_and else done, done if is_and else right_block)
        self.builder.position_at_end(right_block)
        right = self.expression(expr.args[1])
        right_end = self.builder.block
        self.builder.branch(done)
        self.builder.position_at_end(done)
        result = self.builder.phi(ir.IntType(1))
        result.add_incoming(ir.Constant(ir.IntType(1), 0 if is_and else 1), left_block)
        result.add_incoming(right, right_end)
        return result


    def aggregate_equal(self, dtype, left, right):
        """Compare declared components, never storage bytes or padding.

        Layout/type limits already bound this walk. The captured aggregate
        copies may be call results or switch temporaries, not just lvalues.
        Stop at the first unequal component in field/index order, including
        nested records and strings. Empty aggregates compare equal.
        """
        dtype = underlying(dtype)
        if isinstance(dtype, ArrayType):
            components = [(index, dtype.element) for index in range(dtype.count)]
        elif isinstance(dtype, StructType):
            components = [(index, field.type) for index, field in enumerate(dtype.fields) if field.name != "_"]
        elif is_string(dtype):
            return self.string_compare_values("==", self.builder.load(left), self.builder.load(right))
        elif is_float(dtype):
            return self.builder.fcmp_ordered("==", self.builder.load(left), self.builder.load(right))
        else:
            return self.builder.icmp_unsigned("==", self.builder.load(left), self.builder.load(right))
        if not components:
            return ir.Constant(ir.IntType(1), 1)
        unequal = self.function.append_basic_block("aggregate.unequal")
        done = self.function.append_basic_block("aggregate.done")
        for index, element in components:
            # Use the same typed GEP/load path as existing aggregate fields
            # and array indexing; no shared extractvalue type inference needed.
            indices = [ir.Constant(ir.IntType(32), 0),
                       ir.Constant(ir.IntType(64 if isinstance(dtype, ArrayType) else 32), index)]
            a = self.builder.gep(left, indices)
            b = self.builder.gep(right, indices)
            equal = self.aggregate_equal(element, a, b)
            following = self.function.append_basic_block("aggregate.next")
            self.builder.cbranch(equal, following, unequal)
            self.builder.position_at_end(following)
        equal_block = self.builder.block
        self.builder.branch(done)
        self.builder.position_at_end(unequal)
        self.builder.branch(done)
        self.builder.position_at_end(done)
        result = self.builder.phi(ir.IntType(1))
        result.add_incoming(ir.Constant(ir.IntType(1), 1), equal_block)
        result.add_incoming(ir.Constant(ir.IntType(1), 0), unequal)
        return result

    def managed_count_range_inputs(self, ranged):
        """Only the source-proved full-byte formal can borrow its live backing."""
        proof = self.source_function.managed_count_fallback
        if proof is None or ranged is not proof.range_expr or ranged.symbol is not self.source_function.parameters[0]:
            raise ValueError("unproved managed Count fallback range")
        b = self.builder
        pointer, i64 = ir.IntType(8).as_pointer(), ir.IntType(64)
        count = ir.Function(self.module, ir.FunctionType(i64, [pointer]), "pcc_rt_managed_element_count")
        data = ir.Function(self.module, ir.FunctionType(pointer, [pointer]), "pcc_rt_managed_data")
        owner = b.load(self.slots[ranged.symbol])
        limit = b.call(count, [owner])
        origin = b.block
        get = self.function.append_basic_block("count_fallback_data")
        ready = self.function.append_basic_block("count_fallback_range_ready")
        b.cbranch(b.icmp_unsigned("!=", limit, ir.Constant(i64, 0)), get, ready)
        b.position_at_end(get)
        payload = b.call(data, [owner])
        b.branch(ready)
        b.position_at_end(ready)
        backing = b.phi(pointer)
        backing.add_incoming(ir.Constant(pointer, None), origin)
        backing.add_incoming(payload, get)
        return limit, backing

    def string_range(self, statement):
        """Iterate the captured immutable bytes, not the source variable.

        Byte offsets and rune values use the ordinary assignment path, so LHS
        address effects precede stores and run only on actual iterations.
        The hidden offset/decoded width cannot be mutated by the source body.
        """
        value = self.expression(statement.exprs[0])
        pointer = self.builder.extract_value(value, 0)
        length = self.builder.extract_value(value, 1)
        offset_slot = self.temps[id(statement.range_index)]
        self.builder.store(ir.Constant(ir.IntType(64), 0), offset_slot)
        check = self.function.append_basic_block("string.range.check")
        body = self.function.append_basic_block("string.range.body")
        post = self.function.append_basic_block("string.range.post")
        done = self.function.append_basic_block("string.range.done")
        self.branch_targets[id(statement)] = done, post
        self.builder.branch(check)
        self.builder.position_at_end(check)
        offset = self.builder.load(offset_slot)
        self.builder.cbranch(self.builder.icmp_unsigned("<", offset, length), body, done)
        self.builder.position_at_end(body)
        rune, width = self.string_decode_rune(pointer, length, offset)
        if statement.init is not None:
            for expr, value in zip(statement.init.exprs, (offset, rune)):
                self.saved_values[id(expr)] = value
            self.statement(statement.init)
            for expr in statement.init.exprs:
                del self.saved_values[id(expr)]
        self.loops.append((post, done))
        self.breaks.append(done)
        self.statements(statement.body)
        self.breaks.pop()
        self.loops.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(post)
        self.builder.position_at_end(post)
        self.builder.store(self.builder.add(offset, width), offset_slot)
        self.builder.branch(check)
        self.builder.position_at_end(done)

    def string_decode_rune(self, pointer, length, offset):
        """Emit a bounded UTF-8 scalar decoder; caller proved offset < length.

        Every continuation load is dominated by a remaining-length check.
        Reject overlong encodings, surrogates and values above U+10FFFF.
        All malformed/truncated sequences yield U+FFFD and consume ONE byte,
        so a later valid byte (including NUL) is never swallowed with an error.
        This uses public IR only, not a language runtime or host decoder.
        """
        byte_type, rune_type, size_type = ir.IntType(8), ir.IntType(32), ir.IntType(64)
        first = self.builder.load(self.builder.gep(pointer, [offset]))
        ascii_block = self.function.append_basic_block("string.rune.ascii")
        multibyte = self.function.append_basic_block("string.rune.multibyte")
        invalid = self.function.append_basic_block("string.rune.invalid")
        done = self.function.append_basic_block("string.rune.done")
        self.builder.cbranch(self.builder.icmp_unsigned("<", first, ir.Constant(byte_type, 0x80)),
                             ascii_block, multibyte)
        self.builder.position_at_end(ascii_block)
        ascii_rune = self.builder.zext(first, rune_type)
        self.builder.branch(done)
        incoming = [(ascii_rune, 1, ascii_block)]
        self.builder.position_at_end(multibyte)
        remaining = self.builder.sub(length, offset)
        for width, low, high, mask, minimum in (
            (2, 0xc2, 0xdf, 0x1f, 0x80),
            (3, 0xe0, 0xef, 0x0f, 0x800),
            (4, 0xf0, 0xf4, 0x07, 0x10000),
        ):
            available = self.function.append_basic_block("string.rune.available")
            decode = self.function.append_basic_block("string.rune.decode")
            accepted = self.function.append_basic_block("string.rune.accepted")
            following = (self.function.append_basic_block("string.rune.next")
                         if width < 4 else invalid)
            lead = self.builder.and_(
                self.builder.icmp_unsigned(">=", first, ir.Constant(byte_type, low)),
                self.builder.icmp_unsigned("<=", first, ir.Constant(byte_type, high)))
            self.builder.cbranch(lead, available, following)
            self.builder.position_at_end(available)
            self.builder.cbranch(
                self.builder.icmp_unsigned(">=", remaining, ir.Constant(size_type, width)),
                decode, invalid)
            self.builder.position_at_end(decode)
            rune = self.builder.zext(self.builder.and_(first, ir.Constant(byte_type, mask)), rune_type)
            valid = ir.Constant(ir.IntType(1), 1)
            for index in range(1, width):
                at = self.builder.add(offset, ir.Constant(size_type, index))
                byte = self.builder.load(self.builder.gep(pointer, [at]))
                continuation = self.builder.and_(
                    self.builder.icmp_unsigned(">=", byte, ir.Constant(byte_type, 0x80)),
                    self.builder.icmp_unsigned("<=", byte, ir.Constant(byte_type, 0xbf)))
                valid = self.builder.and_(valid, continuation)
                bits = self.builder.zext(self.builder.and_(byte, ir.Constant(byte_type, 0x3f)), rune_type)
                rune = self.builder.or_(self.builder.shl(rune, ir.Constant(rune_type, 6)), bits)
            valid = self.builder.and_(valid, self.builder.icmp_unsigned(">=", rune, ir.Constant(rune_type, minimum)))
            if width == 3:
                scalar = self.builder.or_(
                    self.builder.icmp_unsigned("<", rune, ir.Constant(rune_type, 0xd800)),
                    self.builder.icmp_unsigned(">", rune, ir.Constant(rune_type, 0xdfff)))
                valid = self.builder.and_(valid, scalar)
            if width == 4:
                valid = self.builder.and_(valid, self.builder.icmp_unsigned("<=", rune, ir.Constant(rune_type, 0x10ffff)))
            self.builder.cbranch(valid, accepted, invalid)
            self.builder.position_at_end(accepted)
            self.builder.branch(done)
            incoming.append((rune, width, accepted))
            if width < 4:
                self.builder.position_at_end(following)
        self.builder.position_at_end(invalid)
        self.builder.branch(done)
        incoming.append((ir.Constant(rune_type, 0xfffd), 1, invalid))
        self.builder.position_at_end(done)
        result = self.builder.phi(rune_type)
        size = self.builder.phi(size_type)
        for rune, width, block in incoming:
            result.add_incoming(rune, block)
            size.add_incoming(ir.Constant(size_type, width), block)
        return result, size

    def string_compare(self, expr):
        left, right = [self.expression(item) for item in expr.args]
        return self.string_compare_values(expr.value, left, right)

    def emit_cmpstring_body(self, function):
        """Only the verified original runtime.cmpstring native owner uses order."""
        self.function = function
        self.builder = ir.IRBuilder(function.append_basic_block("entry"))
        value = self.string_compare_values("order", *function.args)
        self.builder.ret(value)

    def string_compare_values(self, op, left, right):
        """Lexicographic unsigned bytes, bounded by both live descriptor lengths.

        This ordinary public-IR loop needs no allocator, runtime call, or panic:
        every byte load is dominated by the two explicit length comparisons.
        """
        left_pointer = self.builder.extract_value(left, 0)
        right_pointer = self.builder.extract_value(right, 0)
        left_length = self.builder.extract_value(left, 1)
        right_length = self.builder.extract_value(right, 1)
        origin = self.builder.block
        check = self.function.append_basic_block("string.check")
        body = self.function.append_basic_block("string.byte")
        advance = self.function.append_basic_block("string.advance")
        difference = self.function.append_basic_block("string.difference")
        length = self.function.append_basic_block("string.length")
        done = self.function.append_basic_block("string.done")
        self.builder.branch(check)
        self.builder.position_at_end(check)
        index = self.builder.phi(ir.IntType(64))
        index.add_incoming(ir.Constant(ir.IntType(64), 0), origin)
        available = self.builder.and_(self.builder.icmp_unsigned("<", index, left_length),
                                      self.builder.icmp_unsigned("<", index, right_length))
        self.builder.cbranch(available, body, length)
        self.builder.position_at_end(body)
        a = self.builder.load(self.builder.gep(left_pointer, [index]))
        b = self.builder.load(self.builder.gep(right_pointer, [index]))
        self.builder.cbranch(self.builder.icmp_unsigned("!=", a, b), difference, advance)
        self.builder.position_at_end(advance)
        following = self.builder.add(index, ir.Constant(ir.IntType(64), 1))
        index.add_incoming(following, advance)
        self.builder.branch(check)
        self.builder.position_at_end(difference)
        if op == "order":
            order_type = ir.IntType(64)
            minus, zero, plus = (ir.Constant(order_type, n) for n in (-1, 0, 1))
            byte_result = self.builder.select(self.builder.icmp_unsigned("<", a, b), minus, plus)
        else:
            byte_result = self.builder.icmp_unsigned(op, a, b)
        self.builder.branch(done)
        self.builder.position_at_end(length)
        if op == "order":
            length_result = self.builder.select(self.builder.icmp_unsigned("<", left_length, right_length), minus,
                self.builder.select(self.builder.icmp_unsigned(">", left_length, right_length), plus, zero))
        else:
            length_result = self.builder.icmp_unsigned(op, left_length, right_length)
        self.builder.branch(done)
        self.builder.position_at_end(done)
        result = self.builder.phi(ir.IntType(64) if op == "order" else ir.IntType(1))
        result.add_incoming(byte_result, difference)
        result.add_incoming(length_result, length)
        return result
