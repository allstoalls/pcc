"""A second checker for proof certificates.

    python -m pcc.proof.recheck CERTIFICATE

``python -m pcc.proof export`` writes every declaration the kernel accepted.
This program reads that text and checks all of it again.  It imports nothing
else from ``pcc.proof`` and works differently on purpose, so that one mistake
is unlikely to be made twice:

=====================  ==============================  ==============================
question               ``kernel`` and ``machine``      here
=====================  ==============================  ==============================
running a term         values with closures            replacing variables in terms
keeping results        none                            equal terms are one object
matching a variable    a definition in the context     the variable is replaced
comparing levels       normal forms                    values at chosen points
termination            closing calls both ways         extending paths by one call
=====================  ==============================  ==============================

The rules are those the kernel's documentation states.  Trust in a proof then
needs both checkers to be wrong about it.  What the two share is the choice of
rules, the reading of the certificate's statements, and Python itself.
"""

from __future__ import annotations

import os
import sys

HEADER = "pcc-proof-certificate 1"

#: Call paths a termination check may visit, and nested types a uniqueness
#: check may visit, before the declaration is rejected.
PATH_LIMIT = 20000
NESTING_LIMIT = 100

#: ``n + k`` and ``n * k`` with an unknown ``n`` stay as they are beyond this.
UNFOLD_LIMIT = 64


class Rejected(Exception):
    """The certificate does not hold."""


# -- terms -------------------------------------------------------------------
# A term is a Node.  Building the same term twice gives the same object.
#
#   bound i          a variable bound i binders further out
#   free x           an open variable, named by a number never used again
#   sort level       a universe
#   const name lvls  a declared name at given levels
#   app f x          lam domain body          pi domain body
#   nat k            the natural number k
#   field name i     argument i of a record, whose constructor is ``name``


class Node:
    __slots__ = ("tag", "a", "b", "loose", "top")

    def __init__(self, tag, a, b, loose, top):
        self.tag = tag
        self.a = a
        self.b = b
        self.loose = loose  # bound variables above this many binders are absent
        self.top = top  # every free variable in the term is below this number


_NODES = {}


def _node(key, tag, a, b, loose, top):
    node = _NODES.get(key)
    if node is None:
        node = Node(tag, a, b, loose, top)
        _NODES[key] = node
    return node


def bound(index):
    return _node(("bound", index), "bound", index, None, index + 1, 0)


def free(number):
    return _node(("free", number), "free", number, None, 0, number + 1)


def sort(level):
    return _node(("sort", level), "sort", level, None, 0, 0)


def const(name, levels=()):
    return _node(("const", name, levels), "const", name, levels, 0, 0)


def nat(value):
    return _node(("nat", value), "nat", value, None, 0, 0)


def field(name, index):
    return _node(("field", name, index), "field", name, index, 0, 0)


def app(fn, arg):
    return _node(("app", fn, arg), "app", fn, arg, max(fn.loose, arg.loose), max(fn.top, arg.top))


def lam(domain, body):
    return _node(
        ("lam", domain, body), "lam", domain, body,
        max(domain.loose, body.loose - 1), max(domain.top, body.top),
    )


def pi(domain, body):
    return _node(
        ("pi", domain, body), "pi", domain, body,
        max(domain.loose, body.loose - 1), max(domain.top, body.top),
    )


_BINARY = {"app": app, "lam": lam, "pi": pi}


def applied(head, args):
    for arg in args:
        head = app(head, arg)
    return head


def spine(term):
    args = []
    while term.tag == "app":
        args.append(term.b)
        term = term.a
    args.reverse()
    return term, args


def fill(term, values):
    """``term`` with its outermost bound variables replaced.

    Bound variable 0 is the last of ``values``.  The values have no loose
    bound variables, so nothing in them ever needs renumbering.
    """
    if term.loose == 0:
        return term
    count = len(values)
    done = {}

    def go(node, depth):
        if node.loose <= depth:
            return node
        key = (node, depth)
        found = done.get(key)
        if found is None:
            if node.tag == "bound":
                position = node.a - depth
                if position >= count:
                    raise Rejected("a term refers outside its context")
                found = values[count - 1 - position]
            else:
                inner = depth if node.tag == "app" else depth + 1
                found = _BINARY[node.tag](go(node.a, depth), go(node.b, inner))
            done[key] = found
        return found

    return go(term, 0)


def put(term, number, value):
    """``term`` with the free variable ``number`` replaced by ``value``."""
    done = {}

    def go(node):
        if node.top <= number:
            return node
        found = done.get(node)
        if found is None:
            if node.tag == "free":
                found = value if node.a == number else node
            else:
                found = _BINARY[node.tag](go(node.a), go(node.b))
            done[node] = found
        return found

    return go(term)


def close(term, number):
    """A binder's body from ``term``, binding the free variable ``number``."""
    done = {}

    def go(node, depth):
        if node.top <= number:
            return node
        key = (node, depth)
        found = done.get(key)
        if found is None:
            if node.tag == "free":
                found = bound(depth) if node.a == number else node
            else:
                inner = depth if node.tag == "app" else depth + 1
                found = _BINARY[node.tag](go(node.a, depth), go(node.b, inner))
            done[key] = found
        return found

    return go(term, 0)


def free_numbers(term):
    found = set()
    seen = set()
    waiting = [term]
    while waiting:
        node = waiting.pop()
        if node.top == 0 or node in seen:
            continue
        seen.add(node)
        if node.tag == "free":
            found.add(node.a)
        else:
            waiting.append(node.a)
            waiting.append(node.b)
    return found


def names_in(term):
    found = set()
    seen = set()
    waiting = [term]
    while waiting:
        node = waiting.pop()
        if node in seen:
            continue
        seen.add(node)
        if node.tag == "const":
            found.add(node.a)
        elif node.tag in _BINARY:
            waiting.append(node.a)
            waiting.append(node.b)
    return found


# -- universe levels ---------------------------------------------------------
# A level is (constant, ((parameter, added), ...)): the largest of them all.


def level_value(level, parameters):
    constant, parts = level
    return max([constant] + [parameters.get(position, 0) + added for position, added in parts])


def level_below(left, right):
    """Whether ``left <= right`` whatever the parameters are.

    Both sides are maxima of ``parameter + number``.  If the claim fails
    anywhere, it fails with all parameters 0 or with one of them larger than
    every number written here and the others 0.
    """
    numbers = [left[0], right[0]] + [added for _, added in left[1] + right[1]]
    large = max(numbers) + 1
    points = [{}] + [{position: large} for position, _ in left[1]]
    return all(level_value(left, point) <= level_value(right, point) for point in points)


