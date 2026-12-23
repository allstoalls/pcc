"""Give a nested case distinction a function of its own.

``if x < y: ...`` inside a function distinguishes the cases of a computed value.
A call of that function that cannot go on would hide the value it waits for, and
a proof could not distinguish the same cases. As a function of its own, with the
computed value as its last argument, the distinction shows what it waits for.

Nothing here is trusted: the kernel checks the function that comes out like any
other, and the caller falls back to the plain form when that fails.
"""

from __future__ import annotations

from pcc.proof.terms import App, Lam, Leaf, Pi, Split, Var, With, free_levels, var


def raised(term, by, bound=0):
    """``term`` under ``by`` more variables."""
    if by == 0:
        return term
    if isinstance(term, Var):
        return Var(term.index + by) if term.index >= bound else term
    if isinstance(term, App):
        return App(raised(term.fn, by, bound), raised(term.arg, by, bound))
    if isinstance(term, Lam):
        return Lam(term.name, raised(term.domain, by, bound), raised(term.body, by, bound + 1))
    if isinstance(term, Pi):
        return Pi(term.name, raised(term.domain, by, bound), raised(term.codomain, by, bound + 1))
    return term


def placed(term, size, outer, known, bound=0):
    """``term`` over ``size`` variables, as one over the first ``outer`` of them.

    ``known`` gives a term over ``outer`` variables for each of the others.
    """
    if isinstance(term, Var):
        if term.index < bound:
            return term
        level = size + bound - 1 - term.index
        if level in known:
            return raised(known[level], bound)
        return Var(outer + bound - 1 - level)
    if isinstance(term, App):
        return App(placed(term.fn, size, outer, known, bound), placed(term.arg, size, outer, known, bound))
    if isinstance(term, Lam):
        return Lam(
            term.name,
            placed(term.domain, size, outer, known, bound),
            placed(term.body, size, outer, known, bound + 1),
        )
    if isinstance(term, Pi):
        return Pi(
            term.name,
            placed(term.domain, size, outer, known, bound),
            placed(term.codomain, size, outer, known, bound + 1),
        )
    return term


