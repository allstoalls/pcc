"""One thread on macOS until the program says otherwise: the source against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import darwin_threads_source, extract_darwin_threads
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_darwin_threads.RUNTIME)
PACKAGE = Path(extract_darwin_threads.PACKAGE)
LIFECYCLE = PACKAGE / extract_darwin_threads.LIFECYCLE
SPEAKER = PACKAGE / extract_darwin_threads.SPEAKER


def changed(path, old, new):
    text = path.read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    return text.replace(old, new)


def fact(facts, title):
    body = facts.split(f"def {title}() -> Bool:")[1].split("def ")[0].rstrip()
    return body.endswith("return True")


def test_the_translation_is_that_of_the_source():
    assert Path(darwin_threads_source.__file__).read_text("utf-8") == extract_darwin_threads.translate(), (
        "run python -m pcc.proof.extract_darwin_threads > pcc/proof/darwin_threads_source.py and repair the proof"
    )


#: The theorem as it is to be read. It states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.darwin_threads import undisturbed_on_macos
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Fn, Nat
from pcc.proof.sole_thread import Process, Run, State


def spoken(read: Fn[Nat, Nat], cell: Nat) -> Process:
    return State(1, True, lambda _: False, lambda _: False, lambda _: False, read, cell)


def no_update_is_lost(read: Fn[Nat, Nat], cell: Nat, v: Process, run: Run[spoken(read, cell), v], t: Nat, runs: Eq[v.plain(t), True], has: Eq[
    v.loaded(t), True
]) -> Eq[v.read(t), v.cell]:
    return undisturbed_on_macos(read, cell, v, run, t, runs, has)
'''


def test_the_theorem_says_that_no_update_is_lost():
    Session()._check_source("<claims>", "claims", CLAIMS)


STORE = 'store_i32(global_addr("pcc_sole_thread"), 0, -1)\n'


@pytest.mark.parametrize("name, old, new, title", [
    ("freestanding_darwin_posix.py", "    " + STORE, "", "runtime_start_says_more_first"),
    ("freestanding_darwin_posix.py", "    " + STORE + "    attributes = stack_alloc(64)\n", "    attributes = stack_alloc(64)\n    " + STORE,
     "runtime_start_says_more_first"),
    ("py_gc_backend.py", "__pcc_runtime_port__ = True\n",
     '__pcc_runtime_port__ = True\nanother = extern("pthread_create", (c_ptr, c_ptr, c_ptr, c_ptr), c_int32)\n', "runtime_start_says_more_first"),
    ("py_gc_backend.py", "__pcc_runtime_port__ = True\n",
     '__pcc_runtime_port__ = True\nlater = extern("dispatch_async_f", (c_ptr, c_ptr, c_ptr), c_void)\n', "runtime_start_says_more_first"),
    ("freestanding_metal_runtime.py", "    " + STORE, "", "runtime_announces_foreign_code"),
    ("freestanding_gc_external_resource.py", "    " + STORE, "", "runtime_announces_foreign_code"),
    ("py_extension_loader_runtime.py", "        " + STORE, "        pass\n", "runtime_announces_foreign_code"),
    ("py_extension_loader_runtime.py", "== 105:\n        # On Darwin a C extension", "== 108:\n        # On Darwin a C extension", "runtime_announces_foreign_code"),
    # Another way to open an extension, before the word is taken back.
    ("py_extension_loader_runtime.py", "    if load_i8(target_sys_platform(), 0) != 119:\n        pcc_capi_fork_ready()\n",
     "    _open_retained_extension_image(path)\n", "runtime_announces_foreign_code"),
    ("py_http_runtime.py", 'cstr("/usr/lib/libcurl.4.dylib")', 'cstr("/usr/local/lib/libgo.dylib")', "runtime_announces_foreign_code"),
    ("py_capi_misc_runtime.py", 'darwin_libsystem_symbol(cstr("fwrite"))', 'darwin_libsystem_symbol(cstr("pthread_create"))',
     "runtime_announces_foreign_code"),
    ("py_capi_misc_runtime.py", 'darwin_libsystem_symbol(cstr("fflush"))', 'darwin_libsystem_symbol(cstr("strerror_r"))',
     "runtime_announces_foreign_code"),
    ("py_capi_misc_runtime.py", 'if _is_pcc_owned_file(fp) != 0:\n        return fflush_c(fp)', 'if False:\n        return fflush_c(fp)',
     "runtime_announces_foreign_code"),
    ("freestanding_runtime_debug.py", '    if load_i32(global_addr("pcc_sole_thread"), 0) == 0:\n        store_i32', "    if True:\n        store_i32",
     "nobody_else_says_one"),
    ("py_gc_backend.py", "__pcc_runtime_port__ = True\n",
     '__pcc_runtime_port__ = True\n\n\ndef again():\n    store_i32(global_addr("pcc_sole_thread"), 0, 1)\n', "nobody_else_says_one"),
])
def test_a_runtime_that_breaks_the_rules_is_not_modelled(tmp_path, name, old, new, title):
    for path in RUNTIME.glob("*.py"):
        if path.name != name:
            (tmp_path / path.name).symlink_to(path)
    (tmp_path / name).write_text(changed(RUNTIME / name, old, new), "utf-8")
    assert not fact(extract_darwin_threads.translate(root=str(tmp_path)), title)


@pytest.mark.parametrize("path, old, new, title", [
    (LIFECYCLE, "        if not self.emit_cpy_main_exitcode:\n            emit_process_alone(self)\n        self._emit_thread_safepoint()\n",
     "        self._emit_thread_safepoint()\n        if not self.emit_cpy_main_exitcode:\n            emit_process_alone(self)\n", "main_says_one_before_all"),
    (LIFECYCLE, "        emit_foreign_access(self)\n        self._emit_static_literal_init_call()\n", "        self._emit_static_literal_init_call()\n",
     "modules_announce_foreign_code"),
    (LIFECYCLE, "            emit_foreign_access(self)\n            self._emit_static_literal_init_call()\n",
     "            self._emit_static_literal_init_call()\n", "modules_announce_foreign_code"),
    (SPEAKER, "    if says_threads(host):\n", "    if True:\n", "main_says_one_before_all"),
    (SPEAKER, "            and not belongs_to_pcc(", "            and belongs_to_pcc(", "modules_announce_foreign_code"),
])
def test_a_code_generator_that_breaks_them_is_not_modelled(tmp_path, path, old, new, title):
    (tmp_path / path.name).write_text(changed(path, old, new), "utf-8")
    files = {"lifecycle" if path is LIFECYCLE else "speaker": str(tmp_path / path.name)}
    assert not fact(extract_darwin_threads.translate(**files), title)


@pytest.mark.parametrize("name, old, new", [
    ("_ctypes.py", "if _DARWIN:\n    # A program can call any function of any library from here on.\n    _foreign_code_may_run()\n", ""),
    ("_scproxy.py", 'b"/System/Library/Frameworks/SystemConfiguration.framework/SystemConfiguration\\0"', 'b"/usr/local/lib/libgo.dylib\\0"'),
    ("_socket_darwin.py", 'b"/usr/lib/libSystem.B.dylib\\0"', 'b"/usr/local/lib/libgo.dylib\\0"'),
    ("_scproxy.py", "from _clibrary import open_library as _open_library\n",
     'from _clibrary import open_library as _open_library\nstart = extern("pthread_create", (c_rawptr, c_rawptr, c_rawptr, c_rawptr), c_int)\n'),
])
def test_a_library_module_that_breaks_them_is_not_modelled(tmp_path, name, old, new):
    (tmp_path / "stdlib").mkdir()
    (tmp_path / "stdlib" / name).write_text((PACKAGE / "stdlib" / name).read_text("utf-8"), "utf-8")
    files = {"package": str(tmp_path), "lifecycle": str(LIFECYCLE), "speaker": str(SPEAKER)}
    assert fact(extract_darwin_threads.translate(**files), "own_modules_are_quiet")
    (tmp_path / "stdlib" / name).write_text(changed(PACKAGE / "stdlib" / name, old, new), "utf-8")
    assert not fact(extract_darwin_threads.translate(**files), "own_modules_are_quiet")


def test_a_false_fact_does_not_check():
    with pytest.raises(CheckError):
        Session()._check_source("<wrong>", "wrong", '''
from pcc.proof.darwin_threads_source import runtime_start_says_more_first
from pcc.proof.prelude import Eq, Refl


def wrong() -> Eq[runtime_start_says_more_first(), False]:
    return Refl()
''')
