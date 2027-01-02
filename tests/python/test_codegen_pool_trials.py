"""Check the parallel route screen without launching workers or a bootstrap."""
from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path

import pytest

from scripts.research import compare_codegen_pools as pools
from tests.python.test_codegen_route_trials import frozen


@pytest.mark.parametrize("mode", ["1", "0", "with-pco"])
def test_staging_preserves_the_original_and_charges_both_phases(tmp_path, monkeypatch, mode):
    from pcc.frontends.python import deferred_frontend_schedule as model, worker_process_pool as pool

    module = frozen(tmp_path)
    source = tmp_path / "input.py"
    source.write_text("pass\n")
    manifest = module["manifest"]
    manifest.write_text(manifest.read_text().replace("\tlogic.py\n", f"\t{source}\n"))
    original = manifest.read_bytes()
    out = tmp_path / "live pool"
    pools._stage(out, [module])
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", str(tmp_path / "tree"))
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", str(12 << 30))
    monkeypatch.setenv("PCC_DIRECT_INDEXED_SIDECAR", mode)
    direct = mode != "1"
    compiler = tmp_path / "pcc 1"
    captured = []

    def run(commands, tasks, width, budget, **kwargs):
        captured.append(len(commands))
        assert len(commands) == len(tasks) == (1 if direct else 2)
        assert width == 6 and budget == 12 << 30
        assert kwargs["observations"] == []
        argv, _ = pool._command_spec(commands[0])
        assert argv[:2] == [str(compiler), "--pcc-python-multi-codegen-worker"]
        rows = Path(argv[2]).read_text().splitlines()
        assert rows[3:] == original.decode().splitlines()[3:]
        assert Path(rows[1]).parent == out / "7"
        floor = model.indexed_frontend_floor_bytes(module["ast"].stat().st_size)
        if direct:
            floor += model.indexed_pco_floor_bytes(module["pidx"].stat().st_size)
        else:
            assert tasks[1]["depends_on"] == 0
            assert tasks[1]["input_path"] == str(Path(rows[2]) / module["pidx"].name)
            assert pool._command_spec(commands[1])[0][-1] == "PCO"
        assert tasks[0]["estimate_bytes"] == floor

    monkeypatch.setattr(pool, "run_resource_worker_processes", run)
    pools._launch(compiler, out, 6)
    assert captured and original == manifest.read_bytes()


