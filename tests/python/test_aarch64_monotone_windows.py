"""Private necessary-window history: no false negatives on dirty output."""
from pcc.backend import self_backend_aarch64_semantics as sem
from pcc.backend import self_backend_aarch64_typed_peepholes as pee
from pcc.backend.indexed_phase_timing import (
    ModulePhaseTiming, mark_worker_owned_finalize_timing,
    worker_owned_finalize_timing_is_stable,
)
from pcc.backend.self_backend_aarch64_window_mask import (
    NecessaryWindowMask, ZERO_TEST, CSET_BRANCH, SIGN_LOAD, TLV_CALL,
)
from pcc.backend.self_backend_value_arena import CompilerIntArena
import pytest

def codes(*names):
    return [sem.semantic_opcode_id(name) for name in names]

@pytest.mark.parametrize("before,after,start,end,bit", [
    (("ldr","mov","sxtw"),("ldr","sxtw"),1,1,SIGN_LOAD),
    (("movz","mov","cbz"),("movz","cbz"),1,1,ZERO_TEST),
    (("cmp","cset","mov","sturb","cbnz"),("cmp","cset","sturb","cbnz"),2,2,CSET_BRANCH),
    (("adrp","mov","add","ldr","blr"),("adrp","add","ldr","blr"),1,1,TLV_CALL),
    (("cmp","mov","mov","sturb","cbz"),("cmp","cset","sturb","cbz"),1,2,CSET_BRANCH),
])
def test_dirty_windows_can_create_new_candidate(before,after,start,end,bit):
    mask=NecessaryWindowMask()
    for code in codes(*before): mask.observe_initial(code)
    mask.finish_initial()
    assert mask.absent(bit)
    ids=CompilerIntArena()
    headers=CompilerIntArena()
    try:
        for index,code in enumerate(codes(*after)):
            ids.append(index);headers.append4(code,0,0,0)
        mask.note_edit(start,end)
        mask.finish_edits(ids,headers)
        assert not mask.absent(bit)
    finally:
        ids.close();headers.close()

def test_monotone_history_never_clears_and_revocation_is_permanent():
    mask=NecessaryWindowMask()
    for code in codes("movz","cbz"): mask.observe_initial(code)
    mask.finish_initial()
    assert not mask.absent(ZERO_TEST)
    mask.revoke()
    assert not mask.absent(CSET_BRANCH)
    mask.finish_initial()
    assert not mask.absent(CSET_BRANCH)

def test_real_finalize_timer_requires_private_marker_and_rejects_instance_hooks(monkeypatch):
    from pcc.backend import indexed_phase_timing as timing
    import sys
    monkeypatch.setattr(sys,"stderr",timing._ORIGINAL_FINALIZE_STREAM)
    public=ModulePhaseTiming("public")
    assert not worker_owned_finalize_timing_is_stable(public)
    owned=ModulePhaseTiming("owned")
    mark_worker_owned_finalize_timing(owned)
    assert worker_owned_finalize_timing_is_stable(owned)
    monkeypatch.setattr(owned,"begin_backend_finalize",lambda phase:123)
    assert not worker_owned_finalize_timing_is_stable(owned)

def test_real_finalize_timer_rejects_custom_class_and_logger(monkeypatch):
    from pcc.backend import indexed_phase_timing as timing
    import sys
    monkeypatch.setattr(sys,"stderr",timing._ORIGINAL_FINALIZE_STREAM)
    class Custom(ModulePhaseTiming):
        pass
    custom=Custom("custom")
    mark_worker_owned_finalize_timing(custom)
    assert not worker_owned_finalize_timing_is_stable(custom)
    owned=ModulePhaseTiming("owned")
    mark_worker_owned_finalize_timing(owned)
    assert worker_owned_finalize_timing_is_stable(owned)
    monkeypatch.setattr(timing,"_write_event",lambda *args,**kwargs:None)
    assert not worker_owned_finalize_timing_is_stable(owned)


def test_preinstalled_custom_stderr_cannot_become_canonical(monkeypatch):
    # Execute the real module initialization with a custom stream already
    # installed; merely capturing sys.stderr at import is not authority.
    import importlib.util
    import io
    import sys
    from pcc.backend import indexed_phase_timing as timing
    custom = io.StringIO()
    monkeypatch.setattr(sys, "stderr", custom)
    spec = importlib.util.spec_from_file_location(
        "pcc.backend._test_preinstalled_finalize_timer", timing.__file__)
    assert spec is not None and spec.loader is not None
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    owned = fresh.ModulePhaseTiming("owned")
    fresh.mark_worker_owned_finalize_timing(owned)
    assert fresh._ORIGINAL_FINALIZE_STREAM is sys.__stderr__
    assert not fresh.worker_owned_finalize_timing_is_stable(owned)
    monkeypatch.setattr(sys, "stderr", sys.__stderr__)
    assert fresh.worker_owned_finalize_timing_is_stable(owned)

@pytest.mark.parametrize("mutation", ["complete", "name", "stderr"])
def test_finalize_owner_rejects_remaining_logger_hooks(monkeypatch, mutation):
    from pcc.backend import indexed_phase_timing as timing
    import io
    import sys
    monkeypatch.setattr(sys, "stderr", timing._ORIGINAL_FINALIZE_STREAM)
    owned = timing.ModulePhaseTiming("owned")
    timing.mark_worker_owned_finalize_timing(owned)
    assert timing.worker_owned_finalize_timing_is_stable(owned)
    if mutation == "complete":
        monkeypatch.setattr(owned, "complete_backend_finalize", lambda *_: None)
    elif mutation == "name":
        monkeypatch.setattr(timing, "_bounded_module_name", lambda _: "custom")
    else:
        monkeypatch.setattr(sys, "stderr", io.StringIO())
    assert not timing.worker_owned_finalize_timing_is_stable(owned)