def level_equal(left, right):
    return left == right or (level_below(left, right) and level_below(right, left))


def level_tidy(constant, parts):
    """One spelling for each level, so that terms at equal levels coincide."""
    best = {}
    for position, added in parts:
        if added > best.get(position, -1):
            best[position] = added
    if best and constant <= max(best.values()):
        constant = 0
    return constant, tuple(sorted(best.items()))


def level_next(level):
    constant, parts = level
    return level_tidy(constant + 1, [(position, added + 1) for position, added in parts])


def level_join(left, right):
    return level_tidy(max(left[0], right[0]), left[1] + right[1])


def level_at(level, given):
    constant, parts = level
    pieces = []
    for position, added in parts:
        base, more = given[position]
        constant = max(constant, base + added)
        pieces.extend((other, extra + added) for other, extra in more)
    return level_tidy(constant, pieces)


def own_levels(count):
    return tuple((0, ((position, 0),)) for position in range(count))


def at_levels(term, given):
    """``term`` with the level parameters replaced by ``given``."""
    if not given:
        return term
    done = {}

    def go(node):
        found = done.get(node)
        if found is None:
            if node.tag == "sort":
                found = sort(level_at(node.a, given))
            elif node.tag == "const":
                found = const(node.a, tuple(level_at(level, given) for level in node.b))
            elif node.tag in _BINARY:
                found = _BINARY[node.tag](go(node.a), go(node.b))
            else:
                found = node
            done[node] = found
        return found

    return go(term)


# -- declarations ------------------------------------------------------------
# A case tree is ("leaf", body), ("split", position, {constructor: tree}) or
# ("with", scrutinee, motive, tree, ((position, type), ...)).


def tree_at_levels(tree, given):
    if tree[0] == "leaf":
        return ("leaf", at_levels(tree[1], given))
    if tree[0] == "split":
        return ("split", tree[1], {name: tree_at_levels(sub, given) for name, sub in tree[2].items()})
    return (
        "with", at_levels(tree[1], given), at_levels(tree[2], given), tree_at_levels(tree[3], given),
        tuple((position, at_levels(kind, given)) for position, kind in tree[4]),
    )


class Family:
    def __init__(self, name, nlevels, nparams, nindices, kind, level):
        self.name = name
        self.nlevels = nlevels
        self.nparams = nparams
        self.nindices = nindices
        self.kind = kind
        self.level = level
        self.constructors = []
        self.positive = [False] * nparams
        self.record = False
        self.open = True


class Maker:
    def __init__(self, name, family, kind, nargs):
        self.name = name
        self.family = family
        self.kind = kind
        self.nargs = nargs


class Function:
    def __init__(self, name, nlevels, arity, kind):
        self.name = name
        self.nlevels = nlevels
        self.arity = arity
        self.kind = kind
        self.tree = None
        self.trees = {}
        self.native = None


NATIVE = {
    "add": lambda n, m: nat(n + m),
    "mul": lambda n, m: nat(n * m),
    "monus": lambda n, m: nat(max(n - m, 0)),
    "lt": lambda n, m: const("true" if n < m else "false"),
    "le": lambda n, m: const("true" if n <= m else "false"),
    "nat_eq": lambda n, m: const("true" if n == m else "false"),
}


def plain_arithmetic(name, adders):
    """The definitions by which ``name`` may be one of the native operations.

    Each recurses on unary numbers; that a native operation computes the same
    is ordinary arithmetic.
    """
    true, false = ("leaf", const("true")), ("leaf", const("false"))
    zero = ("leaf", nat(0))

    def call(fn, *args):
        return applied(const(fn), args)

    def cases(position, on_zero, on_suc):
        return ("split", position, {"zero": on_zero, "suc": on_suc})

    # after one split the context is n, m and p; after two it is n, m, p and q
    p, q = bound(1), bound(0)
    yield "add", "Nat", cases(
        1, ("leaf", bound(1)), ("leaf", app(const("suc"), call(name, bound(2), bound(0))))
    )
    for adder in adders:
        yield "mul", "Nat", cases(1, zero, ("leaf", call(adder, call(name, bound(2), bound(0)), bound(2))))
    yield "monus", "Nat", cases(1, ("leaf", bound(1)), cases(0, zero, ("leaf", call(name, q, p))))
    yield "lt", "Bool", cases(1, false, cases(0, true, ("leaf", call(name, q, p))))
    yield "le", "Bool", cases(0, true, cases(1, false, ("leaf", call(name, p, q))))
    yield "nat_eq", "Bool", cases(
        0, cases(1, true, false), cases(1, false, ("leaf", call(name, p, q)))
    )


# -- open contexts -----------------------------------------------------------

class Case:
    """What is known in one branch of a case tree.

    ``slots`` holds, for each position of the clause context, the term that
    now stands there: a free variable until matching determines it.
    """

    def __init__(self, types, slots, goal, params):
        self.types = types  # free variable -> its type
        self.slots = slots
        self.goal = goal
        self.params = params  # the function's own parameters
        self.determined = set()  # positions of variables matching has solved
        self.solved = []
        self.known = {}  # open term -> its type

    def branch(self):
        copy = Case(dict(self.types), list(self.slots), self.goal, list(self.params))
        copy.determined = set(self.determined)
        return copy

    def now(self, term):
        """``term`` after everything solved so far."""
        for number, value in self.solved:
            term = put(term, number, value)
        return term

    def solve(self, number, value):
        del self.types[number]
        for other in self.types:
            self.types[other] = put(self.types[other], number, value)
        self.solved.append((number, value))
        self.known = {}

    def settle(self):
        for position, term in enumerate(self.slots):
            value = self.now(term)
            if value is not term:
                self.slots[position] = value
                self.determined.add(position)
        self.params = [self.now(term) for term in self.params]
        self.goal = self.now(self.goal)
        self.solved = []


MATCH, CLASH, STUCK = "match", "clash", "stuck"


