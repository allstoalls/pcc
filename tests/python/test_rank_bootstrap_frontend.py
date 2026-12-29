"""Check attribution and sampling without running a compiler."""
from copy import deepcopy

import pytest

from scripts.research import rank_bootstrap_frontend as rank


def test_definition_occurrences_are_matched_without_adding_methods_to_classes(tmp_path):
    host = tmp_path / "host"
    native = tmp_path / "native"
    text = (
        "pcc frontend function done module=pkg name=f elapsed_ms=4\n"
        "pcc frontend function done module=pkg name=f elapsed_ms=2\n"
        "pcc frontend class done module=pkg name=C elapsed_ms=12\n"
        "pcc frontend class method phase pid=11 module=pkg class=C method=f "
        "symbol=pkg_C_f route=direct start_ms=1 body_end_ms=6 end_ms=8\n"
    )
    host.write_text(text)
    native.write_text(text.replace("end_ms=8", "end_ms=11").replace("elapsed_ms=12", "elapsed_ms=17"))
    report = rank.matched(rank.definitions(host), rank.definitions(native))
    assert [(r["name"], r["delta_ms"]) for r in report["hottest"]] == [("C", 5), ("C.f", 3), ("f", 0)]
    assert report["hottest"][2]["occurrences"] == 2
    native.write_text(text.split("\n", 1)[1].replace("route=direct", "route=other"))
    changed = rank.matched(rank.definitions(host), rank.definitions(native))
    assert changed["matched"] == 1
    assert changed["unmatched"] == 3


def test_module_choices_are_disjoint_and_use_the_correct_worker_clock(tmp_path, monkeypatch):
    first, second = tmp_path / "host", tmp_path / "native"
    first.touch()
    second.touch()
    left = {f"mod{i}": dict(instructions=9, blocks=2, fallback_records=0, index=i,
                            route="indexed-native-sections", frontend_generate_ms=300 - i)
            for i in range(100)}
    right = deepcopy(left)
    for i, row in enumerate(right.values()):
        row.update(route="indexed-sidecar", backend_route="indexed-deferred-sidecar",
                   frontend_generate_ms=300, codegen_ms=315, parse_ms=10, manifest_read_ms=5,
                   infer_ms=3, export_view_ms=101 - i, decode_ms=17, backend_inclusive_ms=90)
    right["mod0"].pop("decode_ms")
    monkeypatch.setattr(rank, "read_workers", lambda path, n: (
        dict(target="darwin"), left if path == first else right))
    report = rank.rank(first, second, 100, size=4)
    for label in ("export_views", "generation"):
        groups = report[label]
        assert len(set().union(*groups.values())) == 12
    assert report["slowest_generation"][0]["module"] == "mod99"
    assert report["highest_export_share"][0]["module"] == "mod1"
    assert report["highest_export_share"][0]["export_share"] == 100 / 540
    right["mod0"]["blocks"] += 1
    with pytest.raises(ValueError, match="IR counters"):
        rank.rank(first, second, 100)


def test_direct_native_worker_counts_backend_only_once(tmp_path, monkeypatch):
    first, second = tmp_path / "host", tmp_path / "native"
    first.touch()
    second.touch()
    host = dict(route="indexed-native-sections", instructions=10, blocks=4,
                fallback_records=0, frontend_generate_ms=40, index=5)
    native = dict(host, frontend_generate_ms=50, manifest_read_ms=3, parse_ms=5,
                  infer_ms=2, export_view_ms=40, codegen_ms=150, backend_inclusive_ms=90)
    monkeypatch.setattr(rank, "read_workers", lambda path, count: (
        dict(target="darwin"), {"pkg": host if path == first else native}))
    result = rank.rank(first, second, 1)
    assert result["highest_export_share"][0]["export_share"] == 40 / 200
    assert result["slowest_generation"][0]["delta_ms"] == 10
    native["codegen_ms"] -= 1
    assert rank.rank(first, second, 1)["highest_export_share"] == []
    native["backend_route"] = "indexed-deferred-sidecar"
    with pytest.raises(ValueError, match="complete indexed"):
        rank.rank(first, second, 1)
    native.pop("backend_route")
    native["route"] = "indexed-sidecar"
    with pytest.raises(ValueError, match="complete indexed"):
        rank.rank(first, second, 1)
