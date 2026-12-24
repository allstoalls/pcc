"""Control-flow and ownership regressions for Python for-target rebinding."""

from __future__ import annotations

from tests.owned_ir_validation import verify_ir_text

import re
import subprocess
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from pcc.frontends.python.codegen.for_loop_lowering import (
    _for_prepare_owned_object_target,
    ir,
)
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.pipeline_modes import PyPipelineError


def _compile_to_ll(tmp_path: Path, source: str, name: str) -> str:
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / f"{name}.py"
    out = tmp_path / f"{name}.ll"
    src.write_text(textwrap.dedent(source), encoding="utf-8")
    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    return out.read_text(encoding="utf-8")


def _function_body(ir_text: str, suffix: str) -> str:
    match = re.search(
        r"define\s+[^\n]*@[A-Za-z0-9_]*"
        + re.escape(suffix)
        + r"\s*\([^)]*\)[^{]*\{(.+?)\n\}",
        ir_text,
        re.DOTALL,
    )
    assert match is not None, ir_text
    return match.group(1)


def _assert_owned_error_slot_clear(body: str, name: str) -> None:
    # Both constant ownership and a live flag/phi may guard the real slot.
    # A false-only clear of the dummy slot is not evidence of local cleanup.
    error = re.search(r"^err.exit:\n(.*?)(?=^[A-Za-z0-9_.]+:|\Z)", body, re.M | re.S)
    finish = re.search(r"^err.finish:\n(.*?)(?=^[A-Za-z0-9_.]+:|\Z)", body, re.M | re.S)
    assert error is not None and finish is not None, body
    cleanup = error.group(1)
    root_clear = re.search(r"@pcc_gc_store_root\(ptr (%" + re.escape(name) + r"[\w.]*), ptr null\)", cleanup)
    assert root_clear is not None, cleanup
    selected = root_clear.group(1)
    if ".err.active.slot" in selected:
        # The ownership flag selects the local's own slot; otherwise an empty
        # owner slot is cleared.
        assert re.search(
            re.escape(selected) + r" = select i1 (?:true|%" + re.escape(name)
            + r"[\w.]*), ptr %" + re.escape(name) + r"(?:\.addr|\.err\.slot)[\w.]*, ptr %(?:"
            + re.escape(name) + r"\.err\.empty|err\.empty\.owner)[\w.]*",
            cleanup,
        ), cleanup
    else:
        assert ".addr" in selected or ".err.slot" in selected, cleanup
    assert "@pcc_gc_frame_leave" not in cleanup
    assert "br label %err.finish" in cleanup
    assert "@pcc_gc_frame_leave" in finish.group(1)


def test_live_cpython_native_target_join_remains_fail_closed():
    """Do not replace an arbitrary foreign object with a lossy pcc projection."""
    host = SimpleNamespace(
        env={"item": (object(), ir.IntType(8).as_pointer(), object())},
        # Inside a def, with no module global of that name (read since
        # 816fb03fa, before the binding domains are compared).
        _module_globals={},
        current_func_def=object(),
        _cpy_env_flags={"item": True},
        # A live pre-loop value is the whole reason the two representations
        # would have to join; the drop below is only reachable for a dead one.
        _for_target_pre_value_is_dead=lambda _ident: False,
    )

    with pytest.raises(
        L1CodegenError,
        match="cannot join a CPython-backed for-target with a native object binding",
    ):
        _for_prepare_owned_object_target(host, "item", object())


