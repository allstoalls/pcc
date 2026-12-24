"""The term reader: the tokens of one clause to one term, by operator precedence.

The reader keeps its own stack of open brackets, and each open bracket keeps the
operands and operators that wait for their right side. Nothing here recurses, so
the length of a list, the number of goals and the depth of brackets are not limited.
"""
from pcc.frontends.source_tree import Node, SourceError
from pcc.frontends.prolog.operators import MAX_PRIORITY

ARGUMENT_PRIORITY = 999  # The highest priority of an argument or a list element.
CLOSERS = {"clause": "end", "(": ")", "call": ")", "[": "]", "{": "}"}


class OpenGroup:
    """The clause itself or an open bracket, with the item that is being read in it."""

    __slots__ = ("kind", "position", "name", "start", "items", "has_tail", "operands", "operators")

    def __init__(self, kind, position, name=None, start=0):
        self.kind = kind  # "clause", "(", "[", "{", or "call" for the arguments of a name.
        self.position, self.name = position, name
        self.start = start  # The index of the parenthesis that opens the arguments.
        self.items = []  # The finished arguments or elements.
        self.has_tail = False  # A bar was read: the next item is the tail of the list.
        self.operands = []  # Pairs: a term and its priority.
        self.operators = []  # Pairs: an operator and the position of its name.

    def separated_by(self, kind):
        """Whether a comma or a bar ends an item here instead of being an operator."""
        return kind == "," and self.kind in ("[", "call") or kind == "|" and self.kind == "["


def described(token):
    if token.kind == "end":
        return "the end of the clause"
    return token.text if len(token.text) <= 40 else token.text[:37] + "..."


def list_term(items, tail, position):
    """The list with these items and this tail in its flattest form; the value "|" marks an open tail."""
    if tail is None or tail.kind == "atom" and tail.value == "[]":
        return Node("list", position, None, items)
    if tail.kind == "list":
        return Node("list", position, tail.value, items + tail.children)
    return Node("list", position, "|", items + [tail])


def compound(name, arguments, position):
    if name == "." and len(arguments) == 2:
        return list_term(arguments[:1], arguments[1], position)
    return Node("compound", position, name, arguments)


