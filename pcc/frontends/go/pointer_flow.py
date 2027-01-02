"""Nullable direct-call pointers: source guards, real CFG edges, no runtime.

This domain is not a Rust loan/move lattice. Facts describe possible nullness
and conservative pointee lifetimes, never exclusivity, pointee values or IR
attributes. Parameters start nullable regardless of any observed caller. The
whole supplied source call closure must be non-retaining before IR construction.
"""
from collections import deque
from dataclasses import dataclass, field

from pcc.frontends.go.diagnostics import UnsupportedGo
from pcc.frontends.go.branches import walk
from pcc.frontends.go.records import underlying
from pcc.frontends.go.types import (
    ArrayType, PointerType, Results, SliceType, is_float, is_integer, is_pointer, is_string, result_types,
)


NIL, NONNULL, UNKNOWN = 1, 2, 3


@dataclass(frozen=True)
class CallLifetime:
    """An incoming pointee is live for this activation, not forever/global."""
    function: str


@dataclass(frozen=True)
class LocalLifetime:
    function: str
    symbol: object
    depth: int


@dataclass(frozen=True)
class StaticLifetime:
    symbol: object


@dataclass(frozen=True)
class SavedPointer:
    """Analysis-only switch temporary; never an alias to a pointer slot."""
    expression: int


@dataclass(frozen=True)
class PointerFact:
    nulls: int
    lifetimes: frozenset = frozenset()


NULL = PointerFact(NIL)
UNPROVEN = PointerFact(UNKNOWN)


def static_scalar_field_fact(place):
    """A direct scalar field path rooted in ordinary package storage.

    This proof is about the pointee, not permission to store its pointer in an
    aggregate. Dynamic indices, indirect places and runtime-owned linknames
    are excluded here even if another analysis can prove a particular use.
    """
    if place.kind != "field" or not (
        underlying(place.type) == "bool" or is_integer(place.type) or is_float(place.type)
    ):
        return None
    while place.kind == "field":
        place = place.args[0]
    if place.kind not in ("name", "selector"):
        return None
    base = place.symbol
    if base is None or not base.package_variable or base.linkname is not None:
        return None
    return PointerFact(NONNULL, frozenset({StaticLifetime(base)}))


def pointer(dtype):
    return is_pointer(dtype)


def region_symbol(symbol):
    """Whether a variable's fact is a pointer fact: a pointer, or a slice that
    only borrows its storage (unsafe.Slice)."""
    return pointer(symbol.type) or symbol.borrowed_slice


def join(states):
    """Union possible values; None is unreachable, not a reachable empty map."""
    states = [state for state in states if state is not None]
    if not states:
        return None
    result = dict(states[0])
    for state in states[1:]:
        for symbol in result.keys() | state.keys():
            left, right = result.get(symbol, UNPROVEN), state.get(symbol, UNPROVEN)
            result[symbol] = PointerFact(left.nulls | right.nulls,
                                         left.lifetimes | right.lifetimes)
    return result


@dataclass
class Node:
    kind: str
    value: object = None
    edges: list = field(default_factory=list)
    saved: frozenset = frozenset()