# These cases need an iterable in the CPython domain. A builtin module used as
# a value is still a libpython object, so ``module.digits`` (with
# ``module = string``) is a CPython ``str``, short and deterministic. Without
# libpython such a function compiles to a stub that raises when called, but
# the join is checked while its body is lowered. An imported module's
# functions no longer serve: since 0dba50e0 ``import`` binds pcc's own module,
# so ``fnmatch.filter`` returns a native list.
# ``test_join_source_is_in_the_cpython_domain`` checks the source. A native
# ``list`` parameter supplies the other domain.
_JOIN_CASES = {
    "cpython_binding_then_native_loop": (
        """
        token = module.digits
        total = 0
        for token in values:
            total = total + 1
        return total
        """,
        True,
    ),
    "native_loop_then_cpython_loop": (
        """
        total = 0
        for token in values:
            total = total + 1
        for token in module.digits:
            total = total + 1
        return total
        """,
        True,
    ),
    "read_only_before_the_loop": (
        """
        token = module.digits
        total = len(token)
        for token in values:
            total = total + 1
        return total
        """,
        True,
    ),
    "read_after_the_loop_is_live": (
        """
        token = module.digits
        for token in values:
            pass
        return len(token)
        """,
        False,
    ),
    "binding_loop_nested_in_binding_loop": (
        """
        total = 0
        for token in values:
            for token in module.digits:
                total = total + 1
        return total
        """,
        False,
    ),
    "comprehension_binding_the_name_is_its_own_scope": (
        # Each ``token`` in the generator expression names its own variable
        # (Language Reference 6.2.4), so it reads nothing the loop below
        # could have left behind -- even though that loop sits in another
        # loop, where every read in the function counts.
        """
        total = 0
        for value in values:
            if any(token == value for token in values):
                total = total + 1
            for token in module.digits:
                total = total + 1
        return total
        """,
        True,
    ),
    "comprehension_outermost_iterable_reads_the_enclosing_name": (
        # The outermost iterable is evaluated in the enclosing scope, so it
        # still reads the loop's ``token`` (or its pre-loop value).
        """
        token = module.digits
        for token in values:
            pass
        return len([token for token in token])
        """,
        False,
    ),
    "comprehension_without_the_name_reads_the_enclosing_one": (
        """
        token = module.digits
        for token in values:
            pass
        return len([value for value in values if value == token])
        """,
        False,
    ),
    "read_reachable_through_an_enclosing_back_edge": (
        """
        token = module.digits
        total = 0
        n = 0
        while n < 2:
            total = total + len(token)
            for token in values:
                total = total + 1
            n = n + 1
        return total
        """,
        False,
    ),
}


_JOIN_PRELUDE = (
    "import string\n\n\ndef probe(values: list) -> int:\n    module = string"
)


def test_join_source_is_in_the_cpython_domain(tmp_path):
    """The live cases below are refused only if ``module.digits`` is.

    Should pcc bind a builtin module value natively, every live case would
    compile for that reason alone; this names the cause.
    """
    source = _JOIN_PRELUDE + "\n    token = module.digits\n    return len(token)\n"
    body = _function_body(_compile_to_ll(tmp_path, source, "join_source"), "probe")
    # Only a function that needs libpython is replaced by the stub.
    assert body.lstrip().startswith("strict.nolib.stub:"), (
        "module.digits is no longer a CPython-domain value:\n" + body
    )


@pytest.mark.parametrize("case", sorted(_JOIN_CASES))
def test_mixed_domain_for_target_joins_only_when_the_pre_value_is_dead(
    tmp_path, case
):
    """A for-target may cross representation domains iff nothing observes it.

    ``for x in it:`` rebinds ``x``; the pre-loop value survives only along the
    zero-iteration edge.  A CPython pointer and a native pcc object are both
    ``i8*`` but carry different ownership, and the name holds one compile-time
    domain flag, so preserving one representation into the other's slot is
    what has to be refused -- not the rebinding itself.  When no read can
    reach the zero-iteration edge the old binding is simply dropped.

    The live cases are the ones that keep the analysis honest: a read after
    the loop, a binding loop nested in another (whose body reads belong to
    either loop), a read that an enclosing ``while`` back edge makes
    reachable again after the loop, and a comprehension that reads the
    enclosing name -- through its outermost iterable, or because none of its
    clauses binds it.  A comprehension that binds the name is its own scope.
    """
    body, should_compile = _JOIN_CASES[case]
    source = _JOIN_PRELUDE + textwrap.dedent(
        body
    ).replace("\n", "\n    ")
    if should_compile:
        _compile_to_ll(tmp_path, source, "join_" + case)
        return
    # A native compiler's exit status reaches the test as a pipeline error.
    with pytest.raises((L1CodegenError, PyPipelineError), match="for-target"):
        _compile_to_ll(tmp_path, source, "join_" + case)


