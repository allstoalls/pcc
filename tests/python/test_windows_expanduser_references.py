"""os.path.expanduser for Windows keeps no reference to the strings it joins.

The branch is compiled for Windows only. These tests run its own functions on
any host, over synthetic memory whose objects count references, and compare
the answers with CPython's ntpath. They do not run the Windows kernel or the
real allocator; tests/integration/test_owned_platform_paths.py runs there.
"""

import ast
import ntpath
from pathlib import Path

import pytest

from pcc.runtime.py.py_abi_constants import PY_TYPE_LIST, PY_TYPE_STR, PY_TYPE_TUPLE


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_os_path.py"
ENTRY = "py_os_path_expanduser"
MODELED = ("_path_windows", "_path_windows_equal")  # the target, and a comparison that needs a collector frame
PROFILE = {"USERPROFILE": "C:\\Users\\Alice", "USERNAME": "Alice"}
DRIVE = {"HOMEDRIVE": "D:", "HOMEPATH": "\\Homes\\Alice", "USERNAME": "Alice"}
ENVIRONMENTS = {
    "profile": PROFILE,
    "home-drive": DRIVE,
    "home-path-only": {"HOMEPATH": "\\Homes\\Alice", "USERNAME": "Alice"},
    "other-profile-name": {"USERPROFILE": "C:\\Users\\Admin", "USERNAME": "Alice"},
    "no-user-name": {"USERPROFILE": "C:\\Users\\Alice"},
    "nothing": {},
}
PATHS = ("", "plain", "~", "~/child", "~\\child", "~Alice\\child", "~Bob", "~Bob/child", "~Bobby\\a\\b")