class Checker:
    def __init__(self):
        self.families = {}
        self.makers = {}
        self.functions = {}
        self.order = []  # accepted names, in order
        self.group = ()  # functions whose bodies are being checked
        self._next = 0
        self._reduced = {}
        self._normal = {}
        self._closed_types = {}
        self._equal = {}

    def fresh(self):
        self._next += 1
        return self._next - 1

    def forget(self):
        """New definitions compute more, so old answers may be too weak."""
        self._reduced = {}
        self._normal = {}
        self._equal = {}

    def _declared(self, name):
        return name in self.families or name in self.makers or name in self.functions

    # -- reduction -----------------------------------------------------------

    def reduce(self, term):
        """``term`` until its head is known or cannot be found."""
        found = self._reduced.get(term)
        if found is not None:
            return found
        trail = []
        while True:
            known = self._reduced.get(term)
            if known is not None:
                term = known
                break
            trail.append(term)
            head, args = spine(term)
            if head.tag == "lam" and args:
                count = 0
                while head.tag == "lam" and count < len(args):
                    head = head.b
                    count += 1
                term = applied(fill(head, args[:count]), args[count:])
                continue
            if head.tag == "const" and head.a in self.functions:
                result = self._run(head, args)
                if result is not None:
                    term = result
                    continue
            if head.tag == "field" and args:
                seen = self.constructed(args[0])
                if seen is not None:
                    name, fields = seen
                    term = applied(fields[self.makers[name].family.nparams + head.b], args[1:])
                    continue
            break
        for passed in trail:
            self._reduced[passed] = term
        return term

    def _run(self, head, args):
        """One call of a function, or None when it is stuck."""
        function = self.functions[head.a]
        if function.tree is None or len(args) < function.arity:
            return None
        if function.native is not None:
            right = self.numeral(args[1])
            if right is not None:
                left = self.numeral(args[0])
                if left is not None:
                    return applied(NATIVE[function.native](left, right), args[2:])
                if function.native in ("add", "mul") and right > UNFOLD_LIMIT:
                    return None
        tree = function.tree
        if head.b:
            tree = function.trees.get(head.b)
            if tree is None:
                tree = tree_at_levels(function.tree, head.b)
                function.trees[head.b] = tree
        values = args[: function.arity]
        while tree[0] != "leaf":
            if tree[0] == "split":
                seen = self.constructed(values[tree[1]])
                if seen is None:
                    # A record's fields are known without its constructor.
                    (name, *others) = tree[2] or (None,)
                    if name is None or others or not self.makers[name].family.record:
                        return None
                    values = values + self.fields(name, values[tree[1]])
                    tree = tree[2][name]
                    continue
                name, fields = seen
                tree = tree[2].get(name)
                if tree is None:
                    return None
                values = values + fields[self.makers[name].family.nparams :]
            else:
                copies = [values[position] for position, _ in tree[4]]
                values = values + [fill(tree[1], values)] + copies
                tree = tree[3]
        return applied(fill(tree[1], values), args[function.arity :])

    def fields(self, name, term):
        """Each field of the record ``term``, which ``name`` constructs."""
        return [app(field(name, index), term) for index in range(self.makers[name].nargs)]

    def constructed(self, term):
        """``(constructor, its arguments)`` if the term is fully built."""
        term = self.reduce(term)
        if term.tag == "nat":
            return ("zero", []) if term.a == 0 else ("suc", [nat(term.a - 1)])
        head, args = spine(term)
        if head.tag == "const" and head.a in self.makers:
            maker = self.makers[head.a]
            if len(args) == maker.family.nparams + maker.nargs:
                return head.a, args
        return None

    def numeral(self, term):
        """The number a closed natural stands for, else None."""
        count = 0
        while True:
            term = self.reduce(term)
            if term.tag == "nat":
                return count + term.a
            if term.tag == "const" and term.a == "zero":
                return count
            if term.tag != "app" or term.a.tag != "const" or term.a.a != "suc":
                return None
            count += 1
            term = term.b

    def normal(self, term):
        """``term`` with every part reduced."""
        found = self._normal.get(term)
        if found is not None:
            return found
        value = self.reduce(term)
        if value.tag in ("lam", "pi"):
            number = self.fresh()
            body = self.normal(fill(value.b, [free(number)]))
            result = _BINARY[value.tag](self.normal(value.a), close(body, number))
        elif value.tag == "app":
            number = self.numeral(value)
            if number is not None:
                result = nat(number)
            else:
                head, args = spine(value)
                result = applied(head, [self.normal(arg) for arg in args])
        else:
            result = nat(0) if value.tag == "const" and value.a == "zero" else value
        self._normal[term] = result
        return result

    # -- equality ------------------------------------------------------------

    def equal(self, left, right):
        """Whether two terms of one type compute to the same."""
        if left is right:
            return True
        key = (left, right)
        answer = self._equal.get(key)
        if answer is None:
            answer = self._same_call(left, right) or self._compare(self.reduce(left), self.reduce(right))
            self._equal[key] = answer
        return answer

    def contained(self, small, large):
        """Whether the members of one type are members of the other.

        A chain of function types may end in universes of growing level.
        """
        while not self.equal(small, large):
            small, large = self.reduce(small), self.reduce(large)
            if small.tag == large.tag == "sort":
                return level_below(small.a, large.a)
            if not (small.tag == large.tag == "pi" and self.equal(small.a, large.a)):
                return False
            argument = [free(self.fresh())]
            small, large = fill(small.b, argument), fill(large.b, argument)
        return True

    def _same_call(self, left, right):
        """The same function called on equal arguments."""
        one, mine = spine(left)
        other, theirs = spine(right)
        return (
            one is other
            and one.tag == "const"
            and one.a in self.functions
            and len(mine) == len(theirs) > 0
            and all(self.equal(a, b) for a, b in zip(mine, theirs))
        )

    def _compare(self, left, right):
        if left is right:
            return True
        if left.tag == "lam" or right.tag == "lam":
            if not (self._takes_argument(left) and self._takes_argument(right)):
                return False
            number = free(self.fresh())
            return self.equal(app(left, number), app(right, number))
        if left.tag == "nat" or right.tag == "nat":
            return self._compare_numbers(left, right)
        if left.tag == "sort":
            return right.tag == "sort" and level_equal(left.a, right.a)
        if left.tag == "pi":
            if right.tag != "pi" or not self.equal(left.a, right.a):
                return False
            number = [free(self.fresh())]
            return self.equal(fill(left.b, number), fill(right.b, number))
        for built, other in ((left, right), (right, left)):
            made = self.constructed(built)
            if made is not None and self.constructed(other) is None:
                name, args = made
                family = self.makers[name].family
                return family.record and all(
                    self.equal(a, b) for a, b in zip(args[family.nparams :], self.fields(name, other))
                )
        one, mine = spine(left)
        other, theirs = spine(right)
        if one is not other and not (
            one.tag == other.tag == "const"
            and one.a == other.a
            and len(one.b) == len(other.b)
            and all(level_equal(a, b) for a, b in zip(one.b, other.b))
        ):
            return False
        return len(mine) == len(theirs) and all(self.equal(a, b) for a, b in zip(mine, theirs))

    def _compare_numbers(self, left, right):
        """Two reduced terms, at least one of them a number."""
        while True:
            if left.tag == "nat" and right.tag == "nat":
                return left.a == right.a
            mine, theirs = self.constructed(left), self.constructed(right)
            if mine is None or theirs is None or mine[0] != theirs[0]:
                return False
            if mine[0] != "suc":
                return mine[0] == "zero"
            left, right = self.reduce(mine[1][0]), self.reduce(theirs[1][0])
            if left.tag != "nat" and right.tag != "nat":
                return self.equal(left, right)

    def _takes_argument(self, term):
        if term.tag in ("lam", "free"):
            return True
        head, args = spine(term)
        if head.tag in ("free", "field"):
            return True
        if head.tag != "const":
            return False
        if head.a in self.families:
            family = self.families[head.a]
            return len(args) < family.nparams + family.nindices
        if head.a in self.makers:
            maker = self.makers[head.a]
            return len(args) < maker.family.nparams + maker.nargs
        return True

    # -- typing --------------------------------------------------------------

    def type_of(self, term, case):
        """The type of ``term``, whose free variables ``case`` declares."""
        known = self._closed_types if term.top == 0 else case.known
        found = known.get(term)
        if found is not None:
            return found
        if term.tag == "free":
            if term.a not in case.types:
                raise Rejected("a variable is used outside its scope")
            return case.types[term.a]
        if term.tag == "sort":
            result = sort(level_next(term.a))
        elif term.tag == "const":
            result = self._type_of_name(term.a, term.b)
        elif term.tag == "nat":
            self._need_naturals()
            result = const("Nat")
        elif term.tag == "app":
            head, args = spine(term)
            if head.tag == "field":
                result = self._type_of_field(head, args.pop(0), case)
            else:
                result = self.type_of(head, case)
            for arg in args:
                result = self.reduce(result)
                if result.tag != "pi":
                    raise Rejected("something that is not a function is applied")
                self.require(arg, result.a, case)
                result = fill(result.b, [arg])
        elif term.tag == "lam":
            self.level_of(term.a, case)
            number = self.fresh()
            case.types[number] = term.a
            result = self.type_of(fill(term.b, [free(number)]), case)
            del case.types[number]
            result = pi(term.a, close(result, number))
        elif term.tag == "pi":
            first = self.level_of(term.a, case)
            number = self.fresh()
            case.types[number] = term.a
            second = self.level_of(fill(term.b, [free(number)]), case)
            del case.types[number]
            result = sort(level_join(first, second))
        else:
            raise Rejected("a term refers outside its context")
        if term.top == 0 and self.group:
            # The group's functions leave the scope if a body is rejected.
            known = case.known
        known[term] = result
        return result

    def _type_of_field(self, head, record, case):
        maker = self.makers.get(head.a)
        if maker is None or not maker.family.record or not 0 <= head.b < maker.nargs:
            raise Rejected(f"{head.a} has no such field")
        kind, params = spine(self.reduce(self.type_of(record, case)))
        if kind.tag != "const" or kind.a != maker.family.name:
            raise Rejected(f"a field of {maker.family.name} is read from something else")
        rest = self.reduce(at_levels(maker.kind, kind.b))
        for value in params + self.fields(head.a, record)[: head.b]:
            rest = self.reduce(fill(rest.b, [value]))
        return rest.a

    def _type_of_name(self, name, levels):
        if name in self.families:
            family = self.families[name]
            kind, nlevels, is_open = family.kind, family.nlevels, family.open
        elif name in self.makers:
            maker = self.makers[name]
            kind, nlevels, is_open = maker.kind, maker.family.nlevels, False
        elif name in self.functions:
            function = self.functions[name]
            kind, nlevels, is_open = function.kind, function.nlevels, function.tree is None
        else:
            raise Rejected(f"{name} is not declared")
        if len(levels) != nlevels:
            raise Rejected(f"{name} is given {len(levels)} levels instead of {nlevels}")
        if is_open and levels != own_levels(nlevels):
            raise Rejected(f"{name} is used at other levels in its own declaration")
        return at_levels(kind, levels)

    def _need_naturals(self):
        family = self.families.get("Nat")
        step = pi(const("Nat"), const("Nat"))
        if (
            family is None
            or family.kind is not sort((0, ()))
            or family.nlevels != 0
            or family.constructors != ["zero", "suc"]
            or self.makers["zero"].kind is not const("Nat")
            or self.makers["suc"].kind is not step
        ):
            raise Rejected("numbers are written but Nat is not the natural numbers")

    def require(self, term, kind, case):
        if term.tag == "lam":
            wanted = self.reduce(kind)
            if wanted.tag == "pi":
                self.level_of(term.a, case)
                if self.equal(term.a, wanted.a):
                    number = self.fresh()
                    case.types[number] = term.a
                    opened = [free(number)]
                    self.require(fill(term.b, opened), fill(wanted.b, opened), case)
                    del case.types[number]
                    return
        if not self.contained(self.type_of(term, case), kind):
            raise Rejected("a term does not have the type its place requires")

    def level_of(self, term, case):
        """The level of a type."""
        kind = self.reduce(self.type_of(term, case))
        if kind.tag != "sort":
            raise Rejected("a term stands where a type is required")
        return kind.a

    def _closed(self, term, what):
        if term.loose or term.top:
            raise Rejected(f"{what} is not closed")

    # -- families ------------------------------------------------------------

    def declare_families(self, nlevels, nparams, members):
        """Families whose constructors may use each other: ``(name, kind, constructors)``."""
        names = []
        for name, _, constructors in members:
            names += [name] + [cname for cname, _ in constructors]
        if not names or len(set(names)) != len(names) or any(self._declared(each) for each in names):
            raise Rejected("a name is declared twice")
        # Every kind is read before any member has a name, so none mentions one.
        group = [self._declare_kind(name, nlevels, nparams, kind) for name, kind, _ in members]
        first = [free(self.fresh()) for _ in range(nparams)]
        shared = self._parameter_types(group[0][0], first)
        for family, _, _ in group:
            for mine, common in zip(self._parameter_types(family, first), shared):
                if not self.equal(mine, common):
                    raise Rejected(f"{family.name}: a parameter differs from the group's")
        families = tuple(family for family, _, _ in group)
        for family in families:
            self.families[family.name] = family
        shapes = []
        for family, (_, _, constructors) in zip(families, members):
            for cname, ctype in constructors:
                shapes.append(self._declare_maker(family, families, cname, ctype))
            family.constructors = [cname for cname, _ in constructors]
        for position in range(nparams):
            fine = not any(
                variables[position].a in free_numbers(self.normal(domain))
                for _, variables, domains in group
                for domain in domains[position + 1 :]
            ) and all(
                all(self._grows_with(domain, params[position], families, params) for domain in arguments)
                and not any(params[position].a in free_numbers(self.normal(index)) for index in indices)
                for params, arguments, indices in shapes
            )
            for family in families:
                family.positive[position] = fine
        if len(families) == 1 and nparams == len(group[0][1]) and len(shapes) == 1:
            arguments = shapes[0][1]
            own = families[0].name
            families[0].record = len(arguments) > 0 and not any(
                own in names_in(self.normal(domain)) for domain in arguments
            )
        for family in families:
            family.open = False
        self.order.extend(names)

    def _parameter_types(self, family, values):
        """The types of ``family``'s parameters when they are ``values``."""
        found = []
        rest = self.reduce(family.kind)
        for value in values:
            found.append(rest.a)
            rest = self.reduce(fill(rest.b, [value]))
        return found

    def _declare_kind(self, name, nlevels, nparams, kind):
        """Check a family's type; returns the family, its variables and their types."""
        self._closed(kind, name)
        case = Case({}, [], None, [])
        self.level_of(kind, case)
        variables, domains = [], []
        rest = self.reduce(kind)
        while rest.tag == "pi":
            number = free(self.fresh())
            case.types[number.a] = rest.a
            variables.append(number)
            domains.append(rest.a)
            rest = self.reduce(fill(rest.b, [number]))
        if rest.tag != "sort":
            raise Rejected(f"{name}: a family must end in a universe")
        if not 0 <= nparams <= len(variables):
            raise Rejected(f"{name}: wrong number of parameters")
        for domain in domains[nparams:]:
            if not level_below(self.level_of(domain, case), rest.a):
                raise Rejected(f"{name}: an index is too large for the universe")
        return Family(name, nlevels, nparams, len(variables) - nparams, kind, rest.a), variables, domains

    def _declare_maker(self, family, group, cname, ctype):
        """Check one constructor; returns its parameters, argument types and indices."""
        self._closed(ctype, cname)
        case = Case({}, [], None, [])
        self.level_of(ctype, case)
        params, arguments = [], []
        rest, pattern = self.reduce(ctype), self.reduce(family.kind)
        while rest.tag == "pi":
            number = free(self.fresh())
            if len(params) < family.nparams:
                if not self.equal(rest.a, pattern.a):
                    raise Rejected(f"{cname}: a parameter differs from the family's")
                params.append(number)
                pattern = self.reduce(fill(pattern.b, [number]))
            else:
                if not level_below(self.level_of(rest.a, case), family.level):
                    raise Rejected(f"{cname}: an argument is too large for the universe")
                arguments.append(rest.a)
            case.types[number.a] = rest.a
            rest = self.reduce(fill(rest.b, [number]))
        head, args = spine(rest)
        if len(params) != family.nparams or head.tag != "const" or head.a != family.name:
            raise Rejected(f"{cname}: a constructor must build a member of {family.name}")
        if len(args) != family.nparams + family.nindices or any(
            not self.equal(arg, param) for arg, param in zip(args, params)
        ):
            raise Rejected(f"{cname}: a constructor must keep the family's parameters")
        indices = args[family.nparams :]
        for member in group:
            if any(member.name in names_in(self.normal(index)) for index in indices):
                raise Rejected(f"{cname}: {member.name} occurs in its own index")
            if not all(self._grows_with(domain, member.name, group, params) for domain in arguments):
                raise Rejected(f"{cname}: {member.name} occurs in a place that is not strictly positive")
        self.makers[cname] = Maker(cname, family, ctype, len(arguments))
        return params, arguments, indices

    def _grows_with(self, kind, target, group, params):
        """Whether ``target`` occurs in ``kind`` only strictly positively.

        ``target`` is the name of a family of the ``group`` being declared or
        one of its parameters, a free variable.
        """
        def occurs(term):
            term = self.normal(term)
            if isinstance(target, str):
                return target in names_in(term)
            return target.a in free_numbers(term)

        def positive(term):
            if not occurs(term):
                return True
            term = self.reduce(term)
            if term.tag == "pi":
                return not occurs(term.a) and positive(fill(term.b, [free(self.fresh())]))
            head, args = spine(term)
            if head.tag == "free":
                return head is target and not any(occurs(arg) for arg in args)
            if head.tag != "const" or head.a not in self.families:
                return False
            inner = self.families[head.a]
            if len(args) != inner.nparams + inner.nindices:
                return False
            if any(occurs(index) for index in args[inner.nparams :]):
                return False
            if inner in group:
                return all(self.equal(arg, param) for arg, param in zip(args, params))
            shape = self.reduce(at_levels(inner.kind, head.b))
            for position in range(inner.nparams):
                arg = args[position]
                if occurs(arg) and not (inner.positive[position] and positive_at(arg, shape.a)):
                    return False
                shape = self.reduce(fill(shape.b, [arg]))
            return True

        def positive_at(term, shape):
            """The same for a function whose results are types."""
            shape = self.reduce(shape)
            while shape.tag == "pi":
                if occurs(shape.a):
                    return False
                number = free(self.fresh())
                term = app(term, number)
                shape = self.reduce(fill(shape.b, [number]))
            return shape.tag == "sort" and positive(term)

        return positive(kind)

    # -- functions -----------------------------------------------------------

    def declare_functions(self, nlevels, members):
        """Check functions that may call each other: ``(name, arity, type, tree)``."""
        names = [name for name, _, _, _ in members]
        if not names or len(set(names)) != len(names) or any(self._declared(name) for name in names):
            raise Rejected("a function is declared twice")
        for name, arity, kind, _ in members:
            self._closed(kind, name)
            self.level_of(kind, Case({}, [], None, []))
            if arity < 0:
                raise Rejected(f"{name}: negative arity")
        for name, arity, kind, _ in members:
            self.functions[name] = Function(name, nlevels, arity, kind)
        self.group = tuple(names)
        calls = []
        cases = []
        for name, arity, kind, _ in members:
            case = Case({}, [], kind, [])
            for _ in range(arity):
                goal = self.reduce(case.goal)
                if goal.tag != "pi":
                    raise Rejected(f"{name}: more arguments than its type has")
                number = free(self.fresh())
                case.types[number.a] = goal.a
                case.slots.append(number)
                case.goal = fill(goal.b, [number])
            case.params = list(case.slots)
            cases.append(case)
        for (name, _, _, tree), case in zip(members, cases):
            try:
                self._check_tree(name, tree, case, calls)
            except Rejected as error:
                text = str(error)
                raise Rejected(text if text.startswith(f"{name}:") else f"{name}: {text}")
        self._check_descent(calls)
        for name, arity, kind, tree in members:
            self.functions[name].tree = tree
        self.group = ()
        self.forget()
        for name in names:
            self._recognize(self.functions[name])
        self.order.extend(names)

    def _recognize(self, function):
        """Let a function that is plainly ordinary arithmetic use Python's."""
        if function.arity != 2 or function.nlevels:
            return
        number = const("Nat")
        adders = [name for name, known in self.functions.items() if known.native == "add"]
        for operation, result, tree in plain_arithmetic(function.name, adders):
            if function.tree == tree and function.kind is pi(number, pi(number, const(result))):
                self._need_naturals()
                if result == "Bool" and not self._has_booleans():
                    return
                function.native = operation
                return

    def _has_booleans(self):
        return all(
            name in self.makers and self.makers[name].kind is const("Bool") for name in ("true", "false")
        )

    def _check_tree(self, name, tree, case, calls):
        if tree[0] == "leaf":
            body = fill(tree[1], case.slots)
            self._note_calls(name, body, case, calls)
            self.require(body, case.goal, case)
        elif tree[0] == "split":
            self._check_split(name, tree, case, calls)
        else:
            self._check_with(name, tree, case, calls)

    def _check_split(self, name, tree, case, calls):
        position = tree[1]
        if not 0 <= position < len(case.slots):
            raise Rejected(f"{name}: a case on an unknown variable")
        scrutinee = case.slots[position]
        if scrutinee.tag != "free" or position in case.determined:
            raise Rejected(f"{name}: a case on something already determined")
        head, args = spine(self.reduce(case.types[scrutinee.a]))
        if head.tag != "const" or head.a not in self.families:
            raise Rejected(f"{name}: a case on something that is not data")
        family = self.families[head.a]
        if len(args) != family.nparams + family.nindices:
            raise Rejected(f"{name}: {family.name} is not fully applied")
        for cname in tree[2]:
            if cname not in family.constructors:
                raise Rejected(f"{name}: {cname} does not build {family.name}")
        for cname in family.constructors:
            inner = case.branch()
            status = self._enter(inner, scrutinee.a, family, head.b, args, cname)
            branch = tree[2].get(cname)
            if status == STUCK:
                raise Rejected(f"{name}: cannot tell whether {cname} is possible")
            if status == CLASH:
                if branch is not None:
                    raise Rejected(f"{name}: the case {cname} is impossible")
            elif branch is None:
                raise Rejected(f"{name}: the case {cname} is missing")
            else:
                self._check_tree(name, branch, inner, calls)

    def _enter(self, case, number, family, levels, args, cname):
        """Refine ``case`` by: the variable ``number`` was built by ``cname``."""
        params, indices = args[: family.nparams], args[family.nparams :]
        rest = self.reduce(at_levels(self.makers[cname].kind, levels))
        for param in params:
            rest = self.reduce(fill(rest.b, [param]))
        fields = []
        for _ in range(self.makers[cname].nargs):
            field = free(self.fresh())
            case.types[field.a] = rest.a
            fields.append(field)
            rest = self.reduce(fill(rest.b, [field]))
        case.slots.extend(fields)
        built = spine(rest)[1][family.nparams :]
        status = self._match_all(case, built, indices, self._index_types(family, levels, params, indices))
        if status == MATCH:
            value = case.now(applied(const(cname, levels), params + fields))
            if self._reaches(case, value, number):
                raise Rejected("a variable would be defined by itself")
            case.solve(number, value)
            case.settle()
        return status

    def _index_types(self, family, levels, params, indices):
        rest = self.reduce(at_levels(family.kind, levels))
        for param in params:
            rest = self.reduce(fill(rest.b, [param]))
        kinds = []
        for index in indices:
            kinds.append(rest.a)
            rest = self.reduce(fill(rest.b, [index]))
        return kinds

    def _check_with(self, name, tree, case, calls):
        _, scrutinee, motive, subtree, rebinds = tree
        scrutinee = fill(scrutinee, case.slots)
        self._note_calls(name, scrutinee, case, calls)
        inner = case.branch()
        fresh = free(self.fresh())
        inner.types[fresh.a] = self.type_of(scrutinee, case)
        new = case.slots + [fresh]
        old = case.slots + [scrutinee]
        renamed = []
        for position, kind in rebinds:
            if not 0 <= position < len(case.slots) or position in [known for known, _ in renamed]:
                raise Rejected(f"{name}: malformed generalization")
            original = case.slots[position]
            if original.tag != "free":
                raise Rejected(f"{name}: a determined variable cannot be generalized")
            copied = fill(kind, new)
            self._note_calls(name, copied, inner, calls)
            self.level_of(copied, inner)
            if not self.equal(fill(kind, old), case.types[original.a]):
                raise Rejected(f"{name}: a generalized type is not the variable's type")
            copy = free(self.fresh())
            inner.types[copy.a] = copied
            new = new + [copy]
            old = old + [original]
            renamed.append((position, copy))
        goal = fill(motive, new)
        self._note_calls(name, goal, inner, calls)
        self.level_of(goal, inner)
        if not self.equal(fill(motive, old), case.goal):
            raise Rejected(f"{name}: the abstracted goal is not the goal")
        inner.slots = new
        inner.goal = goal
        for position, copy in renamed:
            inner.params = [put(param, case.slots[position].a, copy) for param in inner.params]
        self._check_tree(name, subtree, inner, calls)

    # -- matching indices ----------------------------------------------------

    def _match_all(self, case, lefts, rights, kinds):
        for left, right, kind in zip(lefts, rights, kinds):
            status = self._match(case, left, right, kind)
            if status != MATCH:
                return status
        return MATCH

    def _match(self, case, left, right, kind):
        """Make two terms of type ``kind`` equal by solving variables."""
        left, right = self.reduce(case.now(left)), self.reduce(case.now(right))
        kind = case.now(kind)
        same = self.equal(left, right)
        if same and self._plain_data(kind, ()):
            return MATCH
        if left.tag == "free" or right.tag == "free":
            if left is right:
                return STUCK
            for variable, value in ((left, right), (right, left)):
                if variable.tag != "free":
                    continue
                status = self._solve(case, variable.a, value)
                if status != STUCK:
                    return status
            return STUCK
        if self.numeral(left) is not None and self.numeral(right) is not None:
            return MATCH if same else CLASH
        mine, theirs = self.constructed(left), self.constructed(right)
        if mine is None or theirs is None:
            return STUCK
        if mine[0] != theirs[0]:
            return CLASH
        family = self.makers[mine[0]].family
        levels = spine(left)[0].b if left.tag != "nat" else ()
        others = spine(right)[0].b if right.tag != "nat" else ()
        params = mine[1][: family.nparams]
        if levels != others or not all(self.equal(a, b) for a, b in zip(params, theirs[1])):
            return STUCK
        if not self._plain_indices(family, levels, params, ()):
            return STUCK
        kinds = []
        rest = self.reduce(at_levels(self.makers[mine[0]].kind, levels))
        for arg in mine[1]:
            kinds.append(rest.a)
            rest = self.reduce(fill(rest.b, [arg]))
        count = family.nparams
        return self._match_all(case, mine[1][count:], theirs[1][count:], kinds[count:])

    def _solve(self, case, number, value):
        place = self._place(number, value, True)
        if place is not None:
            return CLASH if place else STUCK
        if not self.contained(self.type_of(value, case), case.types[number]):
            raise Rejected("a variable would be given a value of another type")
        value = self.normal(value) if self._mentions_solved(case, value) else value
        if self._reaches(case, value, number):
            return STUCK
        case.solve(number, value)
        return MATCH

    @staticmethod
    def _mentions_solved(case, value):
        return any(number not in case.types for number in free_numbers(value))

    def _place(self, number, value, under_constructors):
        """Where ``number`` occurs in ``value``.

        None if nowhere, True if only below constructors, so that the value
        is properly larger than the variable, and False otherwise.
        """
        value = self.reduce(value)
        if value is free(number):
            return under_constructors
        built = self.constructed(value)
        if built is not None and value.tag != "nat":
            nparams = self.makers[built[0]].family.nparams
            found = None
            for position, arg in enumerate(built[1]):
                inner = self._place(number, arg, under_constructors and position >= nparams)
                if inner is False:
                    return False
                found = found or inner
            return found
        return False if number in free_numbers(self.normal(value)) else None

    def _reaches(self, case, value, number):
        """Whether ``value``, or a type its variables have, mentions ``number``."""
        seen = set()
        waiting = list(free_numbers(self.normal(value)))
        while waiting:
            current = waiting.pop()
            if current == number:
                return True
            if current not in seen:
                seen.add(current)
                waiting.extend(free_numbers(self.normal(case.types[current])))
        return False

    def _plain_data(self, kind, visiting):
        """Whether ``kind`` is first-order data, whose equality proofs are unique."""
        head, args = spine(self.reduce(kind))
        if head.tag != "const" or head.a not in self.families:
            return False
        family = self.families[head.a]
        if len(args) != family.nparams + family.nindices:
            return False
        params = args[: family.nparams]
        for known, others in visiting:
            if known is head and all(self.equal(a, b) for a, b in zip(params, others)):
                return True
        if len(visiting) > NESTING_LIMIT:
            return False
        visiting = visiting + ((head, params),)
        if not self._plain_indices(family, head.b, params, visiting):
            return False
        for cname in family.constructors:
            rest = self.reduce(at_levels(self.makers[cname].kind, head.b))
            for param in params:
                rest = self.reduce(fill(rest.b, [param]))
            while rest.tag == "pi":
                if not self._plain_data(rest.a, visiting):
                    return False
                rest = self.reduce(fill(rest.b, [free(self.fresh())]))
        return True

    def _plain_indices(self, family, levels, params, visiting):
        rest = self.reduce(at_levels(family.kind, levels))
        for param in params:
            rest = self.reduce(fill(rest.b, [param]))
        while rest.tag == "pi":
            if not self._plain_data(rest.a, visiting):
                return False
            rest = self.reduce(fill(rest.b, [free(self.fresh())]))
        return True

    # -- termination ---------------------------------------------------------

    def _note_calls(self, caller, term, case, calls):
        """Record how each call in ``term`` relates to the caller's parameters."""
        done = set()
        waiting = [term]
        while waiting:
            node = waiting.pop()
            if node in done:
                continue
            done.add(node)
            head, args = spine(node)
            waiting.extend(args)
            if head.tag in ("lam", "pi"):
                waiting.append(head.a)
                waiting.append(fill(head.b, [free(self.fresh())]))
            elif head.tag == "const" and head.a in self.group:
                arity = self.functions[head.a].arity
                if arity == 0:
                    raise Rejected(f"{caller}: a constant refers to itself")
                if len(args) < arity:
                    raise Rejected(f"{caller}: {head.a} is not given all its arguments")
                mine, theirs = self._data_positions(caller), self._data_positions(head.a)
                arcs = set()
                for source in mine:
                    for target in theirs:
                        if self._is_part(args[target], case.params[source]):
                            arcs.add((source, target, True))
                        elif self.equal(args[target], case.params[source]):
                            arcs.add((source, target, False))
                calls.append((caller, head.a, frozenset(arcs)))

    def _data_positions(self, name):
        """The parameters whose declared type is data or a function into data."""
        function = self.functions[name]
        found = []
        rest = self.reduce(function.kind)
        for position in range(function.arity):
            result = self.reduce(rest.a)
            while result.tag == "pi":
                result = self.reduce(fill(result.b, [free(self.fresh())]))
            head = spine(result)[0]
            if head.tag == "const" and head.a in self.families:
                found.append(position)
            rest = self.reduce(fill(rest.b, [free(self.fresh())]))
        return found

    def _is_part(self, term, whole):
        """Whether ``term`` is a proper part of the data ``whole``."""
        number = self.numeral(whole)
        if number is not None:
            mine = self.numeral(term)
            return mine is not None and mine < number
        head, args = spine(self.reduce(term))
        if head.tag == "field" and len(args) == 1:
            if self.equal(args[0], whole) or self._is_part(args[0], whole):
                return True
        built = self.constructed(whole)
        if built is None:
            return False
        for part in built[1][self.makers[built[0]].family.nparams :]:
            if self.equal(term, part):
                return True
            part = self.reduce(part)
            if part.tag == "free":
                head, args = spine(self.reduce(term))
                if head is part and args:
                    return True
            if self._is_part(term, part):
                return True
        return False

    @staticmethod
    def _check_descent(calls):
        """No endless run of calls: some argument would shrink forever.

        Every path of calls is found by adding one call at its end.  A path
        that returns to its function and equals its own repetition must
        shrink one argument.
        """
        calls = list(dict.fromkeys(calls))
        leaving = {}
        for call in calls:
            leaving.setdefault(call[0], []).append(call)

        def join(first, second):
            best = {}
            for source, middle, strict in first:
                for start, target, more in second:
                    if middle == start:
                        key = (source, target)
                        best[key] = best.get(key, False) or strict or more
            return frozenset((source, target, strict) for (source, target), strict in best.items())

        paths = dict.fromkeys(calls)
        waiting = list(calls)
        while waiting:
            start, end, arcs = waiting.pop()
            for _, target, more in leaving.get(end, ()):
                path = (start, target, join(arcs, more))
                if path not in paths:
                    if len(paths) >= PATH_LIMIT:
                        raise Rejected(f"{start}: too many call paths")
                    paths[path] = None
                    waiting.append(path)
        for start, end, arcs in paths:
            if (
                start == end
                and join(arcs, arcs) == arcs
                and not any(source == target and strict for source, target, strict in arcs)
            ):
                raise Rejected(f"{start}: the recursion need not end")