class Graph:
    """Go control edges, including labels, backedges and dispatch/fallthrough."""
    def __init__(self, function):
        self.nodes = []
        self.labels = {id(statement): self.add('jump')
                       for statement in walk(function.body) if statement.kind == 'label'}
        self.branch_targets = {}
        done = self.add('exit')
        self.entry = self.sequence(function.body, done)

    def add(self, kind, value=None, edges=(), saved=frozenset()):
        self.nodes.append(Node(kind, value, list(edges), saved))
        return len(self.nodes) - 1

    def sequence(self, statements, following, breaking=None, continuing=None, falling=None):
        for statement in reversed(statements):
            following = self.statement(statement, following, breaking, continuing, falling)
        return following

    def statement(self, statement, following, breaking, continuing, falling):
        kind = statement.kind
        if kind == 'empty':
            return following
        if kind == 'label':
            anchor = self.labels[id(statement)]
            self.nodes[anchor].edges = [
                self.sequence(statement.body, following, breaking, continuing, falling)]
            return anchor
        if kind == 'goto':
            return self.add('jump', edges=[self.labels[id(statement.control_target)]])
        if kind == 'block':
            return self.sequence(statement.body, following, breaking, continuing, falling)
        if kind in ('break', 'continue', 'fallthrough'):
            target = (falling if kind == 'fallthrough' else
                      self.branch_targets[id(statement.control_target)][kind == 'continue'])
            assert target is not None, 'Sema must resolve legal control targets'
            return self.add('jump', edges=[target])
        if (kind == 'return' or
                kind == 'expression' and statement.exprs[0].kind == 'builtin_io'
                and statement.exprs[0].value == 'panic'):
            # A real terminal panic has no normal successor. Its argument
            # effects are still evaluated; later edges cannot resurrect it.
            return self.add('action', statement)
        if kind == 'if':
            yes = self.sequence(statement.body, following, breaking, continuing, falling)
            no = self.sequence(statement.otherwise or [], following, breaking, continuing, falling)
            entry = self.add('condition', statement.exprs[0], [yes, no])
            return (self.statement(statement.init, entry, breaking, continuing, falling)
                    if statement.init is not None else entry)
        if kind == 'for':
            header = self.add('jump')
            post = (self.statement(statement.post, header, following, header, falling)
                    if statement.post is not None else header)
            self.branch_targets[id(statement)] = following, post
            body = self.sequence(statement.body, post, following, post, falling)
            if statement.exprs:
                self.nodes[header] = Node('condition', statement.exprs[0], [body, following])
            else:
                self.nodes[header].edges = [body]
            return (self.statement(statement.init, header, breaking, continuing, falling)
                    if statement.init is not None else header)
        if kind == 'range':
            # A statically empty array/integer/string range has no body edge.
            # Dynamic bounds preserve both edges, including zero iterations;
            # do not infer nonnil facts from an unknown trip count.
            ranged = statement.exprs[0]
            dtype = underlying(ranged.type)
            pointer_range = isinstance(dtype, PointerType)
            if pointer_range:
                dtype = underlying(dtype.element)
            if isinstance(dtype, ArrayType):
                has_body = dtype.count > 0
            elif is_string(ranged.type):
                has_body = ranged.constant is None or bool(ranged.constant)
            else:
                has_body = ranged.constant is None or ranged.constant > 0
            header = self.add('range_check', has_body)
            self.branch_targets[id(statement)] = following, header
            body = self.sequence(statement.body, header, following, header, falling)
            if statement.init is not None:
                body = self.statement(statement.init, body, following, header, falling)
            self.nodes[header].edges = [body, following]
            uses_element = len(statement.targets) == 2 and not (
                statement.targets[-1].kind == 'name' and statement.targets[-1].value == '_')
            # Check the captured pointer once, before iteration assignments or
            # body rebinding. Its pointee outlives this loop by the existing
            # lexical/call-duration proof. An empty pointer range never loads
            # an element (unlike evaluating an explicit array dereference).
            entry_kind = 'range_pointer' if pointer_range and has_body and uses_element else 'evaluate'
            return (self.add(entry_kind, ranged, [header])
                    if statement.evaluate_range else header)
        if kind == 'switch':
            self.branch_targets[id(statement)] = following, None
            bodies = [self.add('jump') for _ in statement.cases]
            for index, clause in enumerate(statement.cases):
                fall = bodies[index + 1] if index + 1 < len(bodies) else None
                self.nodes[bodies[index]].edges = [
                    self.sequence(clause.body, following, following, continuing, fall)]
            dispatch = next((body for clause, body in zip(statement.cases, bodies)
                             if clause.kind == 'default'), following)
            selector = statement.exprs[0]
            # A selector is evaluated exactly once; later comparisons use the
            # saved value. This is an evaluation marker, never a cached proof.
            saved = frozenset({id(selector)})
            for clause, body in reversed(list(zip(statement.cases, bodies))):
                for comparison in reversed(clause.exprs):
                    dispatch = self.add('condition', comparison, [body, dispatch], saved)
            entry = self.add('switch_selector', selector, [dispatch])
            return (self.statement(statement.init, entry, breaking, continuing, falling)
                    if statement.init is not None else entry)
        return self.add('action', statement, [following])


