"""Closure expressions: their unique types, call signatures and captures.

https://doc.rust-lang.org/reference/expressions/closure-expr.html
https://doc.rust-lang.org/reference/types/closure.html

A closure is checked where it is written, once per checked body. A type
parameter's Fn-family bound supplies the parameter types; written types and
the body supply the rest. The body sees the enclosing scopes, and every
enclosing local it names is a capture.

Captures are loans of (or moves out of) the enclosing locals. PCC has no owned
loan rules for them yet, so closures need a matching external rustc check
record: that check proves the capture modes, the Fn/FnMut/FnOnce kind and
every use. PCC still derives the types and the capture modes it lowers.

A closure value is the record of its captures: a pointer to the enclosing
local's storage for a borrowed capture, else the moved or copied value. A
reference the body only reads or writes through is copied into the record: it
may be reassigned, or leave its scope, before the closure is called. The body
is one private function taking a pointer to the record.
"""
from dataclasses import dataclass, field

from pcc.ir.compat import ir

from .types import ClosureType, SharedReference

CLOSURE_GAP = ('closure captures need owned loans of the enclosing locals, which are not implemented; '
               'a matching external rustc check admits closures')


@dataclass(eq=False)
class Closure:
    """One closure expression in one checked body."""
    type: ClosureType
    expression: object
    inputs: tuple
    output: object
    # Locals bound before this serial belong to the enclosing scopes.
    first_serial: int
    # Captured (Binding, SHARED | REBORROW | MUTABLE | MOVE), in order of first use.
    captures: list = field(default_factory=list)
    finished: bool = False
    # Calling it moves a capture out, so it is only FnOnce.
    once: bool = False


# How a closure holds an enclosing local, weakest first: `&x`, `&mut *x`,
# `&mut x`, or x itself.
SHARED, REBORROW, MUTABLE, MOVE = CAPTURES = 'shared', 'reborrow', 'mutable', 'move'


def check_closure(checker, expression, expected=None):
    """Type a closure. `expected` is the CallableFact its use requires."""
    from .patterns import check_pattern
    from .semantics import InferredType, unify
    token = expression.token
    if not checker.externally_checked:
        raise token.error(CLOSURE_GAP)
    signature = expression.value
    if expected is not None and len(expected.inputs) != len(signature.parameters):
        raise token.error(f'closure is expected to take {len(expected.inputs)} arguments, but it takes '
                          f'{len(signature.parameters)} (rustc E0593)')
    generics = checker.generics

    def written(ty, wanted, place):
        actual = (InferredType(token, description='closure ' + place) if ty is None
                  else generics.normalize(ty, token, placeholder_context='local'))
        return actual if wanted is None else unify(actual, wanted, token)

    inputs = tuple(written(annotation, expected.inputs[index] if expected is not None else None, 'parameter')
                   for index, (_, annotation) in enumerate(signature.parameters))
    output = written(signature.result, expected.output if expected is not None else None, 'result')
    first_serial = checker.serial + 1
    outer_result, outer_loops, outer_scopes = checker.result, checker.loops, checker.scopes
    checker.result, checker.loops = output, []
    checker.scopes = [*outer_scopes, {}]
    try:
        for (pattern, _), ty in zip(signature.parameters, inputs):
            check_pattern(checker, pattern, ty)
        body = expression.children[0]
        body_ty = checker.expression(body)
        if checker.coercible(body_ty, output, body.token):
            from .syntax import Expr
            expression.children[0] = checker.implicit_reborrow(body, output) or Expr(
                'reference_coerce', body.token, children=[body], ty=output)
        else:
            output = unify(output, body_ty, body.token)
    finally:
        checker.result, checker.loops, checker.scopes = outer_result, outer_loops, outer_scopes
    function = checker.current_function
    owner = function.declaration_name if function is not None else 'constant'
    ty = ClosureType(owner + '#' + str(len(checker.closures)))
    closure = Closure(ty, expression, inputs, output, first_serial)
    checker.closures[ty.identity] = closure
    expression.binding = closure
    return ty


