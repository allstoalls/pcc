"""Admission of a deliberately small by-value C double-complex ABI subset.

The physical pair uses the target aggregate ABI; the C source types remain
unchanged. This checker runs before any AST transformations and establishes
a typed, direct-call-only value grammar. No generic struct masquerade, scalar
conversion, address escape, array/record member, variadic or arithmetic
semantics are implied.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.codegen.c_declaration_state import CodegenError

GAP = "C complex types are not implemented"
TARGETS = frozenset(("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"))


def _nodes(root):
    pending = [root]
    while pending:
        node = pending.pop()
        if node is None:
            continue
        yield node
        pending.extend(child for _, child in node.children())


def _reject(node):
    location = f"{node.coord}: " if node.coord else ""
    raise CodegenError(location + GAP + " outside the direct double-complex ABI subset")


def _type(node, admitted):
    if not isinstance(node, c_ast.TypeDecl) or not isinstance(node.type, c_ast.IdentifierType):
        return None
    names = node.type.names
    if "_Complex" in names:
        if sorted(names) != ["_Complex", "double"] or bool(node.quals):
            _reject(node)
        admitted.add(id(node.type))
        return "complex"
    if names == ["double"] and not node.quals:
        return "double"
    if names == ["void"]:
        return "void"
    return None


def _signature(decl, admitted):
    if not isinstance(decl.type, c_ast.FuncDecl) or decl.type.args is None:
        _reject(decl)
    result = _type(decl.type.type, admitted)
    params = []
    for param in decl.type.args.params:
        if not isinstance(param, (c_ast.Decl, c_ast.Typename)):
            _reject(param)
        kind = _type(param.type, admitted)
        if kind is None:
            _reject(param)
        params.append(kind)
    if params == ["void"]:
        params = []
    if result is None or "void" in params:
        _reject(decl)
    return result, tuple(params)


def _has_raw_complex(root):
    # Direct unevaluated builtin queries remain their prior independent
    # layout-only route, even when this TU includes the component prototypes.
    from pcc.frontends.c.codegen.c_types import direct_complex_query_names
    pending = [root]
    while pending:
        node = pending.pop()
        if (isinstance(node, c_ast.UnaryOp)
                and node.op in ("sizeof", "_Alignof", "__alignof", "__alignof__")
                and direct_complex_query_names(node.expr) is not None):
            continue
        if isinstance(node, c_ast.IdentifierType) and "_Complex" in node.names:
            return True
        pending.extend(child for _, child in node.children())
    return False


def _approved_address(node, functions):
    # Stock Meson has_function uses exactly the ordinary target function
    # address conversion to void*. It is not a call or a stored complex value.
    return (isinstance(node, c_ast.Cast)
            and isinstance(node.to_type.type, c_ast.PtrDecl)
            and isinstance(node.to_type.type.type, c_ast.TypeDecl)
            and isinstance(node.to_type.type.type.type, c_ast.IdentifierType)
            and node.to_type.type.type.type.names == ["void"]
            and isinstance(node.expr, c_ast.UnaryOp) and node.expr.op == "&"
            and isinstance(node.expr.expr, c_ast.ID) and node.expr.expr.name in functions)


def _references(root, functions):
    pending = [root]
    while pending:
        node = pending.pop()
        if _approved_address(node, functions):
            continue
        if isinstance(node, c_ast.ID) and node.name in functions:
            return True
        pending.extend(child for _, child in node.children())
    return False


def _expr(node, values, functions):
    if isinstance(node, c_ast.ID):
        kind = values.get(node.name)
        if kind is None:
            _reject(node)
        return kind
    if isinstance(node, c_ast.Constant) and node.type in ("double", "float", "int"):
        return "double"
    if isinstance(node, c_ast.FuncCall) and isinstance(node.name, c_ast.ID):
        signature = functions.get(node.name.name)
        if signature is None or node.name.name in values:
            _reject(node)
        args = () if node.args is None else tuple(node.args.exprs)
        expected = signature[1]
        if len(args) != len(expected):
            _reject(node)
        for arg, kind in zip(args, expected):
            if _expr(arg, values, functions) != kind:
                _reject(arg)
        return signature[0]
    _reject(node)


def _check_body(definition, signature, functions, admitted):
    # Only a straight-line, direct by-value function admits complex values.
    # All results are initialized before use and have their original C type.
    values = {}
    for param, kind in zip(definition.decl.type.args.params, signature[1]):
        if not isinstance(param, c_ast.Decl) or not param.name or param.name in values:
            _reject(param)
        values[param.name] = kind
    items = definition.body.block_items or []
    returned = False
    for item in items:
        if returned:
            _reject(item)
        if isinstance(item, c_ast.Decl):
            kind = _type(item.type, admitted)
            if (kind not in ("double", "complex") or item.storage
                    or not item.name or item.name in values or item.init is None
                    or _expr(item.init, values, functions) != kind):
                _reject(item)
            values[item.name] = kind
        elif isinstance(item, c_ast.Assignment):
            if (item.op != "=" or not isinstance(item.lvalue, c_ast.ID)
                    or item.lvalue.name not in values
                    or _expr(item.rvalue, values, functions) != values[item.lvalue.name]):
                _reject(item)
        elif isinstance(item, c_ast.Return):
            if signature[0] == "void":
                if item.expr is not None:
                    _reject(item)
            elif item.expr is None or _expr(item.expr, values, functions) != signature[0]:
                _reject(item)
            returned = True
        else:
            _reject(item)
    if signature[0] != "void" and not returned:
        _reject(definition)



def _admit_unused_file_scope_typedefs(ast, admitted):
    """Keep genuine complex typedef spellings without admitting value uses.

    CCodegen.codegen_Typedef records a TypeDecl/IdentifierType alias as its
    original AST and spelling; it does not project this declaration to an
    IR value. Thus a file-scope unused alias chain is a type declaration,
    not a claim about unsupported float/long-double complex value ABI.
    Reject every use outside this exact chain before AST passes can erase it.
    """
    from pcc.frontends.c.c_abi_layout import complex_real_type_names
    aliases = set()
    alias_nodes = set()
    definitions = set()
    for ext in ast.ext:
        if not isinstance(ext, c_ast.Typedef):
            continue
        decl = ext.type
        if (not isinstance(decl, c_ast.TypeDecl)
                or not isinstance(decl.type, c_ast.IdentifierType)):
            continue
        names = decl.type.names
        raw = "_Complex" in names
        chained = len(names) == 1 and names[0] in aliases
        if not raw and not chained:
            continue
        if (not ext.name or ext.name in aliases or ext.quals or decl.quals
                or ext.attributes or tuple(ext.storage) != ("typedef",)):
            _reject(ext)
        if raw:
            try:
                complex_real_type_names(names)
            except ValueError:
                _reject(ext)
            admitted.add(id(decl.type))
        aliases.add(ext.name)
        alias_nodes.add(id(decl.type))
        definitions.add(id(ext))
    if not aliases:
        return
    for node in _nodes(ast):
        # Ordinary variable shadowing is not needed for this deliberately
        # bounded declaration-only route; fail closed rather than mistaking
        # such an identifier for a proved unused type.
        if (isinstance(node, (c_ast.Typedef, c_ast.Decl))
                and node.name in aliases and id(node) not in definitions):
            _reject(node)
        if (isinstance(node, c_ast.IdentifierType) and any(name in aliases for name in node.names)
                and id(node) not in alias_nodes):
            _reject(node)


def admit_direct_complex_unit(ast, complex_types, target):
    if target not in TARGETS:
        _reject(complex_types[0])
    admitted = set()
    _admit_unused_file_scope_typedefs(ast, admitted)
    functions = {}
    for ext in ast.ext:
        decl = ext.decl if isinstance(ext, c_ast.FuncDef) else ext
        if not isinstance(decl, c_ast.Decl) or not isinstance(decl.type, c_ast.FuncDecl):
            continue
        if not _has_raw_complex(decl.type):
            continue
        sig = _signature(decl, admitted)
        if decl.name in functions and functions[decl.name] != sig:
            _reject(decl)
        functions[decl.name] = sig
    for ext in ast.ext:
        decl = ext.decl if isinstance(ext, c_ast.FuncDef) else ext
        if isinstance(decl, c_ast.Decl) and decl.name in functions:
            if not isinstance(decl.type, c_ast.FuncDecl) or _signature(decl, admitted) != functions[decl.name]:
                _reject(decl)
        if isinstance(ext, c_ast.FuncDef):
            body = ext.body
            if (decl.name in functions or _has_raw_complex(body)
                    or _references(body, functions)):
                signature = _signature(decl, admitted)
                _check_body(ext, signature, functions, admitted)
        elif _references(ext, functions):
            _reject(ext)
    for node in complex_types:
        if id(node) not in admitted:
            _reject(node)
    return functions