class Lift:
    """Moves a case tree and its context into the context of a new function."""

    def __init__(self, kernel, ctx, outer_size, shown=(), passed=None):
        self.kernel = kernel
        self.ctx = ctx
        self.machine = kernel.machine(ctx)
        self.outer_size = outer_size
        self.shown = shown  # variables that the function takes even if it ignores them
        self.passed = passed  # what the call gives for each variable from outer_size on
        self.place = {}
        self.written = {}

    def _written(self, level):
        """What a determined variable stands for, as a term."""
        if level not in self.written:
            self.written[level] = self.machine.quote(var(level), self.ctx.size)
        return self.written[level]

    def _open(self, level):
        term = self._written(level)
        return isinstance(term, Var) and term.index == self.ctx.size - 1 - level

    # -- which variables are needed ------------------------------------------

    def _in_term(self, term, depth, found):
        for level in free_levels(term, depth):
            if level < self.ctx.size:
                found.add(level)

    def _in_tree(self, tree, depth, found):
        """Collect the outer variables that ``tree`` at ``depth`` uses."""
        if isinstance(tree, Leaf):
            self._in_term(tree.body, depth, found)
        elif isinstance(tree, Split):
            if tree.level < self.ctx.size:
                found.add(tree.level)
            for name, subtree in tree.branches:
                self._in_tree(subtree, depth + self.kernel.sig.constructors[name].nargs, found)
        else:
            self._in_term(tree.scrutinee, depth, found)
            for position, (level, type_term) in enumerate(tree.rebinds):
                if level < self.ctx.size:
                    found.add(level)
                self._in_term(type_term, depth + 1 + position, found)
            inner = depth + 1 + len(tree.rebinds)
            self._in_term(tree.motive, inner, found)
            self._in_tree(tree.body, inner, found)

    def _needed(self, tree, goal):
        """The open variables to pass, in order, or ``None`` if none is right."""
        size = self.ctx.size
        found = set(self.shown)
        self._in_tree(tree, size, found)
        self._in_term(goal, size, found)
        waiting, needed = list(found), set()
        while waiting:
            level = waiting.pop()
            if level in needed:
                continue
            if self._open(level):
                needed.add(level)
                mentioned = free_levels(self.types(level), size)
            else:
                mentioned = free_levels(self._written(level), size)
            waiting.extend(mentioned)
        order = sorted(needed)
        for level in order:
            if any(other >= level for other in free_levels(self.types(level), size)):
                return None
        return order

    def types(self, level):
        return self.machine.quote(self.ctx.types[level], self.ctx.size)

    # -- writing in the new context ------------------------------------------

    def _term(self, term, depth, start, target):
        """``term`` at ``depth``; variables from ``start`` on now begin at ``target``."""
        if isinstance(term, Var):
            level = depth - 1 - term.index
            here = depth - start + target
            if level >= start:
                return Var(here - 1 - (level - start + target))
            if self._open(level):
                return Var(here - 1 - self.place[level])
            return self._term(raised(self._written(level), depth - self.ctx.size), depth, start, target)
        if isinstance(term, App):
            return App(self._term(term.fn, depth, start, target), self._term(term.arg, depth, start, target))
        if isinstance(term, Lam):
            return Lam(
                term.name, self._term(term.domain, depth, start, target), self._term(term.body, depth + 1, start, target)
            )
        if isinstance(term, Pi):
            return Pi(
                term.name, self._term(term.domain, depth, start, target), self._term(term.codomain, depth + 1, start, target)
            )
        return term

    def _tree(self, tree, depth, target):
        size = self.ctx.size
        if isinstance(tree, Leaf):
            return Leaf(self._term(tree.body, depth, size, target))
        if isinstance(tree, Split):
            return Split(
                self._level(tree.level, target),
                tuple(
                    (name, self._tree(subtree, depth + self.kernel.sig.constructors[name].nargs, target))
                    for name, subtree in tree.branches
                ),
            )
        inner = depth + 1 + len(tree.rebinds)
        return With(
            self._term(tree.scrutinee, depth, size, target),
            self._term(tree.motive, inner, size, target),
            self._tree(tree.body, inner, target),
            tuple(
                (self._level(level, target), self._term(type_term, depth + 1 + position, size, target))
                for position, (level, type_term) in enumerate(tree.rebinds)
            ),
        )

    def _level(self, level, target):
        return self.place[level] if level < self.ctx.size else level - self.ctx.size + target

    def function(self, tree, goal):
        """``(type, arity, tree, levels)`` of the new function, or ``None``.

        ``goal`` is the type of the results as a term over the whole context.
        The function takes the variables ``levels`` of that context.
        """
        order = self._needed(tree, goal)
        if order is None:
            return None
        self.place = {level: position for position, level in enumerate(order)}
        size, count = self.ctx.size, len(order)
        type_term = self._term(goal, size, size, count)
        for position in range(count - 1, -1, -1):
            level = order[position]
            domain = self._term(self.types(level), size, size, position)
            type_term = Pi(self.ctx.names[level], domain, type_term)
        return type_term, count, self._tree(tree, size, count), order

    def arguments(self, order):
        """What the call passes for the variables ``order``, or ``None``."""
        arguments = []
        for level in order:
            term = Var(self.outer_size - 1 - level) if level < self.outer_size else self.passed[level]
            if term is None:
                return None
            arguments.append(term)
        return arguments


def lowered(term, depth, outer_size):
    """``term`` at ``depth`` over the first ``outer_size`` variables, or ``None``."""
    if any(level >= outer_size for level in free_levels(term, depth)):
        return None
    return raised(term, outer_size - depth)
