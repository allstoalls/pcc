"""Focused ownership contracts for frontend worker execution and scheduling."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import pytest

from pcc.frontends.python import pipeline
from pcc.frontends.python import pipeline_frontend_parallel as parallel
from pcc.frontends.python import pipeline_frontend_workers as worker_policy
from pcc.frontends.python import pipeline_frontend_worker_execution as worker_execution
from pcc.frontends.python import module_action_dag


def test_direct_indexed_placeholder_uses_host_target_without_rewriting_explicit_target():
    from pcc.backend.self_backend_ir import ParsedModule

    globals_ = ()
    functions = ()
    placeholder = ParsedModule("unknown-unknown-unknown", globals_, functions)
    selected = worker_execution._concrete_direct_indexed_target(
        placeholder, "arm64-apple-darwin",
    )
    assert selected.triple == "arm64-apple-darwin"
    assert selected.globals_ is globals_
    assert selected.functions is functions

    explicit = ParsedModule("x86_64-unknown-linux-gnu", globals_, functions)
    assert worker_execution._concrete_direct_indexed_target(
        explicit, "arm64-apple-darwin",
    ) is explicit
    with pytest.raises(Exception, match="no supported host target"):
        worker_execution._concrete_direct_indexed_target(
            placeholder, "unknown-unknown-unknown",
        )


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _action_state(source_a: str = "a-v1"):
    summary = module_action_dag.PublicSummary.create(exports=("stable",))
    return module_action_dag.GraphState.create(
        compiler_digest=_digest("compiler"),
        runtime_abi_digest=_digest("runtime"),
        target="darwin:arm64",
        options_digest=_digest("options"),
        modules=(
            module_action_dag.ModuleState.create(
                "a", _digest(source_a), (), summary
            ),
            module_action_dag.ModuleState.create(
                "b", _digest("b-v1"), (), summary
            ),
        ),
    )


def _module_action(state, name: str):
    return module_action_dag.Action(
        module=name,
        stage="module-ir",
        key=module_action_dag.action_key(state, name, "module-ir"),
        reason="test",
    )


def _action_cache_plan(action_root, state):
    """Mirror the identity-bearing plan produced by the real cache owner."""

    return {
        "action_root": str(action_root),
        "compiler_digest": state.compiler_digest,
        "runtime_abi_digest": state.runtime_abi_digest,
        "target": state.target,
        "options_digest": state.options_digest,
    }


def test_worker_command_runner_has_one_owner():
    assert pipeline._run_python_frontend_worker_commands is worker_policy.run_worker_commands


def test_action_dependencies_keep_from_import_submodules_and_ir_provider():
    pipeline_path = Path(pipeline.__file__).resolve()
    pipeline_dependencies = pipeline._python_frontend_action_dependencies(
        str(pipeline_path),
        "pcc.frontends.python.pipeline",
        (
            "pcc.frontends.python.pipeline",
            "pcc.driver.paths",
            "pcc.frontends.python.type_infer",
        ),
    )
    assert pipeline_dependencies == (
        "pcc.driver.paths",
        "pcc.frontends.python.type_infer",
    )

    method_path = pipeline_path.with_name("codegen") / (
        "method_call_expression_lowering.py"
    )
    method_dependencies = pipeline._python_frontend_action_dependencies(
        str(method_path),
        "pcc.frontends.python.codegen.method_call_expression_lowering",
        (
            "pcc.frontends.python.codegen.method_call_expression_lowering",
            "pcc.frontends.python.codegen.errors",
            "pcc.frontends.python.codegen.freestanding_abi_constants",
            "pcc.frontends.python.codegen.marshal",
            "pcc.frontends.python.py_ast",
            "pcc.ir.ir",
        ),
    )
    assert method_dependencies == (
        "pcc.frontends.python.codegen.errors",
        "pcc.frontends.python.codegen.freestanding_abi_constants",
        "pcc.frontends.python.codegen.marshal",
        "pcc.frontends.python.py_ast",
        "pcc.ir.ir",
    )
    assert method_dependencies == tuple(sorted(method_dependencies))


@pytest.mark.parametrize(
    "tree_budget", [None, "0", str(1024**3), str(5 * 1024**3), str(8 * 1024**3)],
    ids=["unset", "zero", "one-gib", "five-gib", "eight-gib"],
)
def test_summary_worker_parallelism_uses_host_width_and_native_memory_guard(
    monkeypatch, tree_budget,
):
    # This pure planning unit owns its budget input. The outer process-tree
    # guard remains active and no real worker is launched with these values.
    if tree_budget is None:
        monkeypatch.delenv("PCC_WORKER_TREE_BUDGET_BYTES", raising=False)
    else:
        monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", tree_budget)
    budgeted = tree_budget not in (None, "0")
    # A platform that does not tell its free memory keeps the fixed width.
    monkeypatch.setattr(worker_policy, "free_memory_bytes", lambda: 0)
    monkeypatch.delenv("PCC_PY_FRONTEND_SUMMARY_JOBS", raising=False)
    monkeypatch.delenv("PCC_PY_FRONTEND_JOBS", raising=False)
    monkeypatch.setattr(parallel, "_parallel_cpu_budget", lambda: 12)
    original_native_jobs = parallel._compiled_native_summary_jobs
    native_requests = []

    def native_summary_jobs(requested):
        assert not budgeted, "budgeted admission must retain its owner's width"
        native_requests.append(requested)
        return original_native_jobs(requested)

    monkeypatch.setattr(parallel, "_compiled_native_summary_jobs", native_summary_jobs)
    for width in (0, 1, 3, 10):
        assert parallel._summary_worker_parallelism(width, ["python", "-m", "pcc"]) == max(1, width)
        expected = max(1, width) if budgeted else (1 if width <= 1 else 2)
        assert parallel._summary_worker_parallelism(width, ["pcc1"]) == expected
    # Without a tree budget, automatic native summaries request host CPU
    # width and retain the existing native risk cap. With a positive budget,
    # admission already chose max_parallel and this helper cannot widen it.
    assert native_requests == ([] if budgeted else [1, 1, 12, 12])

    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "7")
    assert parallel._summary_worker_parallelism(7, ["pcc1"]) == (7 if budgeted else 2)
    if not budgeted:
        assert native_requests[-1] == 7
    monkeypatch.delenv("PCC_PY_FRONTEND_JOBS", raising=False)

    for override, requested in (("7", 7), ("99", 10)):
        monkeypatch.setenv("PCC_PY_FRONTEND_SUMMARY_JOBS", override)
        assert parallel._summary_worker_parallelism(10, ["python", "-m", "pcc"]) == requested
        assert parallel._summary_worker_parallelism(10, ["pcc1"]) == (requested if budgeted else 2)
        # A valid override is still limited by the current owner's width.
        assert parallel._summary_worker_parallelism(3, ["pcc1"]) == (3 if budgeted else 2)
    for invalid in ("0", "-3", "auto", "invalid"):
        monkeypatch.setenv("PCC_PY_FRONTEND_SUMMARY_JOBS", invalid)
        for prefix in (["python", "-m", "pcc"], ["pcc1"]):
            assert parallel._summary_worker_parallelism(10, prefix) == 1


def test_summary_worker_owns_exactly_one_ast_and_publishes_one_wire(tmp_path):
    ast_dir = tmp_path / "ast"
    summary_dir = tmp_path / "summaries"
    ast_dir.mkdir()
    summary_dir.mkdir()
    exports_path = tmp_path / "exports.json"
    result_path = tmp_path / "result.tsv"
    exports_path.write_text("exports", encoding="utf-8")
    ast_path = ast_dir / "module_1.json"
    ast_path.write_text("ast", encoding="utf-8")
    calls = []
    manifest = {
        "assigned_indices": [1],
        "module_names": ["unused", "pkg.leaf"],
        "ast_dir": str(ast_dir),
        "exports_path": str(exports_path),
        "ir_dir": str(summary_dir),
        "result_path": str(result_path),
    }

    def read_exports(path):
        assert path == str(exports_path)
        return {"pkg.leaf": {}}, {}

    def read_ast(path):
        assert path == str(ast_path)
        calls.append(path)
        return "parsed-ast"

    def build_summary(ast_module, module_name, exports):
        assert (ast_module, module_name, exports) == (
            "parsed-ast",
            "pkg.leaf",
            {"pkg.leaf": {}},
        )
        return {"module_name": module_name}

    def write_summary(path, summary):
        assert summary == {"module_name": "pkg.leaf"}
        Path(path).write_text("wire", encoding="utf-8")

    assert worker_execution.run_summary_worker(
        manifest,
        read_native_exports_wire=read_exports,
        read_ast_wire=read_ast,
        build_effect_summary=build_summary,
        write_effect_summary=write_summary,
    ) == 0
    assert calls == [str(ast_path)]
    assert result_path.read_text(encoding="utf-8") == (
        "SUMMARY\t1\tpkg.leaf\t"
        + str(summary_dir / "summary_1.wire")
        + "\n"
    )


def test_summary_worker_batch_keeps_only_one_ast_alive(tmp_path):
    import weakref

    class Ast:
        pass

    ast_dir = tmp_path / "ast"
    summary_dir = tmp_path / "summaries"
    ast_dir.mkdir()
    summary_dir.mkdir()
    result_path = tmp_path / "result.tsv"
    references = []
    export_reads = []
    names = ["pkg.first", "pkg.second", "pkg.third"]
    exports = {name: {} for name in names}

    def read_exports(path):
        export_reads.append(path)
        return exports, {}

    def read_ast(path):
        assert all(ref() is None for ref in references), "previous module AST remained live"
        value = Ast()
        references.append(weakref.ref(value))
        return value

    def build_summary(ast_module, module_name, native_exports):
        assert native_exports is exports
        assert references[-1]() is ast_module
        return {"module_name": module_name}

    def write_summary(path, summary):
        Path(path).write_text(summary["module_name"])

    manifest = {
        "assigned_indices": [0, 1, 2], "module_names": names,
        "ast_dir": str(ast_dir), "exports_path": "shared-exports",
        "ir_dir": str(summary_dir), "result_path": str(result_path),
    }
    assert worker_execution.run_summary_worker(
        manifest, read_native_exports_wire=read_exports, read_ast_wire=read_ast,
        build_effect_summary=build_summary, write_effect_summary=write_summary,
    ) == 0
    assert export_reads == ["shared-exports"]
    assert all(ref() is None for ref in references)
    assert result_path.read_text().splitlines() == [
        f"SUMMARY\t{index}\t{name}\t{summary_dir / ('summary_' + str(index) + '.wire')}"
        for index, name in enumerate(names)
    ]


@pytest.mark.parametrize("indices", [[], [0, 0], [-1], [2]])
def test_summary_worker_rejects_invalid_assignments(tmp_path, indices):
    manifest = {
        "assigned_indices": indices,
        "module_names": ["a", "b"],
    }

    try:
        worker_execution.run_summary_worker(
            manifest,
            read_native_exports_wire=lambda _path: ({}, {}),
            read_ast_wire=lambda _path: None,
            build_effect_summary=lambda *_args: {},
            write_effect_summary=lambda *_args: None,
        )
    except ValueError as exc:
        assert "summary worker" in str(exc)
    else:
        raise AssertionError("summary worker accepted invalid module ownership")


@pytest.mark.parametrize("corruption", [None, "index", "path", "missing"])
@pytest.mark.parametrize("export_size", [None, 12, 32])
def test_summary_coordinator_batches_and_checks_each_owned_result(tmp_path, corruption, export_size):
    names = ["pkg.module_" + str(i) for i in range(17)]
    manifests = {}
    batches = []

    def write_manifest(path, result, output, exports, ast, sources, modules, assigned, **kwargs):
        assert kwargs["job_kind"] == "summary"
        batches.append(list(assigned))
        manifests[path] = (result, output, list(assigned))

    def run_commands(commands, max_parallel):
        assert max_parallel == 1
        for command in commands:
            result, output, assigned = manifests[command.split()[-1]]
            lines = []
            for index in assigned:
                path = Path(output) / ("summary_" + str(index) + ".wire")
                path.write_text(names[index])
                reported_index = 0 if corruption == "index" and index == 8 else index
                reported_path = str(path) + ".wrong" if corruption == "path" and index == 8 else str(path)
                if corruption != "missing" or index != 8:
                    lines.append(f"SUMMARY\t{reported_index}\t{names[index]}\t{reported_path}\n")
            Path(result).write_text("".join(lines))

    def execute():
        return parallel._build_vthread_effect_summaries(
            str(tmp_path), ["unused"] * len(names), names, ["python", "-m", "pcc"],
            entry_module=names[0], sibling_inits=[],
            ir_scaffold_mode="on", verbose=False, max_parallel=1,
            ast_dir="ast", exports_path="exports", write_manifest=write_manifest,
            shell_quote_arg=lambda value: value, worker_arg="worker",
            worker_env_prefix=lambda: "", join_strings=lambda values, separator: separator.join(values),
            run_worker_commands=run_commands, pipeline_error=RuntimeError,
            **({} if export_size is None else {"export_batch_size": export_size}),
        )

    if corruption:
        with pytest.raises(RuntimeError, match="summary worker"):
            execute()
    else:
        paths, width = execute()
        assert width == 1
        assert [Path(path).read_text() for path in paths] == names
    if export_size is None:
        assert batches == [list(range(8)), list(range(8, 16)), [16]]
    elif export_size == 12:
        assert batches == [list(range(12)), list(range(12, 17))]
    else:
        assert batches == [list(range(17))]


@pytest.mark.parametrize("prefix", (["python", "-m", "pcc"], ["pcc1"]), ids=("host", "native"))
@pytest.mark.parametrize("kept", ([], [1, 2, 5], [0, 1, 2, 3, 4, 5, 6, 7], list(range(17))))
def test_summary_workers_get_only_the_modules_without_a_kept_summary(tmp_path, monkeypatch, prefix, kept):
    """The native plan sizes its batches by the trees of the modules it is given."""
    monkeypatch.delenv("PCC_WORKER_TREE_MAX_RSS_BYTES", raising=False)
    names = ["module_" + str(index) for index in range(17)]
    trees = tmp_path / "ast"
    trees.mkdir()
    for index in range(len(names)):
        (trees / f"module_{index}.json").write_text("x" * (100 + index))
    exports = tmp_path / "exports"
    exports.write_text("exports")
    stored = []

    class Kept:
        def restore_summary(self, index, digest, path):
            if index in kept:
                Path(path).write_text(names[index])
            return index in kept

        def store_summary(self, index, digest, path):
            stored.append(index)

    manifests = {}

    def write_manifest(path, result, output, *_args, **_kwargs):
        manifests[path] = result, output, _args[4]

    def run_commands(commands, *, max_parallel):
        for command in commands:
            result, output, assigned = manifests[command.split()[-1]]
            lines = []
            for index in assigned:
                path = Path(output) / f"summary_{index}.wire"
                path.write_text(names[index])
                lines.append(f"SUMMARY\t{index}\t{names[index]}\t{path}\n")
            Path(result).write_text("".join(lines))

    paths, _width = parallel._build_vthread_effect_summaries(
        str(tmp_path), ["unused"] * len(names), names, prefix,
        entry_module=names[0], sibling_inits=[], ir_scaffold_mode="on", verbose=False, max_parallel=1,
        ast_dir=str(trees), exports_path=str(exports), write_manifest=write_manifest,
        shell_quote_arg=lambda value: value, worker_arg="worker", worker_env_prefix=lambda: "",
        join_strings=lambda values, separator: separator.join(values),
        run_worker_commands=run_commands, pipeline_error=RuntimeError, kept_exports=Kept(),
    )
    assert [Path(path).read_text() for path in paths] == names
    assert stored == [index for index in range(len(names)) if index not in kept]


def test_parallel_cache_hit_skips_frontend_worker_execution():
    expected = ([("entry", "ir")], False, False, 2, [])
    called = []

    result = parallel.compile_parallel(
        ["entry.py"],
        ["entry"],
        jobs=1,
        entry_module="entry",
        sibling_inits=(),
        ir_scaffold_mode="on",
        verbose=False,
        can_spawn_worker=lambda: True,
        worker_command_prefix=lambda: ["pcc1"],
        compile_uncached=lambda *_args, **_kwargs: called.append("uncached"),
        plan_cache=lambda *_args, **_kwargs: "plan",
        load_cache=lambda plan, names: expected,
        acquire_cache=lambda _plan: False,
        wait_cache=lambda *_args: None,
        publish_cache=lambda *_args: False,
        release_cache=lambda _plan: called.append("release"),
        host_python_command=lambda: "python3",
        source_root=lambda: "/source",
        profile_begin=lambda _profile: 0,
        profile_end=lambda *_args: None,
        profile_counter=lambda *_args: None,
    )

    assert result == expected
    assert called == []


def test_parallel_worker_failure_is_fail_closed_before_result_parse(tmp_path):
    class ExpectedError(RuntimeError):
        pass

    try:
        parallel.compile_parallel_uncached(
            [str(tmp_path / "entry.py")],
            ["entry"],
            jobs=1,
            entry_module="entry",
            sibling_inits=(),
            ir_scaffold_mode="on",
            verbose=False,
            can_spawn_worker=lambda: True,
            worker_command_prefix=lambda: ["pcc1"],
            chunk_count_for_workers=lambda *_args: 1,
            codegen_chunks=lambda *_args: [[0]],
            ast_wire_enabled=lambda: False,
            build_shared_exports_callback=lambda *_args, **_kwargs: "exports.json",
            write_manifest=lambda *_args, **_kwargs: None,
            shell_quote_arg=str,
            worker_arg="--worker",
            worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
            join_strings=lambda values, sep: sep.join(values),
            run_worker_commands=lambda *_args, **_kwargs: (_ for _ in ()).throw(
                subprocess.CalledProcessError(1, "worker")
            ),
            profiled_gc_collect=lambda *_args, **_kwargs: None,
            read_worker_ir=lambda *_args: "",
            profile_begin=lambda _profile: 0,
            profile_end=lambda *_args: None,
            profile_counter=lambda *_args: None,
            pipeline_error=ExpectedError,
        )
    except ExpectedError as exc:
        assert "parallel frontend codegen worker failed" in str(exc)
    else:
        raise AssertionError("worker failure must fail closed")


@pytest.mark.parametrize("module_count,expected_exports", [
    (4, [list(range(4))]),
    (7, [list(range(7))]),
    (8, [list(range(8))]),
    (9, [list(range(8)), [8]]),
    (17, [list(range(8)), list(range(8, 16)), [16]]),
])
def test_source_workers_separate_export_and_short_codegen_shards(
    tmp_path, module_count, expected_exports,
):
    src_paths = []
    module_names = []
    for index in range(module_count):
        source = tmp_path / ("m" + str(index) + ".py")
        body = "x = " + str(index) + "\n"
        if index == 0:
            body += "#" * 220_000
        source.write_text(body, encoding="utf-8")
        src_paths.append(str(source))
        module_names.append("m" + str(index))

    chunk_counts = []
    export_chunks = []
    manifests = []
    command_batches = []

    def chunks(_paths, count):
        chunk_counts.append(count)
        assert count == module_count
        return [[index] for index in range(module_count)]

    def build_exports(_tmp, _srcs, _names, chunks_arg, *_args, **_kwargs):
        export_chunks.extend(chunks_arg)
        return str(tmp_path / "exports.json")

    def write_manifest(
        manifest_path,
        result_path,
        ir_dir,
        _exports_path,
        _ast_dir,
        _srcs,
        names,
        assigned_indices,
        **_kwargs,
    ):
        manifests.append(
            (
                manifest_path,
                result_path,
                ir_dir,
                names,
                list(assigned_indices),
            )
        )

    def run_commands(commands, *, max_parallel):
        command_batches.append((len(commands), max_parallel))
        for manifest_path, result_path, ir_dir, names, indices in manifests:
            if not any(manifest_path in command for command in commands):
                continue
            assert len(indices) == 1
            index = indices[0]
            ir_path = tmp_path / ("module_" + str(index) + ".ll")
            ir_text = "; " + names[index] + "\n"
            ir_path.write_text(ir_text, encoding="utf-8")
            with open(result_path, "w", encoding="utf-8") as stream:
                stream.write(
                    "OK\t"
                    + str(index)
                    + "\t"
                    + names[index]
                    + "\t0\t0\t"
                    + str(len(ir_text))
                    + "\t"
                    + str(ir_path)
                    + "\n"
                )

    result = parallel.compile_parallel_uncached(
        src_paths,
        module_names,
        jobs=2,
        entry_module="m0",
        sibling_inits=(),
        ir_scaffold_mode="on",
        verbose=False,
        can_spawn_worker=lambda: True,
        worker_command_prefix=lambda: ["python3"],
        chunk_count_for_workers=lambda *_args: module_count,
        codegen_chunks=chunks,
        ast_wire_enabled=lambda: False,
        build_shared_exports_callback=build_exports,
        write_manifest=write_manifest,
        shell_quote_arg=str,
        worker_arg="--worker",
        worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
        join_strings=lambda values, sep: sep.join(values),
        run_worker_commands=run_commands,
        profiled_gc_collect=lambda *_args, **_kwargs: None,
        read_worker_ir=lambda path, _name: open(path, encoding="utf-8").read(),
        profile_begin=lambda _profile: 0,
        profile_end=lambda *_args: None,
        profile_counter=lambda *_args: None,
        pipeline_error=RuntimeError,
    )

    assert chunk_counts == [module_count]
    assert worker_policy.SOURCE_WORKER_MODULES_PER_CHUNK == 8
    assert export_chunks == expected_exports
    assert all(1 <= len(chunk) <= 8 for chunk in export_chunks)
    assert [index for chunk in export_chunks for index in chunk] == list(range(module_count))
    assert [entry[4] for entry in manifests] == [[index] for index in range(module_count)]
    # Host CPython workers are memory-cheap: auto mode keeps the full chunked
    # width with no oversized split.  The split + safe-lane clamp is the
    # compiled pcc1 contract, covered by the native lane test below.
    assert command_batches == [(module_count, 2)]
    assert [name for name, _ir in result[0]] == module_names


def test_native_export_batches_are_bounded_by_total_source_and_count(tmp_path):
    sizes = [1, 2, 65533, 65536, 70000, 200000] + [1] * 9
    paths = []
    for index, size in enumerate(sizes):
        path = tmp_path / ("batch_" + str(index) + ".py")
        path.write_bytes(b"#" * size)
        paths.append(str(path))
    assert parallel._bounded_native_export_chunks(paths) == [
        [0, 1, 2], [3], [4], [5], list(range(6, 14)), [14],
    ]


def test_observed_exports_share_startup_but_keep_unknown_and_large_sources_alone(tmp_path):
    limit = parallel._OBSERVED_EXPORT_BATCH_BYTES
    assert parallel._NATIVE_EXPORT_BATCH_BYTES < limit < worker_policy.SOURCE_WORKER_OVERSIZED_BYTES
    sizes = [100_000, limit - 100_000, 1, None, 1, limit + 1] + [1] * 9
    sources = []
    for index, size in enumerate(sizes):
        source = tmp_path / f"m{index}.py"
        if size is not None:
            source.write_bytes(b"#" * size)
        sources.append(str(source))
    assert parallel._bounded_native_export_chunks(sources, observed=True) == [
        [0, 1], [2], [3], [4], [5], list(range(6, 14)), [14],
    ]
    assert parallel._bounded_native_export_chunks(sources)[:3] == [[0], [1], [2]]


def test_native_export_batch_retains_merged_graph_and_ast_bytes(tmp_path):
    import sys

    names = ["provider", "consumer"]
    paths = []
    for name, source in zip(names, [
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        "from provider import add\ncallback = add\ndef use() -> int:\n    return callback(20, 22)\n",
    ]):
        path = tmp_path / (name + ".py")
        path.write_text(source, encoding="utf-8")
        paths.append(str(path))

    def run(case, chunks):
        state = tmp_path / case
        ast_dir = state / "ast"
        ir_dir = state / "ir"
        ast_dir.mkdir(parents=True)
        ir_dir.mkdir()
        exports, uses, edges, deps = {}, [], [], {}
        for index, chunk in enumerate(chunks):
            manifest = state / ("manifest" + str(index))
            result = state / ("result" + str(index))
            worker_policy.write_worker_manifest(
                str(manifest), str(result), str(ir_dir), "", str(ast_dir),
                paths, names, chunk, entry_module="consumer",
                sibling_inits=(), ir_scaffold_mode="on", verbose=False,
                job_kind="export",
            )
            completed = subprocess.run(
                [sys.executable, "-m", "pcc",
                 "--pcc-python-multi-codegen-worker", str(manifest)],
                capture_output=True, text=True, timeout=20,
            )
            assert completed.returncode == 0, completed.stderr
            fields = result.read_text().strip().split("\t")
            assert fields[0] == "EXPORT"
            shard, _, shard_uses = pipeline._read_native_exports_wire(
                fields[1], include_function_object_uses=True,
            )
            exports.update(shard)
            uses.extend(shard_uses)
            shard_edges, shard_deps = pipeline._read_reexport_edges_wire(
                fields[2], include_module_dependencies=True,
            )
            edges.extend(shard_edges)
            deps.update(shard_deps)
        pipeline._merge_closed_world_reexport_edges(names, exports, edges)
        pipeline._apply_closed_world_function_object_uses(exports, uses)
        ast_bytes = [p.read_bytes() for p in sorted(ast_dir.glob("module_*.json"))]
        assert len(ast_bytes) == len(names)
        return exports, set(uses), set(edges), deps, ast_bytes

    single = run("single", [[0], [1]])
    batch = run("batch", parallel._bounded_native_export_chunks(paths))
    assert single == batch
    assert batch[0]["provider"]["add"]["needs_object"] is True


@pytest.mark.parametrize(
    "tree_budget,observed",
    [(None, False), ("1073741824", False), ("1073741824", True)],
    ids=["unbudgeted", "budgeted", "budgeted-with-observations"],
)
def test_native_auto_frontend_bounds_export_and_codegen_lanes(
    tmp_path,
    monkeypatch,
    tree_budget,
    observed,
):
    # All execution callbacks below are models. Keep their planning inputs
    # explicit without changing the outer watchdog or a real worker pool.
    if tree_budget is None:
        monkeypatch.delenv(worker_policy.WORKER_TREE_BUDGET_ENV, raising=False)
    else:
        monkeypatch.setenv(worker_policy.WORKER_TREE_BUDGET_ENV, tree_budget)
    # A platform that does not tell its free memory keeps the fixed widths.
    monkeypatch.setattr(worker_policy, "free_memory_bytes", lambda: 0)
    # The outer pytest watchdog can itself supply observation transport.
    # Model the scheduler's two inputs independently of that environment.
    if observed:
        monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", str(tmp_path / "modeled-tree.json"))
    else:
        monkeypatch.delenv("PCC_WORKER_TREE_STATE_PATH", raising=False)
    monkeypatch.setattr(parallel, "_parallel_cpu_budget", lambda: 10)
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_NATIVE_OBJECT", "1")
    src_paths = []
    module_names = []
    for index, size in enumerate((220_000, 20, 30, 40)):
        source = tmp_path / ("native" + str(index) + ".py")
        source.write_text("x" * size, encoding="utf-8")
        src_paths.append(str(source))
        module_names.append("native" + str(index))

    export_plan = {}
    command_batches = []
    worker_commands = []
    manifests = []
    counters = {}

    def build_exports(_tmp, _srcs, _names, chunks_arg, *_args, **kwargs):
        export_plan["chunks"] = [list(chunk) for chunk in chunks_arg]
        export_plan["oversized"] = kwargs["oversized_chunk_count"]
        export_plan["safe_jobs"] = kwargs["safe_parallel"]
        return str(tmp_path / "exports.json")

    def write_manifest(
        manifest_path,
        result_path,
        ir_dir,
        _exports_path,
        _ast_dir,
        _srcs,
        names,
        assigned_indices,
        **_kwargs,
    ):
        manifests.append(
            (manifest_path, result_path, ir_dir, names, list(assigned_indices))
        )

    def run_commands(commands, *, max_parallel):
        command_batches.append((len(commands), max_parallel))
        worker_commands.extend(commands)
        for manifest_path, result_path, ir_dir, names, indices in manifests:
            if not any(manifest_path in command for command in commands):
                continue
            index = indices[0]
            ir_path = tmp_path / ("native_module_" + str(index) + ".ll")
            ir_text = "; " + names[index] + "\n"
            ir_path.write_text(ir_text, encoding="utf-8")
            with open(result_path, "w", encoding="utf-8") as stream:
                stream.write(
                    "OK\t"
                    + str(index)
                    + "\t"
                    + names[index]
                    + "\t0\t0\t"
                    + str(len(ir_text))
                    + "\t"
                    + str(ir_path)
                    + "\n"
                )

    result = parallel.compile_parallel_uncached(
        src_paths,
        module_names,
        jobs=10,
        entry_module="native0",
        sibling_inits=(),
        ir_scaffold_mode="on",
        verbose=False,
        can_spawn_worker=lambda: True,
        worker_command_prefix=lambda: ["pcc1"],
        chunk_count_for_workers=lambda *_args: 4,
        codegen_chunks=lambda _paths, _count: [[0], [1], [2], [3]],
        ast_wire_enabled=lambda: False,
        build_shared_exports_callback=build_exports,
        write_manifest=write_manifest,
        shell_quote_arg=str,
        worker_arg="--worker",
        worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
        join_strings=lambda values, sep: sep.join(values),
        run_worker_commands=run_commands,
        profiled_gc_collect=lambda *_args, **_kwargs: None,
        read_worker_ir=lambda path, _name: open(path, encoding="utf-8").read(),
        profile_begin=lambda _profile: 0,
        profile_end=lambda *_args: None,
        profile_counter=lambda _profile, name, value: counters.__setitem__(
            name, value
        ),
        pipeline_error=RuntimeError,
    )

    assert export_plan == {
        "chunks": [[0], [1, 2, 3]] if tree_budget else [[0], [1], [2], [3]],
        "oversized": 0,
        "safe_jobs": 10 if tree_budget else 2,
    }
    if observed:
        assert command_batches == [(4, 10)]
        assert "PCC_DIRECT_INDEXED_NATIVE_OBJECT=0" not in worker_commands[0]
    else:
        assert command_batches == [(1, 1), (3, 10 if tree_budget else 2)]
        assert "PCC_DIRECT_INDEXED_NATIVE_OBJECT=0" in worker_commands[0]
    assert [entry[4] for entry in manifests] == [[0], [1], [2], [3]]
    assert all(
        "PCC_DIRECT_INDEXED_NATIVE_OBJECT=0" not in command
        for command in worker_commands[1:]
    )
    assert counters["multi_frontend_worker_requested_concurrency"] == 10
    assert counters["multi_frontend_worker_concurrency"] == (10 if tree_budget else 2)
    assert [name for name, _ir in result[0]] == module_names


@pytest.mark.parametrize(
    "native_object", [None, "", "1", " 0 "],
    ids=["native-absent", "native-empty", "native-one", "native-explicit"],
)
@pytest.mark.parametrize(
    "frontend_jobs", [None, "", "auto", " 7 "],
    ids=["jobs-absent", "jobs-empty", "jobs-auto", "jobs-explicit"],
)
@pytest.mark.parametrize(
    "worker_outcome", ["success", "nonzero", "exception", "base_exception"],
)
def test_native_in_process_codegen_reuses_coordinator_and_forces_asm(
    tmp_path,
    monkeypatch,
    native_object,
    frontend_jobs,
    worker_outcome,
):
    monkeypatch.setenv("PCC_PY_FRONTEND_IN_PROCESS_CODEGEN", "1")
    original_environment = {
        "PCC_DIRECT_INDEXED_NATIVE_OBJECT": native_object,
        "PCC_PY_FRONTEND_JOBS": frontend_jobs,
    }
    for name, value in original_environment.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    failure = (
        BaseException("in-process worker interrupted")
        if worker_outcome == "base_exception"
        else RuntimeError("in-process worker raised")
    )
    src_paths = []
    module_names = ["large", "small"]
    for index, size in enumerate((220_000, 20)):
        source = tmp_path / ("inproc" + str(index) + ".py")
        source.write_text("x" * size, encoding="utf-8")
        src_paths.append(str(source))
    manifests = {}
    in_process_calls = []

    def write_manifest(
        manifest_path,
        result_path,
        ir_dir,
        _exports_path,
        _ast_dir,
        _srcs,
        names,
        assigned_indices,
        **_kwargs,
    ):
        manifests[manifest_path] = (
            result_path,
            ir_dir,
            names,
            list(assigned_indices),
        )

    def run_in_process(manifest_path):
        assert os.environ["PCC_DIRECT_INDEXED_NATIVE_OBJECT"] == "0"
        assert os.environ["PCC_PY_FRONTEND_JOBS"] == "1"
        in_process_calls.append(manifest_path)
        if len(in_process_calls) == 2:
            if worker_outcome == "nonzero":
                return 7
            if worker_outcome in ("exception", "base_exception"):
                raise failure
        result_path, ir_dir, names, indices = manifests[manifest_path]
        index = indices[0]
        ir_path = Path(ir_dir) / ("module_" + str(index) + ".ll")
        ir_path.write_text("", encoding="utf-8")
        assembly_path = Path(ir_dir) / ("module_" + str(index) + ".direct.s")
        assembly_path.write_text(".text\n", encoding="utf-8")
        Path(result_path).write_text(
            "OK\t"
            + str(index)
            + "\t"
            + names[index]
            + "\t0\t0\t0\t"
            + str(ir_path)
            + "\tASM\t"
            + str(assembly_path)
            + "\n",
            encoding="utf-8",
        )
        return 0

    def compile_in_process():
        return parallel.compile_parallel_uncached(
            src_paths,
            module_names,
            jobs=10,
            entry_module="large",
            sibling_inits=("small",),
            ir_scaffold_mode="on",
            verbose=False,
            can_spawn_worker=lambda: True,
            worker_command_prefix=lambda: ["pcc1"],
            chunk_count_for_workers=lambda *_args: 2,
            codegen_chunks=lambda *_args: [[0], [1]],
            ast_wire_enabled=lambda: False,
            build_shared_exports_callback=lambda *_args, **_kwargs: "exports.json",
            write_manifest=write_manifest,
            shell_quote_arg=str,
            worker_arg="--worker",
            worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
            join_strings=lambda values, sep: sep.join(values),
            run_worker_commands=lambda *_args, **_kwargs: (_ for _ in ()).throw(
                AssertionError("in-process codegen must not launch worker commands")
            ),
            profiled_gc_collect=lambda *_args, **_kwargs: None,
            read_worker_ir=lambda *_args: (_ for _ in ()).throw(
                AssertionError("direct artifact must not read worker IR")
            ),
            profile_begin=lambda _profile: 0,
            profile_end=lambda *_args: None,
            profile_counter=lambda *_args: None,
            pipeline_error=RuntimeError,
            run_worker_manifest_in_process=run_in_process,
        )

    result = None
    if worker_outcome == "success":
        result = compile_in_process()
    elif worker_outcome == "nonzero":
        with pytest.raises(
            RuntimeError, match="in-process frontend codegen worker failed"
        ):
            compile_in_process()
    else:
        with pytest.raises(type(failure)) as caught:
            compile_in_process()
        assert caught.value is failure

    assert len(in_process_calls) == 2
    restored_environment = {
        name: os.environ[name]
        for name in original_environment if name in os.environ
    }
    assert restored_environment == {
        name: value for name, value in original_environment.items()
        if value is not None
    }
    if worker_outcome == "success":
        assert [kind for _name, kind, _path in result[7]] == ["ASM", "ASM"]


@pytest.mark.parametrize(
    ("auto_source_lanes", "jobs"), ((True, 10), (False, 2))
)
def test_native_codegen_checkpoint_persists_sidecars_and_singleton_manifests(
    tmp_path,
    monkeypatch,
    auto_source_lanes,
    jobs,
):
    plan = tmp_path / "codegen.plan"
    output = tmp_path / "pcc2"
    runtime = tmp_path / "runtime.a"
    artifacts = tmp_path / "artifacts"
    runtime.write_bytes(b"runtime")
    artifacts.mkdir()
    monkeypatch.setenv("PCC_DEFER_FRONTEND_CODEGEN_PLAN", str(plan))
    monkeypatch.setenv("PCC_DEFER_FRONTEND_OUTPUT", str(output))
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(runtime))
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", str(8 * 1024**3))
    sources = []
    for index, size in enumerate((220_000, 20)):
        source = tmp_path / ("checkpoint" + str(index) + ".py")
        source.write_text("x" * size, encoding="utf-8")
        sources.append(str(source))

    export_attempts = []

    def build_exports(tmp, _srcs, _names, _chunks, *_args, **kwargs):
        export_attempts.append(tmp)
        ast_dir = Path(kwargs["ast_dir"])
        ast_dir.mkdir(parents=True, exist_ok=True)
        for index in range(2):
            (ast_dir / ("module_" + str(index) + ".json")).write_text(
                "{}", encoding="utf-8"
            )
        exports = Path(tmp) / "native_exports.json"
        exports.write_text("{}", encoding="utf-8")
        return str(exports)

    counters = {}

    def compile_checkpoint(artifact_root=str(artifacts), worker="pcc1"):
        return parallel.compile_parallel_uncached(
            sources,
            ["large", "small"],
            jobs=jobs,
            entry_module="large",
            sibling_inits=("small",),
            ir_scaffold_mode="on",
            verbose=False,
            artifact_dir=artifact_root,
            can_spawn_worker=lambda: True,
            worker_command_prefix=lambda: [str(tmp_path / worker)],
            chunk_count_for_workers=lambda *_args: 2,
            codegen_chunks=lambda *_args: [[0], [1]],
            ast_wire_enabled=lambda: False,
            build_shared_exports_callback=build_exports,
            write_manifest=worker_policy.write_worker_manifest,
            shell_quote_arg=str,
            worker_arg="--worker",
            worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
            join_strings=lambda values, sep: sep.join(values),
            run_worker_commands=lambda *_args, **_kwargs: (_ for _ in ()).throw(
                AssertionError("deferred codegen must stop before worker launch")
            ),
            profiled_gc_collect=lambda *_args, **_kwargs: None,
            read_worker_ir=lambda *_args: "",
            profile_begin=lambda _profile: 0,
            profile_end=lambda *_args: None,
            profile_counter=lambda _profile, name, value: counters.__setitem__(
                name, value
            ),
            pipeline_error=RuntimeError,
            auto_source_lanes=auto_source_lanes,
        )

    # Invalid deferred roots must fail before the expensive metadata export.
    for variable, expected in (
        ("PCC_DEFER_FRONTEND_OUTPUT", "PCC_DEFER_FRONTEND_OUTPUT"),
        ("PCC_RUNTIME_ARCHIVE", "PCC_RUNTIME_ARCHIVE"),
    ):
        with monkeypatch.context() as context:
            context.delenv(variable)
            with pytest.raises(RuntimeError, match=expected):
                compile_checkpoint()
        assert export_attempts == []
    with monkeypatch.context() as context:
        context.setenv("PCC_RUNTIME_ARCHIVE", str(tmp_path / "missing.a"))
        with pytest.raises(RuntimeError, match="runtime archive does not exist"):
            compile_checkpoint()
    assert export_attempts == []

    with pytest.raises(RuntimeError, match="artifact root"):
        compile_checkpoint(artifact_root="")
    with pytest.raises(RuntimeError, match="native worker"):
        compile_checkpoint(worker="python")
    assert export_attempts == []

    result = compile_checkpoint()

    assert result == ("PCC_DEFERRED_FRONTEND_CODEGEN",)
    lines = plan.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "pcc.frontend-codegen-plan.v2"
    # The plan carries a conservative fallback, including when its budget is
    # absent at resume. Budgeted admission still owns the requested CPU width.
    assert lines[7:11] == ["2", "1", "2", "2"]
    assert lines[11] == "pidx-pco-v1"
    assert counters["multi_frontend_codegen_safe_jobs"] == jobs
    assert counters["multi_frontend_export_safe_jobs"] == (10 if auto_source_lanes else 2)
    persisted = [Path(path) for path in lines[12:]]
    assert all(path.is_file() for path in persisted)
    manifest = worker_policy.read_worker_manifest(str(persisted[0]))
    assert Path(manifest["ast_dir"]).is_dir()
    assert Path(manifest["exports_path"]).is_file()

    # Reusing a plan's per-process state must fail before publishing another
    # plan or nesting the new AST under the previous AST directory.
    state_root = plan.with_name(plan.name + ".state." + str(os.getpid()))
    original_state = {
        path.relative_to(state_root): path.read_bytes()
        for path in state_root.rglob("*") if path.is_file()
    }
    original_plan = plan.read_bytes()
    with pytest.raises(FileExistsError):
        compile_checkpoint()
    assert len(export_attempts) == 2
    assert plan.read_bytes() == original_plan
    assert not (Path(manifest["ast_dir"]) / "ast").exists()
    assert {
        path.relative_to(state_root): path.read_bytes()
        for path in state_root.rglob("*") if path.is_file()
    } == original_state


def test_parallel_frontend_reads_worker_ir_into_ordered_text_results(tmp_path):
    manifests = []
    reads = []

    def write_manifest(
        _manifest_path,
        result_path,
        ir_dir,
        _exports_path,
        _ast_dir,
        _src_paths,
        names,
        assigned_indices,
        **_kwargs,
    ):
        manifests.append((result_path, ir_dir, names, list(assigned_indices)))

    def run_commands(_commands, **_kwargs):
        for result_path, ir_dir, names, indices in manifests:
            with open(result_path, "w", encoding="utf-8") as result_stream:
                for index in indices:
                    ir_path = Path(ir_dir) / ("module_" + str(index) + ".ll")
                    ir_text = "; " + names[index] + "\n"
                    ir_path.write_text(ir_text, encoding="utf-8")
                    result_stream.write(
                        "OK\t"
                        + str(index)
                        + "\t"
                        + names[index]
                        + ("\t1\t0\t4\t" if index == 0 else "\t0\t1\t4\t")
                        + str(ir_path)
                        + "\n"
                    )

    def read_worker_ir(path, module_name):
        reads.append((module_name, path))
        return Path(path).read_text(encoding="utf-8")

    result = parallel.compile_parallel_uncached(
        [str(tmp_path / "a.py"), str(tmp_path / "b.py")],
        ["a", "b"],
        jobs=2,
        entry_module="a",
        sibling_inits=("b",),
        ir_scaffold_mode="on",
        verbose=False,
        can_spawn_worker=lambda: True,
        worker_command_prefix=lambda: ["pcc1"],
        chunk_count_for_workers=lambda *_args: 2,
        codegen_chunks=lambda *_args: [[1], [0]],
        ast_wire_enabled=lambda: False,
        build_shared_exports_callback=lambda *_args, **_kwargs: "exports.json",
        write_manifest=write_manifest,
        shell_quote_arg=str,
        worker_arg="--worker",
        worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
        join_strings=lambda values, sep: sep.join(values),
        run_worker_commands=run_commands,
        profiled_gc_collect=lambda *_args, **_kwargs: None,
        read_worker_ir=read_worker_ir,
        profile_begin=lambda _profile: 0,
        profile_end=lambda *_args: None,
        profile_counter=lambda *_args: None,
        pipeline_error=RuntimeError,
        auto_source_lanes=False,
    )

    assert result == (
        [("a", "; a\n"), ("b", "; b\n")],
        True,
        True,
        8,
        ["a"],
    )
    assert [name for name, _path in reads] == ["b", "a"]
    assert all(not Path(path).exists() for _name, path in reads)


def test_parallel_frontend_returns_ordered_native_object_paths_without_reading(
    tmp_path,
):
    manifests = []

    def write_manifest(
        _manifest_path,
        result_path,
        ir_dir,
        _exports_path,
        _ast_dir,
        _src_paths,
        names,
        assigned_indices,
        **_kwargs,
    ):
        manifests.append((result_path, ir_dir, names, list(assigned_indices)))

    def run_commands(_commands, **_kwargs):
        for result_path, ir_dir, names, indices in manifests:
            with open(result_path, "w", encoding="utf-8") as result_stream:
                for index in indices:
                    ir_path = Path(ir_dir) / ("module_" + str(index) + ".ll")
                    ir_path.write_text("", encoding="utf-8")
                    native_path = Path(ir_dir) / (
                        "module_" + str(index) + ".direct.pco"
                    )
                    native_path.write_bytes(("pco-" + names[index]).encode())
                    result_stream.write(
                        "OK\t"
                        + str(index)
                        + "\t"
                        + names[index]
                        + "\t0\t0\t0\t"
                        + str(ir_path)
                        + "\tPCO\t"
                        + str(native_path)
                        + "\n"
                    )

    result = parallel.compile_parallel_uncached(
        [str(tmp_path / "a.py"), str(tmp_path / "b.py")],
        ["a", "b"],
        jobs=2,
        entry_module="a",
        sibling_inits=("b",),
        ir_scaffold_mode="on",
        verbose=False,
        can_spawn_worker=lambda: True,
        worker_command_prefix=lambda: ["pcc1"],
        chunk_count_for_workers=lambda *_args: 2,
        codegen_chunks=lambda *_args: [[1], [0]],
        ast_wire_enabled=lambda: False,
        build_shared_exports_callback=lambda *_args, **_kwargs: "exports.json",
        write_manifest=write_manifest,
        shell_quote_arg=str,
        worker_arg="--worker",
        worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
        join_strings=lambda values, sep: sep.join(values),
        run_worker_commands=run_commands,
        profiled_gc_collect=lambda *_args, **_kwargs: None,
        read_worker_ir=lambda *_args: (_ for _ in ()).throw(
            AssertionError("native-object result must not read worker IR")
        ),
        profile_begin=lambda _profile: 0,
        profile_end=lambda *_args: None,
        profile_counter=lambda *_args: None,
        pipeline_error=RuntimeError,
        auto_source_lanes=False,
    )

    assert result[:5] == ([('a', ''), ('b', '')], False, False, 0, [])
    assert result[5] is None
    assert [name for name, _path in result[6]] == ["a", "b"]
    assert all(Path(path).suffix == ".pco" for _name, path in result[6])


def test_parallel_frontend_preserves_mixed_artifact_module_order(tmp_path):
    manifests = []

    def write_manifest(
        _manifest_path,
        result_path,
        ir_dir,
        _exports_path,
        _ast_dir,
        _src_paths,
        names,
        assigned_indices,
        **_kwargs,
    ):
        manifests.append((result_path, ir_dir, names, list(assigned_indices)))

    def run_commands(_commands, **_kwargs):
        for result_path, ir_dir, names, indices in manifests:
            index = indices[0]
            ir_path = Path(ir_dir) / ("module_" + str(index) + ".ll")
            ir_path.write_text("", encoding="utf-8")
            if index == 0:
                artifact = Path(ir_dir) / "module_0.direct.s"
                artifact.write_text(".text\n", encoding="utf-8")
                marker = "ASM"
            else:
                artifact = Path(ir_dir) / "module_1.direct.pco"
                artifact.write_bytes(b"pco")
                marker = "PCO"
            with open(result_path, "w", encoding="utf-8") as stream:
                stream.write(
                    "OK\t"
                    + str(index)
                    + "\t"
                    + names[index]
                    + "\t0\t0\t0\t"
                    + str(ir_path)
                    + "\t"
                    + marker
                    + "\t"
                    + str(artifact)
                    + "\n"
                )

    result = parallel.compile_parallel_uncached(
        [str(tmp_path / "a.py"), str(tmp_path / "b.py")],
        ["a", "b"],
        jobs=2,
        entry_module="a",
        sibling_inits=("b",),
        ir_scaffold_mode="on",
        verbose=False,
        can_spawn_worker=lambda: True,
        worker_command_prefix=lambda: ["pcc1"],
        chunk_count_for_workers=lambda *_args: 2,
        codegen_chunks=lambda *_args: [[1], [0]],
        ast_wire_enabled=lambda: False,
        build_shared_exports_callback=lambda *_args, **_kwargs: "exports.json",
        write_manifest=write_manifest,
        shell_quote_arg=str,
        worker_arg="--worker",
        worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
        join_strings=lambda values, sep: sep.join(values),
        run_worker_commands=run_commands,
        profiled_gc_collect=lambda *_args, **_kwargs: None,
        read_worker_ir=lambda *_args: (_ for _ in ()).throw(
            AssertionError("mixed direct artifacts must not read worker IR")
        ),
        profile_begin=lambda _profile: 0,
        profile_end=lambda *_args: None,
        profile_counter=lambda *_args: None,
        pipeline_error=RuntimeError,
        auto_source_lanes=False,
    )

    assert [(name, kind) for name, kind, _path in result[7]] == [
        ("a", "ASM"),
        ("b", "PCO"),
    ]


def _direct_pco_release_positions(source):
    needles = {
        "generate": "generated_module = codegen._generate_initial_module()",
        "conditional_render": 'ir_text = str(generated_module) if render_ir_text else ""',
        "structured_emit": "emit_aarch64_darwin_indexed_transport(",
        "structured_mode": "structured_instructions=True",
        "release_frontend": "parsed_modules[index] = None",
        "assemble_lines": "sections, undefined = direct_transport.assemble_sections()",
        "release_transport": "del direct_transport",
        "assemble": "sections, undefined = assemble_file(direct_asm)",
        "release_assembly": 'direct_asm = ""',
        "encode_sections": "encoded = encode_native_object_from_sections(",
        "release_sections": "del sections",
        "write_encoded": "stream.write(encoded)",
    }
    positions = {}
    for name in ("generate", "conditional_render", "structured_emit", "structured_mode", "assemble"):
        positions[name] = source.index(needles[name])
    # The handoff branch has an earlier frontend release. Select the direct
    # structured-object branch, then assert its independent lifetime bounds.
    positions["release_frontend"] = source.index(
        needles["release_frontend"], positions["structured_mode"],
    )
    for name in ("assemble_lines", "release_transport"):
        positions[name] = source.index(needles[name], positions["structured_mode"])
    for name in ("release_assembly", "encode_sections"):
        positions[name] = source.index(needles[name], positions["assemble"])
    for name in ("release_sections", "write_encoded"):
        positions[name] = source.index(needles[name], positions["encode_sections"])
    return needles, positions


def _assert_direct_pco_release_order(source):
    _needles, position = _direct_pco_release_positions(source)
    assert (
        position["generate"]
        < position["conditional_render"]
        < position["structured_emit"]
        < position["structured_mode"]
        < position["release_frontend"]
    )
    assert position["release_frontend"] < position["assemble_lines"] < position["release_transport"] < position["assemble"]
    assert position["assemble"] < position["release_assembly"] < position["encode_sections"]
    assert position["encode_sections"] < position["release_sections"] < position["write_encoded"]


def test_direct_pco_worker_releases_frontend_and_authoring_graphs_in_order():
    source = Path(worker_execution.__file__).read_text(encoding="utf-8")
    _assert_direct_pco_release_order(source)


@pytest.mark.parametrize("left,right", [
    ("generate", "conditional_render"),
    ("structured_mode", "release_frontend"),
    ("release_frontend", "assemble_lines"),
    ("release_transport", "assemble"),
    ("release_assembly", "encode_sections"),
    ("release_sections", "write_encoded"),
])
def test_direct_pco_release_order_rejects_reordered_ownership(left, right):
    source = Path(worker_execution.__file__).read_text(encoding="utf-8")
    needles, position = _direct_pco_release_positions(source)
    first, second = position[left], position[right]
    # Keep both statements, but reverse the actual lifetime boundary. These
    # are source-oracle controls, not fake worker execution or result rows.
    reordered = (
        source[:first] + needles[right]
        + source[first + len(needles[left]):second] + needles[left]
        + source[second + len(needles[right]):]
    )
    with pytest.raises((AssertionError, ValueError)):
        _assert_direct_pco_release_order(reordered)


def test_source_worker_lane_failure_stops_safe_work_and_override_is_authoritative(
    tmp_path, monkeypatch,
):
    large = tmp_path / "large.py"
    small = tmp_path / "small.py"
    large.write_text("#" * 220_000, encoding="utf-8")
    small.write_text("x = 1\n", encoding="utf-8")

    def run_case(auto_source_lanes, worker_prefix=("python3",)):
        calls = []

        def fail_first(commands, *, max_parallel):
            calls.append((len(commands), max_parallel))
            raise subprocess.CalledProcessError(1, commands)

        try:
            parallel.compile_parallel_uncached(
                [str(large), str(small)],
                ["large", "small"],
                jobs=2,
                entry_module="large",
                sibling_inits=(),
                ir_scaffold_mode="on",
                verbose=False,
                can_spawn_worker=lambda: True,
                worker_command_prefix=lambda: list(worker_prefix),
                chunk_count_for_workers=lambda *_args: 2,
                codegen_chunks=lambda *_args: [[0], [1]],
                ast_wire_enabled=lambda: False,
                build_shared_exports_callback=(
                    lambda *_args, **_kwargs: str(tmp_path / "exports.json")
                ),
                write_manifest=lambda *_args, **_kwargs: None,
                shell_quote_arg=str,
                worker_arg="--worker",
                worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
                join_strings=lambda values, sep: sep.join(values),
                run_worker_commands=fail_first,
                profiled_gc_collect=lambda *_args, **_kwargs: None,
                read_worker_ir=lambda *_args: "",
                profile_begin=lambda _profile: 0,
                profile_end=lambda *_args: None,
                profile_counter=lambda *_args: None,
                pipeline_error=RuntimeError,
                auto_source_lanes=auto_source_lanes,
            )
        except RuntimeError as exc:
            assert "parallel frontend codegen worker failed" in str(exc)
        else:
            raise AssertionError("worker failure must fail closed")
        return calls

    # Without observation transport native workers keep the oversized/safe split: the failing
    # oversized lane stops the run before any safe worker launches.
    monkeypatch.setenv(worker_policy.WORKER_TREE_BUDGET_ENV, "1073741824")
    monkeypatch.delenv("PCC_WORKER_TREE_STATE_PATH", raising=False)
    assert run_case(True, worker_prefix=("pcc1",)) == [(1, 1)]
    assert run_case(False, worker_prefix=("pcc1",)) == [(1, 1)]
    # With transport the pool owns both sizes and must still propagate failure.
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", str(tmp_path / "modeled-tree.json"))
    assert run_case(True, worker_prefix=("pcc1",)) == [(2, 2)]
    assert run_case(False, worker_prefix=("pcc1",)) == [(2, 2)]
    # Host CPython workers are not split in auto mode, and a numeric override
    # stays authoritative for every executor.
    assert run_case(True) == [(2, 2)]
    assert run_case(False) == [(2, 2)]


def test_parallel_action_cache_noop_emits_zero_frontend_workers(tmp_path):
    state = _action_state()
    action_root = tmp_path / "actions"
    (tmp_path / "a.py").write_text("a-v1", encoding="utf-8")
    (tmp_path / "b.py").write_text("b-v1", encoding="utf-8")
    expected = []
    for name, ir_text in (("a", "; a\n"), ("b", "; b\n")):
        action = _module_action(state, name)
        artifact = parallel._encode_module_ir_artifact(
            name,
            ir_text,
            False,
            False,
            len(ir_text),
        )
        assert module_action_dag.publish_action_artifact(
            str(action_root), action, artifact
        )
        expected.append((name, ir_text))
    assert module_action_dag.publish_graph_state_file(str(action_root), state)
    command_batches = []

    result = parallel.compile_parallel_uncached(
        [str(tmp_path / "a.py"), str(tmp_path / "b.py")],
        ["a", "b"],
        jobs=2,
        entry_module="a",
        sibling_inits=("b",),
        ir_scaffold_mode="on",
        verbose=False,
        action_cache_plan=_action_cache_plan(action_root, state),
        can_spawn_worker=lambda: True,
        worker_command_prefix=lambda: ["pcc1"],
        chunk_count_for_workers=lambda *_args: 2,
        codegen_chunks=lambda *_args: [[0], [1]],
        ast_wire_enabled=lambda: False,
        build_shared_exports_callback=lambda *_args, **_kwargs: (
            _ for _ in ()
        ).throw(AssertionError("no-op action graph must not run export workers")),
        write_manifest=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("cache hit must not emit a codegen manifest")
        ),
        shell_quote_arg=str,
        worker_arg="--worker",
        worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
        join_strings=lambda values, sep: sep.join(values),
        run_worker_commands=lambda commands, **_kwargs: command_batches.append(commands),
        profiled_gc_collect=lambda *_args, **_kwargs: None,
        read_worker_ir=lambda *_args: (_ for _ in ()).throw(
            AssertionError("cache hit must not read worker IR")
        ),
        profile_begin=lambda _profile: 0,
        profile_end=lambda *_args: None,
        profile_counter=lambda *_args: None,
        pipeline_error=RuntimeError,
        build_action_state=lambda *_args: state,
    )

    assert result == (expected, False, False, len("; a\n") + len("; b\n"), [])
    assert command_batches == []


def test_parallel_action_cache_private_edit_compiles_only_changed_module(tmp_path):
    previous = _action_state()
    current = _action_state("a-private-edit")
    action_root = tmp_path / "actions"
    (tmp_path / "a.py").write_text("a-private-edit", encoding="utf-8")
    (tmp_path / "b.py").write_text("b-v1", encoding="utf-8")
    cached_b = "; cached b\n"
    b_action = _module_action(current, "b")
    assert module_action_dag.publish_action_artifact(
        str(action_root),
        b_action,
        parallel._encode_module_ir_artifact(
            "b", cached_b, False, False, len(cached_b)
        ),
    )
    assert module_action_dag.publish_graph_state_file(str(action_root), previous)
    manifests = []

    def write_manifest(
        _path,
        result_path,
        ir_dir,
        _exports_path,
        _ast_dir,
        _src_paths,
        module_names,
        assigned_indices,
        **_kwargs,
    ):
        manifests.append((result_path, ir_dir, module_names, list(assigned_indices)))

    def run_commands(commands, **_kwargs):
        assert len(commands) == 1
        result_path, ir_dir, names, indices = manifests[0]
        assert indices == [0]
        ir_path = str(tmp_path / "compiled-a.ll")
        with open(ir_path, "w", encoding="utf-8") as stream:
            stream.write("; compiled a\n")
        with open(result_path, "w", encoding="utf-8") as stream:
            stream.write(
                "OK\t0\t"
                + names[0]
                + "\t0\t0\t13\t"
                + ir_path
                + "\n"
            )

    result = parallel.compile_parallel_uncached(
        [str(tmp_path / "a.py"), str(tmp_path / "b.py")],
        ["a", "b"],
        jobs=2,
        entry_module="a",
        sibling_inits=("b",),
        ir_scaffold_mode="on",
        verbose=False,
        action_cache_plan=_action_cache_plan(action_root, current),
        can_spawn_worker=lambda: True,
        worker_command_prefix=lambda: ["pcc1"],
        chunk_count_for_workers=lambda *_args: 2,
        codegen_chunks=lambda *_args: [[0], [1]],
        ast_wire_enabled=lambda: False,
        build_shared_exports_callback=lambda *_args, **_kwargs: "exports.json",
        write_manifest=write_manifest,
        shell_quote_arg=str,
        worker_arg="--worker",
        worker_env_prefix=lambda: "PCC_PY_FRONTEND_JOBS=1",
        join_strings=lambda values, sep: sep.join(values),
        run_worker_commands=run_commands,
        profiled_gc_collect=lambda *_args, **_kwargs: None,
        read_worker_ir=lambda path, _name: open(path, encoding="utf-8").read(),
        profile_begin=lambda _profile: 0,
        profile_end=lambda *_args: None,
        profile_counter=lambda *_args: None,
        pipeline_error=RuntimeError,
        build_action_state=lambda *_args: current,
    )

    assert manifests[0][3] == [0]
    assert result[0] == [("a", "; compiled a\n"), ("b", cached_b)]
    assert result[3] == 13 + len(cached_b)
    assert module_action_dag.load_graph_state_file(str(action_root)) == current