@pytest.mark.usefixtures("priced_idea")
@pytest.mark.parametrize("retained", [False, True])
def test_frozen_control_routing_and_rejection_of_changed_evidence(tmp_path, monkeypatch, retained):
    module = frozen(tmp_path)
    source = tmp_path / "logic.py"
    source.write_text("pass\n")
    manifest = module["manifest"]
    manifest.write_text(manifest.read_text().replace("\tfile\n", f"\t{source}\n")
                        .replace("\tlogic.py\n", f"\t{source}\n"))
    receipt = tmp_path / "stage.json"
    receipt.write_text(json.dumps({"environment": {}}))
    base, control = tmp_path / "base", tmp_path / "control"
    for compiler in (base, control):
        compiler.write_bytes(b"compiler")
        compiler.chmod(0o755)
    trial = tmp_path / "trial"
    trial.write_bytes(b"new compiler")
    trial.chmod(0o755)
    monkeypatch.setattr(pools.sys, "platform", "darwin")
    monkeypatch.setattr(pools.trials.platform, "platform", lambda: "test")
    monkeypatch.setattr(pools.routes, "check_native_linkage", lambda _: [])
    monkeypatch.setattr(pools.trials, "_quiet", lambda _: [0, 0, 0])
    monkeypatch.setattr(pools.trials, "try_exclusive_file_lock", lambda _: nullcontext(True))
    seen = []
    probe = []
    for i in range(4):
        sidecar = tmp_path / f"module_{i}.direct.pidx"
        sidecar.write_bytes(f"index {i}".encode())
        sidecar.with_suffix(".pco").write_bytes(f"object {i}".encode())
        (tmp_path / f"module_{i}.json").write_text("{}")
        result = tmp_path / f"probe-{i}.tsv"
        result.write_text(f"OK\t{i}\tpackage.{i}\t0\t0\t0\tunused.ll\t0\t2\t6\tPIDX\t{sidecar}\n")
        lines = manifest.read_text().splitlines()
        lines[1], lines[-1] = str(result), str(i)
        path = tmp_path / f"probe-{i}.manifest"
        path.write_text("\n".join(lines) + "\n")
        probe.append(path)
    trial_idle = 3100

    def measure(compiler, env, modules, path, direct, width, cap, timeout):
        expected = dict(base=base, control=control, trial=trial if retained else base)
        assert compiler == expected[path.name]
        assert direct == (path.name == "trial")
        assert env["PCC_DIRECT_INDEXED_SIDECAR"] == (("with-pco" if retained else "0") if direct else "1")
        seen.append((path.name, len(modules)))
        n = len(modules) * (1 if direct else 2)
        idle = trial_idle if direct else 4854
        window = dict(attempts={"retire": n}, capacity=dict(launches=n, width=width, unused_worker_ms=idle),
                      wall_ms_by_active_workers={"2" if direct else "4": 100})
        return dict(elapsed_s=1 if direct else 2, cpu_s=3, instructions=5, max_rss_bytes=4,
                    tree_rss_bytes=5, direct=direct, window=window, fallback_records=0,
                    objects={m["name"]: pools.trials.sha(m["pco"]) for m in modules},
                    pidx={} if direct and not retained else {m["name"]: pools.trials.sha(m["pidx"]) for m in modules}), {
                        "background_percent": 95 if len(modules) == 4 else 1,
                    }

    monkeypatch.setattr(pools, "_measure", measure)
    report = pools.compare(base, control, receipt, [manifest], tmp_path / "good",
                           trial=trial if retained else None, probe_manifests=probe if retained else ())
    assert [n for _, n in seen] == ([4] * 3 if retained else []) + [1] * 18
    assert pools.trials.audit(report)["selected"] == "trial"
    for arm, field, bad in (("base", "direct", True), ("trial", "fallback_records", 1),
                            ("control", "objects", {}), ("control", "pidx", {}),
                            ("trial", "tree_rss_bytes", 13 << 30)):
        rows = deepcopy(report["attempts"])
        rows[0]["rows"][arm][field] = bad
        with pytest.raises(ValueError):
            pools.trials.evaluate(report["plan"], rows)
    rows = deepcopy(report["attempts"])
    rows[0]["rows"]["base"]["window"]["capacity"]["launches"] = 1
    with pytest.raises(ValueError, match="admission"):
        pools.trials.evaluate(report["plan"], rows)
    if retained:
        seen.clear()
        monkeypatch.setattr(pools.trials, "_quiet", lambda _: pytest.fail("waited for idle"))
        short = pools.compare(base, control, receipt, [manifest], tmp_path / "one", trial=trial)
        assert short["result"]["reason"] == "insufficient_parallel_work" and not seen
        trial_idle = 13481
        wrong = pools.compare(base, control, receipt, probe, tmp_path / "wrong", trial=trial)
        assert wrong["result"]["reason"] == "mechanism_reversed"
        assert wrong["result"]["mechanism"]["values"] == dict(base=4854, control=4854, trial=13481)
        assert [n for _, n in seen] == [4, 4, 4]
        assert not wrong["attempts"] and not (tmp_path / "wrong/study/report.json").exists()
        rows = deepcopy(report["attempts"])
        rows[0]["rows"]["trial"]["pidx"] = {}
        with pytest.raises(ValueError, match="pool outputs"):
            pools.trials.evaluate(report["plan"], rows)
        with pytest.raises(ValueError, match="different candidate"):
            pools.compare(base, control, receipt, [manifest], tmp_path / "same", trial=control)
    control.write_text("different")
    for duplicate in (control, base):
        with pytest.raises(ValueError, match="byte-identical"):
            pools.compare(base, duplicate, receipt, [manifest], tmp_path / "bad")
    with pytest.raises(ValueError, match="distinct modules"):
        pools.compare(base, base, receipt, [manifest] * 2, tmp_path / "repeated")
