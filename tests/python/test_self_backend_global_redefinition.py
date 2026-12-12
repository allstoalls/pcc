"""A self-backend module defines each global once.

Recursive-stdlib emit-llvm output concatenates one section per module, and
internal names such as frame maps and exception messages repeat across those
sections with different values. The parser kept the first definition and
dropped the rest, so a later module's function read another module's frame
map. A conflicting redefinition now fails instead of miscompiling.
"""

from __future__ import annotations

import pytest

from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend import BackendUnavailable

HEADER = 'target triple = "arm64-apple-darwin"\n'


def test_conflicting_global_definitions_are_rejected():
    text = HEADER + (
        "@.pcc.map.2 = internal constant i64 -5\n"
        "@.pcc.map.2 = internal constant i64 -2\n"
    )
    with pytest.raises(BackendUnavailable, match="conflicting definitions of global @.pcc.map.2"):
        parse_self_backend_module(text)


def test_identical_repeated_definition_parses_once():
    text = HEADER + (
        "@.pcc.map.2 = internal constant i64 -5\n"
        "@.pcc.map.2 = internal constant i64 -5\n"
    )
    module = parse_self_backend_module(text)
    assert [g.name for g in module.globals_] == [".pcc.map.2"]


def test_ir_bundle_preserves_module_local_symbols_and_rejects_public_conflicts():
    from tests.owned_ir_validation import verify_ir_bundle

    def section(name, global_line, function):
        return (
            "; ---- module: " + name + " ----\n" + HEADER + global_line + "\n"
            "define i64 @" + function + "() {\nentry:\n  ret i64 1\n}\n"
        )

    a = section("alpha", "@.exc.msg.6 = internal constant i64 5", "alpha_f")
    b = section("beta", "@.exc.msg.6 = internal constant i64 7", "beta_f")
    progress = []
    names, definitions = verify_ir_bundle(a + b, target="arm64-apple-darwin",
                                          progress=lambda *event: progress.append(event))
    assert progress == [(name, phase, state) for name in ("alpha", "beta")
                        for phase in ("parse", "verify") for state in ("started", "complete")]
    assert names == ("alpha", "beta")
    assert definitions == {"alpha_f": 1, "beta_f": 1}
    with pytest.raises(BackendUnavailable, match="conflicting definitions"):
        parse_self_backend_module(a + b)
    bad_local = section("beta", "@.exc.msg.6 = internal constant i64 7\n"
                        "@.exc.msg.6 = internal constant i64 8", "beta_f")
    with pytest.raises(BackendUnavailable, match="conflicting definitions"):
        verify_ir_bundle(a + bad_local, target="arm64-apple-darwin")
    duplicate_public = section("beta", "@shared = global i64 7", "alpha_f")
    with pytest.raises(AssertionError, match="duplicate public IR definition"):
        verify_ir_bundle(a + duplicate_public, target="arm64-apple-darwin")
    public_a = section("alpha", "@shared = global i64 5", "alpha_f")
    public_b = section("beta", "@shared = global i64 7", "beta_f")
    with pytest.raises(AssertionError, match="duplicate public IR definition"):
        verify_ir_bundle(public_a + public_b, target="arm64-apple-darwin")
    with pytest.raises(AssertionError, match="duplicate IR bundle module"):
        verify_ir_bundle(a + a, target="arm64-apple-darwin")
    with pytest.raises(AssertionError, match="invalid module target declaration"):
        verify_ir_bundle(a + b.replace(HEADER, ""), target="arm64-apple-darwin")
    with pytest.raises(AssertionError, match="invalid IR bundle prefix"):
        verify_ir_bundle("unexpected\n" + a + b, target="arm64-apple-darwin")


def test_compiled_bundle_with_different_borrowed_frame_maps(tmp_path):
    from pcc.frontends.python.pipeline import compile_python_multi
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.owned_ir_validation import verify_ir_bundle

    left = tmp_path / "left.py"
    right = tmp_path / "right.py"
    left.write_text("def left(a, b):\n    return a\n")
    right.write_text("def right(a, b, c):\n    return b\n")
    output = tmp_path / "combined.ll"
    target = host_target_triple()
    compile_python_multi([str(left), str(right)], str(output),
                         emit_llvm_only=True, entry_module="left",
                         module_names=["left", "right"], target_triple=target)
    text = output.read_text()
    with pytest.raises(BackendUnavailable, match="conflicting definitions of global"):
        parse_self_backend_module(text)
    names, definitions = verify_ir_bundle(text, target=target)
    assert names == ("left", "right")
    assert definitions["user_left_left"] == definitions["user_right_right"] == 1
