"""GNU asm operand semantics and supported instruction templates.

An empty template executes no instruction; only its operands matter (GCC
manual, "Extended Asm"). An "=" output tied to an input (a digit or
"[name]" constraint) receives that input; a "+" or untied "=" output keeps
its value (an untied output is unspecified, so its old value is a valid
result); every operand expression is evaluated once. Rewriting before the
high-tier passes lets each pass see the assignment. Nonempty templates are
checked at code generation, where the target and operand types are known.
"""
from pcc.frontends.c.ast import c_ast


def _text(literal):
    value = literal.value
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        value = value[1:-1]
    return value.replace("\\n", "\n").replace("\\t", "\t")


def is_empty_template(node):
    return (isinstance(node, c_ast.AsmStatement) and not node.file_scope and not node.labels
            and "goto" not in node.qualifiers and not _text(node.template).strip())


def aarch64_prefetch(node, target):
    """Recognize an A64 data prefetch with one GNU Q (base-only) operand."""
    if (not target.startswith(("aarch64-", "arm64-")) or node.outputs
            or node.clobbers or len(node.inputs) != 1
            or any(q not in ("volatile", "__volatile", "__volatile__") for q in node.qualifiers)):
        return None
    constraint, expression, name = node.inputs[0]
    fields = _text(node.template).split(None, 1)
    if _text(constraint) != "Q" or len(fields) != 2 or fields[0].lower() != "prfm":
        return None
    operands = [part.strip() for part in fields[1].split(",")]
    if len(operands) != 2 or not (operands[1] == "%0" or name and operands[1] == "%[" + name + "]"):
        return None
    hint = operands[0].lower()
    if hint[:3] not in ("pld", "pst"):
        return None
    locality = {"l1keep": 3, "l2keep": 2, "l3keep": 1, "l1strm": 0}.get(hint[3:])
    if locality is None:
        return None
    return expression, int(hint.startswith("pst")), locality


def aarch64_scalar_minmax(node, target):
    """Decode one A64 FMIN or FMAX with GNU named or numbered FP registers.

    A write-only destination and two distinct input bindings let us evaluate
    the expressions once in declaration order, then select instruction order.
    Do not turn a volatile asm or one with clobbers into a pure operation.
    """
    if (not target.startswith(("aarch64-", "arm64-")) or node.qualifiers or node.clobbers
            or len(node.outputs) != 1 or len(node.inputs) != 2):
        return None
    fields = _text(node.template).split(None, 1)
    if len(fields) != 2 or fields[0] not in ("fmin", "fmax"):
        return None
    operands = node.outputs + node.inputs
    if [_text(constraint) for constraint, _, _ in operands] != ["=w", "w", "w"]:
        return None
    references = {"0": 0, "1": 1, "2": 2}
    for index, (_, _, name) in enumerate(operands):
        if name:
            key = "[" + name + "]"
            if key in references:
                return None
            references[key] = index
    registers = [token.strip() for token in fields[1].split(",")]
    if len(registers) != 3:
        return None
    prefix = registers[0][:2]
    if prefix not in ("%s", "%d") or any(reg[:2] != prefix for reg in registers):
        return None
    order = [references.get(reg[2:]) for reg in registers]
    if order not in ([0, 1, 2], [0, 2, 1]):
        return None
    operation = "minimum" if fields[0] == "fmin" else "maximum"
    return operation, prefix == "%s", order[1] == 2


def aarch64_counter_read(node, target):
    """The output expression of `mrs %0, cntvct_el0`, the virtual counter, or None."""
    if (not target.startswith(("aarch64-", "arm64-")) or len(node.outputs) != 1 or node.inputs
            or any(_text(clobber) not in ("cc", "memory") for clobber in node.clobbers)
            or any(q not in ("volatile", "__volatile", "__volatile__") for q in node.qualifiers)):
        return None
    constraint, expression, name = node.outputs[0]
    if _text(constraint) not in ("=r", "=&r"):
        return None
    fields = _text(node.template).strip().rstrip(";").split(None, 1)
    if len(fields) != 2 or fields[0].lower() != "mrs":
        return None
    operands = [part.strip() for part in fields[1].split(",")]
    register = operands[0].replace("%x", "%", 1)
    if (len(operands) != 2 or operands[1].lower() != "cntvct_el0"
            or not (register == "%0" or name and register == "%[" + name + "]")):
        return None
    return expression


