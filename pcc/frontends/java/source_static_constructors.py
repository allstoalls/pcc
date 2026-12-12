"""Checked native empty and scalar-final constructor declarations.

The source declarations remain separate from ordinary native methods.
Only empty construction and exact straight-line private final int/int[] or nominal field
initialization have a managed allocation/payload owner. No general receiver
ABI, default constructor, delegated or callback construction is inferred.

Recheck the actual mutable AST at declaration binding and before lowering.
A remembered admission flag would not protect against later body mutation.
The richer nonlowering class model has its own constructor semantic owner.
"""


from .source_types import ArrayType, ClassType


def native_constructor_plan(program, constructor, *, bind=False):
    """Exact declaration-order i32 payload offsets/reference slots and source-order stores.

    Each blank field is assigned once, from its bound int parameter or
    a fresh int array of the bound parameter length, or an exact nominal parameter.
    Recompute and check the actual source identities before native lowering.
    """
    fields = tuple(field for field in program.fields if "static" not in field.modifiers)
    if not fields:
        return None
    def gap(token):
        token.error("native constructor requires exact private final int/int[] or nominal parameter assignments",
                    code="java.unsupported.constructor-execution")
    nominal = any(isinstance(field.dtype, ClassType) for field in fields)
    if nominal and "final" not in program.modifiers:
        gap(constructor.token)
    # Arrays and nominal values share the same managed reference-slot plane.
    # The exact field ordinal, source assignment and argument binding below
    # still determine each slot independently of the scalar payload.
    if (program.enclosing_name is not None or program.superclass is not None or program.interfaces
            or len(program.constructors) != 1 or constructor.modifiers not in ({"private"}, {"public"})
            or not constructor.parameters or len(constructor.parameters) != len(constructor.parameter_types)
            or len(constructor.parameters) != len(constructor.parameter_final)
            or any(type(value) is not bool for value in constructor.parameter_final)
            or any(dtype != "int" and not (nominal and isinstance(dtype, ClassType)) for dtype in constructor.parameter_types)
            or not nominal and not any(field.dtype == "int" for field in fields)
            or any(field.modifiers != {"private", "final"} or (field.dtype not in ("int", ArrayType("int")) and not isinstance(field.dtype, ClassType))
                   or field.initializer is not None or field.owner != program.name for field in fields)):
        gap(constructor.token)
    by_name = {}
    scalar_offset = reference_index = 0
    for field in fields:
        if field.dtype == "int":
            by_name[field.token.text] = (field, scalar_offset)
            scalar_offset += 4
        else:
            by_name[field.token.text] = (field, reference_index)
            reference_index += 1
    parameters = {parameter.text: (parameter, index) for index, parameter in enumerate(constructor.parameters)}
    if len(by_name) != len(fields) or len(parameters) != len(constructor.parameters):
        gap(constructor.token)
    stores = []
    assigned = set()
    array_phase = False
    statements = constructor.body.children
    for node in statements:
        if len(assigned) == len(fields):
            break
        if (node.value != "=" or node.current_receiver is not None
                or node.token.text not in by_name or len(node.children) != 1
                or node.token.text in assigned):
            gap(node.token)
        field, offset = by_name[node.token.text]
        rhs = node.children[0]
        if field.dtype == "int":
            if node.kind != "field_assign" or array_phase:
                gap(node.token)
            parameter_node = rhs
        elif isinstance(field.dtype, ClassType):
            if node.kind not in {"assign", "field_assign"} or node.kind == "assign" and node.token.text in parameters:
                gap(node.token)
            parameter_node = rhs
            array_phase = True
        else:
            # The original source's unqualified field assignment must not
            # resolve to a formal parameter shadowing that field.
            if (node.kind not in {"assign", "field_assign"}
                    or node.kind == "assign" and node.token.text in parameters
                    or rhs.kind != "array_new" or rhs.value != ArrayType("int")
                    or len(rhs.children) != 1):
                gap(node.token)
            parameter_node = rhs.children[0]
            array_phase = True
        if (parameter_node.kind != "name" or parameter_node.value != parameter_node.token.text
                or parameter_node.value not in parameters or parameter_node.children):
            gap(node.token)
        parameter, index = parameters[parameter_node.value]
        parameter_type = field.dtype if isinstance(field.dtype, ClassType) else "int"
        if constructor.parameter_types[index] != parameter_type:
            gap(node.token)
        if bind:
            node.symbol, parameter_node.symbol, parameter_node.dtype = field, parameter, parameter_type
            rhs.dtype = field.dtype
        elif (node.symbol is not field or parameter_node.symbol is not parameter
                or parameter_node.dtype != parameter_type or rhs.dtype != field.dtype):
            gap(node.token)
        assigned.add(field.token.text)
        stores.append((field, offset, index))
    if len(assigned) != len(fields):
        gap(constructor.token)
    if len(statements) != len(stores):
        if nominal:
            gap(constructor.token)
        native_constructor_table_plan(program, constructor, tuple(stores), bind=bind)
    return tuple(stores)