def test_zero_iteration_preserves_prior_target_and_owned_root(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        from typing import Any

        def last(values: list[Any]) -> Any:
            item: int = 7
            for item in values:
                pass
            return item
        """,
        "for_target_scalar_object_join",
    )
    body = _function_body(ir_text, "last")
    assert re.search(r"%item\.addr(?:\.\d+)? = alloca ptr", body), body
    assert "item.for.obj.addr" not in body, body
    # ``item: int = 7`` is boxed on the object slot: either the historical
    # ``py_int_from_i64`` call or, since the exact-int tagged lane, a tagged
    # immediate handed to the ownership-transferring root store.
    assert re.search(r"@py_int_from_i64\(|%int\.lit\.tagged", body), body
    assert "@pcc_gc_frame_enter" in body, body
    assert re.search(r"@pcc_gc_store_root(?:_take)?\(", body), body
    _assert_owned_error_slot_clear(body, "item")
    assert not re.search(
        r"store\s+ptr\s+(?!null\b)[^,]+,\s+ptr\s+%item\.addr",
        body,
    ), body


def test_for_target_root_store_is_the_only_old_owner_release(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        from typing import Any

        def replace(values: list[Any]) -> Any:
            item: int = 7
            for item in values:
                pass
            return item
        """,
        "for_target_root_store_transfer",
    )
    body = _function_body(ir_text, "replace")
    # Rebinding is one root-slot replacement.  The generic branchy local
    # release before root-store would make pcc_gc_store_root decref the stale
    # old slot value a second time.
    transfer_match = re.search(
        r"(?ms)^for\.lst\.body\.\d+:.*?^\s*br label %for\.lst\.step\.\d+",
        body,
    )
    assert transfer_match is not None, body
    loop_body = transfer_match.group(0)
    assert "item.owned.release" not in loop_body, loop_body
    # The incoming element's reference moves into the slot with one
    # ownership-transferring root store; the former pin / store_root / unpin
    # / release quartet is gone (per-op row ``for_over_list``).
    assert "@pcc_gc_store_root_take(" in loop_body, loop_body
    assert "@pcc_gc_store_root(" not in loop_body, loop_body
    assert "@pcc_gc_pin(" not in loop_body, loop_body
    assert "@pcc_gc_release(" not in loop_body, loop_body


def test_enumerate_then_dyn_list_and_reversed_reuse_one_valid_target_slot(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        def probe(lines: list[str]) -> int:
            indexes = []
            index: int = 99
            for index, line in enumerate(lines):
                indexes.append(index)
            total: int = 0
            for index in indexes:
                total = total + index
            for index in reversed(indexes):
                total = total + index
            return total + index
        """,
        "for_target_enumerate_reuse",
    )
    body = _function_body(ir_text, "probe")
    assert re.search(r"%index\.addr(?:\.\d+)? = alloca ptr", body), body
    assert "index.for.obj.addr" not in body, body
    assert body.count("@pcc_gc_store_root") >= 2, body
    assert not re.search(r"store\s+ptr\s+%for\.elem[^,]*,\s+ptr\s+%index\.addr", body), body


def test_range_induction_is_separate_from_python_visible_target(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        def probe() -> int:
            total: int = 0
            for index in range(3):
                total = total + index
                index = 100
            return total
        """,
        "range_target_rebind",
    )
    body = _function_body(ir_text, "probe")
    # mem2reg may promote the private counter alloca to a phi, while the
    # semantic ``int`` target may use its exact-object projection.  The two
    # names must nevertheless remain distinct and body rebinding must never
    # publish 100 into compiler induction state.
    assert re.search(
        r"%index\.range\.addr(?:\.\d+)?(?:\.0|\.phi)? = (?:alloca|phi) i64",
        body,
    ), body
    # The visible target owns its own slot: a loop object slot, an exact
    # i64 slot, or the entry-planned object slot of the local.
    assert "index.for.obj.addr" in body or re.search(
        r"%index\.addr(?:\.\d+)? = alloca (?:i64|ptr)",
        body,
    ), body
    assert not re.search(
        r"store i64 100, ptr %index\.range\.addr",
        body,
    ), body
    assert re.search(
        r"%next[^=]*= add i64 %index\.range\.addr[^,]*, 1",
        body,
    ), body


