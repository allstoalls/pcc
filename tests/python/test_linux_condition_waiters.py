"""The Linux condition variable in every order of its atomic steps.

The functions run from the runtime's own source: each atomic operation, each
futex call and each ``sched_yield`` is one step of its thread, and the search
takes every order of the steps of all threads. Atomic operations that are
sequentially consistent, or that a mutex orders, take effect in such an order.
"""

import ast
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_linux_threads.py"
FUNCTIONS = {"mutex_trylock", "mutex_lock", "mutex_unlock", "cond_wait", "_cond_sleep", "_cond_wake", "cond_signal",
             "cond_broadcast", "cond_destroy"}
STEPS = {"atomic_load_i32", "atomic_store_i32", "atomic_cas_i32", "atomic_rmw_i32", "futex", "sched_yield"}
CONDITION, MUTEX = 100, 200
FUTEX_WAIT, FUTEX_WAKE = 128, 129


class _Steps(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        node.decorator_list, node.returns = [], None
        for argument in node.args.args:
            argument.annotation = None
        # A function without a step is a generator too.
        node.body.insert(0, ast.parse("if False: yield").body[0])
        return node

    def visit_AnnAssign(self, node):
        self.generic_visit(node)
        return ast.Assign(targets=[node.target], value=node.value)

    def visit_Call(self, node):
        self.generic_visit(node)
        name = node.func.id
        if name in STEPS:
            return ast.Yield(ast.Tuple([ast.Constant(name), *node.args], ast.Load()))
        if name in FUNCTIONS:
            return ast.YieldFrom(node)
        return node


def _load(change=None):
    source = SOURCE.read_text(encoding="utf-8")
    if change is not None:
        assert source.count(change[0]) == 1
        source = source.replace(*change)
    tree = ast.parse(source)
    kept = [node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name in FUNCTIONS
            or isinstance(node, ast.Assign) and node.targets[0].id == "_COND_WAITERS"]
    module = ast.fix_missing_locations(ast.Module([_Steps().visit(node) for node in kept], []))
    namespace = {"null": lambda: 0}
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace


class _World:
    """The shared words and the threads after the steps in ``order``."""

    def __init__(self, programs, order):
        self.words = {}
        self.sleeping = {}  # thread -> the word that it sleeps on
        self.threads = [program(self) for program in programs]
        self.pending = [next(thread, None) for thread in self.threads]
        for index in order:
            self.step(index)

    def ready(self):
        return [index for index, step in enumerate(self.pending) if step is not None and index not in self.sleeping]

    def key(self):
        """What the rest of the run depends on: the words, who sleeps, and
        each thread's place in each of its functions with their variables."""
        places = []
        for thread in self.threads:
            place = []
            while thread is not None and thread.gi_frame is not None:
                variables = {name: value for name, value in thread.gi_frame.f_locals.items() if isinstance(value, int)}
                place.append((thread.gi_code.co_name, thread.gi_frame.f_lasti, *sorted(variables.items())))
                thread = thread.gi_yieldfrom
            places.append(tuple(place))
        return tuple(sorted(self.words.items())), tuple(sorted(self.sleeping.items())), tuple(places)

    def advance(self, index, answer):
        try:
            self.pending[index] = self.threads[index].send(answer)
        except StopIteration:
            self.pending[index] = None

    def step(self, index):
        name, *operands = self.pending[index]
        if name == "sched_yield":
            return self.advance(index, 0)
        if name == "futex":
            word, operation, value = operands[:3]
            if operation == FUTEX_WAIT:
                if self.words.get(word, 0) != value:
                    return self.advance(index, -11)
                self.sleeping[index] = word
                return None
            for thread in [one for one, on in self.sleeping.items() if on == word][:value]:
                del self.sleeping[thread]
                self.advance(thread, 0)
            return self.advance(index, 0)
        if name == "atomic_rmw_i32":
            operation, address, offset, value = operands[:4]
            old = self.words.get(address + offset, 0)
            self.words[address + offset] = {"add": old + value, "sub": old - value, "xchg": value}[operation]
            return self.advance(index, old)
        address, offset = operands[:2]
        old = self.words.get(address + offset, 0)
        if name == "atomic_cas_i32" and old == operands[2]:
            self.words[address + offset] = operands[3]
        elif name == "atomic_store_i32":
            self.words[address + offset] = operands[2]
        return self.advance(index, old)


def _search(programs):
    """The number of states, or the order of steps that ends with a sleeper."""
    seen, orders = set(), [()]
    while orders:
        order = orders.pop()
        world = _World(programs, order)
        key = world.key()
        if key not in seen:
            seen.add(key)
            ready = world.ready()
            if not ready and world.sleeping:
                return order
            orders.extend(order + (index,) for index in ready)
    return len(seen)


FLAG = 300


def _programs(code, waiters, wake, inside):
    def waiter(world):
        yield from code["mutex_lock"](MUTEX)
        while (yield "atomic_load_i32", FLAG, 0) == 0:
            assert (yield from code["cond_wait"](CONDITION, MUTEX)) == 0
        yield from code["mutex_unlock"](MUTEX)

    def signaler(world):
        yield from code["mutex_lock"](MUTEX)
        yield "atomic_store_i32", FLAG, 0, 1
        if inside:
            yield from code[wake](CONDITION)
        yield from code["mutex_unlock"](MUTEX)
        if not inside:
            yield from code[wake](CONDITION)

    return [waiter] * waiters + [signaler]


@pytest.mark.parametrize("waiters,wake,inside", [
    (1, "cond_signal", False), (1, "cond_signal", True), (2, "cond_broadcast", False), (2, "cond_broadcast", True)])
def test_no_order_of_steps_loses_a_wake(waiters, wake, inside):
    assert isinstance(_search(_programs(_load(), waiters, wake, inside)), int)


def test_the_search_finds_a_lost_wake():
    # The count read before the generation advances: the waiter can come in between.
    change = ('''    atomic_rmw_i32("add", condition, 0, 1, "seq_cst")
    if atomic_load_i32(condition, _COND_WAITERS, "seq_cst") != 0:
''', '''    found = atomic_load_i32(condition, _COND_WAITERS, "seq_cst")
    atomic_rmw_i32("add", condition, 0, 1, "seq_cst")
    if found != 0:
''')
    code = _load(change)

    def waiter(world):
        yield from code["mutex_lock"](MUTEX)
        if (yield "atomic_load_i32", FLAG, 0) == 0:
            yield from code["cond_wait"](CONDITION, MUTEX)
        yield from code["mutex_unlock"](MUTEX)

    def signaler(world):
        # The runtime's deadline waits also signal without the mutex.
        yield "atomic_store_i32", FLAG, 0, 1
        yield from code["cond_signal"](CONDITION)

    order = _search([waiter, signaler])
    assert isinstance(order, tuple)


def test_a_condition_ends_after_every_woken_waiter_left_it():
    code = _load()
    freed = []

    def waiter(world):
        yield from code["mutex_lock"](MUTEX)
        while (yield "atomic_load_i32", FLAG, 0) == 0:
            yield from code["cond_wait"](CONDITION, MUTEX)
        yield from code["mutex_unlock"](MUTEX)

    def ending(world):
        yield from code["mutex_lock"](MUTEX)
        yield "atomic_store_i32", FLAG, 0, 1
        yield from code["cond_broadcast"](CONDITION)
        yield from code["mutex_unlock"](MUTEX)
        yield from code["cond_destroy"](CONDITION)
        freed.append(world.words.get(CONDITION + 4, 0))

    assert isinstance(_search([waiter, ending]), int)
    assert freed and set(freed) == {0}
