"""The Windows runtime finds an open descriptor without a walk over all of them.

These tests run the production functions in one byte-addressed memory, with
models of the lock and the system calls, and compare them with a dictionary.
"""

import ast
import random

import pytest

from tests.python.test_vthread_io_wait_index import Memory
from tests.python.test_vthread_poll_batch import RUNTIME, implementation

NAMES = [
    "fd_lock", "fd_unlock", "close_raw", "descriptor_chain", "descriptor_slot",
    "descriptor_grow", "fd_register_value", "fd_register", "socket_register", "handle",
    "close", "descriptor_field", "fd_control", "poll_many",
]


class Table:
    """The descriptor functions, and the descriptors that should be open."""

    def __init__(self):
        self.memory, self.heap = Memory(), set()
        self.held, self.looked_at = False, 0
        self.open, self.native, self.closed = {}, 5000, []
        self.file_type_queries = []
        self.has_memory_to_grow, self.while_growing = True, None
        load, store = self.memory.loader(8), self.memory.storer(8)
        self.load, self.store, self.store32 = load, store, self.memory.storer(4)

        def load_i64(address, offset):
            # Offset 8 of a record is its number.
            self.looked_at += offset == 8
            return load(address, offset)

        shared = {
            "i64": int, "c_ptr": int, "null": lambda: 0, "ptr_is_null": lambda p: p == 0,
            "ptr_add": lambda p, offset: p + offset, "ptr_to_int": int, "int_to_ptr": int,
            "stack_alloc": self.memory.static, "load_ptr": load, "store_ptr": store,
            "load_i64": load_i64, "store_i64": store,
            "load_i32": self.memory.loader(4), "store_i32": self.store32,
        }
        self.windows = implementation("freestanding_windows.py", NAMES, {
            **shared, "malloc": self.malloc, "calloc": self.calloc, "free": self.free,
            "global_addr": self.memory.global_addr,
            "global_load_ptr": lambda name: load(self.memory.global_addr(name), 0),
            "global_store_ptr": lambda name, p: store(self.memory.global_addr(name), 0, p),
            "atomic_load_i64": lambda p, offset, order: load(p, offset),
            "atomic_store_i64": lambda p, offset, value, order: store(p, offset, value),
            "atomic_test_and_set": self.lock, "atomic_clear": self.unlock,
            "GetStdHandle": lambda number: 100 - number, "error": lambda: -5,
            "GetFileType": self.get_file_type,
            "CloseHandle": lambda value: self.closed.append((value, 0)) or 1,
            "closesocket": lambda value: self.closed.append((value, 1)) or 0,
            "SetHandleInformation": self.unlocked(1), "socket_nonblocking": self.unlocked(0),
            "GetTickCount64": lambda: 0,
        })
        self.windows["socket_poll_many"] = implementation("freestanding_windows_socket.py", [
            "raw", "_poll_interest", "_poll_ready", "socket_poll_many",
        ], {
            **shared, "handle": self.windows["handle"], "WSAPoll": self.unlocked(0),
        })["socket_poll_many"]
        # The globals start with the values that the module gives them.
        for node in ast.parse((RUNTIME / "freestanding_windows.py").read_text()).body:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                form, name, *values = [node.value.func.id] + [a.value for a in node.value.args]
                if form == "define_global_i64" and name.startswith("pcc_win_"):
                    store(self.memory.global_addr(name), 0, values[0])
                elif name == "pcc_win_descriptor_reserve":
                    self.memory.names[name] = self.memory.static(values[0] * 8)

    def malloc(self, size):
        address = self.memory.malloc(size)
        self.heap |= {address} - {0}
        return address

    def calloc(self, count, size):
        assert not self.held  # Other threads spin while the lock is held.
        if self.while_growing:
            action, self.while_growing = self.while_growing, None
            action()
        address = self.memory.calloc(count, size) if self.has_memory_to_grow else 0
        self.heap |= {address} - {0}
        return address

    def free(self, address):
        if address:
            self.heap.remove(address)
            self.memory.free(address)

    def lock(self, address, offset, order):
        assert not self.held
        self.held = True
        return False

    def unlock(self, address, offset, order):
        assert self.held
        self.held = False

    def get_file_type(self, value):
        # The ordinary kind-0 handles in this model represent disk files.
        assert not self.held
        assert any(record[16] == value and record[24] == 0 for record in self.open.values())
        self.file_type_queries.append(value)
        return 1  # FILE_TYPE_DISK

    def unlocked(self, result):
        def call(*arguments):
            assert not self.held
            return result
        return call

    def value(self, name):
        return self.load(self.memory.global_addr("pcc_win_" + name), 0)

    def next_number(self, fd):
        self.store(self.memory.global_addr("pcc_win_next_descriptor"), 0, fd)

    def register(self, kind=0, native=None):
        if native is None:
            self.native += 4
            native = self.native
        fd = self.windows["socket_register" if kind else "fd_register"](native)
        if fd >= 0:
            assert fd not in self.open
            self.open[fd] = {16: native, 24: kind, 32: 0, 40: 1}
        else:
            assert self.closed.pop() == (native, kind)
        return fd

    def close(self, fd):
        record = self.open.pop(fd, None)
        assert self.windows["close"](fd) == (0 if record else -9)
        if record:
            assert self.closed.pop() == (record[16], record[24])

    def check(self, fd):
        record = self.open.get(fd)
        assert self.windows["handle"](fd) == (record[16] if record else -1)
        for offset in (24, 32, 40):
            assert self.windows["descriptor_field"](fd, offset) == (record[offset] if record else -9)

    def check_table(self):
        """Every open descriptor is in its chain, and nothing else is there."""
        found = []
        larger = self.value("descriptors")
        table = larger or self.memory.global_addr("pcc_win_descriptor_reserve")
        for index in range(1 << self.value("descriptor_bits")):
            record = self.load(table, index * 8)
            while record:
                fd = self.load(record, 8)
                assert self.windows["descriptor_chain"](fd) == table + index * 8
                found.append(fd)
                record = self.load(record, 0)
        assert sorted(found) == sorted(self.open)
        assert self.value("descriptor_count") == len(self.open)
        assert len(self.heap) == len(self.open) + (larger != 0)
        assert not self.held and self.closed == []

    def average_lookup(self):
        self.looked_at = 0
        for fd, record in self.open.items():
            assert self.windows["handle"](fd) == record[16]
        return self.looked_at / len(self.open)