def test_nested_same_name_range_has_independent_induction_counters(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        def probe() -> int:
            total: int = 0
            for index in range(3):
                for index in range(2):
                    total = total + 1
            return total
        """,
        "range_nested_same_target",
    )
    body = _function_body(ir_text, "probe")
    assert len(re.findall(
        r"%index\.range\.addr(?:\.\d+)?(?:\.0|\.phi)? = (?:alloca|phi) i64",
        body,
    )) == 2, body
    # The visible target owns its own slot: a loop object slot, an exact
    # i64 slot, or the entry-planned object slot of the local.
    assert "index.for.obj.addr" in body or re.search(
        r"%index\.addr(?:\.\d+)? = alloca (?:i64|ptr)",
        body,
    ), body


def test_unbound_enumerate_target_is_planned_before_later_dyn_rebind(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        def probe(lines: list[str]) -> int:
            indexes = []
            for index, line in enumerate(lines):
                indexes.append(index)
            for index in indexes:
                pass
            for index in reversed(indexes):
                pass
            return len(indexes)
        """,
        "for_target_unbound_enumerate_join",
    )
    body = _function_body(ir_text, "probe")
    # The enumerate assignment and both dynamic loops share an entry-planned
    # object slot.  In particular, the second loop must not box an i64 alloca
    # that the zero-iteration enumerate path never initialized.
    assert re.search(r"%index\.addr(?:\.\d+)? = alloca ptr", body), body
    assert "index.for.obj.addr" not in body, body
    assert not re.search(r"%index\.addr(?:\.\d+)? = alloca i64", body), body
    assert "@py_int_from_i64" in body, body


def test_dyn_tuple_unpack_reuses_planned_exact_int_slot_with_valid_ir(tmp_path):
    """A later Dyn tuple target must honor the function-level int plan.

    Type inference intentionally leaves elements from ``list[Any]`` dynamic.
    The earlier ``enumerate`` binding still commits ``index`` to one exact-int
    object slot for the whole function, so tuple unpack must transfer the
    owned object into that slot instead of unboxing it to i64 first.
    """

    ir_text = _compile_to_ll(
        tmp_path,
        """
        from typing import Any

        def probe(lines: list[str]) -> int:
            for index, line in enumerate(lines):
                pass
            candidate: dict[str, object] = {"events": []}
            events = list(candidate["events"])
            for index, kind, payload in events:
                pass
            return index
        """,
        "for_target_dyn_tuple_unpack_join",
    )
    body = _function_body(ir_text, "probe")
    assert re.search(r"%index\.addr(?:\.\d+)? = alloca ptr", body), body
    # Every value reaches the slot through a root operation, never a raw
    # store; the unpacked element moves from its rooted operand.
    assert not re.search(
        r"store\s+ptr\s+(?!null\b)[^,]+,\s+ptr\s+%index\.addr",
        body,
    ), body
    assert re.search(
        r"@pcc_gc_root_move\(ptr %index\.addr[\w.]*, ptr %unpack\.item\.operand",
        body,
    ), body
    verify_ir_text(ir_text)


