"""Unit ownership, concurrency and result order for the native C frontend."""

from types import SimpleNamespace
import threading

import pytest

from pcc.frontends.c.evaluator import c_evaluator


@pytest.mark.parametrize("fail", [False, True])
def test_native_units_join_parallel_work_in_source_order(monkeypatch, fail):
    compiler = c_evaluator.CEvaluator(backend="self")
    monkeypatch.setattr(c_evaluator, "sys",
                        SimpleNamespace(implementation=SimpleNamespace(name="pcc")))
    rendezvous = threading.Barrier(2, timeout=5)
    entered = []
    finished = []

    def compile_one(unit, base_dir, use_system_cpp, includes, cpp_args, cache_dir,
                    use_cache, level, signature, triple):
        entered.append(threading.get_ident())
        rendezvous.wait()
        assert (base_dir, use_system_cpp, includes, cpp_args) == ("base", False, ["inc"], ["-DX"])
        assert (cache_dir, use_cache, level) == ("cache", False, 2)
        assert (signature, triple) == (compiler.backend_sig, compiler.target_triple)
        finished.append(unit)
        if fail:
            raise ValueError(unit)
        return unit + ".o"

    monkeypatch.setattr(c_evaluator, "_compile_translation_unit_artifact_job", compile_one)
    monkeypatch.setenv("PCC_MACHO_LINK_JOBS", "1")
    args = (["first", "second"], "base", False, 2, ["inc"], ["-DX"], "cache", False, 2)
    if fail:
        with pytest.raises(ValueError, match="first"):
            compiler._compile_translation_units(*args)
    else:
        assert compiler._compile_translation_units(*args) == ["first.o", "second.o"]
    assert len(set(entered)) == 2
    assert sorted(finished) == ["first", "second"]