def finish_closure(checker, closure):
    """Resolve a closure's signature once its enclosing body is inferred."""
    from .patterns import validate_pattern
    from .semantics import resolve
    closure.inputs = tuple(resolve(ty) for ty in closure.inputs)
    closure.output = resolve(closure.output)
    for pattern, _ in closure.expression.value.parameters:
        validate_pattern(checker, pattern)
    find_captures(checker, closure)
    closure.finished = True


def closure_is_copy(checker, ty):
    """Whether every capture is a shared borrow or a copied Copy value."""
    closure = checker.closures[ty.identity]
    return closure.finished and all(mode == SHARED or mode == MOVE and checker.copy_type(binding.ty)
                                    for binding, mode in closure.captures)


def find_captures(checker, closure):
    """Each enclosing local the body names, and how the closure holds it."""
    found = {}

    def note(binding, mode):
        if binding.serial >= closure.first_serial:
            return
        from .types import OWNED_STRING
        if binding.ty == OWNED_STRING:
            raise closure.expression.token.error('owned String captures require closure drop support')
        previous = found.get(binding.serial, (binding, SHARED))[1]
        found[binding.serial] = binding, max(mode, previous, key=CAPTURES.index)

    def through(reference, mode):
        """A place behind `reference`: only the pointer itself is needed."""
        while reference.kind == 'group':
            reference = reference.children[0]
        place = checker.place(reference)
        if (reference.kind != 'name' and place is not None and not checker.through_reference(reference)
                and place[0].serial < closure.first_serial):
            raise reference.token.error('a closure capture behind a reference stored in a local aggregate needs '
                                        'place captures, which are not implemented; bind the reference to a local first')
        visit(reference, REBORROW if mode in (MUTABLE, REBORROW) and reference.ty.mutable else SHARED)

    def visit(expr, mode=MOVE):
        """`mode` is how the parent uses this operand: by value, or in place."""
        from .patterns import pattern_bindings
        kind, children = expr.kind, expr.children
        if kind == 'name' and expr.binding is not None:
            note(expr.binding, SHARED if mode == MOVE and checker.copy_type(expr.ty) else mode)
        elif kind == 'closure':
            for binding, inner in expr.binding.captures:
                note(binding, SHARED if inner == MOVE and checker.copy_type(binding.ty) else inner)
        elif kind == 'group':
            visit(children[0], mode)
        elif kind == 'field':
            # Reading a Copy field leaves the base in place; moving one out
            # needs the base itself.
            mode = SHARED if mode == MOVE and checker.copy_type(expr.ty) else mode
            if isinstance(children[0].ty, SharedReference):
                through(children[0], mode)
            else:
                visit(children[0], mode)
        elif kind == 'index':
            mode = SHARED if mode == MOVE else mode
            if isinstance(children[0].ty, SharedReference):
                through(children[0], mode)
            else:
                visit(children[0], mode)
            visit(children[1])
        elif kind == 'deref':
            through(children[0], mode)
        elif kind == 'borrow':
            visit(children[0], MUTABLE if expr.value else SHARED)
        elif kind == 'assign':
            visit(children[0], MUTABLE)
            visit(children[1])
        elif kind in {'match', 'while_let', 'pattern_let', 'wildcard_let'}:
            patterns = expr.value if kind == 'match' else [expr.value] if kind == 'while_let' else (
                expr.value[:1] if kind == 'pattern_let' else [])
            moved = any(not checker.copy_type(binding.ty) for pattern in patterns
                        for binding in pattern_bindings(pattern))
            visit(children[0], MOVE if moved or checker.place(children[0]) is None else SHARED)
            for child in children[1:]:
                visit(child)
        elif kind == 'call_value':
            callee = children[0].ty
            once = (checker.closures[callee.identity].once if isinstance(callee, ClosureType)
                    else expr.value == 'FnOnce' and not isinstance(callee, SharedReference))
            if isinstance(callee, SharedReference):
                through(children[0], MUTABLE)
            else:
                visit(children[0], MOVE if once else MUTABLE)
            for child in children[1:]:
                visit(child)
        elif kind in {'clone', 'derived_eq', 'array_len', 'str_length', 'str_predicate', 'str_position', 'str_piece',
                      'format_args', 'std_output', 'assert_compare'}:
            for child in children:
                visit(child, SHARED)
        else:
            for child in children[1:] if kind == 'call' else children:
                visit(child)

    visit(closure.expression.children[0])
    closure.once = any(mode == MOVE for _, mode in found.values())
    moves = closure.expression.value.moves
    closure.captures = [(binding, MOVE if moves else mode) for binding, mode in found.values()]


