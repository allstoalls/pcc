"""The trees of goals: control constructs, and goals that the compiler makes."""
from pcc.frontends.source_tree import Node


def conjunction(node):
    """The goals of a body, without recursion over its commas."""
    goals, pending = [], [node]
    while pending:
        node = pending.pop()
        if node.kind == "compound" and node.value == "," and len(node.children) == 2:
            pending.extend(reversed(node.children))
        else:
            goals.append(node)
    return goals


def is_control(node, name, arity):
    return node.kind == "compound" and node.value == name and len(node.children) == arity


def has_cut(goal):
    """Whether a goal contains a cut of the clause itself."""
    if goal.kind == "atom":
        return goal.value == "!"
    if is_control(goal, "->", 2):
        return has_cut(goal.children[1])
    if is_control(goal, ",", 2) or is_control(goal, ";", 2):
        return has_cut(goal.children[0]) or has_cut(goal.children[1])
    return False


def is_body(node):
    """Whether a term is known to be a goal that call/1 accepts, so that its parts can be compiled."""
    if node.kind == "compound":
        return node.value not in (",", ";", "->") or len(node.children) != 2 or all(map(is_body, node.children))
    return node.kind in ("atom", "var", "list")


def atom(name, position):
    return Node("atom", position, name)


def compound(name, position, *arguments):
    return Node("compound", position, name, arguments)


def internal(name, position, *arguments):
    """A goal that a program cannot write."""
    return compound(":", position, atom("builtins", position), compound(name, position, *arguments))
