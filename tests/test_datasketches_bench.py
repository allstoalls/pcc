"""scripts/datasketches_bench.py: the cross-language DataSketches comparison.

Unit nodes check output validation, the summary (medians, pair wins) and that
an arm without a toolchain or owned frontend is reported UNRUN with its
reason. The gated nodes build the C++ and Rust reference arms from the pinned
sources and run the workload with a small N, requiring identical HLL and
Theta estimates across the two languages (the same hashing and work).
"""
import json
import math
import shutil
import sys

import pytest

from scripts import datasketches_bench as bench


def rows(n, seconds):
    return '\n'.join(json.dumps({'family': family, 'n': n, 'seconds': seconds, 'result': 1.0})
                     for family in bench.FAMILIES)


def test_output_must_have_each_family_once_for_the_requested_n():
    assert list(bench.parse_output(rows(10, 0.5), 10)) == list(bench.FAMILIES)
    with pytest.raises(ValueError, match='unexpected workload output'):
        bench.parse_output(rows(11, 0.5), 10)
    with pytest.raises(ValueError, match='families differ'):
        bench.parse_output(rows(10, 0.5).rsplit('\n', 1)[0], 10)


def test_summary_reports_medians_and_pair_wins_against_the_first_arm():
    rounds = []
    for a, b in ((1.0, 2.0), (3.0, 1.0), (2.0, 1.5)):
        rounds.append({'a': {'rows': bench.parse_output(rows(4, a), 4)},
                       'b': {'rows': bench.parse_output(rows(4, b), 4)}})
    summary = bench.summarize(rounds, ['a', 'b'])
    assert summary['a']['hll8_lg12']['median_ns_per_update'] == pytest.approx(2.0e9 / 4)
    assert summary['b']['hll8_lg12']['median_ns_per_update'] == pytest.approx(1.5e9 / 4)
    assert summary['b']['hll8_lg12']['wins_against_a'] == 2 and 'wins_against_a' not in summary['a']['hll8_lg12']


@pytest.mark.parametrize('arm', sorted(bench.PCC_FRONTIERS))
def test_pcc_arms_are_unrun_at_their_first_blocker(arm):
    with pytest.raises(bench.Unrun) as caught:
        bench.unavailable_reference(arm)
    assert str(caught.value) == bench.PCC_FRONTIERS[arm]


@pytest.mark.parametrize('arm', ['go-ref', 'java-ref', 'python-ref'])
def test_reference_arms_without_installed_toolchains_are_unrun(arm, tmp_path, monkeypatch):
    monkeypatch.setattr(bench, 'load_receipt', lambda: None)
    with pytest.raises(bench.Unrun, match='reference toolchains are not installed'):
        bench.BUILDERS[arm](tmp_path)


def test_main_records_unrun_arms_without_timing_them(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(bench, 'load_receipt', lambda: None)
    assert bench.main(['--out', str(tmp_path / 'out'), '--n', '10', '--rounds', '1',
                       '--arms', 'java-pcc,python-ref']) == 0
    result = json.loads((tmp_path / 'out' / 'results.json').read_text())
    assert result['summary'] == {} and result['rounds'] == [{}] and set(result['unrun']) == {'java-pcc', 'python-ref'}
    assert result['screen_only'] is True and 'UNRUN' in capsys.readouterr().out


REFERENCES = None if shutil.which('rustc') and (shutil.which('xcrun') or shutil.which('clang++')) else \
    'needs rustc and a C++ compiler for the reference arms'


@pytest.mark.xdist_group(name='datasketches-reference')
@pytest.mark.pcc_gate(unavailable=REFERENCES)
def test_cpp_and_rust_reference_arms_do_equal_work(tmp_path):
    out = tmp_path / 'out'
    assert bench.main(['--out', str(out), '--n', '20000', '--rounds', '2', '--arms', 'cpp-ref,rust-ref']) == 0
    result = json.loads((out / 'results.json').read_text())
    assert set(result['summary']) == {'cpp-ref', 'rust-ref'} and len(result['rounds']) == 2
    for family in ('hll8_lg12', 'theta_lg12'):
        assert result['summary']['cpp-ref'][family]['result'] == result['summary']['rust-ref'][family]['result']
    for family in bench.FAMILIES:
        assert result['summary']['rust-ref'][family]['wins_against_cpp-ref'] in (0, 1, 2)
    assert sys.platform != 'darwin' or result['identity']['arms']['cpp-ref']['flags'] == '-std=c++17 -O2'


INSTALLED = None if bench.load_receipt() else 'run scripts/datasketches_reference_toolchains.py first'


@pytest.mark.integration
@pytest.mark.xdist_group(name='datasketches-reference')
@pytest.mark.pcc_gate(unavailable=REFERENCES or INSTALLED)
def test_all_five_reference_arms_do_equal_work(tmp_path):
    """Go, Java and the Python package join C++ and Rust with identical HLL/Theta estimates."""
    out = tmp_path / 'out'
    arms = 'cpp-ref,rust-ref,go-ref,java-ref,python-ref'
    assert bench.main(['--out', str(out), '--n', '20000', '--rounds', '1', '--arms', arms]) == 0
    result = json.loads((out / 'results.json').read_text())
    assert set(result['summary']) == set(arms.split(','))
    assert len({summary['hll8_lg12']['result'] for summary in result['summary'].values()}) == 1
    # Same retained hashes and theta in every arm; Java evaluates the final
    # estimate with a different floating expression and can differ by an ulp
    # (at N=20000 it does; at N=10^7 all five agree bit for bit).
    estimates = [summary['theta_lg12']['result'] for summary in result['summary'].values()]
    assert all(math.isclose(value, estimates[0], rel_tol=4 * sys.float_info.epsilon) for value in estimates)


def test_reference_launches_are_recorded_commands_not_shell_scripts(tmp_path):
    launch = bench.write_launch(tmp_path / 'python-ref.json', ['/opt/python', 'workload.py'], {'PYTHONPATH': '/site'})
    assert bench.launch_command(launch) == (['/opt/python', 'workload.py'], {'PYTHONPATH': '/site'})
    assert not launch.read_text().startswith('#!')
    binary = tmp_path / 'cpp-ref'
    assert bench.launch_command(binary) == ([str(binary)], {})


TIME = None if shutil.which('/usr/bin/time') else 'needs /usr/bin/time for the resident-set report'


@pytest.mark.pcc_gate(unavailable=TIME)
def test_measure_runs_a_recorded_launch_with_its_environment(tmp_path):
    workload = tmp_path / 'workload.py'
    workload.write_text(
        'import json, os, sys\n'
        'n = int(sys.argv[1])\n'
        'assert os.environ["PCC_BENCH_PROBE"] == "set"\n'
        'for family in ' + repr(bench.FAMILIES) + ':\n'
        '    print(json.dumps({"family": family, "n": n, "seconds": 0.5, "result": 1.0}))\n')
    launch = bench.write_launch(tmp_path / 'probe.json', [sys.executable, str(workload)], {'PCC_BENCH_PROBE': 'set'})
    rows, rss = bench.measure(launch, 7, 1 << 40)
    assert tuple(rows) == bench.FAMILIES and all(row['n'] == 7 for row in rows.values())
    assert rss > 0
