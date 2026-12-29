"""Bounded host observer tests; no Stage1/bootstrap or full-link claim."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts import host_stage1_pco_capture as capture
from scripts import ci_stage1_pco_inputs as exporter
from scripts import ci_stage1_function_map as fm
from scripts import bootstrap_platform
from pcc.backend import elf_x86_64 as elf
from pcc.backend import owned_elf_link
from pcc.backend.owned_elf_inputs import ElfInputStore
from tests.python.test_elf_x86_64 import _exit_42_object

# Only the Linux Stage1 build is observed, with files opened by O_NOFOLLOW.
pytestmark = pytest.mark.pcc_gate(platforms=("linux", "darwin"))

ROOT = Path(__file__).resolve().parents[1]
SOURCE = {"commit":"a"*40, "source_sha256":"b"*64, "clean_commit":True,
          "source_file_count":4, "source_scope":"compiler-runtime-headers-build-harness-v1"}
PUBLIC_SOURCE = {key: SOURCE[key] for key in ("commit","source_sha256","clean_commit")}
TARGET = capture.TARGET


def raw_sha(raw):
    return hashlib.sha256(raw).hexdigest()


def actual_input(path):
    data = elf.emit_relocatable(_exit_42_object())
    path.write_bytes(data)
    return {"module":capture.MODULE,"kind":"PCO","path":str(path),"bytes":len(data),"sha256":raw_sha(data)}


def command(root, output):
    return [sys.executable,"-m","pcc","--backend","self","--ir-scaffold=on",
            str(root/"pcc/__main__.py"),"-o",str(output)]


def setup(directory, root, output, runtime):
    source_files, owners = capture.source_rows(root)
    argv = command(root, output)
    adapter = Path(capture.__file__).read_bytes()
    (directory / "_pcc_host_stage1_pco_capture.py").write_bytes(adapter)
    (directory / "sitecustomize.py").write_text(
        "import sys\nif sys.orig_argv == " + repr(argv) +
        ":\n    from _pcc_host_stage1_pco_capture import install\n    install()\n", encoding="ascii")
    value = {"schema":capture.SETUP_SCHEMA,"root":str(root),"argv":argv,"out":str(output),
             "target":TARGET,"source":SOURCE,"runtime":runtime,
             "python_sha256":capture.file_sha(Path(sys.executable).resolve()),
             "python_version":list(sys.version_info),"adapter_sha256":raw_sha(adapter),
             "source_files":source_files,"owners":owners}
    capture.write_json(directory/"setup.json",value)
    return value


@pytest.mark.pcc_gate(unavailable=None if capture._host() else "requires host CPython3.15 Linux x64")
def test_exact_source_anchors_and_owners():
    files, owners = capture.source_rows(ROOT)
    assert set(files) == set(capture.SOURCES)
    assert set(owners) == {str(ROOT / p) for p in capture.OWNERS}
    pipeline = owners[str(ROOT/"pcc/frontends/python/pipeline.py")]
    assert (ROOT/"pcc/frontends/python/pipeline.py").read_text().splitlines()[pipeline["line"]-1] == capture.ANCHOR
    link = owners[str(ROOT/"pcc/backend/owned_elf_link.py")]
    assert link["line"] == 0 and link["fn"] == "link_inputs"



def copy_sources(root):
    for name in capture.SOURCES:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)


@pytest.mark.parametrize("relative", capture.SOURCES)
def test_source_rows_follow_an_unrelated_edit(tmp_path, relative):
    copy_sources(tmp_path)
    before, owners = capture.source_rows(tmp_path)
    path = tmp_path / relative
    path.write_bytes(b"# An unrelated edit.\n" + path.read_bytes())
    after, moved = capture.source_rows(tmp_path)
    assert {name for name in capture.SOURCES if after[name] != before[name]} == {relative}
    assert after[relative]["sha256"] == capture.file_sha(path)
    if relative in capture.OWNERS:
        old, new = owners[str(path)], moved[str(path)]
        assert new["firstline"] == old["firstline"] + 1
        assert new["line"] == (old["line"] + 1 if old["line"] else 0)


@pytest.mark.parametrize("change", ("reworded", "repeated", "outside"))
def test_source_rows_refuse_a_moved_anchor(tmp_path, change):
    copy_sources(tmp_path)
    path = tmp_path / "pcc/frontends/python/pipeline.py"
    text = path.read_text(encoding="utf-8")
    line = capture.ANCHOR + "\n"
    assert text.count(line) == 1
    block = "\n\ndef later(input_receipt_link):\n    if True:\n" + line + "            pass\n"
    if change != "repeated":
        text = text.replace(line, line.replace(" is not None", ""))
    if change != "reworded":
        text += block
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="capture anchor drift"):
        capture.source_rows(tmp_path)


def test_staged_inputs_are_exactly_the_manifest(tmp_path):
    runtime = tmp_path / "runtime.a"
    runtime.write_bytes(b"!<arch>\n")
    output = str(tmp_path / "pcc1")
    paths = [actual_input(tmp_path / name)["path"] for name in ("first.pco", "second.pco", "unlisted.pco")]
    cfg = {"out": output, "runtime": {"path": str(runtime), "sha256": capture.file_sha(runtime)}}

    def link(read, listed):
        store = ElfInputStore(TARGET, [str(runtime)])
        for path in read:
            store.stage(path, kind="PCO")
        store.read_archive(0)
        return {"output": output + ".tmp", "target": TARGET, "entry": "_start", "export_symbols": (),
                "map_path": "", "function_map_path": output + ".tmp.functions.jsonl",
                "manifest": "inputs.txt", "manifest_hash": "a" * 64, "assembly": (), "objects": (),
                "store": store, "archives": [str(runtime)], "ordered": [("PCO", path) for path in listed]}

    listed = paths[:2]
    assert [row["path"] for row in capture.staged(link(listed, listed), cfg)["rows"]] == listed
    for read in (paths, [paths[2], *listed], listed[::-1]):
        with pytest.raises(ValueError, match="capture link inputs differ from the manifest"):
            capture.staged(link(read, listed), cfg)
    renamed = link(listed, listed)
    del renamed["manifest_hash"]
    with pytest.raises(KeyError):
        capture.staged(renamed, cfg)


@pytest.mark.parametrize("change", ("", "before-publication", "after-cleanup", "changed-image", "added-artifact"))
def test_publish_needs_the_published_image_and_its_inputs(tmp_path, change):
    runtime = tmp_path / "runtime.a"
    runtime.write_bytes(b"!<arch>\n")
    output = tmp_path / "pcc1"
    mapping = Path(str(output) + fm.SUFFIX)
    selected = actual_input(tmp_path / "selected.pco")
    manifest = tmp_path / "inputs.txt"
    manifest.write_bytes(capture.manifest_bytes([selected]))
    owned_elf_link.link_inputs(target=TARGET, output=str(output), manifest=str(manifest),
                               archives=[str(runtime)], function_map_path=str(mapping))
    artifacts = [(capture.MODULE, "PCO", selected["path"])]
    if change == "before-publication":
        mapping.unlink()
    elif change == "after-cleanup":
        Path(selected["path"]).unlink()
    elif change == "changed-image":
        with output.open("ab") as stream:
            stream.write(b"x")
    elif change == "added-artifact":
        artifacts.append(("pcc.other", "PCO", actual_input(tmp_path / "other.pco")["path"]))
    cfg = {"out": str(output), "source": SOURCE, "source_files": {}, "owners": {},
           "runtime": {"path": str(runtime), "sha256": capture.file_sha(runtime)}}
    staging = {"rows": [{key: selected[key] for key in ("kind", "path", "bytes", "sha256")}],
               "manifest_path": str(manifest), "manifest_sha256": capture.file_sha(manifest),
               "archive_sha256": cfg["runtime"]["sha256"]}
    loc = {"out_path": str(output), "tmp_out_path": str(output) + ".tmp", "input_manifest": str(manifest),
           "runtime_archive": str(runtime), "extra_link_inputs": (), "extra_link_args": (),
           "needs_native_extension_exports": False, "input_receipt_link": None,
           "artifacts": artifacts, "ordered": [(kind, path) for _module, kind, path in artifacts]}
    directory = tmp_path / capture.DIRECTORY
    directory.mkdir()
    if change:
        with pytest.raises((ValueError, OSError)):
            capture.publish(loc, cfg, staging, directory, "b" * 64)
        assert not (directory / "capture.json").exists()
    else:
        capture.publish(loc, cfg, staging, directory, "b" * 64)
        observed, _ = capture.read_json(directory / "capture.json")
        assert observed["inputs"] == [selected]


def test_scope_strip_and_prepare_conflicts(tmp_path, monkeypatch):
    environment = {capture.FLAG:"1", capture.CONFIG:"/stale", "other":"keep"}
    for stage in (1,2,3):
        result=bootstrap_platform._stage_compiler_environment(environment,tmp_path,stage,"0")
        assert capture.FLAG not in result and capture.CONFIG not in result and result["other"]=="keep"
    assert environment[capture.CONFIG]=="/stale"
    output = tmp_path/"pcc1"
    directory = tmp_path/capture.DIRECTORY
    env = dict(capture.REQUIRED_ENV, PCC_OWNED_ELF_FUNCTION_MAP_FOR=str(output),
               PCC_RUNTIME_ARCHIVE=str(tmp_path/"runtime.a"), PYTHONPATH=os.environ.get("PYTHONPATH",""))
    runtime={"path":env["PCC_RUNTIME_ARCHIVE"],"sha256":"c"*64}
    # Actual route refusal is advisory and does not create a directory.
    bad = dict(env, PCC_DEFER_SELF_LINK_PLAN="/bad")
    assert capture.prepare_environment(ROOT,directory,bad,SOURCE,runtime,"d"*64,TARGET,
                                       command=command(ROOT,output)) is bad
    assert not directory.exists()
    assert capture.prepare_environment(ROOT,directory,env,SOURCE,runtime,"d"*64,TARGET,
                                       command=[sys.executable,"-m","pcc","bad"]) is env
    assert not directory.exists()
    for key in ("PCC_HOST_ELF_STAGE_PROFILE","PCC_HOST_ASSEMBLY_PROFILE","PCC_DEBUG_SELF_IR_DUMP_DIR"):
        conflict=dict(env,**{key:"1"})
        assert capture.prepare_environment(ROOT,directory,conflict,SOURCE,runtime,"d"*64,TARGET,
                                           command=command(ROOT,output)) is conflict
    assert not directory.exists()


@pytest.mark.pcc_gate(unavailable=None if capture._host() else "requires host CPython3.15 Linux x64")
def test_exact_prepare_and_worker_argv_does_not_import_observer(tmp_path):
    output=tmp_path/"pcc1";directory=tmp_path/capture.DIRECTORY
    runtime=tmp_path/"runtime.a";runtime.write_bytes(b"!<arch>\n")
    env=os.environ.copy();env.update(capture.REQUIRED_ENV)
    env["PCC_OWNED_ELF_FUNCTION_MAP_FOR"]=str(output)
    env["PCC_RUNTIME_ARCHIVE"]=str(runtime)
    for key in capture.CONFLICT_FLAGS:env.pop(key,None)
    installed=capture.prepare_environment(ROOT,directory,env,SOURCE,
                    {"path":str(runtime),"sha256":capture.file_sha(runtime)},
                    capture.file_sha(Path(sys.executable).resolve()),TARGET,command=command(ROOT,output))
    assert installed is not env and installed[capture.CONFIG]==str(directory/"setup.json")
    assert capture.CONFIG not in env and installed["PYTHONPATH"].split(os.pathsep)[0]==str(directory)
    # Reusing an existing destination is advisory and must not overwrite.
    before=(directory/"setup.json").read_bytes()
    assert capture.prepare_environment(ROOT,directory,env,SOURCE,
                    {"path":str(runtime),"sha256":capture.file_sha(runtime)},
                    capture.file_sha(Path(sys.executable).resolve()),TARGET,command=command(ROOT,output)) is env
    assert (directory/"setup.json").read_bytes()==before
    env=installed
    probe="import sys; assert '_pcc_host_stage1_pco_capture' not in sys.modules; assert all(sys.monitoring.get_tool(i) is None for i in range(6))"
    result=subprocess.run([sys.executable,"-B","-c",probe],cwd=ROOT,env=env,capture_output=True,timeout=10)
    assert result.returncode==0, result.stderr
    assert not (directory/"capture.json").exists()


def edited_checkout(root):
    """Link to this checkout, with an unrelated edit in each owner source."""
    sources = {Path(name) for name in capture.SOURCES}
    parents = {parent for name in sources for parent in name.parents if parent != Path(".")}
    for parent in sorted(parents):
        (root / parent).mkdir(parents=True)
        for entry in (ROOT / parent).iterdir():
            relative = parent / entry.name
            if relative not in sources and relative not in parents:
                (root / relative).symlink_to(entry)
    (root / "scripts").symlink_to(ROOT / "scripts")
    for name in sources:
        (root / name).write_bytes(b"# An unrelated edit.\n" + (ROOT / name).read_bytes())
    return root


@pytest.mark.pcc_gate(unavailable=None if capture._host() else "requires host CPython3.15 Linux x64")
@pytest.mark.parametrize("edited", (False, True))
def test_actual_natural_owner_link_capture_without_early_import(tmp_path, edited):
    # A bounded real original owner path, not a Stage1 compiler build. No
    # monkeypatch, import hook or early PCC import in the observed child.
    root=edited_checkout(tmp_path/"checkout") if edited else ROOT
    output=tmp_path/"pcc1";runtime=tmp_path/"runtime.a"
    runtime.write_bytes(b"!<arch>\n")
    selected=actual_input(tmp_path/"selected.pco")
    directory=tmp_path/capture.DIRECTORY;directory.mkdir()
    setup(directory,root,output,{"path":str(runtime),"sha256":capture.file_sha(runtime)})
    child = """
