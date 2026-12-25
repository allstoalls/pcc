"""Per-frame Java exception ownership using the existing neutral return marks.

A pending slot owns one registered *handle*, not an object identity. Every
slot begins null and is disarmed when that owner moves or is dropped. A
landing captures its incoming owner before any other root is retired. Pending
slots are issued in evaluation order and cleared on every normal completion;
ordinary locals (including hidden loop owners) remain alive for an in-frame
handler. No new managed runtime operation or GC root is introduced here.
"""
from pcc.backend.self_backend_unwind import LANDING, SITE
from pcc.ir.compat import ir

from .source_object_runtime import I32, NULL, POINTER


def contains_handler(node):
    return node.kind == 'try' or (node.kind != 'lambda' and any(contains_handler(child) for child in node.children))


class CatchFrame:
    def __init__(self, lowerer):
        self.lowerer = lowerer
        self.function = lowerer.function
        self.exception = lowerer.entry_slot(POINTER, NULL)
        self.escape = self.function.append_basic_block('exception_escape')
        self.active = None
        self.pending_slots = []
        self.pending = {}  # actual active emitted SSA owner -> its entry slot
        self.cleanups = {}
        self.traps = {}
        self.number = 0

    def slot(self):
        slot = self.lowerer.entry_slot(POINTER, NULL)
        self.pending_slots.append(slot)
        return slot

    def acquire(self, value):
        if value not in self.pending:
            slot = self.slot()
            self.lowerer.builder.store(value, slot)
            self.pending[value] = slot
        return value

    def move(self, value, *, required=False):
        slot = self.pending.pop(value, None)
        if slot is None:
            if required:
                raise AssertionError('Java pending owner not acquired')
        else:
            self.lowerer.builder.store(NULL, slot)
        return value

    def move_to_join(self, value, slot):
        self.lowerer.builder.store(value, slot)
        self.move(value, required=True)

    def join(self, slot):
        value = self.lowerer.builder.load(slot)
        self.pending[value] = slot
        return value

    def target(self):
        return self.active if self.active is not None else self.escape

    def cleanup(self):
        target = self.target()
        if target not in self.cleanups:
            self.cleanups[target] = self.function.append_basic_block('exception_pending_cleanup')
        return self.cleanups[target]

    def call(self, function, arguments, builder):
        self.number += 1
        number = ir.Constant(I32, self.number)
        b = builder
        site = self.lowerer.runtime.external(SITE, ir.VoidType(), [I32])
        landing = self.lowerer.runtime.external(LANDING, POINTER, [I32])
        b.call(site, [number])
        result = b.call(function, arguments)
        owner = b.call(landing, [number])
        incoming = self.function.append_basic_block('exception_incoming')
        normal = self.function.append_basic_block('exception_normal')
        b.cbranch(b.icmp_unsigned('==', owner, NULL), normal, incoming)
        b.position_at_end(incoming)
        b.store(owner, self.exception)
        b.branch(self.cleanup())
        b.position_at_end(normal)
        return result

    def raise_nonnull(self, value):
        b = self.lowerer.builder
        b.store(value, self.exception)
        self.move(value, required=True)
        b.branch(self.cleanup())

    def bind(self, value, slot):
        """Publish the catch owner, disarm delivery, and only then retire old."""
        b = self.lowerer.builder
        previous = b.load(slot)
        b.store(value, slot)
        b.store(NULL, self.exception)
        self.lowerer.runtime.drop(b, previous)

    def drop_slots(self, slots):
        b = self.lowerer.builder
        for slot in reversed(slots):
            value = b.load(slot)
            b.store(NULL, slot)
            self.lowerer.runtime.drop(b, value)

    def finish(self):
        # Late materialization knows the complete entry-slot inventory. A
        # future acquisition has its initialized null slot; it owns nothing.
        if self.pending:
            raise AssertionError('Java expression left a pending owner on a normal path')
        lowerer = self.lowerer
        b = lowerer.builder
        saved = b.block
        for target, block in self.cleanups.items():
            b.position_at_end(block)
            self.drop_slots(self.pending_slots)
            b.branch(target)
        b.position_at_end(self.escape)
        self.drop_slots(lowerer.owned_slots)
        value = b.load(self.exception)
        b.store(NULL, self.exception)
        lowerer.resume_throw(value)
        b.position_at_end(saved)


class InitializerBoundary:
    """Conservative exact call graph for catch-reachable initialization guards.

    Dynamic targets come from the final actual instantiated class tables (all
    entries of the selector, not a guessed implementation). Until failed
    class initialization publishes the failed state and wraps the exception,
    an enclosing Java handler must not be admitted across a guard whose own
    transitive body can initiate a language throw. This rejects unknown guard
    effects, never converts an actual exception into a different result.
    """
    def __init__(self):
        self.edges = {}
        self.protected = []
        self.selectors = {}
        self.throws = set()

    def virtual(self, function, selector):
        self.selectors[function] = selector
        return function

    def record(self, caller, function, handler, token):
        edge = (True, self.selectors[function]) if function in self.selectors else (False, function)
        self.edges.setdefault(caller, []).append(edge)
        if handler is not None:
            self.protected.append((edge, token))

    def verify(self, lowerer):
        virtual = {}
        for entries in lowerer.runtime.entries.values():
            for index, function in entries.items():
                virtual.setdefault(index, set()).add(function)
        guards = set(lowerer.initializers.values())

        def targets(edge):
            indirect, value = edge
            if indirect:
                return tuple(virtual.get(value, ()))
            return (value,) if isinstance(value, ir.Function) else ()

        def closure(seeds):
            seen, pending = set(), list(seeds)
            unknown = not pending
            while pending:
                function = pending.pop()
                if function in seen:
                    continue
                seen.add(function)
                for edge in self.edges.get(function, ()):
                    next_targets = targets(edge)
                    if not next_targets:
                        unknown = True
                    pending.extend(next_targets)
            return seen, unknown

        unsafe = set()
        for guard in guards:
            reached, unknown = closure([guard])
            if unknown or reached & self.throws:
                unsafe.add(guard)
        for edge, token in self.protected:
            reached, unknown = closure(targets(edge))
            if unknown or reached & unsafe:
                token.error('catch across an unresolved or potentially throwing class initializer requires failed-state wrapping',
                            code='java.unsupported.runtime-statements')
