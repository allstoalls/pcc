"""The startup dispatcher is not the optional semaphore provider."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import sys
import types

import pytest

pytestmark = pytest.mark.usefixtures("host_compiler")

ROOT = Path(__file__).resolve().parents[2]
STDLIB = ROOT / "pcc" / "stdlib"
OWNER = "_multiprocessing"
HOOK = "_pcc_multiprocessing_start"
CALL = [(HOOK, "_run_command")]


def _dispatcher():
    spec = importlib.util.spec_from_file_location(HOOK, STDLIB / (HOOK + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "argv",
    (
        ["pcc1", "canary.py", "-o", "canary1", "--backend", "self"],
        ["program", "-c", "other", "words"],
        ["program", "-c"],
        ["program", "-c", "from some_other_module import main"],
        ["program", "arg", "-c", "from multiprocessing.child import main; main(3)"],
    ),
)
@pytest.mark.parametrize("platform", ("linux", "darwin", "win32"))
def test_ordinary_words_do_not_start_a_multiprocessing_child(argv, platform):
    dispatcher = _dispatcher()
    before = types.ModuleType("__main__")
    modules = {"__main__": before}
    dispatcher._sys = types.SimpleNamespace(
        argv=argv[:], modules=modules, platform=platform,
        exit=lambda: pytest.fail("ordinary argv must not exit"),
    )
    assert dispatcher._run_command() is None
    assert dispatcher._sys.argv == argv
    assert modules == {"__main__": before}


@pytest.mark.parametrize(
    "argv,expected,exit_code",
    (
        (["program", "-c", "from multiprocessing.child import main; main(0)",
          "--multiprocessing-fork"], ["-c", "--multiprocessing-fork"], 0),
        (["program", "-X", "dev", "-c",
          "from multiprocessing.child import main; main(0)"], ["-c"], 0),
        (["program", "-Wignore", "-c",
          "import sys; from multiprocessing.child import main; main(0)",
          "one", "two"], ["-c", "one", "two"], 0),
        (["program", "-c", "from multiprocessing.child import main; main(3)",
          "--multiprocessing-fork"], ["-c", "--multiprocessing-fork"], 3),
    ),
)
def test_child_command_executes_in_fresh_main_and_preserves_exit(monkeypatch, argv, expected, exit_code):
    dispatcher = _dispatcher()
    before = types.ModuleType("__main__")
    # Only the child service is a finite fixture. The real dispatcher,
    # Python exec, import and module replacement must all execute.
    parent = types.ModuleType("multiprocessing")
    parent.__path__ = []
    child = types.ModuleType("multiprocessing.child")
    seen = []

    def main(code):
        seen.append((sys.argv[:], sys.modules["__main__"]))
        if code:
            raise SystemExit(code)

    child.main = main
    parent.child = child
    monkeypatch.setitem(sys.modules, "multiprocessing", parent)
    monkeypatch.setitem(sys.modules, "multiprocessing.child", child)
    monkeypatch.setitem(sys.modules, "__main__", before)
    monkeypatch.setattr(sys, "argv", argv[:])
    # This test exercises the POSIX path even on a Windows host. The
    # unsupported Windows recognized-command branch has its own test.
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(SystemExit) as failure:
        dispatcher._run_command()
    assert (failure.value.code or 0) == exit_code
    assert len(seen) == 1 and seen[0][0] == expected
    after = seen[0][1]
    assert after is sys.modules["__main__"] and after is not before
    assert after.__name__ == "__main__"


def test_windows_recognized_child_is_still_unsupported():
    dispatcher = _dispatcher()
    before = types.ModuleType("__main__")
    argv = ["program", "-c", "from multiprocessing.child import main; main(0)"]
    dispatcher._sys = types.SimpleNamespace(
        platform="win32", argv=argv[:], modules={"__main__": before},
        exit=lambda: pytest.fail("unsupported child must not exec"),
    )
    with pytest.raises(ImportError, match="_multiprocessing is not implemented for Windows"):
        dispatcher._run_command()
    assert dispatcher._sys.argv == argv
    assert dispatcher._sys.modules["__main__"] is before


def test_owned_startup_hook_requires_both_retained_source_paths(tmp_path):
    from pcc.frontends.python.codegen.module_lifecycle_lowering import owned_program_start_calls

    names = [OWNER, HOOK]
    paths = [str(STDLIB / (name + ".py")) for name in names]
    assert owned_program_start_calls(paths, names) == CALL
    for index in range(2):
        shadowed = paths[:]
        user = tmp_path / (names[index] + ".py")
        user.write_text("raise RuntimeError('must not initialize user shadow')\n")
        shadowed[index] = str(user)
        assert owned_program_start_calls(shadowed, names) == []
    assert owned_program_start_calls(paths[:1], names[:1]) == []
    assert owned_program_start_calls(paths[1:], names[1:]) == []


@pytest.mark.parametrize("triple", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
                                    "x86_64-w64-windows-gnu"))
def test_real_lexical_closure_links_separate_owned_hook(tmp_path, triple):
    from pcc.frontends.python.codegen.module_lifecycle_lowering import owned_program_start_calls
    from pcc.frontends.python.pipeline_dependency_closure import _prepare_multi_source_compile_closure
    from pcc.frontends.python.provider_platform import select_provider_platform, restore_provider_platform

    source = tmp_path / "program.py"
    source.write_text("import runpy\nimport sys\ndef dormant():\n    import _multiprocessing\n    return _multiprocessing\nprint(sys.argv)\n")
    old = select_provider_platform(triple)
    try:
        paths, names = _prepare_multi_source_compile_closure(
            [str(source)], ["program"], recursive_stdlib=False,
            ir_scaffold_mode="on", entry_module="program",
        )
        providers = dict(zip(names, paths))
        assert Path(providers[OWNER]) == STDLIB / (OWNER + ".py")
        assert Path(providers[HOOK]) == STDLIB / (HOOK + ".py")
        assert "runpy" in providers and "types" in providers
        assert owned_program_start_calls(paths, names) == CALL
    finally:
        restore_provider_platform(old)


def test_main_ir_starts_only_the_owned_dependency_free_hook(tmp_path):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.codegen.module_lifecycle_lowering import owned_program_start_calls
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    names = ["runpy", OWNER, HOOK]
    sources = [str(STDLIB / (name + ".py")) for name in names]

    def emit(paths):
        typed = infer_module(parse_and_lift("print(42)\n", "<program>", "program"))
        generator = L1CodeGen(typed, ir_scaffold_mode="on")
        generator._module_source_path = str(tmp_path / "program.py")
        generator._sibling_module_inits = tuple(names)
        generator._program_module_names = set(names + ["program"])
        generator._program_start_calls = owned_program_start_calls(paths, names)
        return str(generator.generate(typed))

    ir = emit(sources)
    constant = re.search(r'(@\.pcc\.start\.module\.\d+) = internal constant \[\d+ x i8\] c"([^"]+)"', ir)
    assert constant is not None
    decoded = bytes.fromhex(constant.group(2).replace("\\", ""))
    assert decoded == (HOOK + "\0").encode()
    loads = re.findall(r"@py_compiled_module_import_by_name\(ptr (" + re.escape(constant.group(1)) + r")\)", ir)
    assert len(loads) == 1
    assert "start.command" in ir and "start.load:" in ir
    assert "py_main_module_start" in ir
    assert "strict.nolib.stub" not in ir
    shadowed = sources[:-1] + [str(tmp_path / (HOOK + ".py"))]
    assert ".pcc.start.module." not in emit(shadowed)


def test_entry_cache_admission_distinguishes_owned_hooks_from_same_named_shadows(tmp_path):
    from pcc.frontends.python import module_object_cache as cache

    app = tmp_path / "app.py"
    app.write_text("print(42)\n")
    other = tmp_path / "other.py"
    other.write_text("def unrelated(): return 42\n")
    ast_dir = tmp_path / "ast"
    ast_dir.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    names = ["app", OWNER, HOOK, "other"]
    sources = [str(app), str(STDLIB / (OWNER + ".py")), str(STDLIB / (HOOK + ".py")), str(other)]

    def program(paths):
        return cache.ProgramObjects(
            str(tmp_path / "objects"), "same compiler", paths, names, names[1:],
            str(ast_dir), "app", ({}, {}, {}, "", (), {}),
        )

    owned = program(sources)
    # This is a cache admission fixture, not native object provenance.
    for index, content in ((0, b"owned entry"), (3, b"unrelated import")):
        artifact = work / "object.pco"
        artifact.write_bytes(content)
        report = Path(cache.inputs_path(str(work), index))
        wire = (cache._SCHEMA + "\nprogram\tyes\tapp").encode("utf-8")
        # The worker writes a byte protocol, not a platform text file.
        # On Windows write_text would translate LF to CRLF; the consumer
        # correctly rejects that altered schema line.
        report.write_bytes(wire.replace(b"\n", b"\r\n"))
        owned.store(index, str(work), str(artifact), False, False, 12)
        assert program(sources).read(index) is None
        report.write_bytes(wire)
        owned.store(index, str(work), str(artifact), False, False, 12)
        assert program(sources).read(index)[3] == content

    for index in (1, 2):
        user = tmp_path / (names[index] + ".py")
        user.write_text("raise RuntimeError('must not be startup hook')\n")
        changed = sources[:]
        changed[index] = str(user)
        shadow = program(changed)
        assert shadow.read(0) is None
        assert shadow.read(3)[3] == b"unrelated import"
        assert shadow._program == owned._program
        assert shadow._entry_program != owned._entry_program
    assert program(sources).read(0)[3] == b"owned entry"


def test_actual_contextual_and_worker_entry_ir_agree(tmp_path, monkeypatch):
    import subprocess

    from pcc.frontends.python import symbol_names
    from pcc.frontends.python.pipeline_context import build_closed_world_context, _contextual_counts_from_exports
    from pcc.frontends.python.pipeline_dependency_closure import _order_module_inits
    from pcc.frontends.python.pipeline_exports import _write_native_exports_wire
    from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest

    # Explicit small context plus real worker manifest, not a whole-world
    # native build. The lexical closure test above covers actual admission.
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "off")
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "1")
    monkeypatch.setenv("PCC_SELF_BACKEND_JOBS", "1")
    monkeypatch.setattr(symbol_names, "_distinct_modules", {})
    app = tmp_path / "program.py"
    app.write_text("print(42)\n")
    names = ["program", "runpy", OWNER, HOOK]
    paths = [str(app)] + [str(STDLIB / (name + ".py")) for name in names[1:]]
    siblings = _order_module_inits(paths, names, "program")
    symbol_names.set_program_modules(names)
    parsed, exports, derived = build_closed_world_context(paths, names, profile=None)
    context, worker = tmp_path / "context", tmp_path / "worker"
    context.mkdir()
    worker.mkdir()
    assert _contextual_counts_from_exports(
        paths, names, ["program"], parsed, names, exports, derived, "program",
        siblings, "on", str(context),
    ) == {"program": 0}
    export_file = tmp_path / "exports.json"
    _write_native_exports_wire(str(export_file), exports, derived)
    manifest, result = tmp_path / "worker.manifest", tmp_path / "worker.result"
    write_worker_manifest(
        str(manifest), str(result), str(worker), str(export_file), "", paths,
        names, [0], entry_module="program", sibling_inits=tuple(siblings),
        ir_scaffold_mode="on", verbose=False,
    )
    completed = subprocess.run(
        [sys.executable, "-m", "pcc", "--pcc-python-multi-codegen-worker", str(manifest)],
        capture_output=True, text=True, timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    actual = (worker / "module_0.ll").read_bytes()
    assert actual == (context / "program.ll").read_bytes()
    assert b"start.load:" in actual and b"strict.nolib.stub" not in actual
