"""Finite shared dyn Trait objects with real private vtables.

No owning pointer, Drop, mutable trait object, trait upcast, foreign ABI,
associated/super/auto trait combination or generic object-method contract.
The representation is (data pointer, readonly vtable pointer) in the owned
Rust ABI; it is deliberately not a promise about rustc's vtable layout.
"""
from dataclasses import replace

from pcc.ir.compat import ir

from .call_inference import partial
from .generics import children
from .reference_admission import has_regions
from .regions import slot_count
from .types import DynTrait, SharedReference, TypeParameter


def object_methods(checker, target, token):
    traits = checker.traits
    methods = traits.traits.get(target.trait)
    declaration = next((item for item in traits.declarations if item.token.text == target.trait), None)
    if (methods is None or declaration is None or declaration.type_parameters
            or declaration.supertraits or declaration.associated_types
            or declaration.associated_consts or not methods):
        raise token.error("unsupported trait object: shared trait objects require a local nongeneric trait with methods and no associated items or supertraits")
    result = []
    for name in methods:
        entry = traits.signatures.get((target.trait, name))
        if entry is None:
            raise token.error("trait objects in trait declarations are not implemented")
        self_parameter, signature = entry
        receiver = signature.params[0][1] if signature.params else None
        if (not signature.receiver or signature.type_parameters or signature.self_bounds
                or signature.unsafe or not isinstance(receiver, SharedReference)
                or receiver.mutable or receiver.referent != self_parameter):
            raise token.error("trait object methods require a nongeneric shared self receiver without Self: Sized")
        for ty in [signature.result] + [ty for _, ty, _ in signature.params[1:]]:
            if has_regions(ty, checker):
                raise token.error("trait object method arguments and results must be region-free")
            pending = [ty]
            while pending:
                item = pending.pop()
                if isinstance(item, (TypeParameter, DynTrait)):
                    raise token.error("trait object method arguments and results cannot contain Self or unsized types")
                pending.extend(children(item))
        result.append((name, signature))
    return tuple(result)


def coerce_object(checker, expression, target):
    """One genuine unsizing coercion, preserving the original shared loan.

    The reference's original owner must not contain another region slot:
    discarding that region under an erased pointee would extend its lifetime.
    """
    if not isinstance(target, SharedReference) or not isinstance(target.referent, DynTrait):
        return None
    actual = partial(expression.ty)
    if actual == target:
        return None
    if (not isinstance(actual, SharedReference) or actual.mutable or target.mutable
            or isinstance(actual.referent, (TypeParameter, DynTrait))
            or slot_count(actual.referent, checker) != 0):
        raise expression.token.error("shared trait-object coercion requires a concrete region-free borrowed owner")
    object_methods(checker, target.referent, expression.token)
    checker.traits.require(actual.referent, target.referent.trait, expression.token)
    from .syntax import Expr
    return Expr("reference_coerce", expression.token, children=[expression], ty=target)


def check_dynamic_call(checker, expr, receiver, receiver_type, callee, arguments, explicit_arguments):
    from .semantics import unify

    if explicit_arguments is not None:
        raise callee.token.error("generic trait object method calls are not implemented")
    target = receiver_type.referent
    methods = dict(object_methods(checker, target, callee.token))
    signature = methods.get(callee.value)
    if signature is None:
        raise callee.token.error("unknown trait object method")
    if len(arguments) + 1 != len(signature.params):
        raise callee.token.error("trait object method argument count mismatch")
    checker.source_type_access(signature.result, callee.token)
    for argument, (_, parameter, _) in zip(arguments, signature.params[1:]):
        checker.source_type_access(parameter, callee.token)
        unify(parameter, checker.expression(argument), argument.token)
    token, _, mutable = signature.params[0]
    # Keep the ordinary call node/loan consumer: it evaluates the receiver
    # exactly once, before arguments, and carries the actual dyn reference.
    signature = replace(signature, params=[(token, receiver_type, mutable), *signature.params[1:]], body=None)
    expr.children = [callee, receiver, *arguments]
    expr.value = ("dyn_method", target.trait, callee.value)
    expr.binding, expr.ty = signature, signature.result
    return expr.ty


def raw_pointer():
    return ir.IntType(8).as_pointer()


def fat_type(lowerer, target):
    return ir.LiteralStructType([raw_pointer(), raw_pointer()])


def table_type(lowerer, target, token):
    methods = object_methods(lowerer.checker, target, token)
    signatures = tuple(ir.FunctionType(lowerer.type(signature.result),
        [raw_pointer()] + [lowerer.type(ty) for _, ty, _ in signature.params[1:] if ty != "()"])
        for _, signature in methods)
    return ir.LiteralStructType([signature.as_pointer() for signature in signatures]), methods, signatures


def vtable(lowerer, owner, target, token):
    cache = lowerer.__dict__.setdefault("rust_dyn_vtables", {})
    key = target.trait, owner
    if key in cache:
        return cache[key]
    table, methods, signatures = table_type(lowerer, target, token)
    serial = len(cache)
    implementations = lowerer.checker.traits.impls[key]
    thunks = []
    for index, ((name, _), signature) in enumerate(zip(methods, signatures)):
        method = implementations[name]
        concrete = lowerer.declarations[method.identity]
        thunk = ir.Function(lowerer.module, signature, name=f"__pcc_rust_dyn_thunk_{serial}_{index}")
        thunk.linkage = "internal"
        builder = ir.IRBuilder(thunk.append_basic_block("entry"))
        data = builder.bitcast(thunk.args[0], lowerer.type(method.params[0][1]))
        value = builder.call(concrete, [data, *thunk.args[1:]])
        if method.result == "()":
            builder.ret_void()
        else:
            builder.ret(value)
        thunks.append(thunk)
    global_table = ir.GlobalVariable(lowerer.module, table, name=f"__pcc_rust_dyn_table_{serial}")
    global_table.linkage = "private"
    global_table.global_constant = True
    global_table.initializer = ir.Constant(table, thunks)
    cache[key] = global_table
    return global_table


def lower_coercion(lowerer, expression, value):
    owner = expression.children[0].ty.referent
    target = expression.ty.referent
    table = vtable(lowerer, owner, target, expression.token)
    builder = lowerer.builder
    storage = lowerer.temps[id(expression)]
    for index, pointer in enumerate((value, table)):
        field = builder.gep(storage, [ir.Constant(ir.IntType(32), 0), ir.Constant(ir.IntType(32), index)])
        builder.store(builder.bitcast(pointer, raw_pointer()), field)
    return builder.load(storage)


def lower_dynamic_call(lowerer, expression, arguments):
    _, trait, name = expression.value
    target = DynTrait(trait, True)
    table_type_, methods, _ = table_type(lowerer, target, expression.token)
    index = tuple(member for member, _ in methods).index(name)
    builder = lowerer.builder
    data = builder.extract_value(arguments[0], 0)
    table = builder.bitcast(builder.extract_value(arguments[0], 1), table_type_.as_pointer())
    slot = builder.gep(table, [ir.Constant(ir.IntType(32), 0), ir.Constant(ir.IntType(32), index)])
    method = builder.load(slot)
    return builder.call(method, [data, *arguments[1:]])