class PointerFlow:
    def __init__(self, function, callees, *, unsafe_strings=False, addressed=frozenset()):
        self.function = function
        self.callees = callees
        # Every string is immutable process storage except one unsafe.String
        # makes over other storage. Only a function that calls it needs the
        # string rules below, and the set of variables whose address it takes.
        self.unsafe_strings = unsafe_strings
        self.addressed = addressed
        self.graph = Graph(function)
        self.owner = function.abi_symbol
        self.incoming = {symbol: CallLifetime(self.owner) for symbol in function.parameters
                         if pointer(symbol.type)}

    def analyze(self):
        entry = {symbol: (PointerFact(UNKNOWN, frozenset({self.incoming[symbol]}))
                          if symbol in self.incoming else UNPROVEN)
                 for symbol in self.function.locals if region_symbol(symbol)}
        states = [None] * len(self.graph.nodes)
        states[self.graph.entry] = entry
        pending = deque([self.graph.entry])
        queued = {self.graph.entry}
        # Solve first, diagnose only final reachable states. Loop transient
        # states cannot be treated as proofs or cause premature acceptance.
        while pending:
            index = pending.popleft()
            queued.remove(index)
            node = self.graph.nodes[index]
            for target, state in self.transfer(node, states[index], check=False):
                merged = join([states[target], state])
                if merged != states[target]:
                    states[target] = merged
                    if target not in queued:
                        pending.append(target)
                        queued.add(target)
        for node, state in zip(self.graph.nodes, states):
            if state is not None:
                self.transfer(node, state, check=True)

    def require_live(self, fact, token):
        if not fact.lifetimes:
            raise UnsupportedGo(token, 'go.unsupported.pointer-escape',
                                'pointer has no proven live source region')
        for lifetime in fact.lifetimes:
            if isinstance(lifetime, (CallLifetime, LocalLifetime)) and lifetime.function != self.owner:
                raise UnsupportedGo(token, 'go.unsupported.pointer-escape',
                                    'pointer lifetime does not belong to this activation')

    def require_nonnull(self, fact, token):
        if fact.nulls != NONNULL:
            raise UnsupportedGo(token, 'go.unsupported.pointer-nil',
                                'source control flow does not prove this evaluated indirection nonnil')
        self.require_live(fact, token)

    def string_region(self, expr, state):
        """Where the bytes of a string live; empty for static storage."""
        if not self.unsafe_strings or expr.constant is not None:
            return frozenset()
        if (expr.kind == 'call' and expr.symbol is not None and expr.symbol.library_binding is not None
                and expr.symbol.library_binding.borrows_first):
            # Every string in a cut result, including a result tuple, borrows
            # the first operand. The separator is dead after the call.
            return self.string_region(expr.args[0], state)
        if not is_string(expr.type):
            return frozenset()
        if expr.kind == 'owned_text':
            return frozenset({CallLifetime(self.owner)})
        if expr.kind == 'unsafe_string':
            fact = self.evaluate(expr.args[0], state, False)
            return frozenset(item for item in fact.lifetimes if not isinstance(item, StaticLifetime))
        if expr.kind in ('name', 'selector'):
            return state.get(expr.symbol, UNPROVEN).lifetimes
        if expr.kind == 'minmax':
            return frozenset().union(*[self.string_region(item, state) for item in expr.args])
        if expr.kind == 'call' and expr.symbol is None or expr.kind in ('string_slice', 'checked_string_slice'):
            return self.string_region(expr.args[0], state)
        # Calls return, and memory holds, only strings over static storage.
        return frozenset()

    def require_static_string(self, expr, state):
        if self.string_region(expr, state):
            raise UnsupportedGo(expr.token, 'go.unsupported.pointer-escape',
                                'a string backed by the current call or frame may only be kept in a local variable')

    def string_sources(self, statement, values):
        """All string results of a multi-valued cut share one source region."""
        if len(statement.exprs) == len(values):
            return statement.exprs
        return [statement.exprs[0]] * len(values) if statement.exprs else [None] * len(values)

    def store_string(self, state, symbol, expr, before, check):
        region = self.string_region(expr, before) if expr is not None else frozenset()
        if check and region:
            if symbol.package_variable or symbol in self.addressed:
                self.require_static_string(expr, before)
            self.require_region(region, symbol)
        state[symbol] = PointerFact(UNKNOWN, region)

    def require_region(self, lifetimes, symbol):
        for lifetime in lifetimes:
            if isinstance(lifetime, LocalLifetime) and lifetime.depth > symbol.depth:
                raise UnsupportedGo(symbol.token, 'go.unsupported.pointer-escape',
                                    'pointer may outlive its lexical storage region')
            if isinstance(lifetime, CallLifetime) and symbol.depth < 1:
                raise UnsupportedGo(symbol.token, 'go.unsupported.pointer-escape',
                                    'incoming pointer cannot outlive its current call')

    def store(self, state, symbol, fact, check):
        if check and fact.nulls & NONNULL:
            self.require_live(fact, symbol.token)
            self.require_region(fact.lifetimes, symbol)
        state[symbol] = fact

    def unsafe_value(self, expr, state, check, saved):
        """The fact of a pointer or borrowed slice made by package unsafe."""
        facts = [self.evaluate(argument, state, check, saved) for argument in expr.args]
        source = facts[0]
        if expr.kind == 'unsafe_string_data':
            # The data pointer of an empty string may be nil.
            text = expr.args[0]
            region = self.string_region(text, state) or frozenset({StaticLifetime('string')})
            return PointerFact(NONNULL if text.constant else UNKNOWN, region)
        if expr.kind == 'unsafe_add':
            # The result points into the same object, which nil does not name.
            if check:
                self.require_nonnull(source, expr.token)
            return PointerFact(NONNULL, source.lifetimes)
        if check and source.nulls & NONNULL:
            self.require_live(source, expr.token)
        return source if expr.kind != 'unsafe_string' else UNPROVEN

    def address(self, expr, state, check, saved=frozenset()):
        if expr.kind == 'dereference':
            value = self.evaluate(expr.args[0], state, check, saved)
            if check:
                self.require_nonnull(value, expr.token)
            return PointerFact(NONNULL, value.lifetimes)
        if expr.kind in ('name', 'selector'):
            symbol = expr.symbol
            lifetime = (StaticLifetime(symbol) if symbol.package_variable else
                        LocalLifetime(self.owner, symbol, symbol.depth))
            return PointerFact(NONNULL, frozenset({lifetime}))
        if expr.kind == 'field':
            fact = static_scalar_field_fact(expr)
            return fact if fact is not None else self.address(expr.args[0], state, check, saved)
        if expr.kind == 'static_catalog_index':
            base, index = expr.args
            self.evaluate(index, state, check, saved)
            return PointerFact(NONNULL, frozenset({StaticLifetime(base.symbol)}))
        if expr.kind == 'index':
            base, index = expr.args
            if base.addressable:
                fact = self.address(base, state, check, saved)
            else:
                self.evaluate(base, state, check, saved)
                fact = UNPROVEN  # Such an array temporary is not source-addressable.
            self.evaluate(index, state, check, saved)
            return fact
        if expr.kind == 'slice_index':
            # The bounds check leaves only elements of a nonnil slice.
            span = self.evaluate(expr.args[0], state, check, saved)
            self.evaluate(expr.args[1], state, check, saved)
            return PointerFact(NONNULL, span.lifetimes)
        raise AssertionError('unrecognized typed Go address: ' + expr.kind)

    def evaluate(self, expr, state, check, saved=frozenset()):
        if state is None:
            return UNPROVEN
        if id(expr) in saved:
            # Preserve the captured pointer fact, including an address-valued
            # selector. Do not revisit its index/call/dereference operations.
            # Compound targets and non-pointer switches keep their old path.
            return state.get(SavedPointer(id(expr)), self.pointer_value(expr, state))
        kind = expr.kind
        if kind == 'nil':
            return NULL
        if kind == 'static_catalog_feature':
            return PointerFact(NONNULL, frozenset(StaticLifetime(symbol) for symbol in expr.catalog_pointees))
        if kind == 'address':
            return self.address(expr.args[0], state, check, saved)
        if kind == 'buffer_copy':
            for arg in expr.args:
                fact = self.evaluate(arg, state, check, saved)
                if check and arg.borrowed_slice and fact.nulls & NONNULL:
                    self.require_live(fact, arg.token)
            return UNPROVEN
        if kind == 'library_array_bytes':
            array = expr.args[0]
            if array.addressable:
                return self.address(array, state, check, saved)
            # A composite literal has a private slot in this function's frame.
            self.evaluate(array, state, check, saved)
            return PointerFact(NONNULL, frozenset({LocalLifetime(self.owner, id(array), 0)}))
        if kind == 'library_string_bytes':
            text = expr.args[0]
            self.evaluate(text, state, check, saved)
            # Retain unsafe.String's original region. An ordinary string has
            # process-lifetime backing. Neither may escape the read-only call.
            regions = self.string_region(text, state) or frozenset({StaticLifetime(id(text))})
            return PointerFact(UNKNOWN, regions)
        if kind == 'dereference':
            self.address(expr, state, check, saved)
            return UNPROVEN
        if kind in ('array', 'struct'):
            for item in expr.args:
                self.evaluate(item, state, check, saved)
                if check:
                    self.require_static_string(item, state)
            return UNPROVEN
        if kind.startswith('unsafe_'):
            return self.unsafe_value(expr, state, check, saved)
        if expr.constant is not None:
            # In particular constant array len/cap does not evaluate its
            # operand. Do not manufacture a nonnull fact for that operand.
            return UNPROVEN
        if kind == 'binary' and expr.value in ('&&', '||'):
            self.branches(expr, state, check, saved)
            return UNPROVEN
        if kind == 'indirect_call':
            # Sema admits scalar/code-pointer transport only. Evaluate every
            # argument (and the callee) with its normal lexical pointer checks.
            self.evaluate(expr.callee, state, check, saved)
            for argument in expr.args:
                self.evaluate(argument, state, check, saved)
                if check:
                    self.require_static_string(argument, state)
            return UNPROVEN
        if kind == 'call':
            receiver = ([(expr.receiver, self.evaluate(expr.receiver, state, check, saved))]
                        if expr.receiver is not None else [])
            arguments = [self.evaluate(arg, state, check, saved) for arg in expr.args]
            if expr.indirect_receiver and check:
                self.require_nonnull(arguments[0], expr.token)
            if expr.unsafe_base is not None:
                # unsafe.Pointer(uintptr(p) + offset) still refers to p's
                # storage. The operands were evaluated above, exactly once.
                base = self.evaluate(expr.unsafe_base, state, False, saved)
                if check:
                    self.require_nonnull(base, expr.token)
                return PointerFact(NONNULL, base.lifetimes)
            if expr.symbol is None:
                return arguments[0] if pointer(expr.type) else UNPROVEN
            if check:
                target = self.callees.get(expr.symbol.abi_symbol)
                if target is not expr.symbol:
                    raise UnsupportedGo(expr.token, 'go.unsupported.pointer-signatures',
                                        'call target lacks a checked original-source non-retention contract')
                for argument, fact in [*receiver, *zip(expr.args, arguments)]:
                    if (pointer(argument.type) or argument.borrowed_slice) and fact.nulls & NONNULL:
                        self.require_live(fact, argument.token)
                    # Library views propagate the input region above. A user
                    # function could save a descriptor after the owner dies.
                    if expr.symbol.library_binding is None:
                        self.require_static_string(argument, state)
            if expr.symbol.library_binding is not None and expr.symbol.library_binding.borrows_bytes:
                return arguments[0]
            return UNPROVEN  # Pointer results are not admitted.
        if kind == 'field':
            if expr.addressable:
                self.address(expr, state, check, saved)
            else:
                self.evaluate(expr.args[0], state, check, saved)
            return UNPROVEN
        if kind in ('name', 'selector'):
            return self.pointer_value(expr, state)
        if kind == 'slice_index' or kind == 'index' and not isinstance(underlying(expr.args[0].type), str):
            self.address(expr, state, check, saved)
            return UNPROVEN
        if kind == 'slice_view':
            span = self.evaluate(expr.args[0], state, check, saved)
            for bound in expr.args[1:]:
                self.evaluate(bound, state, check, saved)
            return span
        for argument in expr.args:
            self.evaluate(argument, state, check, saved)
        return UNPROVEN

    def pointer_value(self, expr, state):
        if expr.kind == 'nil':
            return NULL
        if expr.kind in ('name', 'selector') and (pointer(expr.type) or expr.borrowed_slice):
            return state.get(expr.symbol, UNPROVEN)
        if expr.kind == 'name' and getattr(expr.symbol, 'variadic_formal', False):
            # The caller keeps the packed arguments for the whole call.
            return PointerFact(UNKNOWN, frozenset({CallLifetime(self.owner)}))
        if expr.kind == 'call' and expr.symbol is None and pointer(expr.type) and expr.unsafe_base is None:
            return self.pointer_value(expr.args[0], state)
        return UNPROVEN

    def refined(self, state, expr, nulls):
        while expr.kind == 'call' and expr.symbol is None and pointer(expr.type):
            expr = expr.args[0]
        if expr.kind == 'nil':
            return dict(state) if nulls & NIL else None
        if expr.kind == 'address':
            return dict(state) if nulls & NONNULL else None
        if expr.kind not in ('name', 'selector') or not pointer(expr.type):
            return dict(state)
        fact = state.get(expr.symbol, UNPROVEN)
        intersection = fact.nulls & nulls
        if not intersection:
            return None
        result = dict(state)
        result[expr.symbol] = PointerFact(intersection,
                                         fact.lifetimes if intersection & NONNULL else frozenset())
        return result

    def branches(self, expr, state, check, saved=frozenset()):
        if state is None:
            return None, None
        if id(expr) in saved:
            check = False  # Saved selector value; no repeated evaluated operation.
        if expr.constant is not None:
            self.evaluate(expr, state, check, saved)
            return (dict(state), None) if bool(expr.constant) else (None, dict(state))
        if (expr.kind == 'call' and expr.symbol is None and len(expr.args) == 1
                and underlying(expr.type) in ('bool', 'untyped bool')
                and underlying(expr.args[0].type) in ('bool', 'untyped bool')):
            # A semantic bool-to-bool conversion preserves truth. This does
            # not recognize user functions by name or infer a callee predicate.
            return self.branches(expr.args[0], state, check, saved)
        if expr.kind == 'unary' and expr.value == '!':
            yes, no = self.branches(expr.args[0], state, check, saved)
            return no, yes
        if expr.kind == 'binary':
            left, right = expr.args
            if expr.value == '&&':
                yes, no = self.branches(left, state, check, saved)
                right_yes, right_no = self.branches(right, yes, check, saved)
                return right_yes, join([no, right_no])
            if expr.value == '||':
                yes, no = self.branches(left, state, check, saved)
                right_yes, right_no = self.branches(right, no, check, saved)
                return join([yes, right_yes]), right_no
            if expr.value in ('==', '!='):
                # Boolean switch selectors are snapshots; nil tests depend
                # only on pointer bindings, which checked calls cannot rebind.
                for value, constant in ((left, right), (right, left)):
                    if constant.type in ('bool', 'untyped bool') and constant.constant is not None:
                        yes, no = self.branches(value, state, check, saved)
                        return (yes, no) if bool(constant.constant) == (expr.value == '==') else (no, yes)
                left_fact = self.evaluate(left, state, check, saved)
                right_fact = self.evaluate(right, state, check, saved)
                # Typed nil conversions and a binding proven nil are ordinary
                # nil operands too; equality never assumes distinct pointers.
                value = right if left_fact.nulls == NIL else left if right_fact.nulls == NIL else None
                if value is not None and pointer(value.type):
                    equal = self.refined(state, value, NIL)
                    unequal = self.refined(state, value, NONNULL)
                    return (equal, unequal) if expr.value == '==' else (unequal, equal)
                if pointer(left.type) and pointer(right.type):
                    # Equality to a known live pointer proves nonnil, not a
                    # distinct allocation or a stronger lifetime. This also
                    # covers pointer switch cases such as `case &value:`.
                    # Inequality conveys no nonnil fact: nil != &value.
                    equal = dict(state)
                    if left_fact.nulls == NONNULL:
                        equal = self.refined(equal, right, NONNULL)
                    if equal is not None and right_fact.nulls == NONNULL:
                        equal = self.refined(equal, left, NONNULL)
                    unequal = dict(state)
                    return (equal, unequal) if expr.value == '==' else (unequal, equal)
                return dict(state), dict(state)
        self.evaluate(expr, state, check, saved)
        return dict(state), dict(state)

    def values(self, expressions, state, check, saved=frozenset()):
        values = [self.evaluate(expr, state, check, saved) for expr in expressions]
        if len(expressions) == 1 and isinstance(expressions[0].type, Results):
            return [values[0] if isinstance(t, SliceType) else UNPROVEN for t in expressions[0].type.elements]
        return values

    def action(self, statement, state, check):
        kind = statement.kind
        result = dict(state)
        if kind == 'const':
            return result
        if kind == '=':
            # Both assignment phases matter. All destination addresses use
            # PRE-store facts, then all RHS values are captured, then stores
            # happen left-to-right (including duplicate pointer targets).
            for target in statement.targets:
                if target.kind == 'managed_scalar_index':
                    # The finite managed-byte store proof retains the owner;
                    # only scalar operands are evaluated here. No raw region
                    # or source-addressable pointer is created. The managed
                    # lowerer resolves the payload after scalar evaluation.
                    proof = self.function.scalar_slice_consumer_proof
                    if (proof is None or proof.element != 'uint8'
                            or target.type != 'uint8' or len(statement.targets) != 1
                            or len(statement.exprs) != 1 or len(target.args) != 2):
                        raise UnsupportedGo(target.token, 'go.unsupported.pointer-storage',
                                            'managed index store has no exclusive byte owner proof')
                    self.evaluate(target, state, check)
                elif not (target.kind == 'name' and target.value == '_'):
                    self.address(target, state, check)
            values = self.values(statement.exprs, state, check)
            strings = self.string_sources(statement, values)
            for target, fact, source in zip(statement.targets, values, strings):
                if target.kind == 'name' and target.value == '_':
                    continue
                if pointer(target.type) or target.borrowed_slice:
                    self.store(result, target.symbol, fact, check)
                elif self.unsafe_strings and is_string(target.type):
                    if target.kind == 'name':
                        self.store_string(result, target.symbol, source, state, check)
                    elif check and source is not None:
                        self.require_static_string(source, state)
            return result
        if kind in ('var', ':='):
            values = self.values(statement.exprs, state, check)
            for index, symbol in enumerate(statement.symbols):
                if symbol.token.text == '_':
                    continue
                if region_symbol(symbol):
                    self.store(result, symbol, values[index] if values else NULL, check)
                elif self.unsafe_strings and is_string(symbol.type):
                    source = self.string_sources(statement, values)[index] if values else None
                    self.store_string(result, symbol, source, state, check)
            return result
        if kind in ('++', '--', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '&^=', '<<=', '>>='):
            target = statement.targets[0]
            self.address(target, state, check)
            self.evaluate(statement.exprs[0], state, check, frozenset({id(target)}))
            return result
        for expression in statement.exprs:
            self.evaluate(expression, state, check)
        if kind == 'return' and check and self.unsafe_strings:
            for expression in statement.exprs:
                self.require_static_string(expression, state)
            for symbol in self.function.result_symbols if not statement.exprs else ():
                if state.get(symbol, UNPROVEN).lifetimes and is_string(symbol.type):
                    raise UnsupportedGo(statement.token, 'go.unsupported.pointer-escape',
                                        'result ' + symbol.token.text + ' holds a string over call or frame storage')
        return result

    def transfer(self, node, state, check):
        if state is None:
            return []
        if node.kind == 'condition':
            yes, no = self.branches(node.value, state, check, node.saved)
            return [(node.edges[0], yes), (node.edges[1], no)]
        if node.kind == 'range_check':
            return [(node.edges[0], dict(state) if node.value else None),
                    (node.edges[1], dict(state))]
        if node.kind in ('evaluate', 'range_pointer', 'switch_selector'):
            fact = self.evaluate(node.value, state, check)
            if node.kind == 'range_pointer' and check:
                self.require_nonnull(fact, node.value.token)
            if node.kind == 'switch_selector' and pointer(node.value.type):
                state = dict(state)
                state[SavedPointer(id(node.value))] = fact
        if node.kind == 'action':
            state = self.action(node.value, state, check)
        return [(edge, state) for edge in node.edges]