class TermReader:
    def __init__(self, table):
        self.table = table
        self.double_quotes = "chars"  # What "..." means: "chars", "codes" or "atom".
        self.tokens, self.index = [], 0
        self.outer, self.group = [], None
        self.no_arguments = set()  # Indexes of parentheses after a prefix operator that hold one term.

    def read(self, tokens):
        """The term that the tokens of a clause form; the last token is its end."""
        self.tokens, self.index = tokens, 0
        self.outer, self.group = [], OpenGroup("clause", tokens[0].position)
        self.no_arguments = set()
        operand_next = True
        while self.index < len(tokens):
            token = tokens[self.index]
            self.index += 1
            operand_next = self.operand(token) if operand_next else self.after_operand(token)
        return self.group.operands[0][0]

    def add(self, term, priority=0):
        self.group.operands.append((term, priority))

    def open(self, kind, position):
        self.outer.append(self.group)
        self.group = OpenGroup(kind, position)

    def name_of(self, token):
        """The name that this token spells, or None."""
        named = token.kind == "name" or token.kind == "string" and self.double_quotes == "atom"
        return token.value if named else None

    # `operand` and `after_operand` consume one token, or a few that belong
    # together, and tell whether an operand must follow.

    def operand(self, token):
        """Read a token where a term or a prefix operator must stand."""
        kind, position, name = token.kind, token.position, self.name_of(token)
        if name is not None:
            return self.name(name, token)
        if kind in ("[", "{") and self.tokens[self.index].kind == CLOSERS[kind]:
            self.index += 1
            return self.name(kind + CLOSERS[kind], token)
        if kind in ("(", "[", "{"):
            self.open(kind, position)
            return True
        if kind in ("var", "integer", "float"):
            self.add(Node(kind, position, token.value))
            return False
        if kind == "string":
            self.add(Node("codes" if self.double_quotes == "codes" else "string", position, token.value))
            return False
        if kind == "|" and self.group.kind == "(" and self.is_whole_item(self.tokens[self.index]):
            self.add(Node("atom", position, "|"))  # The bar needs no quotes when it stands alone in parentheses.
            return False
        raise SourceError(position, f"a term is missing before {described(token)}")

    def name(self, name, token):
        """A name where a term must stand: a functor, a sign, an atom or a prefix operator."""
        position, following = token.position, self.tokens[self.index]
        if following.kind == "(" and not following.spaced and self.index not in self.no_arguments:
            self.outer.append(self.group)
            self.group = OpenGroup("call", position, name, self.index)
            self.index += 1
            return True
        if name == "-" and following.kind in ("integer", "float"):
            self.index += 1
            self.add(Node(following.kind, position, -following.value))
            return False
        if self.table.has(name) and not self.is_whole_item(following):
            if name not in self.table.prefix:
                raise SourceError(position, f"the operator {described(token)} has no left operand; "
                                            "an operator that is an operand needs parentheses")
            self.group.operators.append((self.table.prefix[name], position))
            return True
        self.add(Node("atom", position, name))
        return False

    def read_again_without_arguments(self):
        """Go back to the parenthesis after a prefix operator, to read one term in it instead of arguments.

        `\\+(a -> b, c)` is no argument list, because `->` has a priority above
        999. Scryer reads it as `\\+ (a -> b, c)`, unless the name is an infix or
        postfix operator too. Each parenthesis is read again at most once.
        """
        group, table = self.group, self.table
        if group.kind != "call" or group.name not in table.prefix or \
                group.name in table.infix or group.name in table.postfix:
            return False
        self.no_arguments.add(group.start)
        self.index = group.start
        self.group = self.outer.pop()
        self.group.operators.append((table.prefix[group.name], group.position))
        return True

    def is_whole_item(self, following):
        """Whether the name just read is all of its argument, element, bracket or clause.

        Only there is an operator an atom without parentheses.
        """
        group = self.group
        return not group.operands and not group.operators and (
            following.kind == "end" or following.kind == CLOSERS[group.kind] or group.separated_by(following.kind))

    def after_operand(self, token):
        """Read a token after a finished operand: an infix or postfix operator, or the end of an item."""
        kind, position, group = token.kind, token.position, self.group
        if group.kind == "call" and kind in (",", ")"):
            self.reduce(MAX_PRIORITY + 1)
            if group.operands[-1][1] > ARGUMENT_PRIORITY and self.read_again_without_arguments():
                return True
        if group.separated_by(kind):
            if group.has_tail:
                raise SourceError(position, f"{kind} cannot follow the tail of a list")
            group.items.append(self.finished(ARGUMENT_PRIORITY))
            group.has_tail = kind == "|"
            return True
        if kind in (")", "]", "}", "end"):
            self.close(token)
            return False
        name = kind if kind in (",", "|") else self.name_of(token)
        if name in self.table.infix:
            operator = self.table.infix[name]
            self.take_left(operator, token)
            group.operators.append((operator, position))
            return True
        if name in self.table.postfix:
            operator = self.table.postfix[name]
            self.take_left(operator, token)
            self.add(compound(name, [group.operands.pop()[0]], position), operator.priority)
            return False
        raise SourceError(position, f"an operator is missing before {described(token)}")

    def close(self, token):
        group = self.group
        if token.kind != CLOSERS[group.kind]:
            if group.kind == "clause":
                raise SourceError(token.position, f"{token.kind} closes nothing")
            raise SourceError(token.position, f"{CLOSERS[group.kind]} is missing before {described(token)}")
        if group.kind == "clause":
            self.add(self.finished(MAX_PRIORITY))
            return
        if group.kind == "(":
            term = self.finished(MAX_PRIORITY)
        elif group.kind == "{":
            term = compound("{}", [self.finished(MAX_PRIORITY)], group.position)
        elif group.kind == "call":
            term = compound(group.name, group.items + [self.finished(ARGUMENT_PRIORITY)], group.position)
        else:
            last = self.finished(ARGUMENT_PRIORITY)
            items, tail = (group.items, last) if group.has_tail else (group.items + [last], None)
            term = list_term(items, tail, group.position)
        self.group = self.outer.pop()
        self.add(term)

    def finished(self, limit):
        """Take the whole item from the operand stack."""
        self.reduce(MAX_PRIORITY + 1)
        term, priority = self.group.operands.pop()
        if priority > limit:
            raise SourceError(term.position, f"a term of priority {priority} needs parentheses here")
        return term

    def take_left(self, operator, token):
        """Finish the operators that bind tighter, and check the left operand that remains."""
        self.reduce(operator.priority)
        priority = self.group.operands[-1][1]
        if priority > operator.left_limit():
            raise SourceError(token.position, f"a term of priority {priority} cannot stand before "
                                              f"{described(token)} ({operator.priority}, {operator.type})")

    def reduce(self, priority):
        """Apply the waiting operators that end before an operator of this priority.

        With equal priorities the waiting operator ends only if its right side
        cannot hold such a term, so `a xfy b yfx c` groups to the right.
        """
        operands, operators = self.group.operands, self.group.operators
        while operators and (operators[-1][0].priority < priority or
                             operators[-1][0].right_limit() < operators[-1][0].priority == priority):
            operator, position = operators.pop()
            right, right_priority = operands.pop()
            if right_priority > operator.right_limit():
                raise SourceError(right.position, f"a term of priority {right_priority} cannot stand after "
                                                  f"{operator.name} ({operator.priority}, {operator.type})")
            arguments = [right] if operator.type in ("fx", "fy") else [operands.pop()[0], right]
            operands.append((compound(operator.name, arguments, position), operator.priority))
