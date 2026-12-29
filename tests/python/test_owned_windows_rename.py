"""Windows renames and file names: runtime bodies over a deterministic ABI model.

These are host controls and single-module IR/object emission checks, not
Windows execution. No test builds or links a runtime archive, executes
generated code or loads a DLL.
"""
from __future__ import annotations

import ast
import re

import pytest

from tests.python.owned_runtime_model import ROOT, Ptr, Runtime


class WindowsRuntime(Runtime):
    def __init__(self):
        super().__init__()
        self.last_error = 999
        self.ns.update({
            'target_sys_platform': lambda: self.cstr('win32'),
            'utf16': lambda p: self.wide(self.raw(p).decode()),
            'GetLastError': lambda: self.last_error,
        })
        tree = ast.parse((ROOT / 'pcc/runtime/py/freestanding_windows.py').read_text())
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('error', 'error_code')]
        for node in functions:
            node.decorator_list = []
        exec(compile(ast.Module(functions, type_ignores=[]), 'windows-errors', 'exec'), self.ns)
        self.load(ROOT / 'pcc/runtime/py/freestanding_windows_directory.py')

    def wide(self, text):
        data = text.encode('utf-16-le') + b'\0\0'
        pointer = self.alloc(len(data))
        pointer.memory.data[:] = data
        return pointer

    def wide_text(self, pointer, length=None):
        if length is None:
            length = 0
            while self.byte(pointer, length) or self.byte(pointer, length + 1):
                length += 2
        return self.raw_count(pointer, length).decode('utf-16-le')


@pytest.fixture
def windows():
    model = WindowsRuntime()
    yield model
    assert not model.frames and not model.handles and not model.leases


@pytest.mark.parametrize('name', ('..', '.', r'a\b', 'a/b', 'a:b', 'x\0y', ''))
def test_windows_relative_names_are_single_components(windows, name):
    assert windows.ns['tempdir_component_valid'](windows.wide(name), len(name.encode('utf-16-le'))) == 0


@pytest.mark.parametrize('name', ('CON.x', 'nul', 'lpt1.txt', 'normal.', 'normal ', 'CONIN$', '前缀.bad*', 'a?', '前缀<bad'))
def test_windows_ambiguous_dos_leaf_is_rejected(windows, name):
    assert windows.ns['tempdir_dos_leaf_valid'](windows.wide(name), len(name.encode('utf-16-le'))) == 0


@pytest.mark.parametrize('name', ('program.exe', '前缀', 'console', 'com10', '.config'))
def test_windows_ordinary_names_are_accepted(windows, name):
    length = len(name.encode('utf-16-le'))
    assert windows.ns['tempdir_component_valid'](windows.wide(name), length) == 1
    assert windows.ns['tempdir_dos_leaf_valid'](windows.wide(name), length) == 1


