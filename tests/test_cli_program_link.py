"""The names and the choice of targets of source-language programs. Programs run in integration/test_language_targets.py."""

import pytest

from pcc.driver.cli_program_link import (
    DARWIN, LINUX, LINUX_ARM64, PROGRAM_TARGETS, WASM64, WINDOWS, is_program_target, main_object, program_path,
    program_target, publish_program,
)

MAGIC = {DARWIN: b"\xcf\xfa\xed\xfe", LINUX: b"\x7fELF", LINUX_ARM64: b"\x7fELF", WINDOWS: b"\x64\x86", WASM64: b"\0asm"}


def test_the_requested_target_wins_over_the_host():
    assert program_target(None, DARWIN) == program_target("", DARWIN) == DARWIN
    for target in PROGRAM_TARGETS:
        assert is_program_target(target)
        assert program_target(target, DARWIN) == target


@pytest.mark.parametrize("requested, host", [("riscv64-unknown-linux-gnu", DARWIN), ("x86_64-apple-darwin", LINUX), (None, None),
                                             ("wasm32-unknown-unknown", LINUX)])
def test_another_target_is_an_error_that_names_the_five(requested, host):
    with pytest.raises(ValueError, match="no program target") as raised:
        program_target(requested, host)
    assert all(target in str(raised.value) for target in PROGRAM_TARGETS)


def test_default_names():
    assert program_path("folder/main.rs", None, LINUX) == program_path("folder/main.rs", "", DARWIN) == "folder/main"
    assert program_path("main.go", None, WINDOWS) == "main.exe"
    assert program_path("main.go", None, WASM64) == "main.wasm"
    assert program_path("main.go", "other", WINDOWS) == "other"


def test_a_source_is_not_overwritten(tmp_path):
    source = tmp_path / "program"
    source.write_text("text")
    with pytest.raises(ValueError, match="overwrite the source"):
        publish_program(str(source), None, b"image", LINUX)
    assert source.read_text() == "text"


@pytest.mark.parametrize("target", PROGRAM_TARGETS)
@pytest.mark.parametrize("quiet", (False, True))
def test_the_start_of_a_program_is_an_object_of_its_target(target, quiet):
    image = main_object("program_body", target, ignore_broken_pipe=quiet)
    assert image.startswith(MAGIC[target])
    assert b"program_body" in image
    # Only systems with SIGPIPE ask to ignore it.
    assert (b"signal" in image) == (quiet and target not in (WINDOWS, WASM64))
