"""Actual group-root parent writes, including odd and even path lengths."""
import pytest
from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

SOURCE = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <stddef.h>
extern void *pcc_gc_cycle_full_group_root(void *);
typedef struct Node {uint64_t a; struct Node *parent; uint64_t c; struct Node *ring; uint64_t e;} Node;
int main(void) {
    if(sizeof(Node)!=40 || offsetof(Node,parent)!=8)return 2;
    int depths[]={0,1,2,3,64,256,1024,4096};
    for(int row=0;row<8;row++) {
        int depth=depths[row];Node *nodes=calloc((size_t)(depth+1),sizeof(Node));if(!nodes)return 3;
        for(int i=0;i<=depth;i++)nodes[i].parent=&nodes[i<depth?i+1:depth];
        if(pcc_gc_cycle_full_group_root(nodes)!=&nodes[depth])return 4;
        int changes=0;
        for(int i=0;i<=depth;i++) {
            int original=i<depth?i+1:depth;
            int expected=((i%2)==0 && i<depth-1)?i+2:original;
            if(nodes[i].parent!=&nodes[expected])return 5;
            if(nodes[i].parent!=&nodes[original])changes++;
        }
        if(changes!=depth/2)return 6;
        free(nodes);
    }
    puts("8 actual parent walks match the path-halving image");return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
def test_actual_group_root_parent_walk(tmp_path,pcc_runtime_archive):
    assert run_witness(tmp_path,'group-root-parent-walk',SOURCE,pcc_runtime_archive)==b'8 actual parent walks match the path-halving image\n'
