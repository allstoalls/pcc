"""pcc and pcc1 refuse the same misspelled option of a ``pcc.package`` command.

pcc1 used to skip an argument that it did not know and exit with 0, so that
``--require-fotran`` looked like a check that had passed.
"""
import importlib

import pytest

import pcc.driver.cli_bootstrap as cli_bootstrap

COMMANDS = {
    "toolchain": ("toolchain", []),
    "ext-abi": ("extension_abi", ["--symbol", "PyLong_FromLong"]),
    "linkage": ("linkage", []),
    "campaign": ("campaign", ["--root", "."]),
    "wheel-repo": ("wheel_repo", ["--root", "."]),
    "build-plan": ("build_plan", ["demo"]),
    "inspect": ("inspect", ["demo"]),
    "install": ("install", ["demo"]),
}


def _host(command, arguments):
    main = importlib.import_module("pcc.package." + COMMANDS[command][0]).main
    try:
        return main(arguments)
    except SystemExit as stopped:
        return stopped.code


@pytest.mark.parametrize("extra", ["--reqire-it", "--jsn", "-x", "surplus"])
@pytest.mark.parametrize("command", COMMANDS)
def test_an_unknown_argument_is_an_error_in_pcc_and_pcc1(command, extra, capsys):
    arguments = [*COMMANDS[command][1], extra]
    assert _host(command, arguments) == 2
    capsys.readouterr()

    assert cli_bootstrap._run_python_module_from_pcc1(["-m", "pcc.package", command, *arguments]) == 2
    printed = capsys.readouterr()
    assert printed.out == ""
    assert printed.err == "pcc.package " + command + ": error: unrecognized argument: " + extra + "\n"


@pytest.mark.parametrize("command", ["inspect", "build-plan"])
def test_a_path_can_be_written_with_an_equals_sign(command, tmp_path, capsys):
    (tmp_path / "setup.py").write_text("")
    (tmp_path / "one.c").write_text("")
    texts = []
    for arguments in (["demo", "--json", "--path", str(tmp_path)], ["demo", "--json", "--path=" + str(tmp_path)]):
        assert cli_bootstrap._run_python_module_from_pcc1(["-m", "pcc.package", command, *arguments]) == 0
        texts.append(capsys.readouterr().out)
    assert texts[0] == texts[1]
    assert str(tmp_path) in texts[0]
