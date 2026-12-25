"""Class patterns over ast nodes: __match_args__ of the node classes."""
import ast


def shape(node):
    match node:
        case ast.Expression(body):
            return "expression", shape(body)
        case ast.BinOp(left, ast.Add(), right):
            return shape(left), "+", shape(right)
        case ast.Constant(value):
            return value
        case ast.Name(id, ast.Load()):
            return id
        case ast.Call(function, arguments, []):
            return shape(function), [shape(argument) for argument in arguments]
    return type(node).__name__


print(shape(ast.parse("a + f(1, 'b') + c[0]", mode="eval")))
print(ast.AST.__match_args__, ast.Expr.__match_args__, ast.Load.__match_args__, ast.If.__match_args__)


class Marked(ast.Constant):
    pass


print(shape(Marked(5)), Marked.__match_args__)
