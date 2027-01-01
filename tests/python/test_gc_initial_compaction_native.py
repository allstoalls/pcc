"""The actual initial export filter moves only surviving candidate rows."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded


@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_actual_export_compaction_retains_order(tmp_path,threaded_pcc_runtime_archive):
    source=Path(__file__).with_name("fixtures")/"gc_positive_export_admission.c"
    text=source.read_text()
    decl="extern int64_t pcc_gc_cycle_retain_exported_views(void **,int64_t);"
    anchor="    pcc_gc_cycle_subset_active=1;"
    assert text.count(decl)==text.count(anchor)==1
    text=text.replace(decl,decl+"\nextern int64_t pcc_gc_cycle_filter_exported_views(void **,int64_t);")
    text=text.replace(anchor,anchor+r'''
    /* Initial filter runs before callback ownership is captured. */
    void *compact[4]={nodes[2],nodes[3],nodes[0],nodes[1]};
    int64_t filtered=pcc_gc_cycle_filter_exported_views(compact,4);
    if(leased) {
        if(filtered!=1 || compact[0]!=nodes[3] || !reachable(nodes[2]) ||
           !reachable(nodes[0]) || !reachable(nodes[1]) || reachable(nodes[3])) return 16;
    } else if(filtered!=4 || compact[0]!=nodes[2] || compact[1]!=nodes[3] ||
              compact[2]!=nodes[0] || compact[3]!=nodes[1]) return 17;
    for(int i=0;i<4;i++)*flags(nodes[i])=(old[i]|4)&~1;
''')
    fixture=tmp_path/"initial_compaction.c"
    fixture.write_text(text)
    binary=tmp_path/"initial_compaction"
    built=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode==0,built.stdout+built.stderr
    for _ in range(5):
        result=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (result.returncode,result.stdout,result.stderr)==(0,
            "positive=-1 dead=1 skipped=0 graph=3 post-release=1 prepared=1/2 cycle=2\n","")
