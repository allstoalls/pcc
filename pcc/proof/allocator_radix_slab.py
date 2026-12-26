"""The successful registration loop publishes each of the 16 page words.

The bound loop updates the hash table, occupancy counter and radix tree.
On disjoint radix nodes the first two writes preserve the projected reads.
A stable preflight leaf roster, disjoint memory, valid slot indices,
non-wrapping arithmetic and successful reservations and probes are premises.
The proof checks non-aliasing even across radix leaf boundaries, preservation
of the intermediate path, and the actual acquire walk after the prefix.
It does not prove successful allocation, hash reserve/bind, or concurrency.
"""
from __future__ import annotations
from pcc.proof.allocator_radix_walk_source import actual_walk, offset
from pcc.proof.allocator_radix_walk import published_path
from pcc.proof.collector_refinement import differ, true_is_false
from pcc.proof.allocator_radix_publish import own_write, distinct_node_write
from pcc.proof.allocator_radix_publish_source import write_word
from pcc.proof.allocator_radix_slab_source import bind_word, bound_prefix, publish_prefix
from pcc.proof.arithmetic import both, nat_eq_true, nat_eq_of_eq
from pcc.proof.division import division, mod_less
from pcc.proof.loops import known
from pcc.proof.prelude import Empty, Eq, Inl, Inr, Refl, absurd, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, linear, rewrite


