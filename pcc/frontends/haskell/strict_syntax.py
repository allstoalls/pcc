"""The extension Strict, as a change of the tree: patterns get the bangs that it implies."""
from ..source_tree import Node


def forced(pattern):
    """What a pattern means under Strict: `~p` is an ordinary `p`, and any other one gets a bang."""
    if pattern.kind == "paren":
        return Node("paren", pattern.position, None, [forced(pattern.children[0])])
    if pattern.kind == "lazy":
        return pattern.children[0]
    return pattern if pattern.kind == "bang" else Node("bang", pattern.position, None, [pattern])


def force_patterns(declarations):
    """Change arguments, alternatives, statements and local bindings. A binding of the module stays lazy.

    A local variable without arguments is evaluated by the elaborator, which knows its type.
    """
    pending = [(item, True) for item in declarations]
    while pending:
        node, top = pending.pop()
        if node.kind == "patterns":
            node.children = [forced(item) for item in node.children]
        elif node.kind == "bind" or node.kind == "pattern-binding" and not top:
            node.children[0] = forced(node.children[0])
        pending.extend((item, False) for item in node.children)
