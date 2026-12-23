"""The exact CI integration resource witnesses run in independent guards."""
from pathlib import Path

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
    ],
}


@pytest.mark.parametrize("lane", ["ordinary", "integration"])
def test_shared_linux_singletons_keep_exact_guards_and_other_components(lane, tmp_path):
    assert list(run.SHARED_SINGLETON_NODES[lane]) == SHARED[lane]
    witnesses = [_row(nodeid, lane=lane, groups=()) for nodeid in SHARED[lane]]
    unrelated = [_row("tests/a.py::test_a", lane=lane, groups=("other",)),
                 _row("tests/z.py::test_b", lane=lane, groups=("other",))]
    rows = witnesses + unrelated
    prior = run.batches(rows, lane)
    actual = run.campaign_batches(rows, "shared", lane, platform="linux-x86_64")
    assert [row for batch in actual for row in batch] == [row for batch in prior for row in batch]
    assert unrelated in actual
    for row in witnesses:
        assert [row] in actual
        workers = run.campaign_batch_workers([row], "shared", lane, (), 2, platform="linux-x86_64")
        assert workers == 2
        cmd = run.guarded_command(tmp_path, run.pytest_command(tmp_path, [row["file"]], workers=workers))
        assert cmd[cmd.index("--timeout") + 1] == "90"
        assert cmd[cmd.index("--auto-tree-rss-ceiling-bytes") + 1] == "1073741824"
        assert cmd[cmd.index("--min-tree-rss-bytes") + 1] == "1073741824"
        assert cmd[cmd.index("-n") + 1] == "2"
        assert "--performance-lock" in cmd
    assert run.campaign_batch_workers(unrelated, "shared", lane, (), 2, platform="linux-x86_64") == 6
    assert run.campaign_batches(rows, "shared", lane, platform=None) == prior
    if lane == "integration":
        with pytest.raises(ValueError, match="Darwin packed-link owner inventory changed"):
            run.campaign_batches(rows, "shared", lane, platform="macos-arm64")
        mac_rows = [_row(nodeid, lane=lane, groups=()) for nodeid in run.SHARED_MACOS_PACKED_LINK_NODES]
        mac_plan = run.campaign_batches(mac_rows, "shared", lane, platform="macos-arm64")
        assert len(mac_plan) == len(mac_rows) == 2 and all([row] in mac_plan for row in mac_rows)
        for row in mac_rows:
            workers = run.campaign_batch_workers([row], "shared", lane, (), 2, platform="macos-arm64")
            assert workers == 2
            cmd = run.guarded_command(tmp_path, run.pytest_command(tmp_path, [row["file"]], workers=workers))
            assert cmd[cmd.index("--timeout") + 1] == "90"
            assert cmd[cmd.index("--auto-tree-rss-ceiling-bytes") + 1] == "1073741824"
            assert cmd[cmd.index("--min-tree-rss-bytes") + 1] == "1073741824"
    else:
        assert run.campaign_batches(rows, "shared", lane, platform="macos-arm64") == prior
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
    assert result == [[row] for row in rows[1:]]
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
    explicit = {"PCC_PY_FRONTEND_JOBS": "1"}
    assert select(explicit, batch(parser), "shared", "ordinary") is explicit
