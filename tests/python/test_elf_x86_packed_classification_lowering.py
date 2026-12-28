"""Host lowering of the exact x86 packed classification generator and consumer.

The real owned ``struct`` provider and its float-bits dependency participate in
the closed-world context. The unchanged symbol-identity lookup is replaced by
an explicit ordinary tuple-returning callback. This is owned-IR shape evidence,
not native execution, lifetime parity, or whole-linker qualification.
"""

import ast
from pathlib import Path
import re
import textwrap

import pytest

from pcc.backend import elf_x86_64 as elf
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.type_infer import infer_module
from tests.owned_ir_validation import verify_ir_text


def _provider_source():
    source = Path(elf.__file__).read_text(encoding="utf-8")
    nodes = ast.parse(source).body
    constants = {"_RELA", "R_X86_64_GOTTPOFF"}
    selected = [
        node for node in nodes
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id in constants
                for target in node.targets)
    ]
    assert len(selected) == len(constants)
    helper = next(node for node in nodes if isinstance(node, ast.FunctionDef)
                  and node.name == "_x86_packed_classification_rows")
    # The staged-link proof may skip the classification generator entirely.
    # Extract only the exact nonempty/fallback owner, which still performs the
    # original pop/delete handoff and the actual conditional for expression.
    consumers = [
        (node, statement) for root in nodes for node in ast.walk(root)
        if isinstance(node, ast.If)
        for statement in node.body
        if isinstance(statement, ast.For)
        and isinstance(statement.iter, ast.IfExp)
        and isinstance(statement.iter.body, ast.Call)
        and isinstance(statement.iter.body.func, ast.Name)
        and statement.iter.body.func.id == helper.name
    ]
    assert len(consumers) == 1
    branch, loop = consumers[0]
    assert len(branch.body) == 3 and branch.body[1] is loop
    proof = branch.body[0]
    assert isinstance(proof, ast.If) and len(proof.orelse) == 2
    assert isinstance(loop.target, ast.Tuple) and len(loop.target.elts) == 3
    assert isinstance(loop.iter.test, ast.Name) and loop.iter.test.id == "relocation_sources"
    assert isinstance(loop.iter.orelse, ast.Tuple) and not loop.iter.orelse.elts
    assert isinstance(proof.orelse[0], ast.Assign)
    assert isinstance(proof.orelse[1], ast.Delete)
    assert isinstance(branch.body[-1], ast.Delete)
    lines = source.splitlines(keepends=True)
    consumer = "".join(textwrap.dedent("".join(
        lines[node.lineno - 1:node.end_lineno]
    )) for node in (*proof.orelse, loop, branch.body[-1]))
    prelude = "from __future__ import annotations\nimport struct\n"
    # Only this pre-existing lookup is a stand-in. The generator, its Struct
    # global, the pop/delete ownership transfer, and the for body are exact.
    callback = (
        "def _symbol_identity(objects, definitions, object_index, symbol_index):\n"
        "    return (object_index, symbol_index)\n"
    )
    probe = (
        "def probe(relocations, objects, definitions, object_index, "
        "got_reloc_types, got_seen, got_identities):\n"
        + textwrap.indent(consumer, "    ")
        + "    return got_identities\n"
    )
    return "\n\n".join((
        prelude,
        *(ast.get_source_segment(source, node) for node in selected),
        ast.get_source_segment(source, helper),
        callback,
        probe,
    ))


def _body(text, symbol):
    match = re.search(r"^define [^\n]*@" + re.escape(symbol)
                      + r"\([^\n]*\).*?^}", text, re.M | re.S)
    assert match is not None, symbol
    return match.group(0)


