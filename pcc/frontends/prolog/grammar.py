"""Grammar rules to clauses. Each nonterminal gets two more arguments: the list before and after it."""
from pcc.frontends.source_tree import Node, SourceError

from .goals import atom, compound, conjunction, is_control


def translated(module, head, body):
    """(head, body) of the clause for `head --> body`."""
    pushed = None
    if is_control(head, ",", 2):
        head, pushed = head.children
        if pushed.kind not in ("list", "string", "codes") and pushed.value != "[]":
            raise SourceError(pushed.position, "terminals are expected after the comma in the head of a grammar rule")
    if head.kind not in ("atom", "compound"):
        raise SourceError(head.position, "the head of a grammar rule must be an atom or a compound term")
    before, after = module.state(head.position), module.state(head.position)
    clause = nonterminal(head, before, after)
    if pushed is None:
        return clause, translate(module, body, before, after)
    middle = module.state(head.position)
    return clause, compound(",", head.position, translate(module, body, before, middle), terminals(
        pushed, after, middle))


def nonterminal(node, before, after):
    return compound(node.value, node.position, *node.children, before, after)


def terminals(node, before, after):
    """before = [terminals|after]"""
    position = node.position
    if node.kind == "atom" or not (node.value if node.kind != "list" else node.children):
        return compound("=", position, before, after)
    if node.kind == "list":
        if node.value == "|":
            raise SourceError(position, "a partial list cannot be a list of terminals")
        items = node.children
    elif node.kind == "codes":
        items = [Node("integer", position, ord(item)) for item in node.value]
    else:
        items = [atom(item, position) for item in node.value]
    return compound("=", position, before, Node("list", position, "|", (*items, after)))


def translate(module, node, before, after):
    position = node.position
    if is_control(node, ",", 2):
        # A long body has a long chain of commas.
        parts = conjunction(node)
        goals = []
        for index, part in enumerate(parts):
            following = after if index == len(parts) - 1 else module.state(position)
            goals.append(translate(module, part, before, following))
            before = following
        while len(goals) > 1:
            goals[-2:] = [compound(",", position, *goals[-2:])]
        return goals[0]
    if is_control(node, ";", 2) or is_control(node, "|", 2):
        return compound(";", position, *(translate(module, item, before, after) for item in node.children))
    if is_control(node, "->", 2):
        middle = module.state(position)
        return compound("->", position, translate(module, node.children[0], before, middle),
                        translate(module, node.children[1], middle, after))
    if is_control(node, "\\+", 1):
        raise SourceError(position, "\\+ is no part of a grammar body")
    same = compound("=", position, before, after)
    if is_control(node, "{}", 1):
        return compound(",", position, node.children[0], same)
    if node.kind == "atom" and node.value == "!":
        return compound(",", position, node, same)
    if node.kind in ("list", "string", "codes") or node.kind == "atom" and node.value == "[]":
        return terminals(node, before, after)
    if node.kind == "var":
        return compound("phrase", position, node, before, after)
    if is_control(node, ":", 2) and node.children[1].kind in ("atom", "compound"):
        return compound(":", position, node.children[0], nonterminal(node.children[1], before, after))
    if node.kind not in ("atom", "compound"):
        raise SourceError(position, "a number is no part of a grammar body")
    return nonterminal(node, before, after)
