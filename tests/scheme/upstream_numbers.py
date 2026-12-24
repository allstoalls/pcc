"""Checks of Chez Scheme's own `mats/5_3.ms` that only need number syntax.

Each check there is an expression that must be true. Those built from number
literals, `string->number` and a few exact operations are decided here with
pcc's reader, so upstream's expected values test the number grammar.
"""
import math

from pcc.frontends.scheme.numbers import NotRepresentable, parse_number


class Undecided(Exception):
    """The check needs more than number syntax."""


def string_to_number(text, radix=10, *, r6rs=False):
    try:
        number = parse_number(text, radix)
    except NotRepresentable:
        return False
    return False if number is None or r6rs and number.extended else number.value


def value(node):
    if node.kind in ("number", "string", "boolean"):
        return node.value
    if node.kind != "list" or not node.children or node.children[0].kind != "symbol":
        raise Undecided
    name, arguments = node.children[0].value, [value(item) for item in node.children[1:]]
    if name in ("string->number", "r6rs:string->number") and arguments and type(arguments[0]) is str:
        if len(arguments) == 1 or len(arguments) == 2 and type(arguments[1]) is int and 2 <= arguments[1] <= 36:
            return string_to_number(*arguments, r6rs=name.startswith("r6rs"))
    if name == "-" and len(arguments) == 1 and type(arguments[0]) in (int, float):
        return -arguments[0]
    if name == "inexact" and len(arguments) == 1 and type(arguments[0]) is int:
        return float(arguments[0])
    if name == "/" and len(arguments) == 2 and all(type(item) is int for item in arguments) and arguments[1]:
        number = parse_number(f"{arguments[0]}/{arguments[1]}" if arguments[1] > 0 else f"{-arguments[0]}/{-arguments[1]}")
        return number.value
    raise Undecided


def same(left, right):
    """`eqv?`: exactness and the sign of zero count, and every NaN is the same."""
    if type(left) is not type(right):
        return False
    if type(left) is tuple:
        return len(left) == len(right) and all(same(*pair) for pair in zip(left, right))
    if type(left) is float:
        if math.isnan(left) or math.isnan(right):
            return math.isnan(left) and math.isnan(right)
        return left == right and math.copysign(1.0, left) == math.copysign(1.0, right)
    return left == right


def checks(program):
    """(mat name, check) of every `mat` form in a parsed upstream test file."""
    for form in program.children:
        if form.kind == "list" and form.children and form.children[0].shape() == ("symbol", "mat"):
            for check in form.children[2:]:
                yield form.children[1].value, check


def decide(node):
    """True or False for a check, or None when it needs more than number syntax."""
    if node.kind != "list" or not node.children or node.children[0].kind != "symbol":
        return None
    name, arguments = node.children[0].value, node.children[1:]
    try:
        if name == "not" and len(arguments) == 1:
            inner = decide(arguments[0])
            return value(arguments[0]) is False if inner is None else not inner
        if name in ("eqv?", "equal?", "==") and len(arguments) == 2:
            return same(value(arguments[0]), value(arguments[1]))
        if name == "symbol?" and len(arguments) == 1:
            quoted = arguments[0].children
            return len(quoted) == 2 and quoted[0].shape() == ("symbol", "quote") and quoted[1].kind == "symbol"
    except Undecided:
        pass
    return None