@pytest.mark.parametrize('function,replace', (('rename_file', 1), ('rename_new_file', 0)))
@pytest.mark.parametrize('source,destination,name', (
    (r'C:\base\owned\program.exe.tmp', r'C:\base\owned\program.exe', 'program.exe'),
    (r'C:\base\owned\old', r'C:\base\owned\x', 'x'),
    # Another directory, or a leaf that Win32 and NT read differently.
    (r'C:\base\other\old', r'C:\base\owned\new', None),
    (r'C:\base\owned\nested\old', r'C:\base\owned\new', None),
    (r'C:\base\owned\old', r'C:\base\owned\new.', None),
    (r'C:\base\owned\old', 'C:\\base\\owned\\', None),
))
def test_windows_rename_within_an_owned_directory_gives_the_new_name_alone(
        windows, source, destination, name, function, replace):
    calls = []

    def move(first, second, flags):
        calls.append(('move', windows.wide_text(first), windows.wide_text(second), flags))
        windows.last_error = 32  # The owner's handle refuses the whole path.
        return 0

    def open_source(path, access, share, security, disposition, flags, template):
        assert (access, share, disposition, flags) == (65536 | 1048576, 7, 3, 35651584)
        calls.append(('open', windows.wide_text(path)))
        return 7

    def set_information(handle, io_status, information, size, kind):
        length = windows.read(information, 16)
        assert (handle, kind, windows.byte(information, 0)) == (7, 10, replace)
        assert size == 24 + length and windows.read(information, 8) in (0, None)
        name = Ptr(information.memory, information.offset + 20)
        calls.append(('rename', windows.wide_text(name, length)))
        return 0

    def zeroed(count, size):
        pointer = windows.alloc(count * size)
        windows.memset(pointer, 0, count * size)
        return pointer

    windows.ns.update({
        'errno_from_windows': lambda code: {2: 2, 5: 13, 32: 13, 183: 17}.get(code, 22),
        'note_error': lambda code, number: None,
        'MoveFileExW': move, 'CreateFileW': open_source, 'calloc': zeroed,
        'NtSetInformationFile': set_information, 'CloseHandle': lambda handle: calls.append(('close',)) or 1,
        'component_valid': windows.ns['tempdir_component_valid'],
        'dos_leaf_valid': windows.ns['tempdir_dos_leaf_valid'],
    })
    tree = ast.parse((ROOT / 'pcc/runtime/py/freestanding_windows.py').read_text())
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name in ('rename_file', 'rename_new_file', 'rename_path', 'rename_within_directory')]
    for node in functions:
        node.decorator_list = []
    exec(compile(ast.Module(functions, type_ignores=[]), 'windows-rename', 'exec'), windows.ns)
    status = windows.ns[function](windows.cstr(source), windows.cstr(destination))
    moved = [('move', source, destination, replace)]
    if name is None:
        assert status == -13 and calls == moved
    else:
        assert status == 0
        assert calls == [*moved, ('open', source), ('rename', name), ('close',)]


def test_windows_named_system_imports_are_exact():
    from pcc.backend.pe_x86_64 import system_dll
    assert system_dll('NtCreateFile') == 'NTDLL.dll'
    assert system_dll('RtlNtStatusToDosError') == 'NTDLL.dll'
    assert system_dll('SetFileInformationByHandle') == 'KERNEL32.dll'
    assert system_dll('ConvertStringSecurityDescriptorToSecurityDescriptorW') == 'ADVAPI32.dll'


@pytest.mark.parametrize('module,target', (
    ('freestanding_windows_directory', 'x86_64-pc-windows-msvc'),
    ('freestanding_windows', 'x86_64-pc-windows-msvc'),
    ('freestanding_platform_fs', 'x86_64-pc-windows-msvc'),
    ('freestanding_platform_fs', 'x86_64-unknown-linux-gnu'),
    ('freestanding_platform_fs', 'aarch64-apple-darwin'),
    ('py_file_open', 'x86_64-pc-windows-msvc'),
))
def test_platform_module_emission(tmp_path, module, target):
    """Closed-world validation and owned emission; no link or execution."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.owned_runtime_build import _compile_runtime_module, runtime_ir_passes
    from pcc.ir.optimization.driver import optimize_ir

    runtime = ROOT / 'pcc/runtime'
    output = tmp_path / (module + '.ll')
    _compile_runtime_module(module, str(runtime / 'py' / (module + '.py')), str(output), target)
    text = optimize_ir(output.read_text(), runtime_ir_passes(str(runtime)))
    payload = emit_owned_object(text, target)
    magic = b'\x7fELF' if 'linux' in target else (b'\xcf\xfa\xed\xfe' if 'darwin' in target else b'\x64\x86')
    assert payload.startswith(magic)
    if module == 'freestanding_platform_fs' and 'windows' not in target:
        has_windows_calls = bool(re.search(r'\bcall\b[^\n]*@"?pcc_win_', text))
        assert not has_windows_calls, 'Non-Windows object must not reference Windows-only leaves'
