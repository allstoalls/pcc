"""The text that ``from __future__ import annotations`` stores for an annotation.

CPython's compiler writes it from the tree with rules of its own, which are
simpler than those of the ast module.
"""

import _ast as ast

# The functions that count toward the recursion limit: one in every cycle of calls.
__pcc_recursion_counts__ = ("_text", "_constant",)

# How tightly the text around an expression binds.
_TUPLE = 0
_TEST = 1
_OR = 2
_AND = 3
_NOT = 4
_COMPARE = 5
_EXPRESSION = 6
_FACTOR = 12
_POWER = 13
_AWAIT = 14
_ATOM = 15

_BINARY = {
    ast.BitOr: ("|", 6), ast.BitXor: ("^", 7), ast.BitAnd: ("&", 8), ast.LShift: ("<<", 9), ast.RShift: (">>", 9),
    ast.Add: ("+", 10), ast.Sub: ("-", 10), ast.Mult: ("*", 11), ast.MatMult: ("@", 11), ast.Div: ("/", 11),
    ast.Mod: ("%", 11), ast.FloorDiv: ("//", 11), ast.Pow: ("**", _POWER),
}
_UNARY = {ast.Invert: ("~", _FACTOR), ast.Not: ("not ", _NOT), ast.UAdd: ("+", _FACTOR), ast.USub: ("-", _FACTOR)}
_COMPARISONS = {
    ast.Eq: " == ", ast.NotEq: " != ", ast.Lt: " < ", ast.LtE: " <= ", ast.Gt: " > ", ast.GtE: " >= ",
    ast.Is: " is ", ast.IsNot: " is not ", ast.In: " in ", ast.NotIn: " not in ",
}


def annotation_text(node):
    return _text(node, _TEST)


def _wrapped(text, level, own):
    return "(" + text + ")" if level > own else text


def _listed(nodes, level=_TEST):
    return ", ".join([_text(node, level) for node in nodes])


def _text(node, level):
    """The text of ``node`` where only what binds at least like ``level`` may
    stand without parentheses."""
    kind = type(node)
    if kind is ast.Name:
        return node.id
    if kind is ast.Constant:
        return "..." if node.value is ... else (node.kind or "") + _constant(node.value)
    if kind is ast.Attribute:
        dot = " ." if type(node.value) is ast.Constant and type(node.value.value) is int else "."
        return _text(node.value, _ATOM) + dot + node.attr
    if kind is ast.Subscript:
        return _text(node.value, _ATOM) + "[" + _text(node.slice, _TUPLE) + "]"
    if kind is ast.Call:
        return _call(node)
    if kind is ast.BinOp:
        sign, own = _BINARY[type(node.op)]
        first = own + 1 if own == _POWER else own
        second = own if own == _POWER else own + 1
        return _wrapped(_text(node.left, first) + " " + sign + " " + _text(node.right, second), level, own)
    if kind is ast.UnaryOp:
        sign, own = _UNARY[type(node.op)]
        return _wrapped(sign + _text(node.operand, own), level, own)
    if kind is ast.BoolOp:
        own = _AND if type(node.op) is ast.And else _OR
        parts = [_text(value, own + 1) for value in node.values]
        return _wrapped((" and " if own == _AND else " or ").join(parts), level, own)
    if kind is ast.Compare:
        text = _text(node.left, _EXPRESSION)
        for index in range(len(node.ops)):
            text += _COMPARISONS[type(node.ops[index])] + _text(node.comparators[index], _EXPRESSION)
        return _wrapped(text, level, _COMPARE)
    if kind is ast.IfExp:
        return _wrapped(_text(node.body, _OR) + " if " + _text(node.test, _OR) + " else "
                        + _text(node.orelse, _TEST), level, _TEST)
    if kind is ast.Tuple:
        if not node.elts:
            return "()"
        return _wrapped(_listed(node.elts) + ("," if len(node.elts) == 1 else ""), level, _TUPLE)
    if kind is ast.List:
        return "[" + _listed(node.elts) + "]"
    if kind is ast.Set:
        return "{" + _listed(node.elts) + "}"
    if kind is ast.Dict:
        items = []
        for index in range(len(node.values)):
            key = node.keys[index]
            items.append("**" + _text(node.values[index], _EXPRESSION) if key is None
                         else _text(key, _TEST) + ": " + _text(node.values[index], _TEST))
        return "{" + ", ".join(items) + "}"
    if kind is ast.Slice:
        text = ("" if node.lower is None else _text(node.lower, _TEST)) + ":"
        if node.upper is not None:
            text += _text(node.upper, _TEST)
        return text if node.step is None else text + ":" + _text(node.step, _TEST)
    if kind is ast.Starred:
        return "*" + _text(node.value, _EXPRESSION)
    if kind is ast.JoinedStr or kind is ast.TemplateStr:
        return ("f" if kind is ast.JoinedStr else "t") + repr(_parts(node.values))
    if kind is ast.FormattedValue or kind is ast.Interpolation:
        return _field(node)
    if kind is ast.Lambda:
        arguments = node.args
        text = "lambda " if arguments.args or arguments.posonlyargs else "lambda"
        return _wrapped(text + _parameters(arguments) + ": " + _text(node.body, _TEST), level, _TEST)
    if kind is ast.NamedExpr:
        return _wrapped(_text(node.target, _ATOM) + " := " + _text(node.value, _ATOM), level, _TUPLE)
    if kind is ast.Await:
        return _wrapped("await " + _text(node.value, _ATOM), level, _AWAIT)
    if kind is ast.Yield:
        return "(yield)" if node.value is None else "(yield " + _text(node.value, _TEST) + ")"
    if kind is ast.YieldFrom:
        return "(yield from " + _text(node.value, _TEST) + ")"
    if kind is ast.DictComp:
        text = ("**" + _text(node.key, _TEST) if node.value is None
                else _text(node.key, _TEST) + ": " + _text(node.value, _TEST))
        return "{" + text + _clauses(node.generators) + "}"
    text = _text(node.elt, _TEST) + _clauses(node.generators)
    if kind is ast.GeneratorExp:
        return "(" + text + ")"
    return "[" + text + "]" if kind is ast.ListComp else "{" + text + "}"


