"""The grammar oracle is an explicit test dependency outside ordinary builds."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
REFERENCE = {
    "pcc.frontends.c.parse.c_parser",
    "pcc.frontends.c.lex.c_lexer",
    "pcc.frontends.c.ply",
    "pcc.frontends.c.ply.lex",
    "pcc.frontends.c.ply.yacc",
}


@pytest.mark.parametrize("stale", [False, True])
def test_user_parser_never_loads_the_grammar_oracle(tmp_path, stale):
    source = tmp_path / "entry.c"
    source.write_text("int\fvalue;\n\vint next;")
    env = dict(os.environ, PATH="", CC="", CXX="")
    env.pop("PCC_USE_PLY_C_PARSER", None)
    if stale:
        env["PCC_USE_PLY_C_PARSER"] = "1"
    program = """
import json
import sys
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.c.parse import make_c_parser
from pcc.frontends.c.parse.c_parse_driver import CParseDriver
from pcc.frontends.c.parse.file_parser import parse_file

assert type(make_c_parser()) is CParseDriver
assert type(CEvaluator(backend='self').parser) is CParseDriver
tree = parse_file(sys.argv[1])
assert [(decl.name, decl.coord.line) for decl in tree.ext] == [('value', 1), ('next', 2)]
print(json.dumps(sorted(sys.modules)))
"""
    result = subprocess.run(
        [sys.executable, "-E", "-B", "-s", "-S", "-c", program, str(source)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=25,
    )
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    loaded = set(json.loads(result.stdout))
    assert "pcc.frontends.c.parse.c_lex" in loaded
    assert REFERENCE.isdisjoint(loaded)


def test_compiler_sources_exclude_the_reference_parser():
    from pcc.frontends.python import pipeline

    entry = str(ROOT / "pcc/__main__.py")
    sources, modules, recursive = pipeline._prepare_single_source_compile_closure(
        entry, pipeline._module_name_from_src(entry), emit_llvm_only=False,
        ir_scaffold_mode="on", recursive_stdlib=True, python_library=False,
    )
    sources, modules = pipeline._prepare_multi_source_compile_closure(
        sources, modules, recursive_stdlib=recursive, ir_scaffold_mode="on",
    )
    assert len(sources) == len(modules)
    assert {"pcc.frontends.c.parse." + name for name in (
        "c_parse_driver", "c_lex", "c_parser_actions", "c_parsetab",
    )} <= set(modules)
    assert REFERENCE.isdisjoint(modules)