@pytest.mark.parametrize("inline_frames", [True, False], ids=["default-inline", "legacy-frame"])
def test_exact_packed_generator_and_consumer_lower_with_owned_struct(tmp_path, monkeypatch, inline_frames):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "0")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "0")
    monkeypatch.delenv("PCC_DISABLE_BULK_GENERATOR_FRAME_INIT", raising=False)
    if inline_frames:
        # Exercise the production default, not a forced legacy constructor.
        monkeypatch.delenv("PCC_INLINE_GENERATOR_FRAMES", raising=False)
    else:
        monkeypatch.setenv("PCC_INLINE_GENERATOR_FRAMES", "0")
    root = Path(elf.__file__).resolve().parents[2]
    provider_name = "pcc.backend.elf_x86_64"
    provider = tmp_path / "elf_packed_provider.py"
    provider.write_text(_provider_source(), encoding="utf-8")
    modules, exports, derived = build_closed_world_context(
        [str(root / "pcc/stdlib/_pcc_float_bits.py"),
         str(root / "pcc/stdlib/struct.py"), str(provider)],
        ["pcc.stdlib._pcc_float_bits", "struct", provider_name],
    )
    texts = {}
    for module in modules:
        external = {name: value for name, value in exports.items() if name != module.name}
        typed = infer_module(module, external_exports=external, derived_class_map=derived)
        codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
        codegen._prefer_native_callable_values = True
        codegen._native_module_exports = exports
        codegen._sibling_module_inits = tuple(external)
        text = str(codegen.generate(typed))
        (tmp_path / (module.name + ".ll")).write_text(text, encoding="utf-8")
        verify_ir_text(text)
        assert "strict.nolib.stub" not in text
        assert not re.search(r"\bcall [^\n]*@py_cpy_", text)
        texts[module.name] = text
    defining = texts[provider_name]
    prefix = "user_" + provider_name.replace(".", "_") + "_"
    helper = _body(defining, prefix + "_x86_packed_classification_rows")
    resume = _body(defining, prefix + "_x86_packed_classification_rows__gen_resume")
    consumer = _body(defining, prefix + "probe")
    factories = {"py_gen_make"} if inline_frames else {"py_gen_frame_new", "py_gen_new"}
    # Bind the selected factory to this helper's actual allocated frame and
    # exact decoder resume function. Merely accepting either constructor name
    # would miss an unused frame or a generator bound to another continuation.
    value = r"(%[-a-zA-Z$._0-9]+)"
    resumes = re.findall(
        value + " = bitcast ptr @" + re.escape(prefix + "_x86_packed_classification_rows__gen_resume")
        + " to ptr",
        helper,
    )
    assert len(resumes) == 1
    if inline_frames:
        # One call makes the frame and the generator.
        constructors = re.findall(
            r"\bcall [^\n]*@py_gen_make\(ptr [^,\n]+, i64 ([1-9][0-9]*), ptr " + value + ", ", helper)
        assert len(constructors) == 1 and constructors[0][1] == resumes[0]
        assert int(constructors[0][0]) >> 40 > 0
    else:
        frames = re.findall(value + r" = call ptr \(i64\) @py_gen_frame_new\(i64 [1-9][0-9]*\)", helper)
        constructors = re.findall(r"\bcall [^\n]*@py_gen_new\(ptr " + value + r", ptr " + value + r"\)", helper)
        assert len(frames) == 1 and constructors == [(resumes[0], frames[0])]
    called = set(re.findall(r"\bcall [^\n]*@(py_gen_(?:make|new|frame_new|inline_frame_new|from_inline_frame))\(", helper))
    assert called == factories
    assert re.search(r"\bcall [^\n]*@py_tuple_new\(", resume)
    assert re.search(r"\bcall [^\n]*@py_gen_set_state\(", resume)
    assert "@" + prefix + "_x86_packed_classification_rows(" in consumer
    assert re.search(r"\bcall [^\n]*@py_list_pop\(", consumer)
    struct_methods = {method["name"]: method for method in exports["struct"]["Struct"]["methods"]}
    unpack_from = struct_methods["unpack_from"]["symbol"]
    _body(texts["struct"], unpack_from)
    assert "@" + unpack_from + "(" in resume
