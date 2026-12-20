"""Guard retention for the read-only import binding census (Data Model §3)."""

import pytest

from scripts.research.import_binding_census import analyze, read_sources


def report(source, provider="class Box: pass\n", **extra):
    return analyze({"pkg": ("", True), "pkg.model": (provider, False),
                    "pkg.user": ("from .model import Box as Item\n" + source, False),
                    **{name: (text, False) for name, text in extra.items()}})


def test_alias_calls_and_keyword_construction_have_distinct_denominators():
    data = report("def f(): return Item(), Item(key=2), Item(**{})\n")
    assert data["sites"] == data["locally_unwritten_sites"] == 3
    assert data["rows"] == [{
        "module": "pkg.user", "local": "Item", "provider": "pkg.model",
        "name": "Box", "kind": "class", "calls": 3, "keyword_calls": 2,
        "blockers": [],
    }]
    assert data["policy"] == "retain_live_lookup"


@pytest.mark.parametrize(("statement", "reason"), (
    ("Item = None", "consumer_write"),
    ("del Item", "consumer_write"),
    ("def f():\n    global Item\n    del Item", "consumer_write"),
    ("def f(Item): return Item()", "consumer_write"),
    ("match value:\n    case Item: pass", "consumer_write"),
    ("try: pass\nexcept Exception as Item: pass", "consumer_write"),
    ("globals()['Item'] = None", "consumer_namespace"),
    ("g = vars\ng()['Item'] = None", "consumer_namespace"),
    ("exec('Item = 3')", "consumer_namespace"),
    ("from builtins import globals as g\ng()['Item'] = None", "consumer_namespace"),
    ("def visit[Item](): pass", "consumer_write"),
    ("from other import *", "consumer_namespace"),
))
def test_consumer_writes_and_lexical_shadows_block_classification(statement, reason):
    data = report(statement + "\nItem()")
    assert reason in data["rows"][0]["blockers"]
    assert data["locally_unwritten_sites"] == 0


@pytest.mark.parametrize(("other", "reason"), (
    ("import pkg.user as x\nx.Item = None", "attribute_write"),
    ("import pkg.user as x\ndel x.Item", "attribute_write"),
    ("import pkg.user as x\nsetattr(x, 'Item', None)", "attribute_write"),
    ("import pkg.model as m\ndelattr(m, 'Box')", "attribute_write"),
    ("import pkg.user as x\nsink(x)", "module_escape"),
    ("import pkg.model\nsink(pkg.model)", "module_escape"),
    ("import pkg.model\nsink(pkg.model.__dict__)", "module_escape"),
    ("def expose(): return x\nif cond:\n    if deeper:\n        import pkg.user as x", "module_escape"),
    ("import pkg.model as m\nreturn_value = m.__dict__", "module_escape"),
))
def test_other_modules_can_change_a_binding(other, reason):
    data = report("Item()", other=other)
    assert reason in data["rows"][0]["blockers"]
    assert data["locally_unwritten_sites"] == 0


def test_unknown_effects_and_import_cycles_remain_visible():
    source = "import sys\nsys.modules['pkg.user'] = None\nItem()"
    data = report(source, "import pkg.user\nclass Box: pass\nBox = object\n")
    assert {"import_cycle", "provider_write"} <= set(data["rows"][0]["blockers"])
    assert "pkg.user" in data["hazards"]["registry"]
    aliased = report("from sys import modules as m\nfrom importlib import reload as r\nItem()")
    assert "pkg.user" in aliased["hazards"]["registry"]
    assert "pkg.user" in aliased["hazards"]["dynamic_import"]
    assert report("Item()", "@transform\nclass Box: pass")["rows"][0]["kind"] == "decorated"
    assert report("Item()", "")["rows"][0]["kind"] == "unresolved"


def test_reorder_does_not_change_the_report_or_expose_source_paths(tmp_path):
    from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest

    sources = {"user": "from model import Box\nBox()", "model": "class Box: pass"}
    manifest = tmp_path / "worker.manifest"
    paths = []
    for name, text in sources.items():
        src = tmp_path / (name + ".py")
        src.write_text(text, encoding="utf-8")
        paths.append(str(src))
    write_worker_manifest(str(manifest), "report", "ir", "exports", "ast",
                          paths, list(sources), [0], entry_module="user",
                          sibling_inits=["model"], ir_scaffold_mode="on", verbose=False)
    raw = read_sources(manifest, 2)
    result = analyze(raw)
    assert result == analyze(dict(reversed(list(raw.items()))))
    assert result["sites"] == 1
    assert str(tmp_path) not in str(result)
    with pytest.raises(ValueError):
        read_sources(manifest, 3)
    changed = {**raw, "user": (sources["user"] + "\n", False)}
    assert analyze(changed)["source_sha256"] != result["source_sha256"]
