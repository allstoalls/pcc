"""pwd on the POSIX targets, its absence on Windows, and the signal numbers there."""

import builtins
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from pcc.frontends.python import provider_platform
from tests.host_stdlib_ports import load_call_port


ROOT = Path(__file__).resolve().parents[2]
_FIELDS = ("pw_name", "pw_passwd", "pw_uid", "pw_gid",
           "pw_gecos", "pw_dir", "pw_shell")
_VALUES = ("record-name", "record-password", 17, 23,
           "record-gecos", "record-home", "record-shell")


def _load_source(path, name, platform, visible=None):
    """Execute unchanged source with target sys and explicit provider imports."""
    module = ModuleType(name)
    module.__file__ = str(path)
    real_import = builtins.__import__

    def target_import(name, globals=None, locals=None, fromlist=(), level=0):
        if visible is not None and name in visible:
            return visible[name]
        if name == "sys":
            return SimpleNamespace(platform=platform, implementation=sys.implementation)
        if name == "pwd" and platform == "win32":
            raise ModuleNotFoundError("No module named 'pwd'", name="pwd")
        return real_import(name, globals, locals, fromlist, level)

    module.__dict__["__builtins__"] = dict(vars(builtins), __import__=target_import)
    # The stock signal module registers enum members through sys.modules.
    # Register this exact temporary source module, then restore the host.
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, name, module)
        exec(compile(path.read_text(), str(path), "exec"), module.__dict__)
    return module


def _provider(name, platform):
    return _load_source(ROOT / "pcc" / "stdlib" / (name + ".py"),
                        "_pcc_" + name + "_" + platform, platform)


def test_pwd_record_contract():
    pwd = load_call_port("pwd")
    record = pwd.struct_passwd(_VALUES)
    assert len(record) == 7
    assert tuple(record) == _VALUES and record == _VALUES
    assert record == pwd.struct_passwd(_VALUES)
    assert record != pwd.struct_passwd(_VALUES[:-1] + ("other-shell",))
    assert hash(record) == hash(_VALUES)
    assert repr(record) == "pwd.struct_passwd(" + ", ".join(
        name + "=" + repr(value) for name, value in zip(_FIELDS, _VALUES)
    ) + ")"
    assert (record.n_fields, record.n_sequence_fields, record.n_unnamed_fields) == (7, 7, 0)
    for name, value in zip(_FIELDS, _VALUES):
        assert getattr(record, name) == value
    assert record[2] == 17 and record[-1] == "record-shell"
    assert record[1:3] == _VALUES[1:3]
    assert record.index(23) == 3 and record.count("record-name") == 1
    with pytest.raises(AttributeError):
        record.pw_dir = "changed"
    for values in (_VALUES[:-1], _VALUES + ("extra",)):
        with pytest.raises(TypeError, match=r"takes a 7-sequence \(" + str(len(values)) + "-sequence given"):
            pwd.struct_passwd(values)


def test_pwd_invalid_arguments_precede_any_lookup():
    pwd = load_call_port("pwd")

    def forbidden(*key):
        pytest.fail("invalid arguments reached the user database")

    pwd._users = SimpleNamespace(user_by_id=forbidden, user_by_name=forbidden)
    with pytest.raises(TypeError):
        pwd.getpwnam(b"record-name")
    with pytest.raises(ValueError):
        pwd.getpwnam("record-name\0suffix")
    with pytest.raises(TypeError):
        pwd.getpwuid(1.5)
    for uid in (-2, 4294967295, 4294967296, 2 ** 70):
        with pytest.raises(KeyError, match=r"getpwuid\(\): uid not found'$"):
            pwd.getpwuid(uid)


def test_pwd_missing_entries_name_the_key():
    pwd = load_call_port("pwd")
    asked = []
    pwd._users = SimpleNamespace(user_by_id=asked.append, user_by_name=asked.append)
    with pytest.raises(KeyError) as caught:
        pwd.getpwnam("mis\udcff")
    assert caught.value.args == ("getpwnam(): name not found: 'mis\\udcff'",)
    with pytest.raises(KeyError, match="uid not found: 1"):
        pwd.getpwuid(1)
    # -1 is the id that every system call refuses; CPython looks it up too.
    with pytest.raises(KeyError, match="uid not found: -1"):
        pwd.getpwuid(-1)
    assert asked == [b"mis\xff", 1, -1]