def quotient_one(n: Nat) -> Eq[n//1,n]:
    return linear(division(n,1,Refl()),mod_less(n,1,Refl()))


def offset_one(n: Nat) -> Eq[offset(n,1),(n%4096)*8]:
    return rewrite(quotient_one(n),Refl())


def impossible_close(x: Nat,y: Nat,ordered: Eq[x<y,True],close: Eq[y<x+4096,True],
        same: Eq[x%4096,y%4096]) -> Empty:
    dx = division(x,4096,Refl())
    dy = division(y,4096,Refl())
    match known(x//4096<y//4096):
        case Inl(yes):
            return linear(yes,dx,dy,same,close)
        case Inr(no):
            return linear(no,dx,dy,same,ordered)


def close_offsets_distinct(x: Nat,y: Nat,ordered: Eq[x<y,True],
        close: Eq[y<x+4096,True]) -> Eq[offset(x,1)==offset(y,1),False]:
    return differ(offset(x,1),offset(y,1),lambda same:
        impossible_close(x,y,ordered,close,linear(same,offset_one(x),offset_one(y))))


def preserve_by_offset(read: Fn[Nat,Fn[Nat,Nat]],leaf: Nat,slot: Nat,span: Nat,
        node: Nat,off: Nat,apart: Eq[off==slot,False]) -> Eq[
        write_word(read,leaf,slot,span,node,off),read(node)(off)]:
    match known(node==leaf):
        case Inl(yes):
            return rewrite(yes,rewrite(apart,Refl()))
        case Inr(no):
            return rewrite(no,Refl())


def strict_before(i: Nat,n: Nat,inside: Eq[i<n,True],
        earlier: Eq[i==n-1,False]) -> Eq[i<n-1,True]:
    match known(i<n-1):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(true_is_false(i==n-1,nat_eq_of_eq(i,n-1,linear(inside,no)),earlier))


def prefix_hit(read: Fn[Nat,Fn[Nat,Nat]],leaves: Fn[Nat,Nat],
        base: Nat,span: Nat,n: Nat,i: Nat,
        inside: Eq[i<n,True],bounded: Eq[n<=16,True]) -> Eq[
        publish_prefix(read,leaves,base,span,n,leaves(base+i),offset(base+i,1)),span]:
    match n:
        case 0:
            return linear(inside)
        case _:
            match known(i==n-1):
                case Inl(last):
                    return rewrite(nat_eq_true(i,n-1,last),
                        own_write(lambda b:lambda o:publish_prefix(read,leaves,base,span,n-1,b,o),
                            leaves(base+(n-1)),offset(base+(n-1),1),span))
                case Inr(earlier):
                    before: Eq[i<n-1,True] = strict_before(i,n,inside,earlier)
                    apart = close_offsets_distinct(base+i,base+(n-1),linear(before),linear(bounded))
                    old = prefix_hit(read,leaves,base,span,n-1,i,before,linear(bounded))
                    return trans(preserve_by_offset(lambda b:lambda o:publish_prefix(read,leaves,base,span,n-1,b,o),
                        leaves(base+(n-1)),offset(base+(n-1),1),span,leaves(base+i),offset(base+i,1),apart),old)


def prefix_preserves_node(read: Fn[Nat,Fn[Nat,Nat]],leaves: Fn[Nat,Nat],
        base: Nat,span: Nat,n: Nat,node: Nat,off: Nat,
        apart: Pi[Nat,lambda j:Fn[Eq[j<16,True],Eq[node==leaves(base+j),False]]],
        bounded: Eq[n<=16,True]) -> Eq[
        publish_prefix(read,leaves,base,span,n,node,off),read(node)(off)]:
    match n:
        case 0:
            return Refl()
        case _:
            earlier = prefix_preserves_node(read,leaves,base,span,n-1,node,off,apart,linear(bounded))
            return trans(distinct_node_write(lambda b:lambda o:publish_prefix(read,leaves,base,span,n-1,b,o),
                leaves(base+(n-1)),offset(base+(n-1),1),span,node,off,apart(n-1)(linear(bounded))),earlier)


def prefix_walk(read: Fn[Nat,Fn[Nat,Nat]],leaves: Fn[Nat,Nat],
        root: Nat,base: Nat,span: Nat,n: Nat,i: Nat,l2: Nat,l3: Nat,
        inside: Eq[i<n,True],bounded: Eq[n<=16,True],
        root_live: Eq[root==0,False],l2_live: Eq[l2==0,False],l3_live: Eq[l3==0,False],
        leaf_live: Eq[leaves(base+i)==0,False],
        root_apart: Pi[Nat,lambda j:Fn[Eq[j<16,True],Eq[root==leaves(base+j),False]]],
        l2_apart: Pi[Nat,lambda j:Fn[Eq[j<16,True],Eq[l2==leaves(base+j),False]]],
        l3_apart: Pi[Nat,lambda j:Fn[Eq[j<16,True],Eq[l3==leaves(base+j),False]]],
        w2: Eq[read(root)(offset(base+i,68719476736)),l2],
        w3: Eq[read(l2)(offset(base+i,16777216)),l3],
        wl: Eq[read(l3)(offset(base+i,4096)),leaves(base+i)]) -> Eq[
        actual_walk(lambda b:lambda o:publish_prefix(read,leaves,base,span,n,b,o),root,base+i),span]:
    first = prefix_preserves_node(read,leaves,base,span,n,root,offset(base+i,68719476736),root_apart,bounded)
    second = prefix_preserves_node(read,leaves,base,span,n,l2,offset(base+i,16777216),l2_apart,bounded)
    third = prefix_preserves_node(read,leaves,base,span,n,l3,offset(base+i,4096),l3_apart,bounded)
    return published_path(lambda b:lambda o:publish_prefix(read,leaves,base,span,n,b,o),
        root,base+i,l2,l3,leaves(base+i),span,root_live,l2_live,l3_live,leaf_live,
        trans(first,w2),trans(second,w3),trans(third,wl),
        prefix_hit(read,leaves,base,span,n,i,inside,bounded))


def slab_key_in_range(base: Nat,i: Nat,positive: Eq[0<base,True],
        last_valid: Eq[base+15<281474976710656,True],inside: Eq[i<16,True]) -> Eq[
        0<base+i and base+i<281474976710656,True]:
    lower: Eq[0<base+i,True] = linear(positive)
    upper: Eq[base+i<281474976710656,True] = linear(last_valid,inside)
    return both(lower,upper)


def bind_preserves_radix(read: Fn[Nat, Fn[Nat, Nat]], table: Nat, counter: Nat,
                         cap: Nat, slot: Nat, key: Nat, span: Nat, fresh: Bool,
                         node: Nat, off: Nat, away: Eq[node == table, False],
                         apart: Eq[node == counter, False]) -> Eq[
    bind_word(read, table, counter, cap, slot, key, span, fresh, node, off), read(node)(off)
]:
    match fresh:
        case True:
            return rewrite(apart, rewrite(away, rewrite(away, Refl())))
        case False:
            return rewrite(away, rewrite(away, Refl()))


def radix_projection(read: Fn[Nat, Fn[Nat, Nat]], leaves: Fn[Nat, Nat], base: Nat, span: Nat,
                     table: Nat, counter: Nat, cap: Nat, slots: Fn[Nat, Nat], fresh: Fn[Nat, Bool],
                     n: Nat, node: Nat, off: Nat, away: Eq[node == table, False],
                     apart: Eq[node == counter, False]) -> Eq[
    bound_prefix(read, leaves, base, span, table, counter, cap, slots, fresh, n, node, off),
    publish_prefix(read, leaves, base, span, n, node, off)
]:
    match n:
        case 0:
            return Refl()
        case _:
            key = base + (n - 1)
            previous = radix_projection(read, leaves, base, span, table, counter, cap, slots,
                                        fresh, n - 1, node, off, away, apart)
            same = trans(bind_preserves_radix(
                lambda b: lambda o: bound_prefix(read, leaves, base, span, table, counter,
                                                 cap, slots, fresh, n - 1, b, o),
                table, counter, cap, slots(key), key, span, fresh(key), node, off, away, apart), previous)
            match known(node == leaves(key)):
                case Inr(other):
                    return rewrite(other, same)
                case Inl(hit):
                    match known(off == offset(key, 1)):
                        case Inl(own):
                            return rewrite(hit, rewrite(own, Refl()))
                        case Inr(other):
                            return rewrite(hit, rewrite(other, same))


def bound_walk(read: Fn[Nat, Fn[Nat, Nat]], leaves: Fn[Nat, Nat],
               root: Nat, base: Nat, span: Nat, n: Nat, i: Nat, l2: Nat, l3: Nat,
               table: Nat, counter: Nat, cap: Nat, slots: Fn[Nat, Nat], fresh: Fn[Nat, Bool],
               inside: Eq[i < n, True], bounded: Eq[n <= 16, True],
               root_live: Eq[root == 0, False], l2_live: Eq[l2 == 0, False],
               l3_live: Eq[l3 == 0, False], leaf_live: Eq[leaves(base + i) == 0, False],
               root_apart: Pi[Nat, lambda j: Fn[Eq[j < 16, True], Eq[root == leaves(base + j), False]]],
               l2_apart: Pi[Nat, lambda j: Fn[Eq[j < 16, True], Eq[l2 == leaves(base + j), False]]],
               l3_apart: Pi[Nat, lambda j: Fn[Eq[j < 16, True], Eq[l3 == leaves(base + j), False]]],
               root_table: Eq[root == table, False], root_count: Eq[root == counter, False],
               l2_table: Eq[l2 == table, False], l2_count: Eq[l2 == counter, False],
               l3_table: Eq[l3 == table, False], l3_count: Eq[l3 == counter, False],
               leaf_table: Eq[leaves(base + i) == table, False],
               leaf_count: Eq[leaves(base + i) == counter, False],
               w2: Eq[read(root)(offset(base + i, 68719476736)), l2],
               w3: Eq[read(l2)(offset(base + i, 16777216)), l3],
               wl: Eq[read(l3)(offset(base + i, 4096)), leaves(base + i)]) -> Eq[
    actual_walk(lambda b: lambda o: bound_prefix(read, leaves, base, span, table, counter,
                                                  cap, slots, fresh, n, b, o), root, base + i), span
]:
    key = base + i
    first = offset(key, 68719476736)
    second = offset(key, 16777216)
    third = offset(key, 4096)
    head = radix_projection(read, leaves, base, span, table, counter, cap, slots, fresh, n,
                            root, first, root_table, root_count)
    middle = radix_projection(read, leaves, base, span, table, counter, cap, slots, fresh, n,
                              l2, second, l2_table, l2_count)
    tail = radix_projection(read, leaves, base, span, table, counter, cap, slots, fresh, n,
                            l3, third, l3_table, l3_count)
    leaf = radix_projection(read, leaves, base, span, table, counter, cap, slots, fresh, n,
                            leaves(key), offset(key, 1), leaf_table, leaf_count)
    root_same = prefix_preserves_node(read, leaves, base, span, n, root, first, root_apart, bounded)
    l2_same = prefix_preserves_node(read, leaves, base, span, n, l2, second, l2_apart, bounded)
    l3_same = prefix_preserves_node(read, leaves, base, span, n, l3, third, l3_apart, bounded)
    return published_path(
        lambda b: lambda o: bound_prefix(read, leaves, base, span, table, counter,
                                         cap, slots, fresh, n, b, o),
        root, key, l2, l3, leaves(key), span, root_live, l2_live, l3_live, leaf_live,
        trans(head, trans(root_same, w2)), trans(middle, trans(l2_same, w3)),
        trans(tail, trans(l3_same, wl)), trans(leaf, prefix_hit(read, leaves, base, span, n, i, inside, bounded)))
