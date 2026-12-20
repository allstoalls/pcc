"""Contextual checks need the body facts of modules they never lower."""

from types import SimpleNamespace
import weakref

import pytest

from pcc.frontends.python import pipeline, pipeline_context
from scripts import contextual_fallback as diagnostic


def test_worker_bodies_are_consumed_in_order_and_checked(monkeypatch, tmp_path):
    class Module:
        pass

    refs = []

    def read(path):
        assert all(ref() is None for ref in refs)
        tree = Module()
        tree.name = "left" if not refs else "wrong"
        refs.append(weakref.ref(tree))
        return tree

    monkeypatch.setattr(pipeline, "_read_py_ast_wire", read)
    bodies = diagnostic._selected_bodies(tmp_path, [(3, "left"), (6, "right")])
    assert next(bodies).name == "left"
    with pytest.raises(ValueError, match="right.*wrong"):
        next(bodies)


def test_missing_module_or_graph_fails_before_lowering(monkeypatch):
    with pytest.raises(ValueError, match="unknown contextual"):
        diagnostic.check_selected(["a"], ["a"], ["b"], jobs=1, ir_scaffold_mode="on")
    monkeypatch.setattr(pipeline, "_order_module_inits", lambda *args: [])
    monkeypatch.setattr(pipeline, "_python_frontend_worker_command_prefix", lambda: ["test"])
    monkeypatch.setattr(pipeline, "_build_python_frontend_shared_exports_parallel",
                        lambda *args, **kwargs: "unused")
    monkeypatch.setattr(pipeline, "_read_native_exports_wire", lambda _: ({"a": {}}, {}))
    with pytest.raises(ValueError, match="incomplete"):
        diagnostic.check_selected(["a", "b"], ["a", "b"], ["a"], jobs=1, ir_scaffold_mode="on")


@pytest.mark.parametrize("mode", ["on", "off"])
def test_worker_context_matches_serial_ir_across_shards(tmp_path, monkeypatch, mode):
    sources = {
        "client": (
            "from api import add, pause\n"
            "callback = add\n"
            "def compute() -> int:\n    return callback(20, 22)\n"
            "def run():\n    pause()\n"
        ),
        "api": "from leaf import add, pause\n",
        **{f"extra{i}": "x = 1\n" for i in range(diagnostic.EXPORT_BATCH_SIZE)},
        "leaf": (
            "from pcc.virtual_thread import yield_now\n"
            "def add(a: int, b: int) -> int:\n    return a + b\n"
            "def pause():\n    yield_now()\n"
        ),
    }
    srcs = []
    for name, text in sources.items():
        path = tmp_path / (name + ".py")
        path.write_text(text, encoding="utf-8")
        srcs.append(str(path))
    names = list(sources)
    selected = ["client", "api"]
    serial = tmp_path / "serial"
    workers = tmp_path / "workers"
    serial.mkdir()
    workers.mkdir()
    expected = pipeline.compile_contextual_per_module_fallback_counts(
        srcs, names, selected, ir_scaffold_mode=mode, emit_ir_dir=str(serial),
    )
    loads = []
    read = pipeline._read_py_ast_wire

    def observe(path):
        tree = read(path)
        loads.append(tree.name)
        return tree

    monkeypatch.setattr(pipeline, "_read_py_ast_wire", observe)
    actual = diagnostic.check_selected(
        srcs, names, selected, jobs=2, ir_scaffold_mode=mode, emit_ir_dir=str(workers),
    )
    assert list(actual) == loads == selected
    assert expected == actual and all(count >= 0 for count in actual.values())
    for module in selected:
        name = module + ".ll"
        assert (serial / name).read_bytes() == (workers / name).read_bytes()


def test_worker_codegen_error_retains_diagnostic(monkeypatch, tmp_path, capsys):
    from pcc.frontends.python import type_infer

    def fail(*args, **kwargs):
        raise ValueError("selected body failed")

    monkeypatch.setattr(type_infer, "infer_module", fail)
    counts = pipeline_context._contextual_counts_from_exports(
        ["a.py"], ["a"], ["a"], iter([SimpleNamespace(name="a")]), ["a"],
        {"a": {}}, {}, "a", [], "on", str(tmp_path),
    )
    assert counts == {"a": -1}
    assert "a: ValueError: selected body failed" in capsys.readouterr().err
    assert (tmp_path / "a.error.txt").read_text() == "ValueError: selected body failed\n"
