"""The exact Scala negative native node has one source owner, not a host fallback."""
import ast
from pathlib import Path

import pytest

from scripts import ci_validation_plan as plan, ci_validation_run as run
from scripts.ci_validation_inventory import classify
from scripts import verify_nolibpython
from tests.python import test_native_scala_cli_boundary as boundary

ROOT = Path(__file__).resolve().parents[1]
HOST = "tests/java/test_source_spark_project.py"
NATIVE = "tests/python/test_native_scala_cli_boundary.py"
TEST = "test_pcc1_rejects_a_scala_library_without_main"


def test_scala_boundary_is_retained_in_admitted_shared_ordinary_owner():
    assert HOST in run.modules("java") and NATIVE not in run.modules("java")
    assert NATIVE in run.modules("shared") and HOST not in run.modules("shared")
    assert not plan.requires_native_inputs("java","ordinary")
    assert plan.requires_native_inputs("shared","ordinary")
    host = ast.parse((ROOT/HOST).read_text())
    native = ast.parse((ROOT/NATIVE).read_text())
    assert TEST not in {n.name for n in host.body if isinstance(n,ast.FunctionDef)}
    function, = [n for n in native.body if isinstance(n,ast.FunctionDef) and n.name==TEST]
    assert classify(NATIVE,TEST,False,{})=="ordinary"
    assert any(isinstance(d,ast.Call) and ast.unparse(d.func)=="pytest.mark.pcc_gate"
               for d in function.decorator_list)
    nodes=(ROOT/"tests/shared_backend.txt").read_text().splitlines()
    assert nodes.count(NATIVE+"::"+TEST)==1
    assert nodes.count(HOST+"::test_the_cli_rejects_a_scala_library_without_main")==1
    assert HOST+"::"+TEST not in nodes


@pytest.mark.parametrize("current,legacy,selected", [
    (True,False,"current"),(True,True,"current"),(False,True,"legacy"),
])
def test_native_boundary_uses_declared_compiler_not_host_or_alternate(tmp_path,monkeypatch,current,legacy,selected):
    paths={name:tmp_path/name for name in ("current","legacy")}
    for path in paths.values(): path.write_bytes(b"model only")
    monkeypatch.delenv("PCC_CURRENT_PCC1",raising=False)
    monkeypatch.delenv("PCC1",raising=False)
    if current: monkeypatch.setenv("PCC_CURRENT_PCC1",str(paths["current"]))
    if legacy: monkeypatch.setenv("PCC1",str(paths["legacy"]))
    assert boundary._native_boundary_requested()
    seen=[]
    monkeypatch.setattr(boundary,"find_current_pcc1",lambda root:paths["current"])
    monkeypatch.setattr(verify_nolibpython,"check_native_linkage",lambda p:seen.append(("native",p)))
    monkeypatch.setattr(boundary,"_check_scala_boundary",lambda driver,where:seen.append(("cli",driver,where)))
    boundary.test_pcc1_rejects_a_scala_library_without_main(tmp_path)
    assert seen==[("native",paths[selected]),("cli",[str(paths[selected])],tmp_path)]


def test_missing_current_compiler_is_not_a_legacy_fallback(tmp_path,monkeypatch):
    legacy=tmp_path/"legacy";legacy.write_bytes(b"model only")
    monkeypatch.setenv("PCC_CURRENT_PCC1",str(tmp_path/"missing"))
    monkeypatch.setenv("PCC1",str(legacy))
    monkeypatch.setattr(boundary,"find_current_pcc1",lambda root:None)
    assert boundary._native_boundary_requested()
    with pytest.raises(pytest.fail.Exception,match="no current native pcc1"):
        boundary.test_pcc1_rejects_a_scala_library_without_main(tmp_path)
    monkeypatch.delenv("PCC_CURRENT_PCC1")
    monkeypatch.delenv("PCC1")
    assert not boundary._native_boundary_requested()
