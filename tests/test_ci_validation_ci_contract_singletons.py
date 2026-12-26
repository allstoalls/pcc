"""The exact CI integration resource witnesses run in independent guards."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import ci_validation_run as run


WEAKSET = "tests/python/test_ci_weakset_owners.py"
RESOURCE = "tests/python/test_worker_resource_plan.py"
EXPECTED = [
    *(f"{WEAKSET}::test_ci_weakset_explicit_owners[{program}-{owner}]"
      for program in ("weakset_order", "dynamic_set") for owner in ("pcc0", "pcc1")),
    *(f"{RESOURCE}::test_resource_acceptance_driver_native_five_collectors[{owner}]"
      for owner in ("pcc0", "pcc1")),
]


def _row(nodeid, *, lane="integration", groups=("worker_resource_fixtures",), selected=True):
    return {
        "file": nodeid.split("::", 1)[0],
        "canonical_nodeid": nodeid,
        "groups": list(groups),
        "lane": lane,
        "selected_by_repository": selected,
    }


def test_ci_contract_singletons_keep_exact_guard_and_worker_policy(tmp_path):
    assert list(run.CI_CONTRACT_INTEGRATION_SINGLETON_NODES) == EXPECTED
    rows = [_row(nodeid) for nodeid in EXPECTED]
    rows += [_row(WEAKSET + "::test_ci_weakset_ordinary", lane="ordinary", groups=())]
    legacy = run.batches(rows, "integration", compile_files=(WEAKSET,))
    assert legacy == [rows[:-1]]
    batches = run.campaign_batches(rows, "ci-contracts", "integration", compile_files=(WEAKSET,))
    assert batches == [[row] for row in rows[:-1]]
    assert [row for batch in batches for row in batch] == legacy[0]
    assert all(run.campaign_batch_workers(batch, "ci-contracts", "integration", (WEAKSET,), 2) == 2
               for batch in batches)
    assert run.campaign_batches(rows, "shared", "integration", compile_files=(WEAKSET,)) == legacy
    assert run.campaign_batches(rows, "ci-contracts", "ordinary", compile_files=(WEAKSET,)) == [[rows[-1]]]
    assert run.DEFAULT_WORKERS == 6
    for batch in batches:
        command = run.guarded_command(tmp_path, run.pytest_command(tmp_path, [batch[0]["file"]], workers=2))
        assert command[command.index("--timeout") + 1] == "90"
        assert command[command.index("--auto-tree-rss-ceiling-bytes") + 1] == "1073741824"
        assert command[command.index("--min-tree-rss-bytes") + 1] == "1073741824"
        assert command[command.index("-n") + 1] == "2"
        assert "--performance-lock" in command
    with pytest.raises(ValueError, match="compile-worker policy"):
        run.campaign_batch_workers(batches[-1], "ci-contracts", "integration", (), 6)


@pytest.mark.parametrize("change", ["missing", "duplicate", "extra", "combined_group", "new_module_member"])
def test_ci_contract_singleton_owner_drift_fails_closed(change):
    rows = [_row(nodeid) for nodeid in EXPECTED]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(dict(rows[-1]))
    elif change == "extra":
        rows.append(_row("tests/new.py::test_unreviewed"))
    elif change == "combined_group":
        rows[0]["groups"].append("new_group")
    else:
        rows.append(_row(WEAKSET + "::test_unreviewed", groups=()))
    with pytest.raises(ValueError):
        run.campaign_batches(rows, "ci-contracts", "integration", compile_files=(WEAKSET,))


def test_ci_contract_singletons_keep_unmet_prerequisite_visible_and_other_nodes_atomic():
    rows = [_row(nodeid) for nodeid in EXPECTED]
    rows[2]["selected_by_repository"] = False
    independent = [_row("tests/different.py::test_a", groups=()),
                   _row("tests/different.py::test_b", groups=())]
    rows += independent
    legacy = run.batches(rows, "integration", compile_files=(WEAKSET,))
    batches = run.campaign_batches(rows, "ci-contracts", "integration", compile_files=(WEAKSET,))
    assert batches[0] == independent
    assert [row for batch in batches for row in batch] == [row for batch in legacy for row in batch]
    assert rows[2]["canonical_nodeid"] not in {row["canonical_nodeid"] for batch in batches for row in batch}
    assert rows[2]["selected_by_repository"] is False


SHARED = {
    "ordinary": [
        "tests/python/test_native_c_parse_driver.py::test_compiled_driver_builds_and_calls_native_action_table",
        "tests/python/test_elf_x86_packed_classification_lowering.py::test_exact_packed_generator_and_consumer_lower_with_owned_struct[default-inline]",
        "tests/python/test_elf_x86_packed_classification_lowering.py::test_exact_packed_generator_and_consumer_lower_with_owned_struct[legacy-frame]",
        "tests/python/test_freestanding_stdio_abi.py::test_a_long_argument_has_the_width_of_the_platform[False]",
        "tests/python/test_freestanding_stdio_abi.py::test_a_long_argument_has_the_width_of_the_platform[True]",
    ],
    "integration": [
        "tests/python/test_generator_inline_frame.py::test_inline_factory_preserves_python_lifetimes",
        "tests/python/test_generator_inline_frame.py::test_inline_storage_ownership_slots_across_collection",
        "tests/python/test_generator_inline_frame.py::test_inline_generator_protocol_and_cycle_collection",
        "tests/python/test_indexed_process_split_real.py::test_real_split_and_unsplit_match_complete_objects",
        "tests/python/test_native_object_fastpath.py::test_large_string_table_executes_natively[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_private_link_plan_retires_graph_before_image_allocation_natively[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_fixed_relocation_reads_execute_natively_under_all_collectors[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_packed_relocation_native_link_executes_under_all_collectors[pcc0]",
        "tests/python/test_native_object_fastpath.py::test_packed_relocation_native_link_executes_under_all_collectors[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_final_link_row_kernels_execute_natively[pcc1]",
        "tests/python/test_native_object_fastpath.py::test_native_relocation_packing_matches_the_codec",
        "tests/python/test_native_open_errno.py::test_open_errno_native_five_gc[pcc0]",
        "tests/python/test_native_open_errno.py::test_open_errno_native_five_gc[pcc1]",
        "tests/python/test_macho_native_symbol_rows.py::test_native_rows_match_the_generic_reader[pcc0]",
        "tests/python/test_macho_native_symbol_rows.py::test_native_rows_match_the_generic_reader[pcc1]",
        "tests/python/test_native_os_errno_errors.py::test_native_os_errors_match_cpython[pcc1]",
        "tests/python/test_owned_link_proven_relocations.py::test_native_macho_row_kernels_match_cpython[pcc0]",
        "tests/python/test_owned_link_proven_relocations.py::test_native_macho_row_kernels_match_cpython[pcc1]",
        "tests/python/test_owned_link_proven_relocations.py::test_native_text_patches_match_the_host_pass[pcc0]",
        "tests/python/test_owned_link_proven_relocations.py::test_native_text_patches_match_the_host_pass[pcc1]",
        "tests/python/test_native_text_buffer_compiled.py::test_receipt_pcc1_executes_current_native_text_buffer",
        "tests/python/test_pcc1_value_argument_field_abi.py::test_pcc1_value_arguments_and_nested_fields_execute",
    ],
    "reference": [
        "tests/python/test_pcc_json_whole_string_paths.py::test_native_json_whole_string_paths_match_cpython[pcc0]",
        "tests/python/test_pcc_json_whole_string_paths.py::test_native_json_whole_string_paths_match_cpython[pcc1]",
    ],
}
LINK_DRIVER = "tests/python/test_owned_link_driver.py::test_owned_link_driver_large_relocations_execute_natively"
SHARED_MACOS_INTEGRATION = [
    *(node for node in SHARED["integration"] if "test_packed_relocation_native_link_executes" in node),
    LINK_DRIVER + "[pcc0]", LINK_DRIVER + "[pcc1]",
    "tests/python/test_macho_archive.py::test_parses_the_real_runtime_archive",
    "tests/python/test_macho_link_bodies_match_ld.py::test_every_function_body_matches_ld_r",
    "tests/python/test_macho_link_lossless.py::test_merging_runtime_members_loses_no_relocation",
    "tests/python/test_owned_dwarf_exec.py::test_real_python_source_runs_on_five_collectors_and_hits_native_breakpoint",
]


SHARED_STDIO_RESIDUAL = [
    "tests/python/test_freestanding_stdio_abi.py::test_stdio_abi_outputs_are_generated_from_one_spec",
    "tests/python/test_freestanding_stdio_abi.py::test_freestanding_stdio_consumes_generated_abi_constants",
]


@pytest.mark.parametrize("lane", ["ordinary", "integration", "reference"])
def test_shared_linux_singletons_keep_exact_guards_and_other_components(lane, tmp_path):
    assert list(run.SHARED_SINGLETON_NODES[lane]) == SHARED[lane]
    witnesses = [_row(nodeid, lane=lane, groups=()) for nodeid in SHARED[lane]]
    unrelated = [_row("tests/a.py::test_a", lane=lane, groups=("other",)),
                 _row("tests/z.py::test_b", lane=lane, groups=("other",))]
    residual = [_row(nodeid, lane=lane, groups=()) for nodeid in SHARED_STDIO_RESIDUAL] if lane == "ordinary" else []
    rows = witnesses + unrelated + residual
    prior = run.batches(rows, lane)
    actual = run.campaign_batches(rows, "shared", lane, platform="linux-x86_64")
    assert [row for batch in actual for row in batch] == [row for batch in prior for row in batch]
    assert unrelated in actual
    for row in witnesses:
        assert [row] in actual
        workers = run.campaign_batch_workers([row], "shared", lane, (), 2, platform="linux-x86_64")
        serial = row["canonical_nodeid"] in run.SHARED_SERIAL_INTEGRATION_NODES
        assert workers == (0 if serial else 1)
        cmd = run.guarded_command(tmp_path, run.pytest_command(tmp_path, [row["file"]], workers=workers))
        assert cmd[cmd.index("--timeout") + 1] == "90"
        assert cmd[cmd.index("--auto-tree-rss-ceiling-bytes") + 1] == "1073741824"
        assert cmd[cmd.index("--min-tree-rss-bytes") + 1] == "1073741824"
        if serial:
            assert "-n0" in cmd and "--dist=no" in cmd
        else:
            assert cmd[cmd.index("-n") + 1] == "1"
        assert "--performance-lock" in cmd
    assert run.campaign_batch_workers(unrelated, "shared", lane, (), 2, platform="linux-x86_64") == 1
    assert run.campaign_batches(rows, "shared", lane, platform=None) == prior
    if lane == "integration":
        assert list(run.SHARED_MACOS_INTEGRATION_NODES) == SHARED_MACOS_INTEGRATION
        with pytest.raises(ValueError, match="Darwin shared integration owner inventory changed"):
            run.campaign_batches(rows, "shared", lane, platform="macos-arm64")
        mac_rows = [_row(nodeid, lane=lane, groups=()) for nodeid in SHARED_MACOS_INTEGRATION]
        mac_plan = run.campaign_batches(mac_rows, "shared", lane, platform="macos-arm64")
        assert len(mac_plan) == len(mac_rows) == 8 and all([row] in mac_plan for row in mac_rows)
        for row in mac_rows:
            workers = run.campaign_batch_workers([row], "shared", lane, (), 2, platform="macos-arm64")
            assert workers == 2
            cmd = run.guarded_command(tmp_path, run.pytest_command(tmp_path, [row["file"]], workers=workers))
            assert cmd[cmd.index("--timeout") + 1] == "90"
            assert cmd[cmd.index("--auto-tree-rss-ceiling-bytes") + 1] == "1073741824"
            assert cmd[cmd.index("--min-tree-rss-bytes") + 1] == "1073741824"
    elif lane == "ordinary":
        assert run.campaign_batches(rows, "shared", lane, platform="macos-arm64") == prior
        # Every macOS batch of this lane compiles and links, so all of them
        # have the compile-worker width; the batches themselves stay the same.
        for batch in prior:
            assert run.campaign_batch_workers(batch, "shared", lane, (), 2, platform="macos-arm64") == 2
    else:
        assert run.campaign_batches(rows, "shared", lane, platform="macos-arm64") == prior
    if lane != "reference":
        assert run.campaign_batches(rows, "cpp", lane, platform="linux-x86_64") == prior
    with pytest.raises(ValueError, match="compile-worker policy"):
        run.campaign_batch_workers([witnesses[0]], "shared", lane, (), 6, platform="linux-x86_64")


@pytest.mark.parametrize("change", ["missing", "duplicate", "new_module_member", "new_group"])
def test_shared_linux_singleton_inventory_drift_fails_closed(change):
    lane = "integration"
    rows = [_row(nodeid, lane=lane, groups=()) for nodeid in SHARED[lane]]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(dict(rows[-1]))
    elif change == "new_module_member":
        rows.append(_row(rows[0]["file"] + "::test_unreviewed", lane=lane, groups=()))
    else:
        rows[0]["groups"].append("unknown_lifetime")
    with pytest.raises(ValueError):
        run.campaign_batches(rows, "shared", lane, platform="linux-x86_64")


def test_shared_linux_singleton_prerequisites_remain_unrun():
    rows = [_row(nodeid, groups=()) for nodeid in SHARED["integration"]]
    rows[0]["selected_by_repository"] = False
    result = run.campaign_batches(rows, "shared", "integration", platform="linux-x86_64")
    assert result == [[row] for batch in run.batches(rows, "integration") for row in batch]
    assert {batch[0]["canonical_nodeid"] for batch in result} == set(SHARED["integration"][1:])
    assert not rows[0]["selected_by_repository"]


def test_one_test_batches_compile_on_three_host_workers():
    environment = {"PATH": "/usr/bin"}
    def batch(*nodes):
        return [{"canonical_nodeid": node} for node in nodes]
    parser = run.SHARED_SINGLETON_NODES["ordinary"][0]
    drivers = [node for node in run.CI_CONTRACT_INTEGRATION_SINGLETON_NODES
               if "test_resource_acceptance_driver_native_five_collectors" in node]
    assert [node[-6:] for node in drivers] == ["[pcc0]", "[pcc1]"]
    widened = dict(environment, PCC_PY_FRONTEND_JOBS="3")
    select = run.singleton_compile_environment
    assert select(environment, batch(parser), "shared", "ordinary") == widened
    assert select(environment, batch(drivers[0]), "ci-contracts", "integration") == widened
    assert environment == {"PATH": "/usr/bin"}
    # Native workers, batches of several tests, other lanes and an explicit
    # width keep what they had.
    assert select(environment, batch(drivers[1]), "ci-contracts", "integration") is environment
    assert select(environment, batch(parser, drivers[0]), "shared", "ordinary") is environment
    assert select(environment, batch(parser), "shared", "integration") is environment
    assert select(environment, batch(parser), "cpp", "ordinary") is environment
    # The macOS link driver is one large host compile as well. The two tests
    # that select a compiler by receipt start native pcc1 workers.
    assert select(environment, batch(LINK_DRIVER + "[pcc0]"), "shared", "integration") == widened
    assert select(environment, batch(LINK_DRIVER + "[pcc1]"), "shared", "integration") is environment
    for node in run.RECEIPT_COMPILER_NODES.values():
        assert node in SHARED["integration"]
        assert select(environment, batch(node), "shared", "integration") is environment
    explicit = {"PCC_PY_FRONTEND_JOBS": "1"}
    assert select(explicit, batch(parser), "shared", "ordinary") is explicit


def test_weakset_compile_width_follows_its_last_collected_parameter():
    environment = {"PATH": "/usr/bin"}
    def select(node, env=environment):
        return run.singleton_compile_environment(env, [_row(node)], "ci-contracts", "integration")
    test = WEAKSET + "::test_ci_weakset_explicit_owners"
    for program in ("weakset_order", "dynamic_set"):
        host = f"{test}[{program}-pcc0]"
        native = f"{test}[{program}-pcc1]"
        assert select(host) == {**environment, "PCC_PY_FRONTEND_JOBS": "3"}
        assert select(native) is environment
        explicit = {"PCC_PY_FRONTEND_JOBS": "1"}
        assert select(host, explicit) is explicit
    # A familiar owner suffix alone must not admit an unreviewed node.
    for params in ("unlisted-pcc0", "weakset_order-pcc01", "pcc0-weakset_order"):
        assert select(f"{test}[{params}]") is environment


def test_pressure_singletons_preserve_existing_inner_compiler_admission():
    environment = {"PATH": "/usr/bin"}
    for lane, nodes in run.SHARED_PRESSURE_SINGLETON_NODES.items():
        for node in nodes:
            assert run.singleton_compile_environment(environment, [_row(node, lane=lane, groups=())],
                                                     "shared", lane) is environment


@pytest.mark.parametrize("lane", ["ordinary", "reference"])
@pytest.mark.parametrize("fault", ["missing", "new", "grouped"])
def test_new_pressure_owner_inventory_stays_fail_closed(lane, fault):
    rows = [_row(node, lane=lane, groups=()) for node in SHARED[lane]]
    if lane == "ordinary":
        rows += [_row(node, lane=lane, groups=()) for node in SHARED_STDIO_RESIDUAL]
    if fault == "missing":
        rows.pop()
    elif fault == "new":
        rows.append(_row(rows[-1]["file"] + "::test_unreviewed", lane=lane, groups=()))
    else:
        rows[-1]["groups"] = ["unreviewed_shared_state"]
    with pytest.raises(ValueError, match="shared singleton owner inventory changed"):
        run.campaign_batches(rows, "shared", lane, platform="linux-x86_64")


def test_linux_shared_worker_count_matches_loadgroup_units():
    nodes = [_row("tests/example.py::test_a", groups=("a", "b")),
             _row("tests/example.py::test_b", groups=("b", "a")),
             _row("tests/example.py::test_c", groups=("a_b",)),
             _row("tests/example.py::test_d[x@y]", groups=())]
    assert run.campaign_batch_workers(nodes, "shared", "integration", (), 2,
                                     platform="linux-x86_64") == 2
    assert run.campaign_batch_workers(nodes, "shared", "integration", ("tests/example.py",), 1,
                                     platform="linux-x86_64") == 1
    assert run.campaign_batch_workers(nodes, "shared", "integration", (), 2,
                                     platform="macos-arm64") == 6

    # A real pressure batch has more useful keys than the worker ceiling.
    # Model its original full selected counts (230/9), no node/group mutation.
    pressure_file = "tests/python/test_compact_stackmap_processing_budget.py"
    relocation_file = "tests/python/test_relocation_offset_validation.py"
    relocation = relocation_file + "::test_dense_and_sparse_offset_tracking_execute_natively[pcc1]"
    ordinary = [_row(pressure_file + f"::test_case[{i}]", lane="ordinary", groups=())
                for i in range(136)]
    ordinary += [_row(f"tests/example{i % 7}.py::test_case[{i}]", lane="ordinary", groups=())
                 for i in range(94)]
    ordinary_before = json.dumps(ordinary, sort_keys=True)
    assert len(ordinary) == 230
    assert run.campaign_batch_workers(ordinary, "shared", "ordinary", (), 2,
                                     platform="linux-x86_64") == 4
    assert run.campaign_batch_workers(ordinary, "shared", "ordinary", (pressure_file,), 2,
                                     platform="linux-x86_64") == 2
    assert run.campaign_batch_workers(ordinary[136:], "shared", "ordinary", (), 2,
                                     platform="linux-x86_64") == 6
    assert run.campaign_batch_workers(ordinary, "shared", "ordinary", (), 2,
                                     platform="linux-aarch64") == 6
    assert json.dumps(ordinary, sort_keys=True) == ordinary_before

    integration = [_row(relocation, lane="integration", groups=())]
    integration += [_row(f"tests/example{i % 3}.py::test_case[{i}]", lane="integration", groups=())
                    for i in range(8)]
    integration_before = json.dumps(integration, sort_keys=True)
    assert run.campaign_batch_workers(integration, "shared", "integration", (), 2,
                                     platform="linux-x86_64") == 2
    assert run.campaign_batch_workers(integration, "shared", "integration", (), 1,
                                     platform="linux-x86_64") == 1
    with pytest.raises(ValueError, match="shared relocation owner requires compile-worker policy"):
        run.campaign_batch_workers(integration, "shared", "integration", (), 6,
                                   platform="linux-x86_64")
    assert run.campaign_batch_workers(integration[1:], "shared", "integration", (), 2,
                                     platform="linux-x86_64") == 6
    different_owner = [_row(relocation.replace("[pcc1]", "[pcc0]"), lane="integration", groups=())] + integration[1:]
    assert run.campaign_batch_workers(different_owner, "shared", "integration", (), 2,
                                     platform="linux-x86_64") == 6
    assert run.campaign_batch_workers(integration, "shared", "integration", (), 2,
                                     platform="linux-aarch64") == 6
    assert json.dumps(integration, sort_keys=True) == integration_before
    assert run.DEFAULT_WORKERS == 6 and run.TIMEOUT == 90 and run.RSS == 1073741824


@pytest.mark.parametrize("with_independent", [False, True])
def test_shared_reduced_workers_keep_real_controller_inventory_and_loadgroup(tmp_path, with_independent):
    # Exercise stock xdist, both production reporting plugins and their exact
    # collection/run evidence contract, not a mocked worker counter.
    root = tmp_path / "corpus"
    root.mkdir()
    source = root / "test_model.py"
    source.write_text("""import pytest
