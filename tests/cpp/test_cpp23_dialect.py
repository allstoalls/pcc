"""C++23 [cpp.predefined], [version.syn], [string.view.ops] and [string.ops]."""
from pathlib import Path

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import CPP20_MARK, CPP23_MARK, preprocess_cpp
from scripts.pinned_releases import blob_id, digest, indexed_blobs, load_lock
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)


PROGRAM = r"""
#include <string_view>
#include <string>
int cpp_test_entry() {
    std::string_view text("a\0bc", 4);
    std::string_view needle("\0b", 2);
    if (!text.contains(needle) || !text.contains('c') || !text.contains("bc")) return 1;
    if (text.contains("ab") || !text.contains("")) return 2;
    std::string value("a\0bc", 4);
    return value.contains(needle) && value.contains('\0') && !value.contains("xyz") ? 42 : 3;
}
"""


def preprocess(source, *args):
    return preprocess_cpp(source, cpp_args=list(args), target_triple=TARGET)


def test_dialect_version_parser_and_cache_identity():
    plain = "int f() { return 42; }"
    entries = set()
    for mode, version, marker in (("17", 201703, ""), ("20", 202002, CPP20_MARK),
                                   ("23", 202302, CPP23_MARK)):
        args = ["-std=c++23", "-std=c++" + mode]
        text = preprocess(plain, *args)
        assert text == marker + preprocess(plain)
        entries.add(text)
        parser = CppParser(TARGET)
        parser.parse(text)
        assert parser.cpp20 == (mode != "17")
        for header in ("version", "string_view", "string"):
            required = "202011L" if mode == "23" else "0"
            preprocess(f"#include <{header}>\n#if __cplusplus != {version}L || "
                       f"__cpp_lib_string_contains != {required}\n#error wrong mode\n#endif\n", *args)
    assert len(entries) == 3


@pytest.mark.parametrize("mode", ("17", "20"))
def test_earlier_modes_do_not_expose_contains(mode):
    with pytest.raises(CppDiagnostic, match="contains"):
        CppParser(TARGET).parse(preprocess(PROGRAM, "-std=c++" + mode))


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_cpp23_string_contains(tmp_path, monkeypatch):
    source = preprocess(PROGRAM, "-std=c++23")
    assert run_owned_cpp([("contains.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_cpp23_string_contains_reference(tmp_path):
    assert run_reference_cpp([("contains.cpp", PROGRAM)], tmp_path, "c++23") == 42


@pytest.mark.parametrize("target, reason", [
    (TARGET, "ftlc runs on x86-64 and arm64 Linux"),
    ("x86_64-unknown-linux-gnu", "ftlc builds with GCC 14\\+ or Clang 18\\+ only"),
    ("aarch64-unknown-linux-gnu", "ftlc builds with GCC 14\\+ or Clang 18\\+ only"),
])
def test_ftlc_embedded_runtime_generator_reaches_platform_checks(target, reason):
    name = "ftlc-0.4.28"
    root = Path(__file__).resolve().parents[2] / "projects" / name
    blobs = indexed_blobs(name)
    assert digest(blobs) == load_lock(name)["digest"]
    for rel in ("src/tools/mkembed.cpp", "src/tools/embed.h", "src/support/sanity.h"):
        assert blob_id((root / rel).read_bytes()) == blobs[rel]
    source = root / "src/tools/mkembed.cpp"
    # Record the first actual library gap. Replace this assertion when
    # the generator advances to the next dependency or to execution.
    with pytest.raises(RuntimeError, match=reason):
        preprocess_cpp(source.read_text(), base_dir=str(source.parent), cpp_args=["-std=c++23"],
                       source_name=str(source), target_triple=target)