@pytest.mark.parametrize("target,exists", (
    ("x86_64-pc-windows-msvc", False), ("x86_64-unknown-linux-gnu", True), ("arm64-apple-darwin", True)))
def test_windows_has_no_user_database(target, exists):
    previous = provider_platform.select_provider_platform(target)
    try:
        assert [provider_platform.provider_exists(name) for name in ("pwd", "grp")] == [exists, exists]
    finally:
        provider_platform.restore_provider_platform(previous)


def test_windows_signal_module_has_the_windows_numbers():
    # signal.py is the stock wrapper; target numbers belong to PCC's
    # owned _signal provider, not whichever _signal the host loaded.
    native = _provider("_signal", "win32")
    signal = _load_source(ROOT / "pcc/stdlib/signal.py", "_pcc_signal_win32", "win32",
                          {"_signal": native})
    assert (signal.SIGBREAK, signal.CTRL_C_EVENT, signal.CTRL_BREAK_EVENT, signal.NSIG) == (21, 0, 1, 23)
    assert not hasattr(signal, "SIGUSR1") and not hasattr(signal, "SIGCHLD")
    assert {int(value) for value in signal.valid_signals()} == {2, 4, 8, 11, 15, 21, 22}
    assert signal.Signals(21).name == "SIGBREAK"
    assert signal.Signals(22).name == "SIGABRT"


def test_build_tool_test_module_collects_without_windows_pwd_or_signal():
    path = ROOT / "tests/python/test_py_stdlib_build_tool_closure.py"
    module = _load_source(path, "_pcc_build_tool_windows_contract", "win32")
    assert module.host_pwd is None
    assert module.port_signal is not None
    assert callable(module.test_pwd_struct_passwd_sequence_surface_matches_cpython)
    assert callable(module.test_signal_constants_names_and_valid_set_match_cpython)


def test_build_tool_windows_probe_excludes_only_explicitly_unsupported_providers():
    path = ROOT / "tests/python/test_py_stdlib_build_tool_closure.py"
    module = _load_source(path, "_pcc_build_tool_windows_probe", "win32")

    probe = module._build_tool_probe_for_target()
    assert "import pwd\n" not in probe and "import signal\n" not in probe
    assert "SIGKILL" not in probe and "SIGUSR1" not in probe
    for retained in ("runpy-api", "codec-decode", "uuid4-shape"):
        assert retained in probe
    module.host_pwd = object()
    assert module._build_tool_probe_for_target() == module._COMPILED_PROBE


def test_build_tool_windows_record_and_validation_execute_real_bodies():
    path = ROOT / "tests/python/test_py_stdlib_build_tool_closure.py"
    module = _load_source(path, "_pcc_build_tool_windows_values", "win32")
    module.test_pwd_struct_passwd_sequence_surface_matches_cpython()
    module.test_pwd_lookup_input_validation_matches_cpython()


@pytest.mark.parametrize("target, taken", [
    ("x86_64-pc-windows-msvc", "a"),
    ("aarch64-unknown-linux-gnu", "d"),
    ("arm64-apple-darwin", "b"),
])
def test_star_imports_of_the_target_platform_are_exports(target, taken):
    from pcc.frontends.python.pipeline_closed_world import _closed_world_exporting_imports
    from pcc.frontends.python.py_lift import parse_and_lift

    module = parse_and_lift(
        "import sys\n"
        "if sys.platform == 'win32':\n    from a import *\n"
        "elif sys.platform != 'linux':\n    from b import *\n"
        "elif sys.platform == 'cygwin':\n    from c import *\n"
        "else:\n    from d import *\n",
        "m.py", "m",
    )
    previous = provider_platform.select_provider_platform(target)
    try:
        found = _closed_world_exporting_imports(module, "m", "m.py", {"a", "b", "c", "d"})
        prefix = provider_platform.worker_platform_prefix()
    finally:
        provider_platform.restore_provider_platform(previous)
    assert [stmt.module for stmt in found] == [taken]
    platform = provider_platform.platform_of_target(target)
    assert prefix == ("" if platform == sys.platform else " PCC_PROVIDER_PLATFORM=" + platform)
