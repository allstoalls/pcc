"""A reader of a replaced builtin can use its final meaning in its first export."""

from pathlib import Path

import pytest

from pcc.frontends.python import (
    module_export_cache,
    pipeline,
    pipeline_frontend_metadata_worker as metadata,
    pipeline_frontend_workers as workers,
)


def _export(root, run, sources, chunks, *, cached=False):
    paths = []
    names = list(sources)
    for name, text in sources.items():
        path = root / (name + ".py")
        path.write_text(text, encoding="utf-8")
        paths.append(str(path))
    work = root / run
    trees = work / "ast"
    trees.mkdir(parents=True)
    kept = None
    if cached:
        kept = module_export_cache.ProgramExports(str(root / "cache"), "compiler", paths, names, str(trees))
    visits = []

    def execute(path):
        job = workers.read_worker_manifest(path)
        if job["job_kind"] == "export":
            marks = metadata.read_replaced_definitions(str(trees))
            visits.append({names[i]: marks.get(names[i], []) for i in job["assigned_indices"]})
        return pipeline.run_python_multi_codegen_worker(path)

    result = pipeline._build_python_frontend_shared_exports_parallel(
        str(work), paths, names, chunks, ["pcc1"], entry_module="main", sibling_inits=(),
        ir_scaffold_mode="on", verbose=False, max_parallel=2, oversized_chunk_count=0,
        safe_parallel=2, ast_dir=str(trees), kept_exports=kept, run_worker_manifest_in_process=execute,
    )
    return visits, metadata.read_replaced_definitions(str(trees)), {
        name: (trees / f"module_{i}.json").read_bytes() for i, name in enumerate(names)
    }, Path(result).read_bytes()


WRITER = "import builtins\nbuiltins.answer = 42\n"
READER = "def read():\n    return answer\n"
MARKS = ["builtins.answer"]


def test_reader_and_unrelated_batch_member_export_once(tmp_path):
    modules = {"main": WRITER, "reader": READER, "other": "flag = True\n"}
    visits, marks, trees, _ = _export(tmp_path, "only", modules, [[0], [1, 2]])
    assert visits == [{"main": []}, {"reader": MARKS, "other": []}]
    assert marks == {"reader": MARKS}
    assert b"_pcc_live_answer" in trees["reader"]
    assert b"_pcc_live_answer" not in trees["other"]


@pytest.mark.parametrize("cached", [False, True])
def test_rebound_definition_keeps_the_builtin_mark_on_both_visits(tmp_path, cached):
    modules = {
        "main": WRITER + "import reader\nreader.hook = None\n",
        "reader": READER + "def hook():\n    return 3\n",
        "only": READER,
    }
    visits, marks, trees, _ = _export(tmp_path, "mixed", modules, [[0], [1], [2]], cached=cached)
    both = ["hook", *MARKS]
    assert visits == [{"main": []}, {"reader": MARKS}, {"only": MARKS}, {"reader": both}]
    assert marks == {"reader": both, "only": MARKS}
    assert b"_pcc_live_answer" in trees["reader"] and b"__pcc_def1__hook" in trees["reader"]
    if cached:
        hits, same_marks, same_trees, _ = _export(tmp_path, "warm", modules, [[0, 1, 2]], cached=True)
        assert hits == [] and same_marks == marks and same_trees == trees


def test_unchanged_reader_uses_a_different_cache_key_when_writer_changes(tmp_path):
    modules = {"main": "import reader\n", "reader": READER}
    chunks = [[0, 1]]
    _, _, original, _ = _export(tmp_path, "plain", modules, chunks, cached=True)
    assert b"_pcc_live_answer" not in original["reader"]
    patched = dict(modules, main=WRITER + modules["main"])
    visits, _, changed, output = _export(tmp_path, "patched", patched, chunks, cached=True)
    assert visits == [{"main": []}, {"reader": MARKS}]
    assert b"_pcc_live_answer" in changed["reader"]
    _, _, fresh, reference = _export(tmp_path, "cold", patched, [[0], [1]])
    assert fresh == changed and reference == output
    visits, marks, plain, _ = _export(tmp_path, "back", modules, chunks, cached=True)
    assert visits == [] and marks == {} and plain == original


def test_repeated_batch_keeps_reader_sibling_and_lexical_shadow(tmp_path):
    sources = {
        "main": WRITER + "import service\nservice.work = None\n",
        "service": "def work():\n    return 1\n",
        "reader": READER,
        "shadow": "def local(answer):\n    return answer\n",
    }
    visits, _, trees, _ = _export(tmp_path, "group", sources, [[0], [1, 2, 3]])
    assert visits[1:] == [
        {"service": [], "reader": MARKS, "shadow": MARKS},
        {"service": ["work"], "reader": MARKS, "shadow": MARKS},
    ]
    assert b"_pcc_live_answer" in trees["reader"] and b"_pcc_live_answer" not in trees["shadow"]
    assert b"__pcc_def1__work" in trees["service"]


def test_translation_marks_program_readers_but_not_library_modules(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline_frontend_parallel as parallel

    def library(path):
        return Path(path).stem == "gettext"

    monkeypatch.setattr(parallel, "library_source", library)
    text = "def translate():\n    return _('word')\n"
    visits, marks, trees, _ = _export(tmp_path, "translation", {"main": text, "gettext": text}, [[0, 1]])
    assert visits == [{"main": ["builtins._"], "gettext": []}]
    assert marks == {"main": ["builtins._"]}
    assert b"_pcc_live__" in trees["main"] and b"_pcc_live__" not in trees["gettext"]


def test_reader_scan_leaves_a_parse_failure_to_its_worker(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline_frontend_parallel as parallel

    def unavailable(*args):
        raise OSError("unavailable later source")

    monkeypatch.setattr(parallel, "_own_sources", unavailable)
    with pytest.raises(pipeline.PyPipelineError, match="parse failed for main"):
        _export(tmp_path, "broken", {"main": "def bad(:\n", "reader": READER}, [[0], [1]])


@pytest.mark.integration
def test_reader_observes_late_writes(tmp_path, pcc_runtime_archive, python_program_compiler):
    import subprocess
    import sys

    reader = tmp_path / "reader.py"
    reader.write_text(READER + "def hook():\n    return 1\n", encoding="utf-8")
    script = tmp_path / "main.py"
    script.write_text(
        "import reader, builtins\n"
        "def run():\n"
        "    builtins.answer = 42\n"
        "    print(reader.read(), reader.hook())\n"
        "    reader.hook = reader.read\n"
        "    builtins.answer = 71\n"
        "    print(reader.read(), reader.hook())\n"
        "run()\n",
        encoding="utf-8",
    )
    expected = subprocess.run([sys.executable, "-B", str(script)], capture_output=True, timeout=30, check=True)
    assert expected.stdout.splitlines() == [b"42 1", b"71 71"]
    app = tmp_path / "app"
    python_program_compiler(str(script), str(app), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(app)], capture_output=True, timeout=30, check=True)
    assert (actual.stdout, actual.stderr) == (expected.stdout, expected.stderr)
