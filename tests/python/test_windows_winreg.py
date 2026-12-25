"""Read-only Winreg owner: actual Python source with mocked Win32 calls.

The host model tests storage, LSTATUS, retry, data and ownership contracts.
No Windows registry or host substitute is used. The Windows wheel gate
executes the separate original-provider program against the real registry.
"""
import ast
import importlib.util
from pathlib import Path
import threading

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "pcc/stdlib/_winreg_windows.py"


def _load(path=SOURCE):
    spec = importlib.util.spec_from_file_location("_winreg_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RawMemory:
    def __init__(self):
        self.next = 8
        self.heap = {}
        self.stack = {}
        self.events = []
        self.fail_at = 0
        self.allocations = 0
        self.lock = threading.Lock()

    def allocate(self, size, heap):
        if heap:
            self.allocations += 1
            self.events.append(("malloc", size))
            if self.allocations == self.fail_at:
                return 0
        address = self.next
        self.next += 8
        # A corrupt DWORD size test never writes/reads the huge output buffer.
        (self.heap if heap else self.stack)[address] = bytearray(min(size, 8192))
        return address

    def malloc(self, size):
        return self.allocate(size, True)

    def stack_alloc(self, size):
        return self.allocate(size, False)

    def free(self, address):
        assert address in self.heap, ("double/free non-owner", address)
        self.events.append(("free", address))
        del self.heap[address]

    def data(self, address):
        if address in self.heap:
            return self.heap[address]
        assert address in self.stack, ("use after free", address)
        return self.stack[address]

    def store(self, address, offset, value, size):
        target = self.data(address)
        assert 0 <= offset and offset + size <= len(target)
        target[offset:offset + size] = (value & ((1 << (size * 8)) - 1)).to_bytes(size, "little")

    def load(self, address, offset, size):
        target = self.data(address)
        assert 0 <= offset and offset + size <= len(target)
        return int.from_bytes(target[offset:offset + size], "little", signed=True)

    def bytes(self, address, size):
        assert size <= len(self.data(address))
        return bytes(self.data(address)[:size])

    def wide(self, address):
        if address == 0:
            return None
        return bytes(self.data(address)).decode("utf-16-le", "surrogatepass").rstrip("\0")

    def exchange(self, operation, address, offset, value, order):
        assert (operation, offset, value, order) == ("xchg", 0, 0, "acq_rel")
        with self.lock:
            old = self.load(address, offset, 8)
            self.store(address, offset, value, 8)
            self.events.append(("exchange", address, old))
            return old

    def atomic_load(self, address, offset, order):
        assert (offset, order) == (0, "acquire")
        with self.lock:
            return self.load(address, offset, 8)


class Registry:
    def __init__(self, memory):
        self.memory = memory
        self.events = []
        self.handle = 0x123456789
        self.open_status = 0
        self.close_status = 0
        self.write_failed_output = False
        self.value = b""
        self.kind = 3
        self.size_status = 0
        self.size_hint = None
        self.data_status = []
        self.force_length = None
        self.message = "System message.\r\n"
        self.no_message = False
        self.copy_error = None

    def open(self, key, name, reserved, access, output):
        self.events.append(("open", key, self.memory.wide(name), reserved, access))
        assert self.memory.load(output, 0, 8) == 0
        if not self.open_status or self.write_failed_output:
            self.memory.store(output, 0, self.handle, 8)
        return self.open_status

    def close(self, handle):
        self.events.append(("close", handle))
        return self.close_status

    def query(self, key, name, reserved, typ, buffer, size):
        assert reserved == 0
        if not buffer:
            assert typ == 0 and self.memory.load(size, 0, 4) == 0
            self.events.append(("size", key, self.memory.wide(name)))
            n = len(self.value) if self.size_hint is None else self.size_hint
            self.memory.store(size, 0, n, 4)
            return self.size_status
        capacity = self.memory.load(size, 0, 4) & 0xFFFFFFFF
        self.events.append(("query", key, self.memory.wide(name), capacity))
        status = self.data_status.pop(0) if self.data_status else 0
        if status:
            # Win32 permits an undefined lpcbData value for performance keys.
            self.memory.store(size, 0, 0xFFFFFFFF, 4)
            return status
        n = len(self.value) if self.force_length is None else self.force_length
        if self.force_length is None and n > capacity:
            return 234
        if self.force_length is None:
            self.memory.data(buffer)[:len(self.value)] = self.value
        self.memory.store(typ, 0, self.kind, 4)
        self.memory.store(size, 0, n, 4)
        return 0

    def format_message(self, flags, source, status, language, slot, count, arguments):
        assert (flags, source, language, count, arguments) == (0x1300, 0, 0x400, 0, 0)
        self.events.append(("message", status))
        if self.no_message:
            return 0
        data = self.message.encode("utf-16-le")
        address = self.memory.malloc(len(data))
        self.memory.data(address)[:] = data
        self.memory.store(slot, 0, address, 8)
        return len(data) // 2

    def local_free(self, address):
        self.events.append(("local-free", address))
        self.memory.free(address)
        return 0

    def copy_bytes(self, address, size):
        if self.copy_error is not None:
            raise self.copy_error
        return self.memory.bytes(address, size)


@pytest.fixture
def provider(monkeypatch):
    module = _load()
    memory = RawMemory()
    registry = Registry(memory)
    bindings = {
        "_malloc": memory.malloc, "_stack_alloc": memory.stack_alloc, "_free": memory.free,
        "_is_null": lambda address: address == 0,
        "_store_i8": lambda p, o, v: memory.store(p, o, v, 1),
        "_store_i32": lambda p, o, v: memory.store(p, o, v, 4),
        "_store_i64": lambda p, o, v: memory.store(p, o, v, 8),
        "_load_i32": lambda p, o: memory.load(p, o, 4),
        "_load_i64": lambda p, o: memory.load(p, o, 8),
        "_atomic_exchange": memory.exchange, "_atomic_load": memory.atomic_load,
        "_RegOpenKeyExW": registry.open, "_RegCloseKey": registry.close,
        "_RegQueryValueExW": registry.query, "_FormatMessageW": registry.format_message,
        "_LocalFree": registry.local_free, "_new_bytes": registry.copy_bytes,
        "_error_pending": lambda: 0,
        "_win_error_code": lambda status: {2: -2, 3: -2, 5: -13, 6: -9, 87: -22}.get(status, -5),
    }
    for name, function in bindings.items():
        monkeypatch.setattr(module, name, function)
    return module, memory, registry


def test_nonwindows_winreg_remains_module_not_found(monkeypatch):
    import sys
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(ModuleNotFoundError) as caught:
        _load(SOURCE.with_name("winreg.py"))
    assert caught.value.name == "winreg"


@pytest.mark.parametrize("target,available", (
    ("x86_64-pc-windows-msvc", True),
    ("x86_64-unknown-linux-gnu", False),
    ("arm64-apple-darwin", False),
))
def test_public_and_private_registry_providers_share_windows_only_route(target, available):
    from pcc.frontends.python.provider_platform import (
        provider_exists, restore_provider_platform, select_provider_platform,
    )
    previous = select_provider_platform(target)
    try:
        assert provider_exists("winreg") is available
        assert provider_exists("_winreg_windows") is available
    finally:
        restore_provider_platform(previous)


def test_readonly_open_uses_real_pointer_and_wide_key(provider):
    m, memory, win = provider
    assert m.HKEY_LOCAL_MACHINE == 0xFFFFFFFF80000002
    with pytest.raises(TypeError):
        m.HKEYType()
    with m.OpenKeyEx(m.HKEY_LOCAL_MACHINE, "Software\\𐐀", access=m.KEY_READ | m.KEY_WOW64_64KEY) as key:
        assert bool(key) and int(key) == win.handle
        assert win.events == [("open", -2147483646, "Software\\𐐀", 0, m.KEY_READ | m.KEY_WOW64_64KEY)]
        assert len(memory.heap) == 1  # only the owner's cell; input already freed
    assert not key and int(key) == 0
    key.Close()
    m.CloseKey(key)
    assert win.events.count(("close", win.handle)) == 1
    key._dispose()
    assert not memory.heap
    m.CloseKey(None)
    m.CloseKey(0)
    assert win.events.count(("close", win.handle)) == 1


def test_failed_open_never_closes_undefined_result_and_releases_all_buffers(provider):
    m, memory, win = provider
    win.open_status = 5
    win.write_failed_output = True
    with pytest.raises(PermissionError) as caught:
        m.OpenKey(m.HKEY_LOCAL_MACHINE, "Missing")
    assert caught.value.winerror == 5 and caught.value.errno == 13
    assert caught.value.strerror == "System message"
    assert ("message", 5) in win.events
    assert not any(row[0] == "close" for row in win.events)
    assert not memory.heap


@pytest.mark.parametrize("allocation", (1, 2))
def test_open_allocation_failure_has_no_native_handle_or_leak(provider, allocation):
    m, memory, win = provider
    memory.fail_at = allocation
    with pytest.raises(MemoryError):
        m.OpenKey(m.HKEY_CURRENT_USER, "Name")
    assert not win.events and not memory.heap


@pytest.mark.parametrize("failure", (False, True))
def test_close_consumes_handle_once_even_if_native_close_fails(provider, failure):
    m, memory, win = provider
    key = m.OpenKey(m.HKEY_CURRENT_USER, None)
    win.close_status = 6 if failure else 0
    if failure:
        with pytest.raises(OSError) as caught:
            key.Close()
        assert caught.value.winerror == 6
    else:
        key.Close()
    assert int(key) == 0
    key.Close()
    key._dispose()
    assert win.events.count(("close", win.handle)) == 1
    assert not memory.heap


def test_detach_transfers_raw_handle_and_does_not_close_owner(provider):
    m, memory, win = provider
    win.handle = -2147483646
    key = m.OpenKey(m.HKEY_LOCAL_MACHINE, None)
    raw = key.Detach()
    assert raw == m.HKEY_LOCAL_MACHINE and not key and key.Detach() == 0
    key.Close()
    key._dispose()
    assert not any(row[0] == "close" for row in win.events)
    m.CloseKey(raw)
    assert win.events[-1] == ("close", win.handle)
    assert not memory.heap


def test_concurrent_close_uses_one_atomic_exchange_owner(provider):
    m, memory, win = provider
    key = m.OpenKey(m.HKEY_CURRENT_USER, None)
    barrier = threading.Barrier(3)
    failures = []
    def close():
        barrier.wait()
        try:
            key.Close()
        except BaseException as error:
            failures.append(error)
    threads = [threading.Thread(target=close) for _ in range(2)]
    for thread in threads:
        thread.start()
    barrier.wait()
    for thread in threads:
        thread.join(timeout=3)
        assert not thread.is_alive()
    assert not failures
    assert win.events.count(("close", win.handle)) == 1
    assert [row[2] for row in memory.events if row[0] == "exchange"].count(win.handle) == 1
    key._dispose()
    assert not memory.heap


def test_context_exception_and_finalizer_close_once(provider):
    m, memory, win = provider
    with pytest.raises(ValueError):
        with m.OpenKey(m.HKEY_CURRENT_USER, None) as key:
            raise ValueError("body")
    assert win.events.count(("close", win.handle)) == 1
    key._dispose()
    assert not memory.heap
    key = m.OpenKey(m.HKEY_CURRENT_USER, None)
    win.close_status = 6  # finalization ignores native close errors
    key.__del__()
    key.__del__()
    assert win.events.count(("close", win.handle)) == 2
    assert not memory.heap


@pytest.mark.parametrize("kind,data,expected", [
    (1, "Aé𐐀\0tail".encode("utf-16-le"), "Aé𐐀"),
    (1, "no terminator".encode("utf-16-le") + b"\x7f", "no terminator"),
    (1, b"\x00\xd8", "\ud800"),
    (2, "%PATH%\0".encode("utf-16-le"), "%PATH%"),
    (7, "a\0b\0\0".encode("utf-16-le"), ["a", "b"]),
    (7, "a\0\0b".encode("utf-16-le"), ["a", "", "b"]),
    (7, b"", []),
    (4, b"\xff\xff\xff\xff", 0xFFFFFFFF),
    (4, b"", 0),
    (11, b"\xff" * 8, 0xFFFFFFFFFFFFFFFF),
    (11, b"", 0),
    (3, b"\x00\xff", b"\x00\xff"),
    (3, b"", None),
    (5, b"\x01\x02\x03\x04", b"\x01\x02\x03\x04"),
    (12345, b"raw", b"raw"),
    (12345, b"", None),
])
def test_query_returns_cpython_registry_type_and_exact_bounded_bytes(provider, kind, data, expected):
    m, memory, win = provider
    win.kind, win.value = kind, data
    with m.OpenKey(m.HKEY_CURRENT_USER, None) as key:
        result = m.QueryValueEx(key, "Namé")
        assert result == (expected, kind)
        assert len(memory.heap) == 1
    key._dispose()
    assert not memory.heap


def test_query_handles_size_race_and_performance_data_without_trusting_more_data_size(provider):
    m, memory, win = provider
    win.kind = m.REG_SZ
    win.value = "long".encode("utf-16-le")
    win.size_status = 234
    win.data_status = [234, 234]
    assert m.QueryValueEx(m.HKEY_PERFORMANCE_DATA, None) == ("long", m.REG_SZ)
    assert [row[3] for row in win.events if row[0] == "query"] == [256, 512, 1024]
    assert not memory.heap


@pytest.mark.parametrize("fault", ("size-status", "query-status", "bad-length", "short-numeric", "copy", "allocation"))
def test_query_failure_releases_temporary_buffers_without_closing_borrowed_key(provider, fault):
    m, memory, win = provider
    win.value = b"x"
    if fault == "size-status":
        win.size_status = 2
    elif fault == "query-status":
        win.data_status = [5]
    elif fault == "bad-length":
        win.force_length = 4
    elif fault == "short-numeric":
        win.kind = m.REG_DWORD
    elif fault == "copy":
        win.copy_error = MemoryError("copy")
    else:
        memory.fail_at = 2  # wide allocation first, data allocation second
    with pytest.raises((OSError, MemoryError)):
        m.QueryValueEx(m.HKEY_CURRENT_USER, "Name")
    assert not memory.heap
    assert not any(row[0] == "close" for row in win.events)


def test_query_dword_growth_bound_does_not_wrap(provider):
    m, memory, win = provider
    win.size_hint = 0xFFFFFFFF
    win.data_status = [234]
    with pytest.raises(MemoryError):
        m.QueryValueEx(m.HKEY_CURRENT_USER, None)
    assert [row[3] for row in win.events if row[0] == "query"] == [0xFFFFFFFF]
    assert not memory.heap


@pytest.mark.parametrize("access", (2, 4, 0x20, 0x20006, 0xF003F, 0x02000000))
def test_write_or_privilege_access_refused_before_any_win32_call(provider, access):
    m, memory, win = provider
    with pytest.raises(NotImplementedError):
        m.OpenKey(m.HKEY_LOCAL_MACHINE, "ReadOnly", access=access)
    with pytest.raises(NotImplementedError):
        m.CreateKey(m.HKEY_LOCAL_MACHINE, "NoWrite")
    with pytest.raises(NotImplementedError):
        m.SetValueEx(m.HKEY_LOCAL_MACHINE, "NoWrite", 0, m.REG_SZ, "value")
    assert not memory.heap and not win.events


def test_hkey_and_names_do_not_truncate(provider):
    m, memory, win = provider
    for value in (0x10000000000000000, -0x8000000000000001):
        with pytest.raises(OverflowError):
            m.OpenKey(value, None)
    with pytest.raises(TypeError):
        m.OpenKey(object(), None)
    with pytest.raises(ValueError):
        m.OpenKey(m.HKEY_CURRENT_USER, "name\0tail")
    with pytest.raises(TypeError):
        m.QueryValueEx(m.HKEY_CURRENT_USER, 123)
    assert not memory.heap and not win.events


def _function(tree, name, *, owner=None):
    nodes = tree.body if owner is None else next(
        node.body for node in tree.body if isinstance(node, ast.ClassDef) and node.name == owner)
    return next(node for node in nodes if isinstance(node, ast.FunctionDef) and node.name == name)


def _calls(node, name):
    return [item for item in ast.walk(node) if isinstance(item, ast.Call)
            and isinstance(item.func, ast.Name) and item.func.id == name]


def _source_handle_contract(text):
    """Source-bound structure of the actual single-close owner.

    Combined with the actual source model above, only the atomically taken
    handle can reach a close. The failure output is cleared before raising;
    the zeroed owner exists prior to native acquisition. This is not a GC
    core or Win32 implementation proof.
    """
    tree = ast.parse(text)
    take = _function(tree, "_take_handle")
    exchange, = _calls(take, "_atomic_exchange")
    assert ast.unparse(exchange) == '_atomic_exchange("xchg", slot, 0, 0, "acq_rel")'.replace('"', "'")
    for method in ("Close", "Detach", "_dispose"):
        body = _function(tree, method, owner="HKEYType")
        assert len(_calls(body, "_take_handle")) == 1
        assert not _calls(body, "_peek_handle")
    close = _function(tree, "Close", owner="HKEYType")
    assert ast.unparse(close.body[0]) == "handle = _take_handle(self._slot)"
    native_close, = _calls(close, "_RegCloseKey")
    assert ast.unparse(native_close) == "_RegCloseKey(handle)"
    assert ast.unparse(close.body[1].test) == "handle"
    detach = _function(tree, "Detach", owner="HKEYType")
    assert ast.unparse(detach.body[0]) == "return _unsigned_address(_take_handle(self._slot))"
    assert not _calls(detach, "_RegCloseKey")
    dispose = _function(tree, "_dispose", owner="HKEYType")
    invalidation = next(node for node in dispose.body if ast.unparse(node) == "self._slot = 0")
    cleanup, = [node for node in dispose.body if isinstance(node, ast.Try)]
    assert ast.unparse(cleanup.body[0]) == "handle = _take_handle(slot)"
    assert ast.unparse(cleanup.body[1].test) == "handle"
    final_close, = _calls(dispose, "_RegCloseKey")
    assert ast.unparse(final_close) == "_RegCloseKey(handle)"
    assert invalidation.lineno < _calls(dispose, "_take_handle")[0].lineno < final_close.lineno
    assert [ast.unparse(node) for node in cleanup.finalbody] == ["_free(slot)"]
    assert len(_calls(dispose, "_free")) == 1
    init = _function(tree, "__init__", owner="HKEYType")
    assert ast.unparse(_calls(init, "_store_i64")[0]) == "_store_i64(slot, 0, 0)"
    opened = _function(tree, "OpenKey")
    native_open, = _calls(opened, "_RegOpenKeyExW")
    assert ast.unparse(native_open) == "_RegOpenKeyExW(handle, wide, reserved, access, owner._slot)"
    assert _calls(opened, "HKEYType")[0].lineno < native_open.lineno
    failed = next(node for node in ast.walk(opened) if isinstance(node, ast.If) and ast.unparse(node.test) == "status")
    assert ast.unparse(failed.body[0]) == "_store_i64(owner._slot, 0, 0)"
    assert ast.unparse(failed.body[1]) == "_fail(status)"
    attempt, = [node for node in opened.body if isinstance(node, ast.Try)]
    failure, = attempt.handlers
    assert ast.unparse(failure.type) == "BaseException"
    assert ast.unparse(failure.body[0].test) == "owner is not None"
    assert ast.unparse(failure.body[0].body[0]) == "owner._dispose()"
    assert ast.unparse(failure.body[1]) == "raise"
    assert ast.unparse(attempt.finalbody[0].test) == "wide"
    assert ast.unparse(attempt.finalbody[0].body[0]) == "_free(wide)"
    return True


def test_actual_source_single_close_contract_and_failing_mutations():
    original = SOURCE.read_text()
    assert _source_handle_contract(original)
    mutations = [
        ('_atomic_exchange("xchg", slot, 0, 0, "acq_rel")', '_atomic_load(slot, 0, "acquire")'),
        ("handle = _take_handle(self._slot)", "handle = _peek_handle(self._slot)"),
        ("return _unsigned_address(_take_handle(self._slot))", "return _unsigned_address(_peek_handle(self._slot))"),
        ("self._slot = 0\n        try:\n            handle = _take_handle(slot)", "try:\n            handle = _take_handle(slot)"),
        ("_store_i64(owner._slot, 0, 0)\n            _fail(status)", "_fail(status)"),
        ("status = _RegCloseKey(handle)", "status = _RegCloseKey(self._slot)"),
        ("                _RegCloseKey(handle)\n        finally:", "                _RegCloseKey(slot)\n        finally:"),
        ("            _free(slot)\n\n    def __del__", "            pass\n\n    def __del__"),
        ("owner._dispose()\n        raise", "pass\n        raise"),
        ("_RegOpenKeyExW(handle, wide, reserved, access, owner._slot)", "_RegOpenKeyExW(handle, wide, reserved, access, wide)"),
    ]
    for old, new in mutations:
        assert old in original
        with pytest.raises((AssertionError, ValueError, StopIteration)):
            _source_handle_contract(original.replace(old, new, 1))