def _constant(value):
    if type(value) is tuple:
        items = [_constant(item) for item in value]
        return "(" + ", ".join(items) + ("," if len(items) == 1 else "") + ")"
    text = repr(value)
    if type(value) is complex or type(value) is float:
        text = text.replace("inf", "1e309")
    return text


def _call(node):
    text = _text(node.func, _ATOM)
    if len(node.args) == 1 and not node.keywords and type(node.args[0]) is ast.GeneratorExp:
        return text + _text(node.args[0], _TEST)
    items = [_text(item, _TEST) for item in node.args]
    for keyword in node.keywords:
        items.append(("**" if keyword.arg is None else keyword.arg + "=") + _text(keyword.value, _TEST))
    return text + "(" + ", ".join(items) + ")"


def _clauses(generators):
    text = ""
    for clause in generators:
        text += " async for " if clause.is_async else " for "
        text += _text(clause.target, _TUPLE) + " in " + _text(clause.iter, _OR)
        for condition in clause.ifs:
            text += " if " + _text(condition, _OR)
    return text


def _parameter(node, default):
    text = node.arg if node.annotation is None else node.arg + ": " + _text(node.annotation, _TEST)
    return text if default is None else text + "=" + _text(default, _TEST)


def _parameters(arguments):
    items = []
    positional = arguments.posonlyargs + arguments.args
    required = len(positional) - len(arguments.defaults)
    for index in range(len(positional)):
        items.append(_parameter(positional[index], None if index < required else arguments.defaults[index - required]))
        if index + 1 == len(arguments.posonlyargs):
            items.append("/")
    if arguments.vararg is not None:
        items.append("*" + _parameter(arguments.vararg, None))
    elif arguments.kwonlyargs:
        items.append("*")
    for index in range(len(arguments.kwonlyargs)):
        items.append(_parameter(arguments.kwonlyargs[index], arguments.kw_defaults[index]))
    if arguments.kwarg is not None:
        items.append("**" + _parameter(arguments.kwarg, None))
    return ", ".join(items)


def _parts(nodes):
    """The text and fields inside the quotes of an f-string or t-string."""
    out = []
    for node in nodes:
        if type(node) is ast.Constant:
            out.append(node.value.replace("{", "{{").replace("}", "}}"))
        else:
            out.append(_text(node, _TEST))
    return "".join(out)


def _field(node):
    text = node.str if type(node) is ast.Interpolation else _text(node.value, _OR)
    text = ("{ " if text[:1] == "{" else "{") + text
    if node.conversion >= 0:
        text += "!" + chr(node.conversion)
    spec = node.format_spec
    if spec is not None:
        text += ":" + _parts(spec.values if type(spec) is ast.JoinedStr else [spec])
    return text + "}"
