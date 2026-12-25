"""Phase U: language-neutral source owner and unchanged C++ link contract.

These tests inspect the emitted support sources with a substituted compile
boundary. They do not execute the C++ compiler, unwinder or native program.
The existing native exception and allocation suites exercise the actual code.
"""
import hashlib

import pytest

from pcc.frontends.cpp import exception_runtime
from pcc.ir import unwinding


X86 = "x86_64-unknown-linux-gnu"
ARM_LINUX = "aarch64-unknown-linux-gnu"
ARM_DARWIN = "arm64-apple-darwin"
WINDOWS = "x86_64-pc-windows-msvc"

# The original marker instruction decoders, retained verbatim. Pin only the
# decoder, not the whole emitting module or unrelated C++ runtime support.
_DECODER_SHA256 = {
    X86: "273070f2f4ebedd7090c5325b0bc48b260d3aeebf1dc75deb1dfa4c841680b12",
    ARM_LINUX: "5c40554a64619fe090049f9ac5cec4e138853f8ae2a90036e3f9483e9a15e413",
    ARM_DARWIN: "5c40554a64619fe090049f9ac5cec4e138853f8ae2a90036e3f9483e9a15e413",
}
_EXPECTED_WALKER = """
__attribute__((weak)) void __pcc_unwind(void *exception, void *frame_pointer) {
    unsigned long *frame = (unsigned long *)frame_pointer;
    for (;;) {
        unsigned long entry = entry_point(frame[1]);
        frame = (unsigned long *)frame[0];
        if (!entry || !frame) break;
        if (entry != 1) __builtin_pcc_unwind(frame, entry, exception);
    }
}
"""
_CPP_WRAPPER = """
static void unwind(struct exception *e, unsigned long *frame) {
    // The supplied frame is the language caller's, not this helper's.
    __pcc_unwind(e, frame);
    __pcc_cxx_terminate();
}
"""


def assert_neutral_source(text, target):
    # Compare the actual source of the shared body, not an unrelated
    # conceptual walker or a status word tested on normal call returns.
    assert text.count("__attribute__((weak)) void __pcc_unwind(") == 1
    assert text.endswith(_EXPECTED_WALKER)
    decoder = text[:-len(_EXPECTED_WALKER)]
    assert hashlib.sha256(decoder.encode("utf-8")).hexdigest() == _DECODER_SHA256[target]
    for foreign in ("__pcc_cxx_", "struct exception", "abort(", "malloc(", "pcc_gc_"):
        assert foreign not in text


@pytest.mark.parametrize("target", [X86, ARM_LINUX, ARM_DARWIN])
def test_shared_source_has_one_weak_opaque_owner_and_old_decoder(target):
    assert unwinding.available(target)
    assert exception_runtime.available(target)
    assert_neutral_source(unwinding.source(target), target)


@pytest.mark.parametrize("before,after", [
    ("entry_point(frame[1])", "entry_point(frame[0])"),
    ("frame = (unsigned long *)frame[0]", "frame = (unsigned long *)frame[1]"),
    ("if (entry != 1)", "if (entry == 1)"),
    ("if (!entry || !frame) break;", "if (!entry || !frame) abort();"),
    ("__builtin_pcc_unwind(frame, entry, exception)", "__builtin_pcc_unwind(frame_pointer, entry, exception)"),
    ("0x90) return 1", "0x90) return 0"),
    ("__attribute__((weak))", ""),
])
def test_changed_frame_mark_or_stop_behavior_rejected(before, after):
    text = unwinding.source(X86)
    assert before in text
    with pytest.raises(AssertionError):
        assert_neutral_source(text.replace(before, after, 1), X86)


def test_duplicate_neutral_entry_rejected():
    text = unwinding.source(X86)
    with pytest.raises(AssertionError):
        assert_neutral_source(text + _EXPECTED_WALKER, X86)


@pytest.fixture
def support_sources(monkeypatch):
    from pcc.frontends.c.evaluator import c_evaluator

    calls = []

    def compile_boundary(name, text, target):
        calls.append((name, text, target))
        # Preserve compiled-unit shape without compiling a translation unit.
        return name, text, None, ()

    monkeypatch.setattr(c_evaluator, "compile_support_unit", compile_boundary)
    exception_runtime.support_units.cache_clear()
    try:
        yield calls
    finally:
        exception_runtime.support_units.cache_clear()


def assert_cpp_boundary(source, target):
    # Original language-specific termination is outside the shared walker;
    # never capture the new helper's own frame in place of the original one.
    assert_neutral_source(unwinding.source(target), target)
    assert source.count(unwinding.source(target)) == 1
    assert source.count("__attribute__((weak)) void __pcc_unwind(") == 1
    assert source.count(_CPP_WRAPPER) == 1
    assert source.count("unwind(e, __builtin_pcc_frame());") == 3
    assert source.count("__builtin_pcc_unwind(") == 1
    assert "static _Thread_local struct exception *caught;" in source


@pytest.mark.parametrize("target", [X86, ARM_LINUX, ARM_DARWIN])
def test_cpp_driver_keeps_both_support_units_and_original_boundary(support_sources, target):
    first, second = exception_runtime.support_units(target)
    assert tuple(call[0] for call in support_sources) == (
        "__pcc_cxx_allocation.c", "__pcc_cxx_bad_alloc.cpp",
    )
    assert first[0] == support_sources[0][0] and second[0] == support_sources[1][0]
    assert_cpp_boundary(first[1], target)
    assert "__pcc_unwind" not in second[1]
    assert exception_runtime.support_units(target) == (first, second)
    assert len(support_sources) == 2  # one cached pair per target


@pytest.mark.parametrize("before,after", [
    ("__pcc_unwind(e, frame);", "__pcc_unwind(e, __builtin_pcc_frame());"),
    ("    __pcc_unwind(e, frame);\n    __pcc_cxx_terminate();", "    __pcc_unwind(e, frame);"),
    ("unwind(e, __builtin_pcc_frame());", "unwind(e, 0);"),
])
def test_wrong_cpp_boundary_or_supplied_frame_rejected(support_sources, before, after):
    library, _ = exception_runtime.support_units(X86)
    assert before in library[1]
    with pytest.raises(AssertionError):
        assert_cpp_boundary(library[1].replace(before, after, 1), X86)


def test_windows_keeps_allocation_only_support(support_sources):
    assert not unwinding.available(WINDOWS)
    assert not exception_runtime.available(WINDOWS)
    with pytest.raises(ValueError, match="no shared exception unwinder"):
        unwinding.source(WINDOWS)
    (allocation,) = exception_runtime.support_units(WINDOWS)
    assert allocation[0] == "__pcc_cxx_allocation.c"
    assert allocation[1].count("static void __pcc_cxx_allocation_failed(void) { abort(); }") == 1
    assert "__pcc_unwind" not in allocation[1] and "entry_point(" not in allocation[1]
    assert len(support_sources) == 1


@pytest.mark.parametrize("target", ["riscv64-unknown-linux-gnu", "i686-unknown-linux-gnu"])
def test_unknown_mark_targets_do_not_emit_unwinder(target):
    assert not unwinding.available(target)
    assert not exception_runtime.available(target)
    with pytest.raises(ValueError, match="no shared exception unwinder"):
        unwinding.source(target)
