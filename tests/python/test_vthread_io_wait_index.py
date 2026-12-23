"""Waits for descriptors, found by fd, deadline and thread without a walk.

These tests execute the production scheduler and waitset functions in one
byte-addressed memory, over a kernel model for each backend, and compare them
with a dictionary of waits. test_vthread_io_waitset_runtime checks the emitted
route over real descriptors.
"""

import ast
from pathlib import Path
import random

import pytest

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py"
SCHEDULER_NAMES = {
    "_counter", "_counter_add", "_counter_set", "_timer_meld", "_timer_take_children",
    "_timer_heap_add", "_timer_heap_remove", "_scheduler_wait_deadline_locked",
    "_waitset_init", "_waitset_dispose_locked", "_block_on_fd_common",
    "py_virtual_thread_poll_io", "py_virtual_thread_io_resource_register",
    "py_virtual_thread_io_resource_generation", "py_virtual_thread_io_resource_close_begin",
}
IN, OUT, HUP = 1, 4, 16
BACKENDS = ["poll", "kqueue", "epoll"]


class Memory:
    def __init__(self):
        self.data = bytearray(1 << 16)
        self.top = 64
        self.sizes, self.names = {}, {}
        self.loads = 0
        self.allocations_left = -1

    def malloc(self, size):
        if self.allocations_left == 0:
            return 0
        self.allocations_left -= 1
        address, self.top = self.top, self.top + (size + 15) // 16 * 16
        while self.top > len(self.data):
            self.data.extend(bytes(len(self.data)))
        self.data[address:address + size] = b"\xa5" * size
        self.sizes[address] = size
        return address

    def calloc(self, count, size):
        address = self.malloc(count * size)
        if address:
            self.fill(address, 0, count * size)
        return address

    def realloc(self, old, size):
        address = self.malloc(size)
        if address and old:
            kept = min(size, self.sizes[old])
            self.data[address:address + kept] = self.data[old:old + kept]
            self.free(old)
        return address

    def free(self, address):
        if address:
            self.fill(address, 0xDD, self.sizes.pop(address))

    def fill(self, address, value, size):
        self.data[address:address + size] = bytes([value]) * size

    def static(self, size):
        """Zeroed storage that is not allocated: globals and stack slots."""
        left, self.allocations_left = self.allocations_left, -1
        address = self.calloc(size, 1)
        self.allocations_left = left
        return address

    def global_addr(self, name):
        if name not in self.names:
            self.names[name] = self.static(640)
        return self.names[name]

    def loader(self, size):
        def load(address, offset):
            assert address > 0
            self.loads += 1
            return int.from_bytes(self.data[address + offset:address + offset + size],
                                  "little", signed=True)
        return load

    def storer(self, size):
        def store(address, offset, value):
            assert address > 0
            self.data[address + offset:address + offset + size] = (
                value & (1 << 8 * size) - 1).to_bytes(size, "little")
        return store


