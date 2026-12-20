"""macOS arm64 target selection and an independent installed SDK oracle."""

from pathlib import Path
import re
import shutil
import subprocess

import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    REFERENCE_UNAVAILABLE, TARGET, UNAVAILABLE, run_owned_cpp, run_reference_cpp,
)


PROGRAM = """
#if !__has_include(<TargetConditionals.h>)
#error missing macOS target facts
#endif
#include <TargetConditionals.h>
#include <TargetConditionals.h>
#if TARGET_IPHONE_SIMULATOR || TARGET_OS_SIMULATOR || TARGET_OS_IPHONE
#error desktop code must not select mobile APIs
#endif
int cpp_test_entry() {
    return TARGET_OS_MAC + TARGET_OS_OSX + TARGET_CPU_ARM64
         + TARGET_RT_64_BIT + TARGET_RT_LITTLE_ENDIAN + TARGET_RT_MAC_MACHO + 36;
}
"""


@pytest.mark.parametrize("target", [TARGET, "aarch64-apple-darwin", "arm64-apple-macosx14.0"])
def test_platform_header_uses_the_selected_target(target):
    text = preprocess_cpp(PROGRAM, target_triple=target, line_markers=False)
    assert "TARGET_" not in text and "cpp_test_entry" in text


@pytest.mark.parametrize(("target", "options"), [
    ("x86_64-unknown-linux-gnu", []), ("aarch64-unknown-linux-gnu", []),
    ("x86_64-pc-windows-msvc", []), (TARGET, ["-nostdinc"]),
])
def test_other_targets_and_nostdinc_cannot_discover_the_darwin_default(target, options):
    text = preprocess_cpp("""
#if __has_include(<TargetConditionals.h>)
#error found a foreign SDK header
#endif
""", target_triple=target, cpp_args=options, line_markers=False)
    assert not text.strip()


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_owned_conditionals_program(tmp_path, monkeypatch):
    source = preprocess_cpp(PROGRAM, target_triple=TARGET)
    assert run_owned_cpp([("platform.cpp", source)], tmp_path, monkeypatch) == 42


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE or REFERENCE_UNAVAILABLE)
def test_conditionals_agree_with_the_installed_macos_sdk(tmp_path):
    compiler = shutil.which("clang++")
    assert compiler
    macros = subprocess.run(
        [compiler, "-arch", "arm64", "-std=c++17", "-dM", "-E", "-x", "c++", "-"],
        input="#include <TargetConditionals.h>\n", text=True, capture_output=True,
        timeout=10, check=True,
    ).stdout
    header = Path(__file__).resolve().parents[2] / "pcc/frontends/cpp/include-darwin/TargetConditionals.h"
    pattern = r"^#define (TARGET_\w+) (\d+)$"
    expected = dict(re.findall(pattern, macros, re.MULTILINE))
    actual = dict(re.findall(pattern, header.read_text(), re.MULTILINE))
    assert actual and actual == {key: expected[key] for key in actual}
    assert run_reference_cpp([("platform.cpp", PROGRAM)], tmp_path) == 42