_CPUID_REGISTERS = {
    "a": 0, "b": 1, "c": 2, "d": 3,
    "eax": 0, "ebx": 1, "ecx": 2, "edx": 3, "rax": 0, "rbx": 1, "rcx": 2, "rdx": 3,
}


def x86_64_cpuid(node, target):
    """Decode the x86-64 CPUID instruction with register operands.

    Return the leaf and subleaf expressions (the subleaf may be None) and the
    result register index of every output, or None for any other statement.
    CPUID reads EAX and ECX and writes EAX, EBX, ECX and EDX, so each of those
    must be an output or a clobber, as GCC requires.
    """
    if (not target.startswith("x86_64-") or _text(node.template).strip().rstrip(";") != "cpuid"
            or any(q not in ("volatile", "__volatile", "__volatile__") for q in node.qualifiers)):
        return None
    results = []
    for constraint, _expression, _name in node.outputs:
        body = _text(constraint)
        if body[:1] != "=" or body[1:].lstrip("&") not in ("a", "b", "c", "d"):
            return None
        results.append(_CPUID_REGISTERS[body[-1]])
    if len(set(results)) != len(results):
        return None
    inputs = {}
    for constraint, expression, _name in node.inputs:
        body = _text(constraint)
        if body.isdigit() and int(body) < len(results):
            register = results[int(body)]
        elif body in ("a", "c"):
            register = _CPUID_REGISTERS[body]
        else:
            return None
        if register in inputs or register not in (0, 2):
            return None
        inputs[register] = expression
    written = set(results)
    for clobber in node.clobbers:
        name = _text(clobber).lstrip("%")
        if name in ("cc", "memory"):
            continue
        if name not in _CPUID_REGISTERS:
            return None
        written.add(_CPUID_REGISTERS[name])
    if 0 not in inputs or written | set(inputs) != {0, 1, 2, 3}:
        return None
    return inputs[0], inputs.get(2), results


def _void(expression, coord):
    void = c_ast.TypeDecl(None, [], c_ast.IdentifierType(["void"], coord), coord)
    return c_ast.Cast(c_ast.Typename(None, [], void, coord), expression, coord)


def _evaluated_once(expression, coord):
    """A statement evaluating an lvalue operand's side effects without reading it."""
    if isinstance(expression, c_ast.ID):
        return None
    return _void(c_ast.UnaryOp("&", expression, coord), coord)


def rewrite(node):
    coord = node.coord
    names = {name: index for index, (_c, _e, name) in enumerate(node.outputs) if name}
    tied, statements = {}, []
    for constraint, expression, _name in node.inputs:
        body = _text(constraint).lstrip("=+&%")
        target = int(body) if body.isdigit() else names.get(body[1:-1]) if body.startswith("[") else None
        if target is not None and target < len(node.outputs):
            tied[target] = expression
        else:
            statements.append(_void(expression, coord))
    for index, (_constraint, expression, _name) in enumerate(node.outputs):
        if index in tied:
            statements.append(c_ast.Assignment("=", expression, tied[index], coord))
        else:
            evaluated = _evaluated_once(expression, coord)
            if evaluated is not None:
                statements.append(evaluated)
    return c_ast.Compound(statements, coord)


def rewrite_empty_templates(ast):
    """Replace every empty-template asm statement in place; return the AST."""
    pending = [ast]
    while pending:
        node = pending.pop()
        for slot in getattr(type(node), "__slots__", ()):
            if slot in ("coord", "__weakref__"):
                continue
            value = getattr(node, slot, None)
            if isinstance(value, list):
                for index, item in enumerate(value):
                    if is_empty_template(item):
                        value[index] = rewrite(item)
                    elif isinstance(item, c_ast.Node):
                        pending.append(item)
            elif is_empty_template(value):
                setattr(node, slot, rewrite(value))
            elif isinstance(value, c_ast.Node):
                pending.append(value)
    return ast