from pathlib import Path

def record(name, worker_id):
    assert worker_id.startswith("gw")
    Path(__file__).with_name(name + ".worker").write_text(worker_id)

@pytest.mark.xdist_group("a")
@pytest.mark.xdist_group(name="b")
def test_one(worker_id):
    record("one", worker_id)

@pytest.mark.xdist_group(name="a_b")
def test_two(worker_id):
    record("two", worker_id)

@pytest.mark.parametrize("value", ["x@y"])
def test_independent(worker_id, value):
    assert value == "x@y"
    record("independent", worker_id)

def test_not_owned():
    raise AssertionError("not selected")
""")
    (root / "pytest.ini").write_text("""[pytest]
addopts = -n 6 --dist=loadgroup
""")
    references = tmp_path / "references.json"
    references.write_text('{"functions":{}}')
    modules = tmp_path / "modules.json"
    modules.write_text(json.dumps([source.name]))
    env = dict(os.environ, PYTHONPATH=str(run.ROOT), PYTHONDONTWRITEBYTECODE="1",
               PYTEST_ADDOPTS="", PCC_VALIDATION_REFERENCES=str(references),
               PCC_VALIDATION_COLLECTION=str(modules))
    env.pop("PCC_VALIDATION_SELECTION", None)
    collect = tmp_path / "collect"
    collect.mkdir()
    child_env = dict(env, PCC_VALIDATION_INVENTORY=str(collect / "inventory"))
    collected = subprocess.run(run.pytest_command(collect, [source.name], collect=True),
                               cwd=root, env=child_env, capture_output=True, text=True, timeout=25)
    assert collected.returncode == 0, collected.stdout + collected.stderr
    rows = json.loads((collect / "inventory/controller.json").read_text())["rows"]
    wanted = {"test_one", "test_two"}
    if with_independent:
        wanted.add("test_independent")
    batch = [row for row in rows if row["function"] in wanted]
    expected = [row["canonical_nodeid"] for row in batch]
    workers = run.campaign_batch_workers(batch, "shared", "ordinary", (), 2, platform="linux-x86_64")
    assert workers == (2 if with_independent else 1)
    output = tmp_path / "execute"
    output.mkdir()
    selection = output / "selection.json"
    selection.write_text(json.dumps(expected))
    child_env = dict(env, PCC_VALIDATION_INVENTORY=str(output / "inventory"),
                     PCC_VALIDATION_SELECTION=str(selection), PCC_VALIDATION_WORKERS=str(workers))
    result = subprocess.run(run.pytest_command(output, [source.name], workers=workers),
                            cwd=root, env=child_env, capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    summary = run.summarize_batch(output, expected, rows, workers=workers)
    assert summary["evidence_errors"] == [], summary
    assert [row["nodeid"] for row in summary["outcomes"]] == sorted(expected)
    assert all(row["status"] == "PASS" and row["terminal_node"] for row in summary["outcomes"])
    inventory_names = sorted(p.name for p in (output / "inventory").glob("*.json"))
    assert inventory_names == [f"gw{i}.json" for i in range(workers)]
    # The suffix-marked tests really executed together; the test body's worker
    # assertion also rules out a silent -n0 fallback.
    events = [json.loads(line) for line in (output / "live.jsonl").read_text().splitlines()]
    grouped = [event for event in events if event.get("event") == "report"
               and event.get("when") == "call" and event["nodeid"].endswith("@a_b")]
    assert len(grouped) == 2
    assert (root / "one.worker").read_text() == (root / "two.worker").read_text()
    assert (root / "independent.worker").exists() == with_independent


def test_exact_shared_native_singletons_use_one_real_controller_receipt(tmp_path):
    # Ordinary host-only model. The real project tests are NOT imported,
    # compiled or run; use only their exact selected identity for admission.
    import platform
    import copy

    exact = (
        "tests/python/test_native_open_errno.py::test_open_errno_native_five_gc[pcc1]",
        "tests/python/test_native_os_errno_errors.py::test_native_os_errors_match_cpython[pcc1]",
        "tests/python/test_pcc1_python_smoke.py::test_pcc1_pytest_marker_selection_matches_repo_gates",
    )
    assert run.SHARED_SERIAL_INTEGRATION_NODES == exact
    env = {"PATH": "/usr/bin"}
    for node in exact:
        row = _row(node, lane="integration", groups=())
        original = copy.deepcopy(row)
        assert run.campaign_batch_workers([row], "shared", "integration", (), 2,
                                         platform="linux-x86_64") == 0
        assert run.singleton_compile_environment(env, [row], "shared", "integration") is env
        for other_domain, lane, platform_name in (("cpp", "integration", "linux-x86_64"),
            ("shared", "ordinary", "linux-x86_64"), ("shared", "integration", "linux-aarch64"),
            ("shared", "integration", "macos-arm64")):
            assert run.campaign_batch_workers([row], other_domain, lane, (), 2, platform=platform_name) > 0
        for invalid in ([dict(row, groups=["unreviewed"])], [row, _row("tests/a.py::test_a", groups=())]):
            with pytest.raises(ValueError, match="exact ungrouped singleton"):
                run.campaign_batch_workers(invalid, "shared", "integration", (), 2, platform="linux-x86_64")
        assert row == original
    root = tmp_path / "corpus"
    file, node = exact[0].split("::", 1)
    source = root / file
    source.parent.mkdir(parents=True)
    source.write_text("""import pytest
