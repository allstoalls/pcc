"""The end of a function whose result is an object in the caller's storage.

Each `return` has to construct that object. N4659 [stmt.return]/2: flowing off
the end is undefined behaviour, and the program is valid. The body then traps,
so the caller never sees an object that nothing constructed.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.noreturn import trap


def record_constructed_return(parser, final_return):
    """Call only AFTER finish_return has successfully constructed the destination.

    Pass the exact ABI Return node contained in its completed output tree, not
    the whole cleanup Compound. Works uniformly for direct/copy/forward owners.
    """
    proof = getattr(parser, 'class_result_constructed_returns', None)
    if proof is None or getattr(parser, 'class_result_projection', None) is None:
        raise CppDiagnostic('cpp.unsupported.class-result-construction',
                            'constructed return has no active result body', final_return.coord)
    if not isinstance(final_return, c_ast.Return):
        raise TypeError('constructed return proof requires the exact ABI Return node')
    proof.append(final_return)


def finish_body(body, constructed_returns, coord):
    """Require that every return constructs the result, and trap at an end that control may reach.

    The returns come only from the successful result-construction owner. Loops,
    switches, exceptions and calls that do not return have no proof here that
    the end is unreachable. They get a trap that nothing executes.
    """
    allowed = {id(node) for node in constructed_returns}
    def check(node, in_statement_expression=False):
        in_statement_expression = in_statement_expression or isinstance(node, c_ast.StmtExpr)
        if in_statement_expression and isinstance(node, c_ast.Return):
            raise CppDiagnostic('cpp.unsupported.class-result-control-flow',
                                'return from a statement expression has no completion proof', node.coord)
        if isinstance(node, c_ast.Return) and id(node) not in allowed:
            raise CppDiagnostic('cpp.unsupported.class-result-construction',
                                'a class result return lacks successful destination construction', node.coord)
        for _, child in node.children():
            check(child, in_statement_expression)
    def labeled(node):
        return isinstance(node, c_ast.Label) or any(labeled(child) for _, child in node.children())
    def terminates(node):
        if isinstance(node, c_ast.Return):
            return id(node) in allowed
        if isinstance(node, c_ast.Compound):
            items = list(node.block_items or ())
            # A jump can reach what follows a label, whatever is before it.
            start = max((index for index, item in enumerate(items) if labeled(item)), default=0)
            return any(terminates(item) for item in items[start:])
        if isinstance(node, c_ast.If):
            return node.iffalse is not None and terminates(node.iftrue) and terminates(node.iffalse)
        return False
    check(body)
    if not terminates(body):
        body.block_items = [*(body.block_items or ()), trap(coord)]