class World:
    """The two modules, a clock, a kernel and the waits that should exist."""

    def __init__(self, backend, seed=0):
        self.memory, self.backend = Memory(), backend
        self.choose = random.Random(seed)
        self.now = 1000
        self.ready, self.kernel = {}, {}
        self.waits, self.threads, self.order = {}, {}, 0
        self.woken, self.roots, self.reservations_left = [], set(), -1
        self.during_wait = self.during_sleep = None
        self.poll_calls, self.wakeups, self.open_sockets = 0, 0, []
        load = self.memory.loader(8)
        store = self.memory.storer(8)
        self.load, self.store = load, store
        shared = {
            "null": lambda: 0, "ptr_is_null": lambda value: int(value == 0),
            "ptr_eq": lambda left, right: int(left == right),
            "ptr_add": lambda address, offset: address + offset,
            "malloc": self.memory.malloc, "calloc": self.memory.calloc,
            "realloc": self.memory.realloc, "free": self.memory.free,
            "memset": self.memory.fill, "stack_alloc": self.memory.static,
            "load_ptr": load, "load_i64": load, "load_i32": self.memory.loader(4),
            "load_i8": self.memory.loader(1), "store_ptr": store, "store_i64": store,
            "store_i32": self.memory.storer(4), "store_i8": self.memory.storer(1),
            "cstr": lambda text: text,
        }
        self.waitset = self.execute("freestanding_io_waitset.py", lambda name: True, {
            **shared, "i64": int, "c_ptr": int, "frame_address": lambda: 0,
            "unsigned_div_i64": lambda a, b: a // b, "unsigned_rem_i64": lambda a, b: a % b,
            "logical_shift_right_i64": lambda value, by: (value & (1 << 64) - 1) >> by,
            "clock_gettime": self.clock_gettime, "close": self.close,
            "kqueue_create": lambda: 7, "kevent_call": self.kevent,
            "epoll_create1": lambda flags: 7, "eventfd_create": lambda value, flags: 8,
            "epoll_ctl": self.epoll_ctl, "epoll_wait": self.epoll_wait,
            "read": lambda fd, target, size: -11, "write": lambda fd, source, size: 8,
            "poll_many": self.poll_many, "socket_open": self.socket_open,
            "socket_bind": self.socket_address, "socket_connect": self.socket_address,
            "socket_sockname": self.socket_address, "socket_send": self.socket_send,
            "socket_recv": self.socket_recv, "fd_control": lambda fd, command, value: 0,
            "pcc_thread_blocking_enter": lambda frame: 0,
            "pcc_thread_blocking_leave": lambda entered: None,
        })
        self.waitset.update(_is_darwin=lambda: 1, _has_linux_epoll=lambda: 1)
        selected = lambda name: (name in SCHEDULER_NAMES or name.startswith(("_fd_", "_io_"))
                                 and name != "_io_ready_push")
        self.scheduler = self.execute("py_virtual_thread_runtime.py", selected, {
            **shared,
            **{name: function for name, function in self.waitset.items()
               if name.startswith("pcc_io_waitset_")},
            "is_tagged_int": lambda value: 0, "PY_TYPE_VIRTUAL_THREAD": 113,
            "global_addr": self.memory.global_addr,
            "global_load_ptr": lambda name: load(self.memory.global_addr(name), 0),
            "global_store_ptr": lambda name, value: store(self.memory.global_addr(name), 0, value),
            "atomic_load_i64": lambda address, offset, order: load(address, offset),
            "atomic_store_i64": lambda address, offset, value, order: store(address, offset, value),
            "atomic_rmw_i64": self.atomic_add,
            "pcc_platform_getenv": lambda name: backend,
            "_cstr_equals": lambda left, right: int(left == right),
            "pcc_gc_load_ptr": lambda owner, slot: load(slot, 0),
            "pcc_gc_store_root": lambda slot, value: store(slot, 0, value),
            "pcc_gc_scheduler_root_register_handle": lambda node: self.roots.add(node) or node,
            "pcc_gc_scheduler_root_unregister_handle": self.roots.remove,
            "_scheduler_lock": lambda: 0, "_scheduler_unlock": lambda: None,
            "_checked": lambda thread: thread, "_now_ms": lambda: self.now,
            "_effect": lambda *event: None, "_timer_cancel": lambda thread: 0,
            "poll_fd": lambda fd, asked, timeout_ms: self.bits(fd, asked),
            "_ready_reserve": self.reserve, "_ready_commit": self.commit,
            "_ready_release": self.memory.free,
            "py_raise_owned": lambda error: None, "py_exc_new": lambda kind, text: 0,
        })

    def execute(self, name, selected, namespace):
        nodes = []
        for node in ast.parse((RUNTIME / name).read_text()).body:
            if isinstance(node, ast.FunctionDef) and selected(node.name):
                node.decorator_list = []
                nodes.append(node)
            elif (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                    and isinstance(node.value, ast.Constant)):
                nodes.append(node)
        exec(compile(ast.Module(nodes, type_ignores=[]), name, "exec"), namespace)
        return namespace

    # --- runtime services

    def atomic_add(self, operation, address, offset, value, order):
        old = self.load(address, offset)
        self.store(address, offset, old + value)
        return old

    def clock_gettime(self, clock, target):
        self.store(target, 0, self.now // 1000)
        self.store(target, 8, self.now % 1000 * 1000000)
        return 0

    def reserve(self, thread):
        if self.reservations_left == 0:
            return 0
        self.reservations_left -= 1
        return self.memory.calloc(8, 8)

    def commit(self, thread, node, io_ready=0):
        self.store(thread, 32, 1)
        self.woken.append(self.threads[thread])
        self.memory.free(node)

    # --- kernel

    def close(self, fd):
        if fd == 7:
            self.kernel.clear()
        elif fd == 9:
            self.open_sockets.remove(fd)
        return 0

    def bits(self, fd, asked):
        return self.ready.get(fd, 0) & (asked | 56)

    def sleep(self, timeout_ms):
        """Nothing is ready: only the timeout can end the wait."""
        if timeout_ms != 0:
            assert timeout_ms > 0, "the poll would sleep forever"
            self.now += timeout_ms

    def interleave(self):
        if self.during_wait is not None:
            action, self.during_wait = self.during_wait, None
            action()

    def poll_many(self, records, count, timeout_ms):
        load_i16, store_i16 = self.memory.loader(2), self.memory.storer(2)
        if count > 10240:
            return -22

        def look():
            ready = 0
            for record in range(records, records + count * 8, 8):
                fd = self.memory.loader(4)(record, 0)
                bits = 0
                if fd == 9:
                    bits = IN if self.wakeups else 0
                elif fd >= 0:
                    bits = self.bits(fd, load_i16(record, 4))
                store_i16(record, 6, bits)
                ready += bits != 0
            return ready

        self.poll_calls += 1
        ready = look()
        if not ready and timeout_ms != 0 and self.during_sleep is not None:
            action, self.during_sleep = self.during_sleep, None
            action()
            ready = look()
        if not ready:
            self.sleep(timeout_ms)
        self.interleave()
        return ready

    def socket_open(self, family, kind, protocol):
        if (family, kind) != (2, 2) or self.reservations_left == 0:
            return -24
        self.open_sockets.append(9)
        return 9

    def socket_address(self, fd, address, size):
        data = self.memory.data[address:address + size]
        assert (fd, size, bytes(data[:2]), bytes(data[4:8])) == (9, 16, b"\x10\x02", b"\x7f\0\0\x01")
        return 0

    def socket_send(self, fd, data, size, flags):
        assert (fd, size) == (9, 1)
        self.wakeups += 1
        return 1

    def socket_recv(self, fd, data, size, flags):
        if self.wakeups == 0:
            return -35
        self.wakeups -= 1
        return 1

    def kevent(self, queue, changes, change_count, events, capacity, timeout):
        load_i16, load = self.memory.loader(2), self.load
        for index in range(change_count):
            change = changes + index * 32
            key = load(change, 0), load_i16(change, 8)
            if load_i16(change, 10) & 2:
                if key not in self.kernel:
                    return -2
                del self.kernel[key]
            elif key[1] != -10:
                self.kernel[key] = {"token": load(change, 24), "fresh": True}
        if not events:
            return 0
        found = []
        for (fd, kind), entry in self.kernel.items():
            bits = self.bits(fd, IN if kind == -1 else OUT)
            if bits and entry["fresh"]:
                found.append((fd, kind, bits, entry))
        self.choose.shuffle(found)
        found = found[:capacity]
        for index, (fd, kind, bits, entry) in enumerate(found):
            entry["fresh"] = False  # EV_CLEAR
            event = events + index * 32
            self.store(event, 0, fd)
            self.memory.storer(2)(event, 8, kind)
            self.memory.storer(2)(event, 10, 0x8000 if bits & HUP else 0)
            self.store(event, 24, entry["token"])
        if not found:
            self.sleep(-1 if not timeout else load(timeout, 0) * 1000 + load(timeout, 8) // 1000000)
        self.interleave()
        return len(found)

    def epoll_ctl(self, queue, operation, fd, events, token):
        if operation == 1:
            if fd in self.kernel:
                return -17
        elif fd not in self.kernel:
            return -2
        if operation == 2:
            del self.kernel[fd]
        else:
            self.kernel[fd] = {"events": events, "token": token, "armed": True}
        return 0

    def epoll_wait(self, queue, events, capacity, timeout_ms):
        found = [(entry, self.bits(fd, entry["events"] & 5)) for fd, entry in self.kernel.items()
                 if entry["armed"] and self.bits(fd, entry["events"] & 5)]
        self.choose.shuffle(found)
        found = found[:capacity]
        for index, (entry, bits) in enumerate(found):
            entry["armed"] = False  # EPOLLONESHOT
            self.memory.storer(4)(events, index * 12, bits)
            self.store(events, index * 12 + 4, entry["token"])
        if not found:
            self.sleep(timeout_ms)
        self.interleave()
        return len(found)

    # --- operations and what they should do

    def thread(self, name):
        thread = self.memory.calloc(25, 8)
        self.memory.storer(4)(thread, 8, 113)
        self.store(thread, 32, 2)
        self.threads[thread] = name
        return thread

    def wait(self, thread, fd, events, timeout_ms):
        self.waits.pop(self.threads[thread], None)
        result = self.scheduler["_block_on_fd_common"](thread, fd, events, timeout_ms, 0, 0, 0)
        if result == 0:
            self.order += 1
            deadline = self.now + timeout_ms if timeout_ms >= 0 else -1
            self.waits[self.threads[thread]] = (fd, events, deadline, self.order)
        return result

    def cancel(self, thread):
        expected = int(self.waits.pop(self.threads[thread], None) is not None)
        assert self.scheduler["_io_cancel"](thread) == expected
        assert self.load(thread, 64) == 0 and self.load(thread, 120) == 0

    def poll(self, timeout_ms=0):
        self.woken.clear()
        return self.scheduler["py_virtual_thread_poll_io"](timeout_ms)

    def due(self):
        return {name for name, (fd, events, deadline, _) in self.waits.items()
                if self.bits(fd, events) or 0 <= deadline <= self.now}

    def take_woken(self):
        """Forget the waits that ended; those of one fd end newest first."""
        assert len(set(self.woken)) == len(self.woken)
        by_reason = {}
        for name in self.woken:
            fd, events, _, order = self.waits.pop(name)
            by_reason.setdefault((fd, bool(self.bits(fd, events))), []).append(order)
        for orders in by_reason.values():
            assert orders == sorted(orders, reverse=True)

    def check(self):
        """Tables, heap, roots and registrations hold exactly the waits."""
        links, table = [], self.memory.global_addr("pcc_vthread_io_waits_py")
        link = self.scheduler["_fd_after"](table, 0)
        while link:
            assert self.load(self.load(link, 16), 0) == link
            links.append(link)
            link = self.scheduler["_fd_after"](table, link)
        found = {self.threads[self.load(link, -56)]:
                 (self.load(link, 0), self.load(link, 24), self.load(link, -48)) for link in links}
        assert len(found) == len(links)
        assert found == {name: wait[:3] for name, wait in self.waits.items()}
        assert self.roots == {link - 56 for link in links}
        counter = self.memory.global_addr("pcc_vthread_io_count_py")
        assert self.load(counter, 0) == self.load(table, 16) == len(links)
        assert self.scheduler["_scheduler_wait_deadline_locked"](self.now, -1) == min(
            (deadline for _, _, deadline, _ in self.waits.values() if deadline >= 0), default=-1)
        wanted = {}
        for fd, events, _, _ in self.waits.values():
            wanted[fd] = wanted.get(fd, 0) | events
        waitset = self.memory.global_addr("pcc_vthread_waitset_py")
        if self.load(self.memory.global_addr("pcc_vthread_waitset_ready_py"), 0):
            assert self.registered(waitset) == wanted
            if self.backend == "kqueue":
                assert set(self.kernel) == {(fd, kind) for fd, events in wanted.items()
                                            for bit, kind in ((IN, -1), (OUT, -2)) if events & bit}
            elif self.backend == "epoll":
                assert {fd: entry["events"] & 5 for fd, entry in self.kernel.items()
                        if fd != 8} == wanted

    def registered(self, waitset):
        """fd -> interest of the live slots; also checks the slot index."""
        load_i32, load_i8 = self.memory.loader(4), self.memory.loader(1)
        slots, length, capacity = (self.load(waitset, offset) for offset in (8, 16, 24))
        live, deadlines, undelivered, fds = {}, 0, 0, set()
        for index in range(length):
            slot = slots + index * 40
            fd = self.load(slot, 0)
            assert fd not in fds
            fds.add(fd)
            assert load_i32(self.waitset["_index_entry"](waitset, fd), 0) == index + 1
            deadlines += self.load(slot, 16) >= 0
            undelivered += self.load(slot, 24) != 0
            if load_i8(slot, 33) == 1:
                live[fd] = self.load(slot, 8)
        assert length <= capacity and self.load(waitset, 32) == len(live)
        assert (load_i32(waitset, 4), load_i32(waitset, 84)) == (deadlines, undelivered)
        return live


def quiet_poll(world):
    due = world.due()
    assert world.poll() == len(due)
    assert set(world.woken) == due
    world.take_woken()
    world.check()


def random_step(world, threads, fds):
    choose = world.choose
    action = choose.random()
    if action < 0.5:
        world.wait(choose.choice(threads), choose.choice(fds), choose.choice((IN, OUT, IN | OUT)),
                   choose.choice((-1, -1, 0, 5, 5, 40, choose.randrange(200))))
    elif action < 0.65:
        world.cancel(choose.choice(threads))
    elif action < 0.9:
        world.ready[choose.choice(fds)] = choose.choice((0, 0, IN, OUT, IN | OUT, HUP))
        # A change of state is a new edge.
        for entry in world.kernel.values():
            entry["fresh"] = True
    else:
        world.now += choose.randrange(30)


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("seed", range(8))
def test_random_waits_agree_with_a_dictionary(backend, seed):
    world = World(backend, seed)
    threads = [world.thread(name) for name in range(90)]
    # 100 and its neighbours at a distance of 64 and 128 share buckets.
    fds = [*range(20, 40), 100, 164, 228, 292, 1124]
    for step in range(500):
        random_step(world, threads, fds)
        world.check()
        if step % 7 == 0:
            quiet_poll(world)
        if step == 250:
            # A carrier pool that stops drops the kernel's side of the waits.
            assert world.scheduler["_waitset_dispose_locked"]() == 0
            assert not world.kernel
            assert world.scheduler["_waitset_init"]() == 0
            world.check()


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("seed", range(6))
def test_changes_while_a_poll_is_in_the_kernel_lose_no_wakeup(backend, seed):
    """Events collected before a wait was cancelled, replaced or added must not
    end the wrong wait, and a due wait ends at the latest in the next poll."""
    world = World(backend, seed)
    threads = [world.thread(name) for name in range(24)]
    fds = list(range(30, 40))
    for _ in range(150):
        for _ in range(3):
            random_step(world, threads, fds)
        collected = {}

        def others_run():
            collected.update((name, world.waits[name]) for name in world.due())
            for _ in range(4):
                random_step(world, threads, fds)

        world.during_wait = others_run
        assert world.poll() == len(world.woken)
        world.during_wait = None
        # An event may be older than the descriptor's present state, but not
        # older than the wait that it ends.
        assert all(name in world.due() or collected.get(name) == world.waits[name]
                   for name in world.woken)
        world.take_woken()
        world.check()
        quiet_poll(world)


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("seed", range(4))
def test_failed_allocations_keep_every_wait(backend, seed):
    world = World(backend, seed)
    threads = [world.thread(name) for name in range(120)]
    fds = list(range(20, 90))
    for _ in range(120):
        for _ in range(4):
            world.memory.allocations_left = world.choose.randrange(5)
            random_step(world, threads, fds)
            world.memory.allocations_left = -1
            world.check()
        due = world.due()
        world.reservations_left = world.choose.randrange(4)
        result = world.poll()
        world.reservations_left = -1
        assert set(world.woken) <= due
        assert result == (len(due) if len(world.woken) == len(due) else -1)
        world.take_woken()
        world.check()
        quiet_poll(world)


@pytest.mark.parametrize("backend", BACKENDS)
def test_closing_a_descriptor_ends_all_its_waits_or_none(backend):
    world = World(backend)
    call = world.scheduler
    generations = [call["py_virtual_thread_io_resource_register"](fd) for fd in range(20, 120)]
    assert generations == list(range(1, 101))
    assert call["py_virtual_thread_io_resource_register"](30) == -1
    for name in range(9):
        world.wait(world.thread(name), 30 if name % 3 else 94, IN, -1 if name % 2 else 50)
    world.reservations_left = 4
    assert call["py_virtual_thread_io_resource_close_begin"](30) == -1
    assert world.woken == []
    world.check()
    world.reservations_left = -1
    assert call["py_virtual_thread_io_resource_close_begin"](30) == 0
    assert world.woken == [8, 7, 5, 4, 2, 1]
    world.take_woken()
    world.check()
    assert call["py_virtual_thread_io_resource_generation"](30) == -1
    assert call["py_virtual_thread_io_resource_generation"](94) == 75
    assert call["py_virtual_thread_io_resource_close_begin"](30) == -1
    assert call["py_virtual_thread_io_resource_register"](30) == 101


@pytest.mark.parametrize("backend", BACKENDS)
def test_waits_for_one_descriptor_end_newest_first(backend):
    """Also after the table has grown, which splits each chain in two."""
    world = World(backend)
    for name in range(300):
        world.wait(world.thread(name), (30, 94, 158)[name % 3], IN, -1)
    world.check()
    world.ready[94] = IN
    quiet_poll(world)
    assert world.woken == list(range(298, 0, -3))


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("seed", range(4))
def test_a_waitset_with_its_own_deadlines_agrees_with_a_dictionary(backend, seed):
    """Other callers let the waitset keep deadlines and feed it readiness."""
    world = World(backend, seed)
    choose, call = world.choose, world.waitset
    waitset, result = world.memory.static(88), world.memory.static(32)
    assert call["pcc_io_waitset_init"](waitset, BACKENDS.index(backend)) == 0
    waits, fed = {}, {}
    for _ in range(700):
        fd, action = choose.randrange(20, 90), choose.random()
        if action < 0.45:
            events, deadline = choose.choice((IN, OUT)), choose.choice((-1, world.now + choose.randrange(60)))
            assert call["pcc_io_waitset_add"](waitset, fd, events, deadline, 0) == 0
            waits[fd] = events, deadline
        elif action < 0.6:
            assert call["pcc_io_waitset_remove"](waitset, fd) == int(waits.pop(fd, None) is not None)
            fed.pop(fd, None)
        elif action < 0.75:
            events = choose.choice((IN, OUT, HUP))
            call["pcc_io_waitset_set_ready"](waitset, fd, events)
            if fd in waits:
                fed[fd] = fed.get(fd, 0) | events
        elif action < 0.8:
            call["pcc_io_waitset_clear_ready"](waitset, fd)
            fed.pop(fd, None)
        elif action < 0.9 and backend != "poll":
            world.ready[fd] = choose.choice((0, IN, OUT))
        elif waits:
            limit = world.now + choose.randrange(40)
            bits = {fd: (fed.get(fd, 0) | world.ready.get(fd, 0)) & (events | 56)
                    for fd, (events, _) in waits.items()}
            hits = {fd: hit for fd, hit in bits.items() if hit}
            before = world.now
            assert call["pcc_io_waitset_wait_until"](waitset, before, limit, result) == 0
            if backend == "poll":  # It observes and never sleeps.
                assert world.now == before
            elif not hits:
                ends = [limit, *(deadline for _, deadline in waits.values() if deadline >= 0)]
                assert world.now == (max(before, min(ends)) if waits else before)
            expired = [fd for fd, (_, deadline) in waits.items()
                       if fd not in hits and 0 <= deadline <= world.now]
            events, count, timed_out, timeouts = (world.load(result, offset) for offset in (0, 8, 16, 24))
            assert {world.load(events, 16 * i): world.load(events, 16 * i + 8)
                    for i in range(count)} == hits and count == len(hits)
            assert sorted(world.load(timed_out, 8 * i) for i in range(timeouts)) == sorted(expired)
            for fd in [*hits, *expired]:
                del waits[fd]
                fed.pop(fd, None)
        assert world.registered(waitset) == {fd: events for fd, (events, _) in waits.items()}


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_poll_sleeps_until_the_earliest_deadline(backend):
    world = World(backend)
    for name, timeout in enumerate((900, 40, -1, 41, 40)):
        world.wait(world.thread(name), 30 + name, IN, timeout)
    assert world.poll(100000) == 2
    assert world.now == 1040 and sorted(world.woken) == [1, 4]
    world.take_woken()
    # Ready wins over the deadline, which is inclusive.
    world.ready[33] = IN
    world.now = 1041
    quiet_poll(world)
    assert set(world.waits) == {0, 2}


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_poll_without_memory_keeps_every_wait(backend):
    world = World(backend)
    for name in range(20):
        world.wait(world.thread(name), 30 + name, IN, 5 if name % 2 else -1)
    world.ready[30] = IN
    world.now += 5
    world.memory.allocations_left = 0
    assert world.poll() == -1 and world.woken == []
    world.memory.allocations_left = -1
    world.check()
    quiet_poll(world)
    assert len(world.waits) == 9


def test_the_fallback_makes_one_call_for_all_descriptors():
    world = World("poll")
    for name in range(300):
        world.wait(world.thread(name), 20 + name % 100, IN, -1)
    world.ready[119] = world.ready[20] = IN
    assert world.poll() == 6 and world.poll_calls == 1
    world.take_woken()
    world.check()


def test_the_fallback_splits_a_list_that_one_call_does_not_take():
    world = World("poll")
    for name in range(10300):
        world.wait(world.thread(name), 20 + name, IN, -1)
    world.ready[20 + 10299] = IN
    assert world.poll() == 1 and world.poll_calls == 2
    world.take_woken()
    # Only the first call can sleep, so the wait for the others is short.
    before = world.now
    assert world.poll(-1) == 0
    assert world.poll_calls == 4 and world.now == before + 10


def test_another_thread_ends_a_sleeping_fallback_poll():
    world = World("poll")
    world.wait(world.thread("idle"), 30, IN, -1)
    late = world.thread("late")
    world.during_sleep = lambda: world.wait(late, 40, IN, 25)
    # Without the interruption the model would fail: nothing else ends this.
    assert world.poll(-1) == 0
    assert world.wakeups == 0 and world.open_sockets == [9]
    world.check()
    start = world.now
    assert world.poll(-1) == 1 and world.woken == ["late"] and world.now == start + 25
    world.take_woken()
    assert world.scheduler["_waitset_dispose_locked"]() == 0 and world.open_sockets == []


def test_a_fallback_without_a_wakeup_only_naps():
    world = World("poll")
    world.wait(world.thread("idle"), 30, IN, -1)
    world.wait(world.thread("late"), 40, IN, 25)
    world.reservations_left = 0  # Also stands for the lack of descriptors.
    start = world.now
    assert [world.poll(-1), world.now, world.poll(-1), world.now] == [0, start + 10, 0, start + 20]
    world.reservations_left = -1
    assert world.poll(-1) == 1 and world.now == start + 25


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_large_burst_is_drained_by_repeated_polls(backend):
    world = World(backend)
    for name in range(1000):
        world.wait(world.thread(name), 20 + name, IN, -1)
        world.ready[20 + name] = IN
    polls = 0
    while world.waits:
        assert world.poll() == len(world.woken) > 0
        world.take_woken()
        polls += 1
    assert polls <= 4
    world.check()


@pytest.mark.parametrize("backend", ["kqueue", "epoll"])
def test_idle_waits_do_not_add_to_the_cost_of_a_wakeup_or_a_cancellation(backend):
    def cost(idle, deadline):
        world = World(backend)
        for name in range(idle):
            world.wait(world.thread(name), 100 + name, IN, deadline)
        busy = world.thread("busy")
        world.wait(busy, 50, IN, -1)
        world.poll()
        world.memory.loads = 0
        for _ in range(64):
            world.ready[50] = IN
            world.kernel.get((50, -1), {})["fresh"] = True
            assert world.poll() == 1
            world.wait(busy, 50, IN, -1)
            world.ready[50] = 0
        wakeups, world.memory.loads = world.memory.loads, 0
        for thread in list(world.threads)[:idle // 2]:
            world.cancel(thread)
        return wakeups / 64, world.memory.loads / (idle // 2)

    for deadline in (-1, 60000):
        few, many = cost(16, deadline), cost(2048, deadline)
        # A few more steps for equal low bits of the fd and for the heap.
        assert many[0] < few[0] * 1.2 and many[1] < few[1] * 1.5, (few, many)
