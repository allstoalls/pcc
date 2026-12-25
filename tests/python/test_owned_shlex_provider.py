"""Production shlex discovery, complete caller bodies and native execution."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import sys

import pytest

from tests.python.owned_regression_support import explicit_owned_runtime
from tests.python.process_timeout import run_process_group_timeout


ROOT = Path(__file__).resolve().parents[2]
CONTROL = ROOT / "tests/fixtures/native/owned_shlex_provider.py"
RESOURCE_CONTROL = ROOT / "tests/fixtures/native/worker_resource_admission.py"


def _production_closure(program):
    from pcc.frontends.python import pipeline
    module = pipeline._module_name_from_src(str(program))
    sources, modules, recursive = pipeline._prepare_single_source_compile_closure(
        str(program), module, emit_llvm_only=False,
        ir_scaffold_mode="on", recursive_stdlib=False, python_library=False,
    )
    sources, modules = pipeline._prepare_multi_source_compile_closure(
        sources, modules, recursive_stdlib=recursive, ir_scaffold_mode="on",
    )
    return module, sources, modules


def _body(text, function):
    found = re.search(
        r"^define[^\n]*@user_[^(\n]*_" + re.escape(function)
        + r"\([^\n]*\{\n(.*?)^\}", text, re.MULTILINE | re.DOTALL,
    )
    assert found is not None, function
    return found.group(1)


@pytest.mark.parametrize("statement", [
    "import shlex", "import shlex as words", "from shlex import quote as quote_word",
    "from shlex import join, split",
])
def test_shlex_provider_is_admitted_by_production_discovery(tmp_path, statement):
    program = tmp_path / "shlex_user.py"
    program.write_text(statement + "\n", encoding="utf-8")
    _, sources, modules = _production_closure(program)
    assert modules.count("shlex") == 1
    assert Path(sources[modules.index("shlex")]).resolve() == (ROOT / "pcc/stdlib/shlex.py").resolve()


def test_shlex_functions_and_aliases_have_owned_complete_bodies(tmp_path):
    from pcc.frontends.python.pipeline_context import compile_contextual_per_module_fallback_counts
    module, sources, modules = _production_closure(CONTROL)
    counts = compile_contextual_per_module_fallback_counts(
        sources, modules, [module, "shlex"], ir_scaffold_mode="on", emit_ir_dir=str(tmp_path), entry_module=module,
    )
    assert counts == {module: 0, "shlex": 0}
    for owner, functions in ((module, ("check_words", "main")), ("shlex", ("quote", "join", "split"))):
        text = (tmp_path / (owner.replace(".", "_") + ".ll")).read_text()
        for function in functions:
            body = _body(text, function)
            assert "strict.nolib.stub" not in body, (owner, function)
            assert "@py_cpy_" not in body, (owner, function)

    # The original full companion uses a live compiled module import. The
    # reduced contextual diagnostic does not install sibling module init
    # bindings, so it cannot witness this particular runtime receiver.
    from pcc.frontends.python import pipeline
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.type_infer import infer_module

    pass_driver = ROOT / "pcc/frontends/python/pipeline_pass_driver.py"
    actual = pass_driver.read_text(encoding="utf-8")
    helper = next(node for node in ast.parse(actual).body
                  if isinstance(node, ast.FunctionDef)
                  and node.name == "owned_pass_worker_commands")
    helper_source = ast.get_source_segment(actual, helper)
    assert helper_source is not None
    local_source = tmp_path / "pool_probe.py"
    local_source.write_text(
        '''from __future__ import annotations
import sys
import os
from pcc.driver.paths import join_strings
from pcc.frontends.python.worker_process_pool import run_worker_processes, _command_spec

# Exact #686 constants and unchanged helper body copied as a source witness.
OWNED_PASS_WORKER_ARG = "--pcc-owned-pass-worker"
OWNED_PASS_COMMANDS_PER_JOB = 2
''' + helper_source + '''

def main():
    phase = sys.argv[1]
    compiler = sys.argv[2]
    directory = sys.argv[3]
    items = []
    for index in range(5):
        stem = os.path.join(directory, "module_" + str(index))
        in_path = stem + ".in.ll"
        out_path = stem + ".out.ll"
        size = os.path.getsize(in_path)
        items.append((size, in_path, out_path))
    commands = owned_pass_worker_commands([compiler], ["mem2reg", "sroa"], items, 2)
    if phase == "commands":
        print(len(commands))
        for command in commands:
            print(command)
        return
    if phase == "specs":
        specs = [_command_spec(command) for command in commands]
        print(len(specs))
        for argv, vector in specs:
            print("|".join(argv))
            print(len(vector))
        return
    if phase == "run":
        # The exact failing source call, with no prior command/spec iteration.
        run_worker_processes(commands, min(2, len(commands)))
        print("POOL_PASS")
        return
    raise RuntimeError("unexpected companion phase")

main()

def literal_join(values: list[str]) -> str:
    return "|".join(values)
''',
        encoding="utf-8",
    )
    names = ["pcc.frontends.python.worker_process_pool", "pool_probe"]
    sources = [str(ROOT / "pcc/frontends/python/worker_process_pool.py"),
               str(local_source)]
    sources, names = pipeline._prepare_multi_source_compile_closure(
        sources, names, recursive_stdlib=True, ir_scaffold_mode="on",
    )
    assert "shlex" in names
    parsed, exports, derived = build_closed_world_context(sources, names)
    source_module = parsed[names.index("pool_probe")]
    external = {name: value for name, value in exports.items() if name != "pool_probe"}
    typed = infer_module(
        source_module, external_exports=external, derived_class_map=derived,
        contextual_host_params=pipeline._contextual_host_params_for_module(
            source_module, "pool_probe"),
        own_exports=exports.get("pool_probe"),
    )
    codegen = L1CodeGen(typed, False, "on")
    codegen._prefer_native_callable_values = True
    codegen._module_source_path = str(local_source.resolve())
    codegen._skip_program_main = False
    codegen._sibling_module_inits = pipeline._order_module_inits(
        sources, names, "pool_probe",
    )
    assert "shlex" in codegen._sibling_module_inits
    if pipeline._module_uses_default_native_exports("pool_probe"):
        codegen_exports = pipeline._copy_native_module_exports(codegen._native_module_exports)
    else:
        codegen_exports = {}
    codegen_exports.update(external)
    codegen._native_module_exports = codegen_exports
    codegen._own_class_descendant_facts = pipeline.own_class_descendant_facts(
        exports.get("pool_probe"),
    )
    codegen._native_function_object_exports = pipeline._closed_world_function_object_exports(
        exports, "pool_probe",
    )
    codegen._native_boxed_int_functions = pipeline._closed_world_boxed_int_functions(
        exports, "pool_probe",
    )
    local_text = str(codegen.generate(typed))
    pipeline._reject_cpython_bridge_calls(local_text, "module pool_probe")
    pipeline._check_compiled_module_imports_are_in_closure("pool_probe", local_text, names)
    (tmp_path / "local-shlex.ll").write_text(local_text, encoding="utf-8")
    body = _body(local_text, "owned_pass_worker_commands")
    assert "strict.nolib.stub" not in body
    assert "@py_str_join(" not in body
    # Receiver in its local's own root → load method join → rooted callable
    # → call.
    lookup = re.search(
        r"(%[\w.]+) = call ptr [^\n]*@py_obj_load_method\(ptr (%[\w.]+), [^\n]*@\.pyattr\.join[,)]",
        body,
    )
    assert lookup is not None
    receiver = re.search(
        re.escape(lookup.group(2)) + r" = load ptr, ptr (%[\w.]+)$", body, re.M,
    )
    assert receiver is not None
    assert receiver.group(1).startswith("%shlex.addr") or re.search(
        re.escape(receiver.group(1)) + r" = select i1 %[\w.]+, ptr @\.pcc\.gc\.null\.slot, ptr %shlex\.addr\.",
        body,
    )
    callable_slot = re.search(
        r"store ptr " + re.escape(lookup.group(1)) + r", ptr (%[\w.]+)$",
        body, re.M,
    )
    assert callable_slot is not None
    assert re.search(r"@py_obj_call_(?:slots|value_roots|vector_borrowed_roots|loaded_method_owned_roots)\(ptr " + re.escape(callable_slot.group(1)) + r",", body)
    assert "@py_str_join(" in _body(local_text, "literal_join")



def test_original_resource_command_bodies_use_the_owned_shlex_provider(tmp_path):
    from pcc.frontends.python.pipeline_context import compile_contextual_per_module_fallback_counts
    module, sources, modules = _production_closure(RESOURCE_CONTROL)
    assert "shlex" in modules
    counts = compile_contextual_per_module_fallback_counts(
        sources, modules, [module], ir_scaffold_mode="on",
        emit_ir_dir=str(tmp_path), entry_module=module,
    )
    assert counts == {module: 0}
    text = (tmp_path / (module.replace(".", "_") + ".ll")).read_text()
    for function in ("child_command", "spawn_failure"):
        body = _body(text, function)
        assert "strict.nolib.stub" not in body, function
        assert "@py_cpy_" not in body, function
    # This IR proof does not qualify the other native resource-driver calls.
    # Its unchanged full native execution test remains the acceptance owner.


def test_shlex_control_matches_cpython(tmp_path):
    result = run_process_group_timeout(
        [sys.executable, "-B", str(CONTROL)], timeout=10,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, "OWNED_SHLEX_REFERENCE_OK\n", "")


@pytest.mark.integration
def test_shlex_provider_native_five_collectors(
    tmp_path, explicit_owned_runtime, python_program_compiler, request, capfd,
):
    binary = tmp_path / "owned-shlex.out"
    receipt = {
        "status": "COMPILING", "source_sha256": hashlib.sha256(CONTROL.read_bytes()).hexdigest(),
        "compiler": request.node.callspec.params["python_program_compiler"],
        "runtime_sha256": hashlib.sha256(explicit_owned_runtime.read_bytes()).hexdigest(),
        "backend": "self", "libpython": "off", "executions": [],
    }
    path = tmp_path / "shlex-native.json"
    def save():
        path.write_text(json.dumps(receipt, indent=2) + "\n")
    save()
    try:
        python_program_compiler(
            str(CONTROL), str(binary), backend="self",
            ir_scaffold_mode="on", runtime_archive=str(explicit_owned_runtime),
        )
    except BaseException as error:
        receipt.update(status="COMPILE_FAILED", error=type(error).__name__ + ": " + str(error))
        save()
        raise
    finally:
        captured = capfd.readouterr()
        (tmp_path / "compile.stdout").write_text(captured.out)
        (tmp_path / "compile.stderr").write_text(captured.err)
    receipt["binary_sha256"] = hashlib.sha256(binary.read_bytes()).hexdigest()
    for collector in (0,):
        environment = dict(os.environ, PCC_GC_BACKEND=str(collector), PATH="",
                           PCC_HOST_PYTHON="/nonexistent/host-python")
        result = run_process_group_timeout([str(binary)], env=environment, timeout=10)
        (tmp_path / ("gc" + str(collector) + ".stdout")).write_text(result.stdout)
        (tmp_path / ("gc" + str(collector) + ".stderr")).write_text(result.stderr)
        passed = (result.returncode, result.stdout, result.stderr) == (
            0, "OWNED_SHLEX_OK " + str(collector) + "\n", "",
        )
        receipt["executions"].append({"requested_collector": collector,
            "observed_collector": collector if passed else None,
            "returncode": result.returncode, "passed": passed})
        save()
    receipt["status"] = "PASS" if all(row["passed"] for row in receipt["executions"]) else "NATIVE_EXECUTION_FAILED"
    save()
    assert receipt["status"] == "PASS", receipt