def native_constructor_table_plan(program, constructor, stores, *, bind=False):
    """Recognize only the exact paired recurrence after the bounded array stores.

    Local and parameter binding identities are checked again on the actual AST.
    For n in [0,65536], the first loop writes only i<n. For n>=2, x starts
    in [0,n), doubling fits signed i32, and the masked branch returns x to
    [0,n). The second loop therefore reads/writes only indices in [0,n).
    n=0 runs neither loop; n=1 writes exp[0]=1 but never enters the log loop.
    The recurrence does not require a valid primitive polynomial or a power
    of two; those are library preconditions, not Java array-safety assumptions.
    """
    statements = constructor.body.children[len(stores):]
    if not statements:
        return None
    def gap():
        constructor.token.error("native constructor requires exact bounded paired int-table loops",
                                code="java.unsupported.constructor-execution")
    arrays = [(field, offset, parameter) for field, offset, parameter in stores
              if field.dtype == ArrayType("int")]
    if len(statements) != 3 or len(arrays) != 2 or arrays[0][2] != arrays[1][2]:
        gap()
    exp, exp_slot, size_index = arrays[0]
    log, log_slot, _ = arrays[1]
    local, first, second = statements
    if (len(first.children) != 4 or len(second.children) != 4
            or len(first.children[3].children) != 3):
        gap()
    init1, init2 = first.children[0], second.children[0]
    conditional = first.children[3].children[2]
    if len(conditional.children) != 3 or len(conditional.children[1].children) != 2:
        gap()
    xor = conditional.children[1].children[0]
    if len(xor.children) != 1:
        gap()
    parameters = {token.text: (token, index) for index, token in enumerate(constructor.parameters)}
    primitive_name = xor.children[0].token.text
    if primitive_name not in parameters:
        gap()
    primitive, primitive_index = parameters[primitive_name]
    if primitive_index == size_index:
        gap()
    size = constructor.parameters[size_index]
    fields = {field.token.text for field in program.fields}
    names = (local.token.text, init1.token.text, init2.token.text)
    if (names[0] == names[1] or names[0] == names[2]
            or any(name in fields or name in parameters for name in names)
            or exp.token.text in parameters or log.token.text in parameters):
        gap()

    # Shape rows encode the exact source grammar, token spelling, typed node
    # and lexical identity; no arbitrary source expression is reinterpreted.
    def row(kind, token, value, dtype=None, symbol=None, children=()):
        return (kind, token, value, dtype, symbol, children)
    def name(token, dtype, symbol):
        return row("name", token.text, token.text, dtype, symbol)
    def integer(value):
        return row("integer", value, value, "int")
    def binary(operator, left, right, dtype="int"):
        return row("binary", operator, operator, dtype, children=(left, right))
    def var(node, value):
        return row("var", node.token.text, "int", "int", node.token, (integer(value),))
    def assign(token, operator, value=()):
        return row("assign", token.text, operator, "int", token, value)
    def access(field, index):
        return row("array_access", "[", None, "int", field, (name(field.token, field.dtype, field), index))
    def block(*body):
        return row("block", "{", None, children=body)
    def element_store(field, index, value):
        return row("array_assign", "=", "=", "int", field, (access(field,index), value))
    size_value = name(size, "int", size)
    x_value = name(local.token, "int", local.token)
    i1 = name(init1.token, "int", init1.token)
    i2 = name(init2.token, "int", init2.token)
    size_minus_one = binary("-", size_value, integer("1"))
    expected = (
        var(local,"1"),
        row("for", "for", None, children=(
            var(init1,"0"), binary("<", i1, size_value, "boolean"),
            assign(init1.token,"++"),
            block(element_store(exp,i1,x_value),
                  assign(local.token,"*=", (integer("2"),)),
                  row("if","if",False,children=(
                      binary(">=",x_value,size_value,"boolean"),
                      block(assign(local.token,"^=", (name(primitive,"int",primitive),)),
                            assign(local.token,"&=", (size_minus_one,))),
                      row("empty","if",None),
                  ))),
        )),
        row("for","for",None,children=(
            var(init2,"0"), binary("<",i2,size_minus_one,"boolean"),
            assign(init2.token,"++"),
            block(element_store(log,access(exp,i2),i2)),
        )),
    )
    def check(node, shape):
        kind, text, value, dtype, symbol, children = shape
        if (node.kind != kind or node.token.text != text or node.value != value
                or node.current_receiver is not None or node.inference_token is not None
                or node.is_final or len(node.children) != len(children)):
            gap()
        if bind:
            node.dtype, node.symbol = dtype, symbol
        elif node.dtype != dtype or node.symbol is not symbol:
            gap()
        for child, child_shape in zip(node.children, children):
            check(child, child_shape)
    for node, shape in zip(statements, expected):
        check(node, shape)
    return exp_slot, log_slot, size_index, primitive_index