def validate_pointer_flow(program):
    """Close the source call graph, then validate every body independently.

    Sema already rejects pointer results/aggregate fields/pointees/package
    storage, captures, unsafe operations and unknown/indirect calls. Those
    restrictions are the structural non-retention proof, not inferred LLVM
    attributes. Recursive source calls retain no pointer beyond the call stack.
    """
    callees = {function.abi_symbol: function for function in program.functions}
    assert len(callees) == len(program.functions), 'duplicate owned Go ABI symbol'
    for function in program.functions:
        if any(pointer(dtype) for dtype in result_types(function.result)):
            raise UnsupportedGo(function.token, 'go.unsupported.pointer-signatures',
                                'pointer results have no non-retention contract')
    # Close ALL source call edges, even in an unreachable block. A body cannot
    # advertise non-retention by relying on a missing or unchecked callee.
    def expressions(statement):
        yield from statement.exprs
        yield from statement.targets
        for nested in [statement.init, statement.post]:
            if nested is not None:
                yield from expressions(nested)
        for nested in statement.body + (statement.otherwise or []) + statement.cases:
            yield from expressions(nested)

    unsafe_strings, addressed = set(), {}
    for function in program.functions:
        pending = [expr for statement in function.body for expr in expressions(statement)]
        seen = set()
        while pending:
            expr = pending.pop()
            if id(expr) in seen:
                continue
            seen.add(id(expr))
            pending.extend(expr.args)
            if expr.receiver is not None:
                pending.append(expr.receiver)
            if expr.kind == 'indirect_call':
                pending.append(expr.callee)
            if expr.kind in ('unsafe_string', 'owned_text'):
                unsafe_strings.add(function.abi_symbol)
            if expr.kind == 'address':
                place = expr.args[0]
                while place.kind in ('field', 'index'):
                    place = place.args[0]
                if place.kind == 'name':
                    addressed.setdefault(function.abi_symbol, set()).add(place.symbol)
            if expr.kind in ('call', 'function_ref') and expr.symbol is not None:
                if callees.get(expr.symbol.abi_symbol) is not expr.symbol:
                    raise UnsupportedGo(expr.token, 'go.unsupported.pointer-signatures',
                                        'call target lacks a checked original-source non-retention contract')
    for function in program.functions:
        PointerFlow(function, callees, unsafe_strings=function.abi_symbol in unsafe_strings,
                    addressed=addressed.get(function.abi_symbol, frozenset())).analyze()