def test_dyn_for_target_can_rebind_to_exact_int_in_the_planned_slot(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        from typing import Any
        from pcc.extern import c_abi_typed_export

        @c_abi_typed_export("pcc_for_then_exact", "i64", ("ptr",))
        def probe(values: list[Any]) -> int:
            value: int = 7
            for value in values:
                pass
            value = 1 << 70
            return value
        """,
        "for_target_dyn_then_exact",
    )
    body = _function_body(ir_text, "pcc_for_then_exact")
    assert len(re.findall(r"%value\.addr(?:\.\d+)? = alloca ptr", body)) == 1, body
    assert "value.for.obj.addr" not in body, body
    assert "@py_int_shl" in body, body
    assert "@py_int_to_i64" in body, body
    assert not re.search(r"store\s+i64\s+[^,]+,\s+ptr\s+%value\.addr", body), body


def test_method_dyn_for_target_restores_its_exact_int_projection(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        from typing import Any

        class Counter:
            def probe(self, values: list[Any]) -> int:
                value: int = 7
                for value in values:
                    pass
                value = 1 << 70
                return value
        """,
        "method_for_target_dyn_then_exact",
    )
    body = _function_body(ir_text, "Counter_probe")
    assert len(re.findall(r"%value\.addr(?:\.\d+)? = alloca ptr", body)) == 1, body
    assert "value.for.obj.addr" not in body, body
    assert "@py_int_shl" in body, body
    assert not re.search(r"store\s+i64\s+[^,]+,\s+ptr\s+%value\.addr", body), body


def test_for_target_join_covers_zero_nonzero_break_continue_and_error_edges(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        from typing import Any

        def choose(values: list[Any], stop: bool) -> Any:
            value: int = 41
            try:
                for value in values:
                    if value == "skip":
                        continue
                    if stop:
                        break
            except ValueError:
                pass
            return value
        """,
        "for_target_control_edges",
    )
    body = _function_body(ir_text, "choose")
    assert re.search(r"%value\.addr(?:\.\d+)? = alloca ptr", body), body
    assert "value.for.obj.addr" not in body, body
    _assert_owned_error_slot_clear(body, "value")
    assert "@pcc_gc_frame_leave" in body, body
    assert "@pcc_gc_release" in body, body


def test_enumerate_i64_target_rebound_from_dyn_list_verifies_and_runs(
    tmp_path,
    monkeypatch,
    pcc_runtime_archive,
):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    src = tmp_path / "for_target_join_run.py"
    exe = tmp_path / "for_target_join_run.out"
    fixture = (
        Path(__file__).resolve().parents[1]
        / "fixtures"
        / "for_target_representation_join_runtime.py"
    )
    src.write_text(fixture.read_text(encoding="utf-8"), encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        backend="self",
    )
    run = subprocess.run(
        [str(exe)],
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    assert run.stdout == "7\nb\n99\n6\n0\n3\n7\n1\n7\nb\n3\n6\n"


def test_for_target_owned_state_is_function_local(tmp_path):
    ir_text = _compile_to_ll(
        tmp_path,
        """
        from typing import Any

        def first(values: list[Any]) -> Any:
            item: int = 7
            for item in values:
                pass
            return item

        def second(item: Any) -> Any:
            return item
        """,
        "for_target_function_state_isolation",
    )
    first = _function_body(ir_text, "first")
    second = _function_body(ir_text, "second")
    assert re.search(r"%item\.addr(?:\.\d+)? = alloca ptr", first), first
    assert "item.for.obj.addr" not in first, first
    assert "item.for.obj.addr" not in second, second
    assert "item.for.err" not in second, second
    assert "ret.retain" in second, second


def test_repeated_dict_iteration_reuses_one_native_object_target(tmp_path):
    """A copied dict and its typed source must agree on the target lane."""
    ir_text = _compile_to_ll(
        tmp_path,
        """
        def names_after_refresh(values: dict[str, str]) -> list[str]:
            previous = values.copy()
            names = []
            for key in previous:
                names.append(key)
            for key in values:
                if key not in previous:
                    names.append(key)
            return names
        """,
        "for_target_repeated_dict_iteration",
    )
    body = _function_body(ir_text, "names_after_refresh")
    # One object slot carries ``key`` through both loops: the entry-planned
    # local slot, or a loop object slot when the name had none.
    assert re.findall(r"%key\.(?:for\.obj\.)?addr(?:\.\d+)? = alloca (\w+)", body) == ["ptr"], body
    assert body.count("@py_dict_loop_keys") == 2, body