import os
from pathlib import Path

@pytest.mark.integration
@pytest.mark.parametrize("owner", ["pcc0", pytest.param("pcc1", marks=pytest.mark.xdist_group("unreviewed")) if os.getenv("PCC_SYNTHETIC_GROUPED") else "pcc1"])
def test_open_errno_native_five_gc(owner, worker_id):
    assert owner == "pcc1" and worker_id == "master"
    Path(__file__).with_suffix(".controller").write_text(worker_id)
""")
    (root / "pytest.ini").write_text("[pytest]\naddopts = -n 6 --dist=loadgroup\nmarkers =\n    integration: host test only\n")
    references = tmp_path / "references.json"
    references.write_text('{"functions":{}}')
    modules = tmp_path / "modules.json"
    modules.write_text(json.dumps([file]))
    child = dict(os.environ, PYTHONPATH=str(run.ROOT), PYTHONDONTWRITEBYTECODE="1",
                 PYTEST_ADDOPTS="", PCC_VALIDATION_REFERENCES=str(references),
                 PCC_VALIDATION_COLLECTION=str(modules), PCC_VALIDATION_WORKERS="6")
    child.pop("PCC_VALIDATION_SELECTION", None)
    child.pop("PCC_SYNTHETIC_GROUPED", None)
    collect = tmp_path / "collect"
    collect.mkdir()
    collected = subprocess.run(run.pytest_command(collect, [file], collect=True), cwd=root,
        env=dict(child, PCC_VALIDATION_INVENTORY=str(collect / "inventory")),
        capture_output=True, text=True, timeout=25)
    assert collected.returncode == 0, collected.stdout + collected.stderr
    frozen = run.summarize_collection(collect, [file], 0)["rows"]
    expected = [exact[0]]

    def execute(label, selected, *, grouped=False):
        output = tmp_path / label
        output.mkdir()
        selection = output / "selection.json"
        selection.write_text(json.dumps(selected))
        execution = dict(child, PCC_VALIDATION_INVENTORY=str(output / "inventory"),
                         PCC_VALIDATION_SELECTION=str(selection), PCC_VALIDATION_WORKERS="0")
        execution.pop("PCC_VALIDATION_COLLECTION")
        if grouped:
            execution["PCC_SYNTHETIC_GROUPED"] = "1"
        command = run.pytest_command(output, [file], workers=0)
        assert "-n0" in command and "--dist=no" in command
        result = subprocess.run(command, cwd=root, env=execution, capture_output=True, text=True, timeout=25)
        return output, result

    output, result = execute("execute", expected)
    if sys.platform != "linux" or platform.machine().lower() not in ("x86_64", "amd64"):
        assert result.returncode != 0 and not source.with_suffix(".controller").exists()
        assert "controller execution requires exact Linux singleton" in result.stderr + result.stdout
        return
    assert result.returncode == 0, result.stdout + result.stderr
    assert source.with_suffix(".controller").read_text() == "master"
    summary = run.summarize_batch(output, expected, frozen, workers=0)
    assert summary["evidence_errors"] == [] and all(row["status"] == "PASS" for row in summary["outcomes"]), summary
    assert run.batch_continuation(dict(summary, returncode=0, guard_error=None))[0]
    inventory = output / "inventory"
    assert sorted(p.name for p in inventory.glob("*.json")) == run.execution_inventory_names(0) == ["controller.json"]
    controller = inventory / "controller.json"
    original = controller.read_bytes()
    live = output / "live.jsonl"
    original_live = live.read_bytes()

    def refuse():
        summary = run.summarize_batch(output, expected, frozen, workers=0)
        assert summary["evidence_errors"] or not all(row["terminal_node"] for row in summary["outcomes"])
        assert not run.batch_continuation(dict(summary, returncode=0, guard_error=None))[0]

    controller.unlink()
    refuse()
    controller.write_bytes(original)
    for extra in ("gw0.json", "other.json"):
        path = inventory / extra
        path.write_bytes(original)
        refuse()
        path.unlink()
    for mutation in (lambda w: w.update(collect_only=True), lambda w: w.update(workers=1),
                     lambda w: w.update(dist="loadgroup"), lambda w: w.update(selected=[]),
                     lambda w: w.update(local_schedule={"workers": 0, "dist": "loadgroup"}),
                     lambda w: next(r for r in w["rows"] if r["canonical_nodeid"] == exact[0]).update(groups=["unreviewed"])):
        changed = json.loads(original)
        mutation(changed)
        controller.write_text(json.dumps(changed))
        refuse()
        controller.write_bytes(original)
    for mutation in (lambda rows: rows[0].update(dist="loadgroup"),
                     lambda rows: rows[0].update(argv=[]),
                     lambda rows: rows.remove(next(r for r in rows if r["event"] == "collected")),
                     lambda rows: rows.remove(next(r for r in rows if r["event"] == "report" and r["when"] == "teardown")),
                     lambda rows: rows[-1].update(testscollected=2), lambda rows: rows.pop()):
        rows = [json.loads(line) for line in original_live.splitlines()]
        mutation(rows)
        live.write_text("".join(json.dumps(row) + "\n" for row in rows))
        refuse()
        live.write_bytes(original_live)
    source.with_suffix(".controller").unlink()
    for label, selection, grouped in (("multi", [*expected, exact[0].replace("[pcc1]", "[pcc0]")], False),
                                      ("duplicate", expected * 2, False),
                                      ("unknown", [exact[0].replace("[pcc1]", "[pcc0]")], False),
                                      ("grouped", expected, True)):
        rejected, result = execute(label, selection, grouped=grouped)
        assert result.returncode != 0 and not source.with_suffix(".controller").exists()
        assert not (rejected / "inventory/controller.json").exists()
    assert run.summarize_batch(output, expected, frozen, workers=0)["evidence_errors"] == []


@pytest.mark.parametrize("domain,lane,node", [
    ("shared", "ordinary",
     "tests/python/test_native_c_parse_driver.py::test_compiled_driver_builds_and_calls_native_action_table"),
    ("shared", "integration",
     "tests/python/test_native_open_errno.py::test_open_errno_native_five_gc[pcc0]"),
    ("ci-contracts", "integration", EXPECTED[0]),
    ("ci-contracts", "integration", EXPECTED[4]),
])
def test_exact_linux_native_singleton_admits_inner_compile_budget(tmp_path, monkeypatch, domain, lane, node):
    from scripts import ci_validation_coverage as coverage

    row = _row(node, lane=lane, groups=())
    timeout = run.campaign_batch_timeout([row], domain, lane, platform="linux-x86_64")
    assert timeout == 600
    command = run.guarded_command(tmp_path, ["pytest"], timeout_s=timeout)
    assert command[command.index("--timeout") + 1] == "600"
    assert command[command.index("--auto-tree-rss-ceiling-bytes") + 1] == str(run.RSS)
    assert command[command.index("--min-tree-rss-bytes") + 1] == str(run.RSS)
    assert "--performance-lock" in command
    # A related test, different platform, lane, owner or non-singleton does
    # not inherit the enlarged deadline.
    other = dict(row, canonical_nodeid=node + "_different")
    assert run.campaign_batch_timeout([other], domain, lane, platform="linux-x86_64") == 90
    assert run.campaign_batch_timeout([row, other], domain, lane, platform="linux-x86_64") == 90
    assert run.campaign_batch_timeout([row], domain, lane, platform="macos-arm64") == 90
    assert run.campaign_batch_timeout([row], domain, lane, platform=None) == 90
    assert run.campaign_batch_timeout([row], "rust", lane, platform="linux-x86_64") == 90
    assert run.campaign_batch_timeout([row], domain, "reference", platform="linux-x86_64") == 90

    receipt = dict(status="COMPLETE", timeout_s=600, max_tree_rss_bytes=run.RSS,
                   peak_tree_rss_bytes=100, returncode=0)
    original = {"sha": "exact-source-fixture"}
    monkeypatch.setattr(run, "identity", lambda: original)
    def invoke(command, **kwargs):
        assert command[command.index("--timeout") + 1] == "600"
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(run.subprocess, "run", invoke)
    run.save(tmp_path / "result.json", receipt)
    assert run.run_guard(tmp_path, ["pytest"], {}, original, timeout_s=timeout) == 0
    assert coverage.guard(tmp_path, (0,), timeout_s=timeout) == 0
    with pytest.raises(ValueError, match="incomplete/resource/cleanup guard"):
        coverage.guard(tmp_path, (0,))
    for changed in (90, 599, 601):
        run.save(tmp_path / "result.json", dict(receipt, timeout_s=changed))
        with pytest.raises(ValueError, match="resource/guard anomaly"):
            run.run_guard(tmp_path, ["pytest"], {}, original, timeout_s=timeout)
        with pytest.raises(ValueError, match="incomplete/resource/cleanup guard"):
            coverage.guard(tmp_path, (0,), timeout_s=timeout)
    for defect in (dict(status="TIMEOUT"), dict(peak_tree_rss_bytes=run.RSS + 1),
                   dict(post_exit_cleanup_pids=[1])):
        run.save(tmp_path / "result.json", dict(receipt, **defect))
        with pytest.raises(ValueError, match="incomplete/resource/cleanup guard"):
            coverage.guard(tmp_path, (0,), timeout_s=timeout)
