"""The serial worker trial must replay the actual module and measure both stages."""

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
