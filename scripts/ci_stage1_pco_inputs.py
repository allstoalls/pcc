"""Export only a validated Stage1 selected-object capture; never build or relink."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts import ci_stage1_bundle as bundle
from scripts import ci_stage1_function_map as fm
from scripts import host_stage1_pco_capture as capture

OUTPUT_DIR = "build/stage1-pco-inputs-export"
SCHEMA = "pcc.ci-stage1-pco-inputs.v1"


def validate_capture(root, directory, image, mapping, binding, shared):
    """Cross-bind private capture to separately verified successful stage/map.

    No original temporary input pathname is reopened. Only the one retained
    PCO is rehashed/copied, and the complete ordered manifest is descriptive
    evidence, not a claim that the original inputs remain available.
    """
    root, directory, image, mapping = map(Path, (root, directory, image, mapping))
    for name in ("setup.json", "capture.json", "observer-complete.json",
                 "ordered-inputs.txt", "class-gen.pco", "_pcc_host_stage1_pco_capture.py", "sitecustomize.py"):
        bundle.regular_file(directory / name, root)
    setup, setup_sha = capture.read_json(directory / "setup.json")
    row, capture_sha = capture.read_json(directory / "capture.json")
    complete, complete_sha = capture.read_json(directory / "observer-complete.json")
    capture.need(set(complete) == {"status", "pid", "capture_sha256"}
                 and complete["status"] == "COMPLETE" and complete["capture_sha256"] == capture_sha
                 and type(complete["pid"]) is int and complete["pid"] > 0 and complete["pid"] == row["pid"],
                 "capture observer did not complete")
    capture.need(set(setup) == {"schema", "root", "argv", "out", "target", "source", "runtime",
                                "python_sha256", "python_version", "adapter_sha256", "source_files", "owners"}
                 and setup["schema"] == capture.SETUP_SCHEMA and row["schema"] == capture.SCHEMA
                 and row["scope"] == "FULL_INPUTS_VALIDATED_IN_JOB_ONLY"
                 and row["setup_sha256"] == setup_sha and setup["root"] == str(root)
                 and setup["out"] == row["output"] == str(image)
                 and setup["target"] == row["target"] == capture.TARGET,
                 "capture setup/owner identity differs")
    capture.need(directory == image.parent / capture.DIRECTORY
                 and capture._command(setup["argv"], root) == str(image)
                 and setup["python_version"][:2] == [3, 15]
                 and setup["python_sha256"] == shared["stages"][0]["input_compiler_sha256"]
                 and capture.file_sha(Path(sys.executable).resolve()) == setup["python_sha256"],
                 "capture host interpreter/command differs")
    files, owners = capture.source_rows(root)
    capture.need(files == setup["source_files"] == row["source_files"]
                 and owners == setup["owners"] == row["owners"],
                 "capture exact owner source differs")
    adapter_sha = capture.file_sha(Path(capture.__file__).resolve(), capture.CAP)
    capture.need(adapter_sha == setup["adapter_sha256"]
                 == capture.file_sha(directory / "_pcc_host_stage1_pco_capture.py", capture.CAP),
                 "capture adapter bytes differ")
    expected_hook = ("import sys\nif sys.orig_argv == " + repr(setup["argv"]) +
                     ":\n    from _pcc_host_stage1_pco_capture import install\n    install()\n").encode("ascii")
    capture.need(capture.checked_bytes(directory / "sitecustomize.py", capture.CAP) == expected_hook,
                 "capture startup hook differs")
    capture.need(set(row) == {"schema", "scope", "source", "runtime", "source_files", "owners",
                             "target", "output", "setup_sha256", "pid", "manifest_sha256", "archive_sha256",
                             "inputs", "selected_index", "selected", "image_sha256", "image_bytes",
                             "map_sha256", "map_bytes", "selected_map_functions"},
                 "capture result schema differs")
    # The existing bundle/map binding intentionally exports only the three
    # admitted source identity keys, whereas the shared driver retains the
    # original broader source snapshot. Require complete observer/shared
    # equality and the exact public binding projection, not dict equality
    # between two distinct receipt schemas.
    capture.need(row["source"] == setup["source"] == shared["source"]
                 and binding["source"] == {key: row["source"][key]
                                            for key in ("commit","source_sha256","clean_commit")}
                 and row["runtime"] == setup["runtime"] == shared["runtime"]
                 and row["archive_sha256"] == shared["runtime"]["sha256"],
                 "capture source/runtime differs from successful stage")
    capture.need(row["image_sha256"] == binding["compiler_sha256"]
                 and row["image_bytes"] == binding["compiler_bytes"]
                 and row["map_sha256"] == binding["map_sha256"]
                 and row["map_bytes"] == binding["map_bytes"]
                 and row["output"] == binding["compiler_producer_path"]
                 and str(mapping) == binding["map_producer_path"],
                 "capture image/map differs from successful stage")
    inputs, index = row["inputs"], row["selected_index"]
    capture.check_rows(inputs, index)
    capture.need(row["selected"] == inputs[index], "capture selected row differs")
    manifest = capture.checked_bytes(directory / "ordered-inputs.txt", capture.MANIFEST_CAP)
    capture.need(manifest == capture.manifest_bytes(inputs)
                 and hashlib.sha256(manifest).hexdigest() == row["manifest_sha256"],
                 "capture original manifest differs")
    mapped = capture.map_selected_identity(mapping, inputs[index], index)
    capture.need(all(row[k] == v for k, v in mapped.items()), "capture selected map differs")
    # A second copy at export verifies the entire retained object hash and ELF
    # identity without trusting the observer's copy or loading all inputs.
    selected = row["selected"]
    capture.need(capture.file_sha(directory / "class-gen.pco", capture.PCO_CAP) == selected["sha256"]
                 and (directory / "class-gen.pco").stat().st_size == selected["bytes"],
                 "capture retained PCO differs")
    return row, {
        "capture_sha256": capture_sha, "setup_sha256": setup_sha,
        "observer_complete_sha256": complete_sha,
    }


def export_existing(root, lease):
    root = Path(root).resolve(strict=True)
    paths, _ = bundle.layout("linux-x86_64")
    image = root / paths["compiler"]
    mapping = Path(str(image) + fm.SUFFIX)
    stage = root / bundle.STAGE
    shared_path = root / paths["shared_receipt"]
    manifest = root / fm.BUNDLE_MANIFEST
    map_binding = root / fm.OUTPUT_DIR / "receipt.json"
    map_export = root / fm.OUTPUT_DIR / "function-map.jsonl"
    directory = image.parent / capture.DIRECTORY
    for path in (image, mapping, stage, shared_path, manifest, map_binding, map_export):
        bundle.regular_file(path, root)
    binding = fm.validate_transport(image, map_export, map_binding, stage, shared_path, manifest, lease)
    bundle_manifest, bundle_sha = capture.read_json(manifest)
    bundle.validate_receipts(root, bundle_manifest)
    capture.need(bundle_sha == binding["bundle_manifest_sha256"], "capture bundle identity differs")
    shared, shared_sha = capture.read_json(shared_path)
    capture.need(shared_sha == binding["shared_receipt_sha256"], "capture shared receipt differs")
    row, hashes = validate_capture(root, directory, image, mapping, binding, shared)
    _, map_binding_sha = capture.read_json(map_binding)
    destination = root / OUTPUT_DIR
    capture.need(not os.path.lexists(destination), "capture export directory already exists")
    with tempfile.TemporaryDirectory(prefix="stage1-pco-inputs.", dir=root / "build") as tmp:
        out = Path(tmp) / "out"
        out.mkdir()
        capture.copy_pco(directory / "class-gen.pco", out / "class-gen.pco", row["selected"])
        raw = capture.checked_bytes(directory / "ordered-inputs.txt", capture.MANIFEST_CAP)
        capture.need(raw == capture.manifest_bytes(row["inputs"])
                     and hashlib.sha256(raw).hexdigest() == row["manifest_sha256"],
                     "capture manifest changed during export")
        with (out / "ordered-inputs.txt").open("xb") as stream:
            stream.write(raw)
        # Bind the exact original stage and map receipts again before publish.
        for path, expected in ((stage, binding["stage_receipt_sha256"]),
                               (shared_path, binding["shared_receipt_sha256"]),
                               (manifest, binding["bundle_manifest_sha256"]),
                               (map_binding, map_binding_sha),
                               (directory / "capture.json", hashes["capture_sha256"]),
                               (directory / "setup.json", hashes["setup_sha256"]),
                               (directory / "observer-complete.json", hashes["observer_complete_sha256"])):
            capture.need(capture.file_sha(path, capture.CAP) == expected, "capture receipt changed during export")
        result = {
            "schema": SCHEMA, "scope": "FULL_INPUTS_VALIDATED_IN_JOB_ONLY",
            "producer": lease, "source": row["source"], "runtime": row["runtime"],
            "target": capture.TARGET, "compiler_producer_path": str(image),
            "compiler_sha256": row["image_sha256"], "compiler_bytes": row["image_bytes"],
            "map_sha256": row["map_sha256"], "map_bytes": row["map_bytes"],
            "map_binding_sha256": map_binding_sha, "stage_receipt_sha256": binding["stage_receipt_sha256"],
            "shared_receipt_sha256": binding["shared_receipt_sha256"],
            "bundle_manifest_sha256": binding["bundle_manifest_sha256"], **hashes,
            "archive_sha256": row["archive_sha256"], "manifest_sha256": row["manifest_sha256"],
            "source_files": row["source_files"], "owners": row["owners"],
            "inputs": row["inputs"], "selected_index": row["selected_index"],
            "selected": row["selected"], "selected_map_functions": row["selected_map_functions"],
            "relink_qualified": False,
        }
        capture.write_json(out / "receipt.json", result)
        capture.need(not os.path.lexists(destination), "capture export directory appeared")
        os.replace(out, destination)
    return result


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    capture.need(bundle.host_platform() == "linux-x86_64", "capture export requires Linux x64")
    result = export_existing(ROOT, bundle.workflow_lease())
    print("Stage1 selected PCO diagnostic accepted:", result["selected"]["sha256"],
          result["selected_map_functions"], "mapped functions; no relink qualification")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