# Lowering.

def storage_type(lowerer, ty):
    closure = lowerer.checker.closures[ty.identity]
    return ir.LiteralStructType([
        lowerer.type(binding.ty) if by_value else lowerer.type(binding.ty).as_pointer()
        for binding, by_value in stored_captures(closure)])


def stored_captures(closure):
    """(Binding, whether its value is stored rather than its address), for
    the captures that occupy storage: a unit local has none."""
    return [(binding, mode in (MOVE, REBORROW) or mode == SHARED and isinstance(binding.ty, SharedReference))
            for binding, mode in closure.captures if binding.ty != '()']


def lower_closure(lowerer, expr):
    """The closure value: its captures, taken now."""
    closure, builder = expr.binding, lowerer.builder
    captures = stored_captures(closure)
    if not captures:
        return ir.Constant(lowerer.type(closure.type), None)
    storage = lowerer.temps[id(expr)]
    for index, (binding, by_value) in enumerate(captures):
        slot = lowerer.slots[binding.serial]
        builder.store(builder.load(slot) if by_value else slot, member(builder, storage, index))
    return builder.load(storage)


def member(builder, storage, index):
    return builder.gep(storage, [ir.Constant(ir.IntType(32), 0), ir.Constant(ir.IntType(32), index)])


def closure_function(lowerer, ty):
    """The private function of a closure type; its body is lowered once."""
    if ty.identity not in lowerer.closure_functions:
        closure = lowerer.checker.closures[ty.identity]
        parameters = [lowerer.type(ty).as_pointer()] + [
            lowerer.type(item) for item in closure.inputs if item != '()']
        lowerer.closure_functions[ty.identity] = ir.Function(
            lowerer.module, ir.FunctionType(lowerer.type(closure.output), parameters),
            name='__pcc_rust_closure_' + ty.identity.encode('utf-8').hex())
        lowerer.pending_closures.append(closure)
    return lowerer.closure_functions[ty.identity]


def lower_body(lowerer, closure):
    """Lower one closure's function body into a fresh function state."""
    from .patterns import pattern_bindings
    function = lowerer.closure_functions[closure.type.identity]
    lowerer.enter(function)
    environment, *arguments = function.args
    for index, (binding, by_value) in enumerate(stored_captures(closure)):
        slot = member(lowerer.builder, environment, index)
        lowerer.slots[binding.serial] = slot if by_value else lowerer.builder.load(slot)
    patterns = [pattern for pattern, _ in closure.expression.value.parameters]
    for pattern in patterns:
        for binding in pattern_bindings(pattern):
            lowerer.allocate(binding)
    arguments = iter(arguments)
    values = [next(arguments) if ty != '()' else None for ty in closure.inputs]
    for pattern, value in zip(patterns, values):
        lowerer.bind_pattern(pattern, value)
    lowerer.finish_body(closure.expression.children[0], closure.output)


def lower_call(lowerer, expr):
    """`f(x)`: f's captures by address, then the arguments in source order."""
    callee, *arguments = expr.children
    ty = callee.ty
    if isinstance(ty, SharedReference):
        environment, ty = lowerer.expression(callee), ty.referent
        while isinstance(ty, SharedReference) and not lowerer.builder.block.is_terminated:
            environment, ty = lowerer.builder.load(environment), ty.referent
    elif lowerer.checker.place(callee) is not None:
        environment = lowerer.place_pointer(callee)
    else:
        value = lowerer.expression(callee)
        if lowerer.builder.block.is_terminated:
            return None
        environment = lowerer.temps[id(expr)]
        lowerer.builder.store(value, environment)
    values = [lowerer.expression(argument) for argument in arguments]
    if lowerer.builder.block.is_terminated:
        return None
    if not isinstance(ty, ClosureType):
        raise callee.token.error(f'calls through a value of type {ty} are not implemented')
    operands = [value for value, argument in zip(values, arguments) if argument.ty != '()']
    return lowerer.builder.call(closure_function(lowerer, ty), [environment, *operands])