import sys, os
from pathlib import Path
from scripts import host_stage1_pco_capture as c
directory=Path(sys.argv[1])
cfg, h=c.read_json(directory/'setup.json')
assert not any(row['module'] in sys.modules for row in cfg['owners'].values())
obs=c.Observer(cfg,directory,h)
obs.arm()
from pcc.frontends.python.pipeline import _link_with_self_backend_direct_artifacts
_link_with_self_backend_direct_artifacts([(c.MODULE,'PCO',sys.argv[2])],cfg['out'],cfg['runtime']['path'],False,target_triple=c.TARGET)
assert obs.done and not obs.failed
obs.close()
assert all(sys.monitoring.get_tool(i) is None for i in range(6))
os.environ.pop('PCC_OWNED_ELF_FUNCTION_MAP_FOR',None)
_link_with_self_backend_direct_artifacts([(c.MODULE,'PCO',sys.argv[2])],cfg['out']+'.off',cfg['runtime']['path'],False,target_triple=c.TARGET)
"""
    env=os.environ.copy();env.update(capture.REQUIRED_ENV)
    env["PCC_OWNED_ELF_FUNCTION_MAP_FOR"]=str(output)
    for flag in capture.CONFLICT_FLAGS: env.pop(flag,None)
    result=subprocess.run([sys.executable,"-B","-c",child,str(directory),selected["path"]],
                          cwd=root,env=env,capture_output=True,timeout=25)
    assert result.returncode==0,result.stderr.decode()
    observed,h=capture.read_json(directory/"capture.json")
    complete,_=capture.read_json(directory/"observer-complete.json")
    assert complete["status"]=="COMPLETE" and complete["capture_sha256"]==h
    assert observed["selected"]==selected and observed["inputs"]==[selected]
    assert observed["image_sha256"]==capture.file_sha(output)==capture.file_sha(Path(str(output)+".off"))
    assert output.read_bytes()==Path(str(output)+".off").read_bytes()
    assert not Path(str(output)+".off"+fm.SUFFIX).exists()
    assert observed["map_sha256"]==capture.file_sha(Path(str(output)+fm.SUFFIX))
    assert (directory/"class-gen.pco").read_bytes()==Path(selected["path"]).read_bytes()
    assert (directory/"ordered-inputs.txt").read_bytes()==capture.manifest_bytes([selected])
    assert not any(p.name.endswith(".tmp") for p in tmp_path.iterdir())


def fixture(tmp_path):
    # Actual tiny owned ELF, function map and matching bounded capture receipt.
    # The synthetic success-binding stub here is not a Stage1 receipt; ordinary
    # map/Stage1 binding transport is exercised by its existing independent tests.
    root=tmp_path/"checkout";root.mkdir()
    copy_sources(root)
    output=root/"build/platform-qualification/shared/pcc1"
    directory=output.parent/capture.DIRECTORY;directory.mkdir(parents=True)
    selected=actual_input(root/"selected.pco")
    mapping=Path(str(output)+fm.SUFFIX)
    owned_elf_link.link_inputs(target=TARGET,output=str(output),objects=[selected["path"]],
                               function_map_path=str(mapping))
    runtime={"path":str(root/"build/worker-prior-gate/runtime/libpy_runtime_pcc_py.a"),
             "sha256":"c"*64, "provenance_sha256":"d"*64, "capi_inventory_sha256":"e"*64}
    cfg=setup(directory,root,output,runtime)
    raw=capture.manifest_bytes([selected])
    (directory/"ordered-inputs.txt").write_bytes(raw)
    shutil.copyfile(selected["path"],directory/"class-gen.pco")
    mapped=capture.map_selected_identity(mapping,selected,0)
    row={"schema":capture.SCHEMA,"scope":"FULL_INPUTS_VALIDATED_IN_JOB_ONLY",
         "source":SOURCE,"runtime":runtime,"source_files":cfg["source_files"],"owners":cfg["owners"],
         "target":TARGET,"output":str(output),"setup_sha256":capture.file_sha(directory/"setup.json"),
         "pid":123,"manifest_sha256":raw_sha(raw),"archive_sha256":runtime["sha256"],
         "inputs":[selected],"selected_index":0,"selected":selected,**mapped}
    capture.write_json(directory/"capture.json",row)
    capture.write_json(directory/"observer-complete.json",{"status":"COMPLETE","pid":123,
                        "capture_sha256":capture.file_sha(directory/"capture.json")})
    shared={"source":SOURCE,"runtime":runtime,"stages":[{"input_compiler_sha256":cfg["python_sha256"]}]}
    binding={"source":PUBLIC_SOURCE,"compiler_sha256":mapped["image_sha256"],"compiler_bytes":mapped["image_bytes"],
             "compiler_producer_path":str(output),"map_producer_path":str(mapping),
             "map_sha256":mapped["map_sha256"],"map_bytes":mapped["map_bytes"]}
    return root,directory,output,mapping,binding,shared


@pytest.mark.pcc_gate(unavailable=None if capture._host() else "requires host CPython3.15 Linux x64")
def test_private_capture_validates_actual_map_and_original_manifest(tmp_path):
    args=fixture(tmp_path)
    row,hashes=exporter.validate_capture(*args)
    assert row["selected_map_functions"]>=1 and len(hashes)==3


@pytest.mark.pcc_gate(unavailable=None if capture._host() else "requires host CPython3.15 Linux x64")
@pytest.mark.parametrize("damage",("incomplete","pcosize","pcohash","symlink","manifest","wrong-map",
                                    "wrong-archive","wrong-source","wrong-owner","selected-index","changed-input-row"))
def test_capture_refuses_unqualified_evidence(tmp_path,damage):
    args=fixture(tmp_path)
    root,directory,output,mapping,binding,shared=args
    if damage=="incomplete":
        (directory/"observer-complete.json").unlink()
    elif damage=="pcosize":
        with (directory/"class-gen.pco").open("ab") as f: f.write(b"x")
    elif damage=="pcohash":
        p=directory/"class-gen.pco";raw=bytearray(p.read_bytes());raw[-1]^=1;p.write_bytes(raw)
    elif damage=="symlink":
        p=directory/"class-gen.pco";p.unlink();p.symlink_to(root/"selected.pco")
    elif damage=="manifest":
        with (directory/"ordered-inputs.txt").open("ab") as f:f.write(b"x")
    elif damage=="wrong-map":
        binding["map_sha256"]="0"*64
    elif damage=="wrong-archive":
        shared["runtime"]["sha256"]="0"*64
    elif damage=="wrong-source":
        shared["source"]={"commit":"0"*40}
    elif damage=="wrong-owner":
        (root/"pcc/backend/owned_elf_link.py").write_text("# changed owner\n")
    else:
        row,_=capture.read_json(directory/"capture.json")
        if damage=="selected-index": row["selected_index"]=1
        else: row["inputs"][0]["path"]=str(root/"wrong.pco")
        # Rehash both receipts to ensure the validator does not rely only
        # on terminal JSON digest matching.
        path=directory/"capture.json";path.unlink();capture.write_json(path,row)
        done,_=capture.read_json(directory/"observer-complete.json")
        done["capture_sha256"]=capture.file_sha(path)
        path=directory/"observer-complete.json";path.unlink();capture.write_json(path,done)
    with pytest.raises((ValueError,OSError,KeyError)):
        exporter.validate_capture(*args)


def test_workflow_capture_only_both_markers_and_validated_transport():
    source=(ROOT/".github/workflows/pcc1-package-parity.yml").read_text()
    line=next(r for r in source.splitlines() if "PCC_BOOTSTRAP_STAGE1_PCO_INPUTS:" in r)
    assert all(x in line for x in ("[stage1-x64-function-map]","[stage1-x64-pco-inputs]","linux-x86_64","'push'"))
    section=source.split("      - name: Validate optional exact Stage1 x64 selected PCO\n",1)[1]
    validator,tail=section.split("      - name: Preserve optional exact Stage1 x64 selected PCO\n",1)
    assert "steps.stage1_function_map.outcome == 'success'" in validator
    assert "steps.stage1_bundle.outcome == 'success'" in validator
    # Fail closed like every native wheel step; later steps keep their guards.
    assert "continue-on-error" not in validator
    upload=tail.split("      - name:",1)[0]
    assert "steps.stage1_pco_inputs.outcome == 'success'" in upload
    assert "continue-on-error" not in upload
    assert [x.strip() for x in upload.splitlines() if x.startswith("            build/")] == [
        "build/stage1-pco-inputs-export/class-gen.pco",
        "build/stage1-pco-inputs-export/ordered-inputs.txt",
        "build/stage1-pco-inputs-export/receipt.json",
    ]
    assert "!build/platform-qualification/shared/stage1-pco-input-capture/**" in source



@pytest.mark.pcc_gate(unavailable=None if capture._host() else "requires host CPython3.15 Linux x64")
def test_actual_tiny_export_uses_existing_map_transport_and_no_duplicate_image(tmp_path):
    from scripts import ci_stage1_bundle as bundle
    root,directory,output,mapping,binding,shared=fixture(tmp_path)
    paths, allowed=bundle.layout("linux-x86_64")
    runtime=shared["runtime"]
    lease={"repository":"owner/pcc","workflow":".github/workflows/pcc1-package-parity.yml",
           "run_id":123,"run_attempt":1,"sha":SOURCE["commit"]}
    checked=fm.validate_function_map(output,mapping)
    stage={"phase":"stage1","status":"PASS","returncode":0,"source":SOURCE,
           "compiler":{"path":str(output),"sha256":checked["image_sha256"]},
           "runtime":{"path":runtime["path"],"target":TARGET,"config":bundle.CONFIG,
                      "hashes":{"":runtime["sha256"],".provenance.json":runtime["provenance_sha256"],
                                ".capi_syms":runtime["capi_inventory_sha256"]}}}
    canary={"source_sha256":"1"*64,"executable_sha256":"2"*64,"output_sha256":"3"*64,
            "compile":{"seconds":1.0},"run":{"seconds":1.0}}
    shared.update(schema="pcc.platform-bootstrap.v1",target=TARGET,compiler_path=str(output))
    shared["stages"][0].update(stage=1,seconds=1.0,sha256=checked["image_sha256"],canary=canary,
                              parity={"seconds":0.5,"output_sha256":"4"*64},
                              function_map={"status":"PASS","path":str(mapping),**checked})
    stage_path=root/bundle.STAGE;stage_path.parent.mkdir(parents=True,exist_ok=True)
    shared_path=root/paths["shared_receipt"]
    capture.write_json(stage_path,stage);capture.write_json(shared_path,shared)
    files={n:{"sha256":"4"*64,"size":1,"source_path":str(root/n),"mode":0o644} for n in allowed}
    files[paths["compiler"]].update(sha256=checked["image_sha256"],size=checked["image_bytes"],mode=0o755)
    for name,path in ((bundle.STAGE,stage_path),(paths["shared_receipt"],shared_path)):
        files[name].update(sha256=capture.file_sha(path),size=path.stat().st_size)
    for suffix,val in stage["runtime"]["hashes"].items():files[bundle.RUNTIME+suffix]["sha256"]=val
    for name,key in (("canary.py","source_sha256"),("canary1","executable_sha256"),("canary1-run.log","output_sha256")):
        files[bundle.SHARED+name]["sha256"]=canary[key]
    manifest=root/fm.BUNDLE_MANIFEST;manifest.parent.mkdir(parents=True)
    capture.write_json(manifest,{"schema":bundle.SCHEMA,"platform":"linux-x86_64","producer":lease,
                               "paths":paths,"source":PUBLIC_SOURCE,"target":TARGET,"runtime_config":bundle.CONFIG,
                               "files":files})
    # Existing production map transport validates all actual image/map bytes
    # and fixture receipt identities; this is not an actual Stage1 receipt.
    fm.export_existing(root,lease)
    result=exporter.export_existing(root,lease)
    out=root/exporter.OUTPUT_DIR
    assert sorted(p.name for p in out.iterdir())==["class-gen.pco","ordered-inputs.txt","receipt.json"]
    assert (out/"class-gen.pco").read_bytes()==(directory/"class-gen.pco").read_bytes()
    assert result["relink_qualified"] is False and result["compiler_sha256"]==capture.file_sha(output)
    assert result["map_binding_sha256"]==capture.file_sha(root/fm.OUTPUT_DIR/"receipt.json")
    with pytest.raises(ValueError,match="already exists"):
        exporter.export_existing(root,lease)


def test_private_relink_hardlinks_survive_original_cleanup(tmp_path):
    directory=tmp_path/'capture';directory.mkdir()
    rows=[actual_input(tmp_path/'a.pco'),dict(actual_input(tmp_path/'b.pco'),module='other')]
    setup_sha='a'*64;capture_sha='b'*64
    capture.write_json(directory/'relink-request.json',{'schema':'pcc.stage1-relink-request.v1','setup_sha256':setup_sha})
    capture.retain_relink_inputs(directory,rows,setup_sha,capture_sha)
    private=directory/'relink-private';received,_=capture.read_json(private/'receipt.json')
    assert received['capture_sha256']==capture_sha
    for row in received['inputs']:
        original=Path(row['path']);link=Path(row['retained_path'])
        assert original.stat().st_ino==link.stat().st_ino
        original.unlink();assert capture.file_sha(link)==row['sha256']
    assert received['manifest_sha256']==capture.file_sha(private/'ordered-inputs.txt')


def test_private_relink_declines_symlink_and_no_copy_fallback(tmp_path,monkeypatch):
    directory=tmp_path/'capture';directory.mkdir();row=actual_input(tmp_path/'a.pco')
    capture.write_json(directory/'relink-request.json',{'schema':'pcc.stage1-relink-request.v1','setup_sha256':'a'*64})
    def fail(*a,**kw):raise OSError('cross-device')
    monkeypatch.setattr(capture.os,'link',fail)
    with pytest.raises(OSError):capture.retain_relink_inputs(directory,[row],'a'*64,'b'*64)
    assert not (directory/'relink-private/receipt.json').exists()
    assert Path(row['path']).is_file()