def test_nonblocking_control_queries_only_the_disk_handle():
    table = Table()
    disk, sock = table.register(), table.register(1)
    for fd in (disk, sock):
        assert table.windows["fd_control"](fd, 4, 2048) == 0
        table.open[fd][32] = 2048
        table.check(fd)
    assert table.file_type_queries == [table.open[disk][16]]
    table.close(disk)
    table.close(sock)
    table.check_table()


@pytest.mark.parametrize("seed", range(6))
def test_descriptors_match_a_dictionary(seed):
    table, choose = Table(), random.Random(seed)
    issued, largest = 3, 0
    for step in range(2500):
        action = choose.random()
        fd = choose.choice([-2, -1, *range(3, issued + 3)])
        if table.open and choose.random() < 0.7:
            fd = choose.choice(list(table.open))
        # More are opened in the first half, and more closed in the second.
        if action < (0.5 if step < 1250 else 0.2):
            table.has_memory_to_grow = choose.random() < 0.6
            fails = choose.random() < 0.05
            table.memory.allocations_left = 0 if fails else -1
            assert table.register(choose.randrange(2)) == (-12 if fails else issued)
            table.memory.allocations_left = -1
            issued += not fails
            largest = max(largest, len(table.open))
        elif action < 0.65:
            table.close(fd)
        elif action < 0.8:
            command, value = choose.choice([(2, 0), (2, 1), (4, 0), (4, 2048)])
            status = table.windows["fd_control"](fd, command, value)
            assert status == (0 if fd in table.open else -9)
            if status == 0:
                table.open[fd][40 if command == 2 else 32] = value
        else:
            table.check(fd)
            for command, offset in ((1, 40), (3, 32)):
                expected = table.open[fd][offset] if fd in table.open else -9
                assert table.windows["fd_control"](fd, command, 0) == expected
        if step % 100 == 0:
            table.check_table()
    assert largest > 256 and table.value("descriptor_bits") >= 8
    for fd in range(3, issued + 2):
        table.check(fd)
    for fd in list(table.open):
        table.close(fd)
    table.check_table()


