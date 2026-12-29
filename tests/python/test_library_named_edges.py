"""Library modules that a program links only when it names what needs them.

shutil packs archives and argparse asks shutil for the terminal's size;
gzip, tarfile and zipfile have a command line. Without these rules every
program with an argument parser would link all compression modules.
"""
from __future__ import annotations

import pytest

from pcc.frontends.python import pipeline_dependency_closure as closure

_WATCHED = {"argparse", "builtins", "tarfile", "zipfile", "_pcc_eval"}
# argparse translates its messages, and gettext runs a catalogue's plural rule.
_ARGPARSE = {"argparse", "builtins", "_pcc_eval"}


@pytest.mark.parametrize("source,expected", (
    ("import shutil\nprint(shutil.which('sh'))\n", set()),
    # A parser only looks messages up; no catalogue of the program is read.
    ("import argparse\nprint(argparse.ArgumentParser())\n", {"argparse", "builtins"}),
    ("import shutil\nshutil.make_archive('a', 'tar')\n", {"tarfile", "zipfile"}),
    ("from shutil import unpack_archive\nunpack_archive('a.zip')\n", {"tarfile", "zipfile"}),
    ("import shutil\nprint(shutil.get_archive_formats())\n", {"tarfile"}),
    ("import shutil\ndef make_archives(): pass\n", set()),
    ("import gzip\nprint(gzip.compress(b''))\n", set()),
    ("import gzip\ndef main(): pass\nmain()\n", set()),
    ("import gzip\ngzip.main()\n", _ARGPARSE),
    ("import tarfile as t\nt.main()\n", _ARGPARSE | {"tarfile"}),
    ("from zipfile import ZipFile, main\nmain([])\n", _ARGPARSE | {"zipfile"}),
    ("import zipfile\nprint(zipfile.ZipInfo())\n", {"zipfile"}),
    ("import zipapp\nprint(zipapp.MAIN_TEMPLATE)\n", {"zipfile"}),
    ("import importlib.util\nprint(importlib.util.cache_from_source('a.py'))\n", set()),
    ("import importlib\nprint(importlib.import_module(input()))\n", {"builtins", "_pcc_eval"}),
))
def test_a_program_links_what_it_can_reach(source, expected, tmp_path):
    entry = tmp_path / "program.py"
    entry.write_text(source, encoding="utf-8")
    for recursive in (False, True):
        modules = closure._prepare_multi_source_compile_closure(
            [str(entry)], ["program"], recursive_stdlib=recursive, ir_scaffold_mode="on")[1]
        if recursive or len(modules) > 1:
            assert _WATCHED & set(modules) == expected, recursive
