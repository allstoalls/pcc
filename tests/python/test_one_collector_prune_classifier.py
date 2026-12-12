"""The migration inventory distinguishes forbidden ABI spellings from dependencies."""
from scripts.one_collector import prune_tests


def test_retired_call_and_embedded_native_fixture_stay_visible(tmp_path, monkeypatch):
    monkeypatch.setattr(prune_tests, "NAMES", {"retired_operation"})
    path = tmp_path / "example.py"
    path.write_text(
        'def test_prohibition():\n'
        '    """Previously called retired_operation."""\n'
        '    # 说明：retired_operation has been removed.\n'
        '    assert "retired_operation" not in compile_program()\n'
        'def test_mixed():\n'
        '    assert "retired_operation" not in retired_operation()\n'
        'NATIVE = """void f(void) {\nretired_operation();\n}"""\n'
        'def test_native():\n'
        '    compile_program(NATIVE)\n'
    )
    _, _, cases, _, _ = prune_tests.classify(path)
    assert {node.name: flagged for node, flagged in cases} == {
        "test_prohibition": False, "test_mixed": True, "test_native": True,
    }


def test_review_preserves_archived_input_and_reopens_a_changed_helper(tmp_path, monkeypatch):
    import ast
    import json
    import pytest

    monkeypatch.setattr(prune_tests, "NAMES", {"retired_operation"})
    monkeypatch.setattr(prune_tests, "REPO", tmp_path)
    reviews = tmp_path / "reviews.json"
    monkeypatch.setattr(prune_tests, "RETAINED", reviews)
    (tmp_path / "tests").mkdir()
    result_path = tmp_path / "build/one-collector/prune.json"
    result_path.parent.mkdir(parents=True)
    path = tmp_path / "tests/test_history.py"
    source = ('def read_record():\n    return parse("retired_operation")\n'
              'def test_reader():\n    assert read_record() == 1\n')
    path.write_text(source)
    identity = "tests/test_history.py::test_reader"
    reviews.write_text(json.dumps({identity: {
        "fingerprint": prune_tests.control_fingerprint(source, ast.parse(source).body[1]),
        "reason": "Reads a prior-format sample record.",
    }}))
    assert prune_tests.main(["apply"]) == 0
    report = json.loads(result_path.read_text())
    assert path.read_text() == source and list(report["retained_controls"]) == [identity]
    assert not report["whole"] and not report["partial"]
    path.write_text(source.replace('parse("retired_operation")', "retired_operation()"))
    with pytest.raises(SystemExit, match="require review"):
        prune_tests.main(["apply"])
    assert path.exists() and json.loads(result_path.read_text())["changed_reviews"] == [identity]