def check_constructor_array_arguments(plan, node):
    """Only exact int-literal lengths within the existing native array bound.

    Re-read the original literal and compare its actual typed constant before
    lowering, so a stale numeric proof cannot authorize a changed expression.
    """
    if plan is None:
        return
    from .source_native_arrays import MAX_INITIALIZER_COMPONENTS
    from .source_sema import integer_literal
    for field, _, parameter in plan:
        if field.dtype != ArrayType("int"):
            continue
        argument = node.children[parameter]
        if (argument.kind != "integer" or argument.value != argument.token.text
                or argument.children or argument.dtype != "int"
                or type(argument.constant) is not int):
            argument.token.error("constructor array length requires a bounded nonnegative int literal",
                                 code="java.unsupported.array-storage")
        dtype, value = integer_literal(argument)
        if dtype != "int" or value != argument.constant or not 0 <= value <= MAX_INITIALIZER_COMPONENTS:
            argument.token.error("constructor array length requires a bounded nonnegative int literal",
                                 code="java.unsupported.array-storage")


def check_static_constructor_declarations(program, *, bind=False):
    signatures = set()
    for constructor in program.constructors:
        signature = constructor.parameter_types
        if signature in signatures:
            constructor.token.error("duplicate constructor signature")
        signatures.add(signature)
        if (constructor.modifiers - {"private", "protected", "public"}
                or len(constructor.modifiers & {"private", "protected", "public"}) > 1):
            constructor.token.error("invalid constructor modifier")
    # Validate signatures across the retained declaration set before applying
    # the narrow native capability domain to any one overload.
    for constructor in program.constructors:
        invalid = (constructor.is_constructor is not True or constructor.implicit is not False
                   or constructor.token.text != program.simple_name
                   or constructor.owner != program.name or constructor.result != "void"
                   or constructor.body.kind != "block"
                   or constructor.locals or constructor.constructor_target is not None
                   or constructor.initialization_steps
                   or program.instance_initializers or program.initialization_steps
                   or any("static" not in method.modifiers for method in program.methods))
        if not invalid and any("static" not in field.modifiers for field in program.fields):
            native_constructor_plan(program, constructor, bind=bind)
            continue
        if (invalid or constructor.modifiers != {"private"}
                or constructor.parameters or constructor.parameter_types or constructor.parameter_final
                or constructor.body.children):
            constructor.token.error(
                "native static source admits only private no-argument empty constructor declarations; "
                "constructor execution requires the shared managed runtime",
                code="java.unsupported.constructor-execution")

    if not program.constructors and any("static" not in field.modifiers for field in program.fields):
        program.token.error("native instance fields require an explicit scalar constructor",
                            code="java.unsupported.constructor-execution")
