"""A diagnostic compiler may replace one measured module in its original position."""
from __future__ import annotations

import hashlib

import pytest

from scripts.research.deferred_module_costs import trial_link_manifest


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture
def example(tmp_path):
    root = tmp_path.resolve() / "bin"
    folder = root / "pcc2.pcc-pco.42"
    folder.mkdir(parents=True)
    compiler, control = root / "pcc1", root / "pcc2"
    archive = root / "runtime.a"
    compiler.write_bytes(b"compiler")
    control.write_bytes(compiler.read_bytes())
    archive.write_bytes(b"runtime")
    paths, rows = [], []
    for index in range(3):
        item = folder / f"module_{index}.direct.pco"
        item.write_text(f"object-{index}")
        tree = item.with_suffix(".pidx")
        tree.write_text(f"index-{index}")
        paths.append(item)
        rows.append(dict(module=f"pkg.part{index}", index=index, fallback_records=0,
                         route="indexed-sidecar", backend_route="indexed-deferred-sidecar",
                         pidx_sha256=sha(tree), pco_sha256=sha(item)))
    manifest = root / "pcc2.pcc-codegen-plan.internal-inputs"
    manifest.write_text("pcc.macho-internal-inputs.v1\n3\n" + "".join(f"PCO\t{p}\n" for p in paths))
    plan = root / "pcc2.pcc-codegen-plan"
    plan.write_text(f"pcc.frontend-codegen-plan.v2\n{compiler}\n{control}\n{archive}\n"
                    f"profile\n{manifest}\n{folder}\n3\n")
    stage = dict(
        identity=dict(target="arm64-apple-darwin", backend="self", multi_files=3,
                      image_sha256=sha(compiler), runtime_sha256=sha(archive)),
        evidence_sha256=dict(worker_compiler=sha(compiler), compiled_image=sha(control),
                             codegen_plan=sha(plan), link_input_manifest=sha(manifest)),
        worker_window=dict(attempts={"retire": 6}), chained_emission=dict(modules=rows[1:] + rows[:1]),
    )
    replay = root.parent / "replay" / paths[1].name
    replay.parent.mkdir()
    replay.write_bytes(paths[1].read_bytes())
    replay.with_suffix(".pidx").write_bytes(paths[1].with_suffix(".pidx").read_bytes())
    candidate = root.parent / paths[1].name
    candidate.write_bytes(b"trial")
    return dict(root=root, stage=stage, archive=archive, module="pkg.part1",
                replay=replay, candidate=candidate, candidate_sha256=sha(candidate)), paths


def test_single_replacement_rechecks_original_objects(example):
    inputs, paths = example
    trial = trial_link_manifest(**inputs)
    paths[1] = inputs["candidate"]
    assert trial == "pcc.macho-internal-inputs.v1\n3\n" + "".join(f"PCO\t{p}\n" for p in paths)
    assert trial_link_manifest(**inputs) == trial
    paths[2].write_bytes(b"unexpected change")
    with pytest.raises(ValueError, match="changed object at index 2"):
        trial_link_manifest(**inputs)


@pytest.mark.parametrize("fault", (
    "pcc1", "pcc2", "archive", "plan", "manifest", "replay", "candidate", "pidx",
    "same", "retry", "fallback", "absent", "duplicate", "order", "mixed", "internal",
    # Windows allows no newline in a directory name.
    pytest.param("invalid", marks=pytest.mark.pcc_gate(platforms=("linux", "darwin"))),
))
def test_mixed_handoffs_are_rejected(example, fault):
    inputs, paths = example
    root, stage = inputs["root"], inputs["stage"]
    evidence = stage["evidence_sha256"]
    rows = stage["chained_emission"]["modules"]
    plan = root / "pcc2.pcc-codegen-plan"
    manifest = root / "pcc2.pcc-codegen-plan.internal-inputs"
    if fault in ("pcc1", "pcc2"):
        (root / fault).write_bytes(b"other")
    elif fault in ("archive", "replay", "candidate"):
        inputs[fault].write_bytes(b"other")
    elif fault in ("manifest", "plan"):
        (manifest if fault == "manifest" else plan).write_text("other")
    elif fault == "order":
        manifest.write_text(manifest.read_text().replace(str(paths[0]), str(paths[2])))
        evidence["link_input_manifest"] = sha(manifest)
    elif fault == "mixed":
        plan.write_text(plan.read_text().replace(str(inputs["archive"]), "other.a"))
        evidence["codegen_plan"] = sha(plan)
    elif fault == "pidx":
        inputs["replay"].with_suffix(".pidx").write_text("different input")
    elif fault == "same":
        inputs.update(candidate=inputs["replay"], candidate_sha256=sha(inputs["replay"]))
    elif fault in ("internal", "invalid"):
        directory = root / "new" if fault == "internal" else root.parent / "new\nPCO"
        directory.mkdir()
        inputs["candidate"] = inputs["candidate"].rename(directory / paths[1].name)
    elif fault == "retry":
        stage["worker_window"]["attempts"]["retry"] = 1
    elif fault == "fallback":
        rows[0]["fallback_records"] = 1
    elif fault == "absent":
        inputs["module"] = "pkg.other"
    elif fault == "duplicate":
        rows[0]["index"] = rows[1]["index"]
    with pytest.raises(ValueError):
        trial_link_manifest(**inputs)