@pytest.mark.parametrize("distance", [1, 2, 16, 100, 1024])
def test_a_lookup_does_not_depend_on_the_number_of_open_descriptors(distance):
    """A program may keep only every n-th descriptor open."""
    table = Table()
    for index in range(4000):
        table.next_number(3 + index * distance)
        assert table.register(1) == 3 + index * distance
        if index in (99, 999, 3999):
            assert table.average_lookup() < 3
    table.check_table()


def test_a_poll_looks_at_each_socket_in_a_few_steps():
    table = Table()
    for count in (100, 1000):
        while len(table.open) < count:
            table.register(1)
        records = table.memory.static(count * 8)
        for index, fd in enumerate(table.open):
            table.store32(records, index * 8, fd)
            table.store32(records, index * 8 + 4, 1)
        table.looked_at = 0
        assert table.windows["poll_many"](records, count, 0) == 0
        # A walk took count * (count + 1). Each socket is looked up twice.
        assert table.looked_at < 4 * count
    table.check_table()


def test_a_table_that_cannot_grow_still_finds_everything():
    table = Table()
    table.has_memory_to_grow = False
    fds = [table.register(index % 2) for index in range(500)]
    assert fds == list(range(3, 503)) and table.value("descriptor_bits") == 6
    for fd in fds[::3]:
        table.close(fd)
    for fd in fds:
        table.check(fd)
    table.check_table()
    # It catches up, one doubling for each new descriptor.
    table.has_memory_to_grow = True
    for _ in range(4):
        table.register()
    assert table.value("descriptor_bits") == 9
    table.check_table()
    assert table.average_lookup() < 3


@pytest.mark.parametrize(("count", "bits"), [(64, 6), (128, 7)])
def test_two_threads_grow_the_table_at_once(count, bits):
    table = Table()
    for _ in range(count):
        table.register()
    assert table.value("descriptor_bits") == bits

    def other_thread():
        # It adds a descriptor, grows the table and closes one that moved.
        table.register(1)
        table.close(10)

    table.while_growing = other_thread
    table.register()
    assert table.while_growing is None and table.value("descriptor_bits") == bits + 1
    table.check_table()
    for fd in range(3, count + 8):
        table.check(fd)


def test_numbers_are_not_used_again_and_run_out():
    table = Table()
    first = table.register(1, native=700)
    table.close(first)
    # Windows gives the same handle out again. The old number stays closed.
    second = table.register(1, native=700)
    assert (first, second) == (3, 4)
    table.check(first)
    table.check(second)
    table.next_number(2147483646)
    assert table.register() == 2147483646
    assert table.register() == table.register(1) == -24
    table.check(2147483646)
    table.check_table()


def test_standard_streams_are_not_in_the_table():
    table = Table()
    table.register()
    for fd in range(3):
        assert table.windows["handle"](fd) == 110 + fd
        assert table.windows["descriptor_field"](fd, 24) == -9
        assert table.windows["fd_control"](fd, 2, 1) == -9
        assert table.windows["close"](fd) == 0
        assert table.closed.pop() == (110 + fd, 0)
    table.check_table()
