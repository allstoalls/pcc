"""Compare statements of the source with the text that a translator knows.

The text may have places, names that start with ``PLACE_``. A place stands for
one expression of the source, which :func:`places` returns under the rest of
its name, so that the translator can read it. Everything else has to be the
same program, however it is laid out. A translator that reads a function this
way refuses every change but one in a place, and has no second opinion about
what it skipped.
"""
from __future__ import annotations

import ast

PLACE = "PLACE_"


class Unsupported(ValueError):
    """The source is not what the translator knows."""


def body(function):
    """The statements of a function or class without its docstring."""
    first = function.body[0]
    told = isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)
    return function.body[1:] if told else function.body


def definition(tree, *path):
    """The one function or class with this name, in the class named before it if there is one."""
    for name in path:
        found = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name == name]
        if len(found) != 1:
            raise Unsupported(f"{len(found)} definitions of {'.'.join(path)}")
        tree = found[0]
    return tree


def places(nodes, text, what):
    """What stands at the places of ``text``, if ``nodes`` are its statements."""
    found = {}

    def same(node, known):
        if isinstance(known, ast.Name) and known.id.startswith(PLACE):
            name = known.id[len(PLACE):]
            if name in found or not isinstance(node, ast.expr):
                return False
            found[name] = node
            return True
        if type(node) is not type(known):
            return False
        if isinstance(node, ast.AST):
            return all(same(getattr(node, field, None), getattr(known, field, None)) for field in node._fields)
        if isinstance(node, list):
            return len(node) == len(known) and all(map(same, node, known))
        return node == known

    wanted = ast.parse(text).body
    for index, known in enumerate(wanted):
        if index >= len(nodes) or not same(nodes[index], known):
            shown = ast.unparse(nodes[index]) if index < len(nodes) else "the end"
            raise Unsupported(f"{what}: {shown.splitlines()[0]} instead of {ast.unparse(known).splitlines()[0]}")
    if len(nodes) != len(wanted):
        raise Unsupported(f"{what}: more statements, from {ast.unparse(nodes[len(wanted)]).splitlines()[0]}")
    return found


def spelled(node, words, what):
    """A condition in the words of the proof: ``words`` gives one for each question that it may ask."""
    if isinstance(node, ast.BoolOp):
        joined = " and " if isinstance(node.op, ast.And) else " or "
        return "(" + joined.join(spelled(part, words, what) for part in node.values) + ")"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return f"(not {spelled(node.operand, words, what)})"
    if isinstance(node, ast.Constant) and isinstance(node.value, bool):
        return str(node.value)
    text = ast.unparse(node)
    if text not in words:
        raise Unsupported(f"{what} asks {text}")
    return words[text]


def bare(text):
    """A spelled condition without the brackets around the whole."""
    return ast.unparse(ast.parse(text, mode="eval"))
