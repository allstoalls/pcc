"""The serial worker trial must replay the actual module and measure both stages."""

from contextlib import nullcontext
from copy import deepcopy
import json
from pathlib import Path

import pytest

from scripts.research import compare_codegen_routes as routes


def frozen(tmp_path):
    row = ["OK", "7", "package.logic", "0", "0", "0", "unused.ll", "0", "2", "6"]
    sidecar = tmp_path / "module_7.direct.pidx"
    sidecar.write_bytes(b"intermediate")
    sidecar.with_suffix(".pco").write_bytes(b"object")
    (tmp_path / "module_7.json").write_text("{}")
    (tmp_path / "exports").write_text("exports")
    result = tmp_path / "worker.tsv"
    result.write_text("\t".join(row + ["PIDX", str(sidecar)]) + "\n")
    manifest = tmp_path / "worker.manifest"
    lines = [routes.MANIFEST_SCHEMA, str(result), str(tmp_path), str(tmp_path / "exports"),
             "codegen", str(tmp_path), "program", "on", "0", "0", "8"]
    lines.extend(f"{i}\tpackage.{i}\tfile" for i in range(7))
    manifest.write_text("\n".join(lines + ["7\tpackage.logic\tlogic.py", "1", "7"]) + "\n")
    return routes.inputs(manifest)


@pytest.mark.parametrize("direct", (True, False))
def test_scripted_workers_must_reproduce_the_packed_object(tmp_path, monkeypatch, direct):
    module = frozen(tmp_path)
    hashes = routes.seal(module["manifest"], module["result"], [module])
    calls = []

    def execute(command, env, log):
        calls.append(command)
        if len(calls) == 1:
            assert command[-2] == "--pcc-python-multi-codegen-worker"
            assert env["PCC_DIRECT_INDEXED_SIDECAR"] == ("0" if direct else "1")
            rows = Path(command[-1]).read_text().splitlines()
            assert rows[3:] == module["manifest"].read_text().splitlines()[3:]
            kind = "pco" if direct else "pidx"
            path = Path(rows[2]) / module[kind].name
            path.write_bytes(module[kind].read_bytes())
            fields = module["result"].read_text().split("\t")[:-2]
            Path(rows[1]).write_text("\t".join(fields + [kind.upper(), str(path)]) + "\n")
            log.write_text("pcc direct indexed capture module=package.logic fallback_records=0\n")
        else:
            assert command[3] == "--pcc-self-backend-indexed-emit-worker"
            assert command[-1] == "PCO"
            assert Path(command[-3]).read_bytes() == b"intermediate"
            Path(command[-2]).write_bytes(b"object")
        return dict(elapsed_s=1, cpu_s=2, instructions=3, max_rss_bytes=4, peak_footprint_bytes=5)

    monkeypatch.setattr(routes, "execute", execute)
    template = (["time", "-lp", "pcc1", "--pcc-python-multi-codegen-worker", "manifest"], {})
    result = routes.measure(tmp_path / "run", template, module, direct, hashes)
    assert len(calls) == (1 if direct else 2)
    assert routes.totals([result]) == dict(elapsed_s=len(calls), cpu_s=2 * len(calls),
                                          instructions=3 * len(calls), max_rss_bytes=4, peak_footprint_bytes=5)
    assert routes.seal(module["manifest"], module["result"], [module]) == hashes
    calls.clear()
    hashes[str(module["pco"])] = "0" * 64
    with pytest.raises(ValueError, match="packed object differs"):
        routes.measure(tmp_path / "wrong", template, module, direct, hashes)


def test_original_sidecar_requires_its_own_index_and_no_libpython(tmp_path):
    module = frozen(tmp_path)
    row = module["result"].read_text()
    for invalid in (row.replace("module_7", "module_4"), row.replace("\t0\t", "\t1\t", 1)):
        module["result"].write_text(invalid)
        with pytest.raises(ValueError, match="ownership mismatch"):
            routes.inputs(module["manifest"])


@pytest.mark.usefixtures("priced_idea")
def test_compiler_trials_check_both_phases_and_reject_a_changed_control(tmp_path, monkeypatch):
    module = frozen(tmp_path)
    source = tmp_path / "logic.py"
    source.write_text("pass\n")
    manifest = module["manifest"]
    manifest.write_text(manifest.read_text().replace("\tfile\n", f"\t{source}\n")
                        .replace("\tlogic.py\n", f"\t{source}\n"))
    receipt = tmp_path / "stage.json"
    receipt.write_text(json.dumps({"environment": dict(
        PCC_PYTHON_IR_PASSES="off", PCC_PY_FRONTEND_IR_CACHE="0", PCC_SELF_BACKEND_OBJECT_CACHE="0",
        PCC_PY_FRONTEND_WORKER_TIMING="1", PCC_WORKER_TREE_STATE_PATH="expired",
    )}))
    compilers = {arm: tmp_path / arm for arm in routes.trials.ARMS}
    for key, path in compilers.items():
        path.write_text("trial" if key == "trial" else "baseline")
        path.chmod(0o755)
    monkeypatch.setattr(routes.sys, "platform", "darwin")
    monkeypatch.setattr(routes.trials.platform, "platform", lambda: "test")
    monkeypatch.setattr(routes, "check_native_linkage", lambda p: [])
    monkeypatch.setenv("PCC_WORKER_TREE_STATE_PATH", "current")
    monkeypatch.setattr(routes.trials, "_quiet", lambda _: [0, 0, 0])
    monkeypatch.setattr(routes.trials, "try_exclusive_file_lock", lambda _: nullcontext(True))
    monkeypatch.setattr(routes.host, "window", lambda *_: {"background_percent": 1})
    monkeypatch.setattr(routes.host, "sample", lambda: None)
    calls = []

    def measure(directory, template, item, direct, hashes):
        command, env = template
        assert env["PCC_WORKER_TREE_STATE_PATH"] == "current" and not direct
        arm = Path(command[2]).name
        calls.append(arm)
        phase = dict(elapsed_s=1 if arm == "trial" else 2, cpu_s=3, instructions=5,
                     max_rss_bytes=1, peak_footprint_bytes=2)
        return dict(module=item["name"], direct=False, phases=[phase, phase],
                    pco=hashes[str(item["pco"])], pidx=hashes[str(item["pidx"])])

    monkeypatch.setattr(routes, "measure", measure)
    report = routes.compare_compilers(compilers, receipt, [manifest], tmp_path / "out", factor="read",
                                      idea="reads")
    assert len(calls) == 3 * (1 + 5)
    assert routes.trials.audit(report)["selected"] == "trial"
    for field in ("pidx", "pco", "phases"):
        invalid = deepcopy(report["attempts"])
        invalid[0]["rows"]["trial"]["runs"][0][field] = [] if field == "phases" else "0" * 64
        with pytest.raises(ValueError, match="incomplete deferred worker"):
            routes.trials.evaluate(report["plan"], invalid)
    compilers["control"].write_text("changed")
    with pytest.raises(ValueError, match="matching control"):
        routes.compare_compilers(compilers, receipt, [manifest], tmp_path / "other", factor="read",
                                 idea="reads")
