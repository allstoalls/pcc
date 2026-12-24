"""The GCC builtins cases are linked programs, as builtins.exp builds them."""

from pathlib import Path

from tests.gcc_torture_cases import gcc_torture_program

GCC_TORTURE_ROOT = Path(__file__).resolve().parents[2] / "projects" / "gcc-torture-execute"
BUILTINS = GCC_TORTURE_ROOT / "builtins"


def _names(case):
    return [source.relative_to(GCC_TORTURE_ROOT).as_posix() for source in gcc_torture_program(case)]


def test_an_ordinary_case_is_its_own_program():
    assert _names(GCC_TORTURE_ROOT / "20000112-1.c") == ["20000112-1.c"]


def test_every_part_of_a_builtins_program_selects_the_program():
    expected = ["builtins/strcat.c", "builtins/strcat-lib.c", "builtins/lib/main.c"]
    assert _names(BUILTINS / "strcat.c") == _names(BUILTINS / "strcat-lib.c") == expected


def test_a_library_file_runs_in_the_first_program_that_includes_it():
    main, library, entry = gcc_torture_program(BUILTINS / "lib" / "strcat.c")
    assert '"lib/strcat.c"' in library.read_text()
    assert entry == BUILTINS / "lib" / "main.c"
    assert main.with_name(main.stem + "-lib.c") == library


def test_every_builtins_source_has_a_complete_program():
    cases = sorted(BUILTINS.rglob("*.c"))
    assert cases
    for case in cases:
        assert len(gcc_torture_program(case)) == 3, case