class Memory:
    """Strings and tuples with the runtime's layout, reference counts and frees."""

    def __init__(self, environment, failing=0):
        self.bytes = bytearray(64)
        self.environment = environment
        self.objects = {}
        self.raw = set()
        self.freed = []
        self.allocations = 0
        self.failing = failing

    def reserve(self, size):
        pointer = len(self.bytes)
        self.bytes.extend(bytes(size))
        return pointer

    def fails(self):
        self.allocations += 1
        return self.allocations == self.failing

    def load(self, pointer, offset, size):
        address = pointer + offset
        assert pointer != 0 and address + size <= len(self.bytes), "invalid read"
        assert not any(start <= address < end for start, end in self.freed), "read after free"
        return int.from_bytes(self.bytes[address:address + size], "little")

    def store(self, pointer, offset, value, size):
        assert pointer != 0, "invalid write"
        self.bytes[pointer + offset:pointer + offset + size] = value.to_bytes(size, "little")

    def new(self, tag, length, size):
        if self.fails():
            return 0
        pointer = self.reserve(size)
        self.store(pointer, 8, tag, 4)
        self.store(pointer, 16, length, 8)
        self.objects[pointer] = [1, tag, length, size]
        return pointer

    def string(self, data, length):
        pointer = self.new(PY_TYPE_STR, length, 41 + length)
        if pointer and data:
            self.move(pointer + 40, data, length)
        return pointer

    def move(self, target, source, length):
        assert length >= 0
        self.bytes[target:target + length] = self.bytes[source:source + length]

    def malloc(self, size):
        if self.fails():
            return 0
        pointer = self.reserve(size)
        self.raw.add(pointer)
        return pointer

    def text(self, pointer):
        return self.bytes[pointer + 40:pointer + 40 + self.load(pointer, 16, 8)].decode()

    def getenv(self, name):
        if name not in self.environment:
            return 0
        data = self.environment[name].encode() + b"\0"
        pointer = self.reserve(len(data))
        self.bytes[pointer:] = data
        return pointer

    def set_item(self, pointer, index, item):
        if item:
            self.objects[item][0] += 1
        self.store(pointer, 24 + index * 8, item, 8)

    def decref(self, pointer):
        if pointer == 0:
            return
        references, tag, length, size = self.objects[pointer]
        assert references > 0
        self.objects[pointer][0] -= 1
        if references == 1:
            items = [self.load(pointer, 24 + i * 8, 8) for i in range(length)] if tag == PY_TYPE_TUPLE else []
            del self.objects[pointer]
            self.freed.append((pointer, pointer + size))
            for item in items:
                self.decref(item)

    def same(self, left, left_size, right, right_size):
        parts = [self.bytes[p:p + n].decode() for p, n in ((left, left_size), (right, right_size))]
        return int(ntpath.normcase(parts[0]) == ntpath.normcase(parts[1]))

    def expand(self, path):
        """The text that expanduser returns, or None; and what is still alive."""
        namespace = {
            "PY_TYPE_LIST": PY_TYPE_LIST, "PY_TYPE_STR": PY_TYPE_STR, "PY_TYPE_TUPLE": PY_TYPE_TUPLE,
            "null": lambda: 0, "cstr": str, "ptr_is_null": lambda p: int(p == 0), "is_tagged_int": lambda p: 0,
            "ptr_add": lambda p, offset: p + offset, "load_i8": lambda p, o: self.load(p, o, 1),
            "load_i32": lambda p, o: self.load(p, o, 4), "load_i64": lambda p, o: self.load(p, o, 8),
            "load_ptr": lambda p, o: self.load(p, o, 8), "pcc_gc_load_ptr": lambda owner, slot: self.load(slot, 0, 8),
            "store_i8": lambda p, o, value: self.store(p, o, value, 1), "memmove": self.move,
            "malloc": self.malloc, "free": self.raw.remove, "getenv": self.getenv,
            "py_str_new": self.string, "py_tuple_new": lambda n: self.new(PY_TYPE_TUPLE, n, 24 + 8 * n),
            "py_tuple_set_item": self.set_item, "py_decref": self.decref,
            "_path_windows": lambda: 1, "_path_windows_equal": self.same,
        }
        functions = {node.name: node for node in ast.parse(SOURCE.read_text(encoding="utf-8")).body
                     if isinstance(node, ast.FunctionDef)}
        wanted, body = [ENTRY], []
        while wanted:  # the entry and every function of the module that it reaches
            node = functions.pop(wanted.pop(), None)
            if node is None or node.name in MODELED:
                continue
            node.decorator_list = []
            body.append(node)
            wanted += [name.id for name in ast.walk(node) if isinstance(name, ast.Name)]
        exec(compile(ast.Module(body=body, type_ignores=[]), str(SOURCE), "exec"), namespace)
        data = path.encode()
        argument = self.reserve(41 + len(data))
        self.bytes[argument + 40:argument + 40 + len(data)] = data
        self.store(argument, 8, PY_TYPE_STR, 4)
        self.store(argument, 16, len(data), 8)
        self.objects[argument] = [1, PY_TYPE_STR, len(data), 41 + len(data)]
        result = namespace[ENTRY](argument)
        assert self.raw == set()
        assert self.objects.pop(argument)[0] == 1
        text = None
        if result:
            text = self.text(result)
            assert self.objects.pop(result)[0] == 1
        return text, [(self.text(p) if tag == PY_TYPE_STR else "tuple", references)
                      for p, (references, tag, _, _) in self.objects.items()]


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("environment", ENVIRONMENTS.values(), ids=ENVIRONMENTS)
def test_expansion_matches_ntpath_and_releases_every_part(monkeypatch, environment, path):
    for name in ("USERPROFILE", "HOMEDRIVE", "HOMEPATH", "USERNAME"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    assert Memory(environment).expand(path) == (ntpath.expanduser(path), [])


@pytest.mark.parametrize("path", ("~/child", "~Bob\\child"))
@pytest.mark.parametrize("environment", (PROFILE, DRIVE), ids=("profile", "home-drive"))
def test_a_failed_allocation_releases_every_part(environment, path):
    complete = Memory(environment)
    complete.expand(path)
    assert complete.allocations > 1
    for failing in range(1, complete.allocations + 1):
        assert Memory(environment, failing).expand(path)[1] == [], f"allocation {failing}"