# -- reading a certificate ---------------------------------------------------

class Reader:
    """Reads and checks a certificate line by line.

    A term or tree line defines the next number; later lines refer to it.
    """

    def __init__(self):
        self.checker = Checker()
        self.terms = []
        self.trees = []
        self.declarations = 0
        self.finished = False

    @staticmethod
    def number(text):
        if not (text.isascii() and text.isdigit()):
            raise Rejected(f"malformed number {text!r}")
        return int(text)

    def term(self, text):
        number = self.number(text)
        if number >= len(self.terms):
            raise Rejected("a term is used before it is written")
        return self.terms[number]

    def tree(self, text):
        number = self.number(text)
        if number >= len(self.trees):
            raise Rejected("a case tree is used before it is written")
        return self.trees[number]

    def level(self, text):
        first, *rest = text.split(",")
        parts = []
        for piece in rest:
            position, colon, added = piece.partition(":")
            if not colon:
                raise Rejected(f"malformed level {text!r}")
            parts.append((self.number(position), self.number(added)))
        return level_tidy(self.number(first), parts)

    def pairs(self, words, size=2):
        if len(words) % size:
            raise Rejected("a line is cut short")
        return [words[start : start + size] for start in range(0, len(words), size)]

    def line(self, words):
        if self.finished:
            raise Rejected("text after the end")
        kind, words = words[0], words[1:]
        if kind == "v":
            (index,) = words
            self.terms.append(bound(self.number(index)))
        elif kind == "s":
            (level,) = words
            self.terms.append(sort(self.level(level)))
        elif kind == "c":
            self.terms.append(const(words[0], tuple(self.level(level) for level in words[1:])))
        elif kind == "f":
            name, index = words
            self.terms.append(field(name, self.number(index)))
        elif kind == "n":
            (value,) = words
            self.terms.append(nat(self.number(value)))
        elif kind in ("a", "l", "p"):
            left, right = words
            build = app if kind == "a" else lam if kind == "l" else pi
            self.terms.append(build(self.term(left), self.term(right)))
        elif kind == "leaf":
            (body,) = words
            self.trees.append(("leaf", self.term(body)))
        elif kind == "split":
            branches = {}
            for name, tree in self.pairs(words[1:]):
                if name in branches:
                    raise Rejected(f"two cases for {name}")
                branches[name] = self.tree(tree)
            self.trees.append(("split", self.number(words[0]), branches))
        elif kind == "with":
            rebinds = tuple(
                (self.number(position), self.term(term)) for position, term in self.pairs(words[3:])
            )
            self.trees.append(
                ("with", self.term(words[0]), self.term(words[1]), self.tree(words[2]), rebinds)
            )
        elif kind == "data":
            constructors = [(name, self.term(term)) for name, term in self.pairs(words[4:])]
            self.families(self.number(words[1]), self.number(words[2]), [(words[0], self.term(words[3]), constructors)])
        elif kind == "families":
            nlevels, nparams, words = self.number(words[0]), self.number(words[1]), words[2:]
            members = []
            while words:
                end = 3 + 2 * self.number(words[2])
                if len(words) < end:
                    raise Rejected("a constructor is missing")
                constructors = [(name, self.term(term)) for name, term in self.pairs(words[3:end])]
                members.append((words[0], self.term(words[1]), constructors))
                words = words[end:]
            self.families(nlevels, nparams, members)
        elif kind == "functions":
            members = [
                (name, self.number(arity), self.term(term), self.tree(tree))
                for name, arity, term, tree in self.pairs(words[1:], 4)
            ]
            nlevels = self.number(words[0])
            for _, _, term, tree in members:
                self.levels_within(term, nlevels)
                self.tree_levels_within(tree, nlevels)
            self.checker.declare_functions(nlevels, members)
            self.declarations += len(members)
        elif kind == "end":
            (count,) = words
            if self.number(count) != self.declarations:
                raise Rejected("the number of declarations is wrong")
            self.finished = True
        else:
            raise Rejected(f"unknown line {kind!r}")

    def families(self, nlevels, nparams, members):
        for _, kind, constructors in members:
            for term in [kind] + [term for _, term in constructors]:
                self.levels_within(term, nlevels)
        self.checker.declare_families(nlevels, nparams, members)
        self.declarations += len(members)

    def levels_within(self, term, count):
        """Every level parameter in ``term`` must be one of ``count``."""
        seen = set()
        waiting = [term]
        while waiting:
            node = waiting.pop()
            if node in seen:
                continue
            seen.add(node)
            levels = (node.a,) if node.tag == "sort" else node.b if node.tag == "const" else ()
            if any(position >= count for level in levels for position, _ in level[1]):
                raise Rejected("a level parameter is not declared")
            if node.tag in _BINARY:
                waiting.append(node.a)
                waiting.append(node.b)

    def tree_levels_within(self, tree, count):
        if tree[0] == "leaf":
            self.levels_within(tree[1], count)
        elif tree[0] == "split":
            for subtree in tree[2].values():
                self.tree_levels_within(subtree, count)
        else:
            self.levels_within(tree[1], count)
            self.levels_within(tree[2], count)
            for _, kind in tree[4]:
                self.levels_within(kind, count)
            self.tree_levels_within(tree[3], count)


def recheck(lines):
    """Check a certificate given as text lines; returns the :class:`Reader`."""
    reader = Reader()
    count = 0
    for count, line in enumerate(lines, 1):
        text = line.rstrip("\n")
        try:
            if count == 1:
                if text != HEADER:
                    raise Rejected("not a proof certificate")
            else:
                words = text.split(" ")
                if "" in words:
                    raise Rejected("malformed line")
                reader.line(words)
        except Rejected as error:
            raise Rejected(f"line {count}: {error}")
        except (ValueError, IndexError):
            raise Rejected(f"line {count}: malformed line")
        except RecursionError:
            raise Rejected(f"line {count}: the proof is nested too deeply")
    if not reader.finished:
        raise Rejected("the certificate has no end")
    return reader


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: python -m pcc.proof.recheck CERTIFICATE", file=sys.stderr)
        return 2
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 100000))
    try:
        with open(argv[0], encoding="utf-8") as handle:
            reader = recheck(handle)
    except OSError as error:
        print(f"{argv[0]}: cannot read: {os.strerror(error.errno)}", file=sys.stderr)
        return 1
    except Rejected as error:
        print(f"{argv[0]}: {error}", file=sys.stderr)
        return 1
    print(f"rechecked {reader.declarations} declarations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
