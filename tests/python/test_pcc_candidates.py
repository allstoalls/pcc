"""The record of tried performance ideas has to support what it claims."""
import copy
import json
import subprocess

import pytest

from scripts import pcc_candidates as candidates

ATTEMPT = dict(date="2026-12-29", base="a" * 40, trial="b" * 40, workload="objects", metric="wall seconds",
               before=2.0, after=1.5, verdict="gain", evidence="https://example.org/run")
ADOPTED = dict(schema=candidates.SCHEMA, hypothesis="Do less work", issue=1, paths=["pcc/runtime/py/x.py"],
               commits=["b" * 40], status="adopted", attempts=[ATTEMPT])


def test_every_committed_record_is_valid():
    records = candidates.load()
    assert records
    assert {record["status"] for record in records.values()} <= candidates.STATES.keys()


def test_open_candidates_name_a_falsifiable_mechanism():
    idea = dict(ADOPTED, status="open", next="Probe before timing")
    with pytest.raises(ValueError, match="mechanism"):
        candidates.validate(idea)
    check = dict(metric="calls", direction="decrease", probe="one call with two arguments")
    assert candidates.validate(dict(idea, mechanism=check))["mechanism"] == check
    for key, value in (("direction", "faster"), ("metric", ""), ("probe", " ")):
        with pytest.raises(ValueError):
            candidates.validate(dict(idea, mechanism={**check, key: value}))


@pytest.mark.parametrize("change, message", [
    (dict(after=2.5), "a gain has to lower"),
    (dict(verdict="loss"), "a loss has to raise"),
    (dict(verdict="ineligible"), "eligible measured gain"),
    (dict(verdict="faster"), "unknown verdict"),
    (dict(before=0), "positive costs"),
    (dict(before=float("nan")), "positive costs"),
    (dict(trial="b" * 9), "full commit id"),
    (dict(evidence="docs/no-such-file.md"), "evidence not found"),
    (dict(date="yesterday"), "yesterday"),
])
def test_an_attempt_cannot_claim_more_than_it_measured(change, message):
    record = copy.deepcopy(ADOPTED)
    record["attempts"][0].update(change)
    with pytest.raises(ValueError, match=message):
        candidates.validate(record)


@pytest.mark.parametrize("status, extra", [
    ("open", {}), ("rejected", {}), ("rejected", dict(reason="No gain")), ("adopted", dict(next="More")),
])
def test_each_state_needs_its_own_explanation(status, extra):
    with pytest.raises(ValueError, match="needs exactly"):
        candidates.validate(dict(ADOPTED, status=status, **extra))


def test_find_by_words_path_and_state(tmp_path):
    rejected = dict(ADOPTED, status="rejected", attempts=[], hypothesis="Cache the lookup",
                    paths=["pcc/runtime_other.py"], reason="No gain", reopen_when="The lookup gets hot")
    for name, record in (("less-work", ADOPTED), ("lookup-cache", rejected)):
        (tmp_path / (name + ".json")).write_text(json.dumps(record))
    records = candidates.load(tmp_path)

    def names(*words, **options):
        return [name for name, _ in candidates.find(records, words, **options)]

    assert names("LOOKUP", "hot") == ["lookup-cache"]
    assert names("lookup", "objects") == []
    assert names(path="pcc/runtime") == ["less-work"]
    assert names(path="pcc/runtime_other.py") == ["lookup-cache"]
    assert names(status="adopted") == ["less-work"]
    assert "reopen when: The lookup gets hot" in candidates.describe("lookup-cache", rejected)
    assert "-25.00%) gain" in candidates.describe("less-work", ADOPTED)


def test_older_source_packets_are_found():
    assert [p.name for p in candidates.packets(["cohort", "half-bands"])] == ["worker-cohort-halves"]


def test_a_broken_record_names_its_file(tmp_path):
    (tmp_path / "less-work.json").write_text(json.dumps(dict(ADOPTED, issue="1")))
    with pytest.raises(ValueError, match=r"less-work\.json: issue must be a number"):
        candidates.load(tmp_path)


def test_adopted_commits_have_to_land(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args], cwd=tmp_path,
                              check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "landed")
    landed = git("rev-parse", "HEAD")
    git("commit", "-q", "--allow-empty", "-m", "local")
    local = git("rev-parse", "HEAD")
    monkeypatch.setattr(candidates, "ROOT", tmp_path)
    candidates.check_landed({"x": dict(ADOPTED, commits=[landed])}, landed)
    with pytest.raises(ValueError, match="is not part of"):
        candidates.check_landed({"x": dict(ADOPTED, commits=[local])}, landed)
    # An idea that is still open may point at a local commit.
    candidates.check_landed({"x": dict(ADOPTED, status="open", commits=[local])}, landed)
