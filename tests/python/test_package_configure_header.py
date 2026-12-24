"""Package header templates, including native module dispatch without host tools."""

import os
import subprocess
import sys

import pytest

from pcc1_gate import find_current_pcc1, repo_root, skip_or_fail_no_current_pcc1
from pcc.package.configure_header import configure_header


SOURCE = (
    "#ifndef LIB_CONFIG_H\r\n"
    "#define LIB_CONFIG_H\r\n"
    "#cmakedefine ENABLE\r\n"
    " # cmakedefine   TRACE @VALUE@\r\n"
    " # cmakedefine01 ENABLE\r\n"
    "#cmakedefine01 UNSET\r\n"
    "#define VERSION \"@VALUE@.${MINOR}\"\r\n"
    "#endif"
)
EXPECTED = (
    "#ifndef LIB_CONFIG_H\n"
    "#define LIB_CONFIG_H\n"
    "#define ENABLE\n"
    "/* #undef TRACE */\n"
    " # define ENABLE 1\n"
    "#define UNSET 0\n"
    '#define VERSION "4.8"\n'
    "#endif\n"
)


@pytest.mark.parametrize("value", ["", "N", "nO", "FALSE", "0", "OfF", "IGNORE",
                                   "NOTFOUND", "a-NOTFOUND"])
def test_false_values(value):
    assert configure_header("#cmakedefine FEATURE 7\n#cmakedefine01 FEATURE\n",
                            {"FEATURE": value}) == "/* #undef FEATURE */\n#define FEATURE 0\n"


@pytest.mark.parametrize("value", ["00", "0.0", "yes", "NOTfound", "a-notfound", "-1"])
def test_true_values_preserve_indentation_and_suffix(value):
    source = "  #  cmakedefine   X @N@ // bundled\n#cmakedefine01 X\n"
    expected = "  #  define   X 42 // bundled\n#define X 1\n"
    assert configure_header(source, {"X": value, "N": "42"}) == expected


def test_substitutions_are_literal_and_single_pass():
    assert configure_header("", {}) == ""
    assert configure_header("\n\n", {}) == "\n\n"
    assert configure_header("// user@host @X@ ${Y} @missing@\n", {
        "X": "@Y@", "Y": "${X}",
    }) == "// user@host @Y@ ${X} \n"
    assert configure_header("#cmakedefine01 X 5", {"X": "NO"}) == "#define X 5 0\n"


@pytest.mark.parametrize("source", ["#cmakedefine", "#cmakedefine01 !oops",
                                    "a\x00b", "${unterminated", "${A${B}}"])
def test_unsupported_templates_fail_without_partial_output(source):
    with pytest.raises(ValueError):
        configure_header(source, {})


@pytest.mark.parametrize("lane", ["pcc0", "pcc1"])
def test_configure_header_driver_does_not_shell_out(tmp_path, lane):
    root = repo_root()
    driver = [sys.executable, "-m", "pcc"]
    if lane == "pcc1":
        pcc1 = find_current_pcc1(root)
        if pcc1 is None:
            skip_or_fail_no_current_pcc1("configure-header requires a current native compiler")
        driver = [str(pcc1)]
    template = tmp_path / "config.h.in"
    template.write_bytes(SOURCE.encode())
    args = driver + ["-m", "pcc.package", "configure-header", str(template)]
    env = dict(os.environ, PATH=str(tmp_path), PCC_HOST_PYTHON=str(tmp_path / "missing"))
    result = subprocess.run(args + ["-DENABLE", "-DTRACE=off", "-DVALUE=4", "-DMINOR=8"],
                            capture_output=True, cwd=root, env=env, timeout=15)
    assert (result.returncode, result.stderr) == (0, b"")
    assert result.stdout == EXPECTED.replace("\n", os.linesep).encode()
    assert template.read_bytes() == SOURCE.encode()
    for arg in ("-D1X=yes", "-DX=bad\n#define injected", "-D=bad", "--unknown"):
        failed = subprocess.run(args + [arg], capture_output=True, cwd=root, env=env, timeout=15)
        assert failed.returncode == 2
        assert b"PCC-PKG-CONFIGURE-HEADER" in failed.stderr and not failed.stdout
