"""What the disposal does to the counts, seen from the model.

``dead`` are the objects that the verdict left unmarked, ``freed`` the ones
that the loop frees: all of them but the classes. The model clears the owned
references of the dead, retires the freed objects and gives up the holds. The
source takes the same counts away in its own order, one at a time.
"""
from __future__ import annotations


from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true, zero_add
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import Edge, First, Later, Member, Ref, inside, into, tally
from pcc.proof.collector_clear import drop, head_false, kids_alive, kids_dead, kids_of, live_counts, refs_append, refs_to, rest_false
from pcc.proof.collector_payment import into_join
from pcc.proof.collector_recheck import counted_edge, graph_edge, not_zero, own_edge
from pcc.proof.collector_refinement import look, otherwise, branch, true_is_false
from pcc.proof.collector_verdict import from_object, graph, join, listed
from pcc.proof.collector_yard import every
from pcc.proof.heap_safety import Good, Heap, Sound, State, cancel_counted, released, retire, retire_good
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, impossible, linear


def left_with(dead: Fn[Nat, Bool], bases: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]], u: Nat) -> List[Nat]:
    """What an object refers to after the clearing."""
    return bases(u) if dead(u) else refs(u)


def left_of(freed: Fn[Nat, Bool], items: List[Maybe[Nat]]) -> List[Nat]:
    """The members that the loop keeps."""
    match items:
        case Nil():
            return Nil()
        case Cons(Nothing(), rest):
            return left_of(freed, rest)
        case Cons(Just(u), rest):
            return left_of(freed, rest) if freed(u) else Cons(u, left_of(freed, rest))


def Split(refs: Fn[Nat, List[Nat]], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]]) -> Type:
    """The references of an object are its owned slots and its base references."""
    return Pi[Nat, lambda u: Pi[Nat, lambda v: Eq[into(from_object(u, refs(u)), v), refs_to(v, owned(u)) + refs_to(v, bases(u))]]]


# -- the references that are left --------------------------------------------

def turn_around(a: Nat, b: Nat) -> Eq[a == b, b == a]:
    match look(a == b), look(b == a):
        case (Inl(yes), Inl(other)):
            return trans(yes, sym(other))
        case (Inr(no), Inr(other)):
            return trans(no, sym(other))
        case (Inl(yes), Inr(no)):
            return absurd(true_is_false(b == a, nat_eq_of_eq(b, a, sym(nat_eq_true(a, b, yes))), no))
        case (Inr(no), Inl(yes)):
            return absurd(true_is_false(a == b, nat_eq_of_eq(a, b, sym(nat_eq_true(b, a, yes))), no))


def tally_eq(a: Bool, b: Bool, n: Nat, k: Nat, e: Eq[a, b], f: Eq[n, k]) -> Eq[tally(a, n), tally(b, k)]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def into_object(u: Nat, xs: List[Nat], v: Nat) -> Eq[into(from_object(u, xs), v), refs_to(v, xs)]:
    match xs:
        case Nil():
            return Refl()
        case Cons(c, rest):
            return tally_eq(c == v, v == c, into(from_object(u, rest), v), refs_to(v, rest), turn_around(c, v), into_object(u, rest, v))


def add_parts(a: Nat, b: Nat, c: Nat, x: Nat, y: Nat, z: Nat, w: Nat, t: Nat, e: Eq[t, a + b], f: Eq[a, x + y], g: Eq[b, z + w], h: Eq[
    c, y + z
]) -> Eq[t, c + (x + w)]:
    return linear(e, f, g, h)


def add_same(a: Nat, b: Nat, z: Nat, w: Nat, t: Nat, c: Nat, e: Eq[t, a + b], g: Eq[b, z + w], h: Eq[c, a + z]) -> Eq[t, c + w]:
    return linear(e, g, h)


def took(dead: Fn[Nat, Bool], bases: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]], u: Nat, yes: Eq[dead(u), True]) -> Eq[
    left_with(dead, bases, refs, u), bases(u)
]:
    return branch(yes, Refl())


def kept_all(dead: Fn[Nat, Bool], bases: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]], u: Nat, no: Eq[dead(u), False]) -> Eq[
    left_with(dead, bases, refs, u), refs(u)
]:
    return otherwise(no, Refl())


def sum_same(a: Nat, b: Nat, c: Nat, d: Nat, e: Eq[a, b], f: Eq[c, d]) -> Eq[a + c, b + d]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def cleared_graph(
    dead: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]],
    others: List[Edge], split: Split(refs, owned, bases), v: Nat,
) -> Eq[
    into(graph(refs, items, others), v),
    into(graph(lambda u: left_with(dead, bases, refs, u), items, others), v) + refs_to(v, kids_of(dead, owned, items)),
]:
    """The clearing takes exactly the owned references of the dead away."""
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(), rest):
            return cleared_graph(dead, refs, owned, bases, rest, others, split, v)
        case Cons(Just(u), rest):
            match look(dead(u)):
                case Inl(yes):
                    return trans(
                        add_parts(
                            into(from_object(u, refs(u)), v), into(graph(refs, rest, others), v),
                            into(join(from_object(u, bases(u)), graph(lambda u: left_with(dead, bases, refs, u), rest, others)), v),
                            refs_to(v, owned(u)), refs_to(v, bases(u)),
                            into(graph(lambda u: left_with(dead, bases, refs, u), rest, others), v),
                            refs_to(v, kids_of(dead, owned, rest)),
                            into(join(from_object(u, refs(u)), graph(refs, rest, others)), v),
                            into_join(from_object(u, refs(u)), graph(refs, rest, others), v), split(u)(v),
                            cleared_graph(dead, refs, owned, bases, rest, others, split, v),
                            trans(
                                into_join(from_object(u, bases(u)), graph(lambda u: left_with(dead, bases, refs, u), rest, others), v),
                                cong(lambda n: n + into(graph(lambda u: left_with(dead, bases, refs, u), rest, others), v), into_object(
                                    u, bases(u), v
                                )),
                            ),
                        ),
                        sym(sum_same(
                            into(graph(lambda u: left_with(dead, bases, refs, u), Cons(Just(u), rest), others), v),
                            into(join(from_object(u, bases(u)), graph(lambda u: left_with(dead, bases, refs, u), rest, others)), v),
                            refs_to(v, kids_of(dead, owned, Cons(Just(u), rest))),
                            refs_to(v, owned(u)) + refs_to(v, kids_of(dead, owned, rest)),
                            cong(lambda xs: into(join(from_object(u, xs), graph(lambda u: left_with(dead, bases, refs, u), rest, others)), v), took(
                                dead, bases, refs, u, yes
                            )),
                            trans(cong(lambda ks: refs_to(v, ks), kids_dead(dead, owned, u, rest, yes)), refs_append(
                                v, owned(u), kids_of(dead, owned, rest)
                            )),
                        )),
                    )
                case Inr(no):
                    return trans(
                        add_same(
                            into(from_object(u, refs(u)), v), into(graph(refs, rest, others), v),
                            into(graph(lambda u: left_with(dead, bases, refs, u), rest, others), v),
                            refs_to(v, kids_of(dead, owned, rest)),
                            into(join(from_object(u, refs(u)), graph(refs, rest, others)), v),
                            into(join(from_object(u, refs(u)), graph(lambda u: left_with(dead, bases, refs, u), rest, others)), v),
                            into_join(from_object(u, refs(u)), graph(refs, rest, others), v),
                            cleared_graph(dead, refs, owned, bases, rest, others, split, v),
                            into_join(from_object(u, refs(u)), graph(lambda u: left_with(dead, bases, refs, u), rest, others), v),
                        ),
                        sym(sum_same(
                            into(graph(lambda u: left_with(dead, bases, refs, u), Cons(Just(u), rest), others), v),
                            into(join(from_object(u, refs(u)), graph(lambda u: left_with(dead, bases, refs, u), rest, others)), v),
                            refs_to(v, kids_of(dead, owned, Cons(Just(u), rest))), refs_to(v, kids_of(dead, owned, rest)),
                            cong(lambda xs: into(join(from_object(u, xs), graph(lambda u: left_with(dead, bases, refs, u), rest, others)), v), kept_all(
                                dead, bases, refs, u, no
                            )),
                            cong(lambda ks: refs_to(v, ks), kids_alive(dead, owned, u, rest, no)),
                        )),
                    )


# -- the references of the freed objects -------------------------------------

def tally_plus(b: Bool, n: Nat, m: Nat) -> Eq[tally(b, n + m), tally(b, n) + m]:
    match b:
        case True:
            return linear()
        case False:
            return Refl()


def inside_all(d: Fn[Nat, Bool], u: Nat, xs: List[Nat], more: List[Edge], v: Nat, n: Nat, e: Eq[d(u), True], rest: Eq[
    inside(d, more, v), n
]) -> Eq[inside(d, join(from_object(u, xs), more), v), refs_to(v, xs) + n]:
    match xs:
        case Nil():
            return trans(rest, sym(zero_add(n)))
        case Cons(c, later):
            return trans(
                tally_eq(
                    d(u) and c == v, v == c, inside(d, join(from_object(u, later), more), v), refs_to(v, later) + n,
                    trans(cong(lambda b: b and c == v, e), turn_around(c, v)), inside_all(d, u, later, more, v, n, e, rest),
                ),
                tally_plus(v == c, refs_to(v, later), n),
            )


def inside_none(d: Fn[Nat, Bool], u: Nat, xs: List[Nat], more: List[Edge], v: Nat, n: Nat, e: Eq[d(u), False], rest: Eq[
    inside(d, more, v), n
]) -> Eq[inside(d, join(from_object(u, xs), more), v), n]:
    match xs:
        case Nil():
            return rest
        case Cons(c, later):
            return trans(
                cong(lambda b: tally(b and c == v, inside(d, join(from_object(u, later), more), v)), e),
                inside_none(d, u, later, more, v, n, e, rest),
            )


def no_more(n: Nat, no: Eq[1 <= n, False]) -> Eq[n, 0]:
    match n:
        case 0:
            return Refl()
        case _:
            return impossible(no)


def tally_grows(a: Bool, b: Bool, hit: Bool, n: Nat, m: Nat, less: Fn[Eq[a, True], Eq[b, True]], e: Eq[n <= m, True]) -> Eq[
    tally(a and hit, n) <= tally(b and hit, m), True
]:
    match a, b, hit:
        case (True, True, True):
            return linear(e)
        case (True, True, False):
            return e
        case (True, False, _):
            return absurd(true_is_false(False, less(Refl()), Refl()))
        case (False, True, True):
            return linear(e)
        case (False, True, False):
            return e
        case (False, False, _):
            return e


def inside_grows(d: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], v: Nat, less: Pi[Nat, lambda u: Fn[
    Eq[d(u), True], Eq[batch(u), True]
]]) -> Eq[inside(d, edges, v) <= inside(batch, edges, v), True]:
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            return tally_grows(
                d(s), batch(s), t == v, inside(d, rest, v), inside(batch, rest, v), less(s), inside_grows(d, batch, rest, v, less)
            )


def inside_fewer(d: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], v: Nat, less: Pi[Nat, lambda u: Fn[
    Eq[d(u), True], Eq[batch(u), True]
]], none: Eq[inside(batch, edges, v), 0]) -> Eq[inside(d, edges, v), 0]:
    match look(1 <= inside(d, edges, v)):
        case Inr(no):
            return no_more(inside(d, edges, v), no)
        case Inl(some):
            return linear(some, inside_grows(d, batch, edges, v, less), none)


def freed_graph(
    dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]],
    others: List[Edge], less: Pi[Nat, lambda u: Fn[Eq[freed(u), True], Eq[dead(u), True]]], v: Nat, none: Eq[inside(freed, others, v), 0],
) -> Eq[inside(freed, graph(lambda u: left_with(dead, bases, refs, u), items, others), v), refs_to(v, kids_of(freed, bases, items))]:
    """After the clearing the freed objects have only their base references."""
    match items:
        case Nil():
            return none
        case Cons(Nothing(), rest):
            return freed_graph(dead, freed, refs, bases, rest, others, less, v, none)
        case Cons(Just(u), rest):
            match look(freed(u)):
                case Inl(yes):
                    return trans(
                        inside_all(
                            freed, u, left_with(dead, bases, refs, u), graph(lambda u: left_with(dead, bases, refs, u), rest, others), v,
                            refs_to(v, kids_of(freed, bases, rest)), yes, freed_graph(dead, freed, refs, bases, rest, others, less, v, none),
                        ),
                        trans(
                            cong(lambda xs: refs_to(v, xs) + refs_to(v, kids_of(freed, bases, rest)), took(dead, bases, refs, u, less(u)(yes))),
                            trans(sym(refs_append(v, bases(u), kids_of(freed, bases, rest))), cong(
                                lambda ks: refs_to(v, ks), sym(kids_dead(freed, bases, u, rest, yes))
                            )),
                        ),
                    )
                case Inr(no):
                    return trans(
                        inside_none(
                            freed, u, left_with(dead, bases, refs, u), graph(lambda u: left_with(dead, bases, refs, u), rest, others), v,
                            refs_to(v, kids_of(freed, bases, rest)), no, freed_graph(dead, freed, refs, bases, rest, others, less, v, none),
                        ),
                        cong(lambda ks: refs_to(v, ks), sym(kids_alive(freed, bases, u, rest, no))),
                    )


# -- the cleared heap is sound -----------------------------------------------

def put_first(u: Nat, xs: List[Nat], more: List[Edge], v: Nat, m: Member[v, xs]) -> Member[Ref(u, v), join(from_object(u, xs), more)]:
    match xs, m:
        case (Cons(_, _), First()):
            return First()
        case (Cons(_, rest), Later(below)):
            return Later(put_first(u, rest, more, v, below))


def put_later(u: Nat, xs: List[Nat], more: List[Edge], e: Edge, m: Member[e, more]) -> Member[e, join(from_object(u, xs), more)]:
    match xs:
        case Nil():
            return m
        case Cons(_, rest):
            return Later(put_later(u, rest, more, e, m))


def put_source(refs: Fn[Nat, List[Nat]], u: Nat, s: Nat, v: Nat, more: List[Edge], same: Eq[s, u], m: Member[v, refs(u)]) -> Member[
    Ref(s, v), join(from_object(u, refs(u)), more)
]:
    match same:
        case Refl():
            return put_first(u, refs(u), more, v, m)


def Fewer(less: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]]) -> Type:
    return Pi[Nat, lambda u: Pi[Nat, lambda v: Fn[Member[v, less(u)], Member[v, refs(u)]]]]


def still_edge(
    less: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge], fewer: Fewer(less, refs), s: Nat,
    v: Nat, m: Member[Ref(s, v), graph(less, items, others)],
) -> Member[Ref(s, v), graph(refs, items, others)]:
    """The clearing adds no reference."""
    match items:
        case Nil():
            return m
        case Cons(Nothing(), rest):
            return still_edge(less, refs, rest, others, fewer, s, v, m)
        case Cons(Just(u), rest):
            match own_edge(u, less(u), graph(less, rest, others), s, v, m):
                case Inl(Both(same, here)):
                    return put_source(refs, u, s, v, graph(refs, rest, others), same, fewer(u)(v)(here))
                case Inr(below):
                    return put_later(
                        u, refs(u), graph(refs, rest, others), Ref(s, v), still_edge(less, refs, rest, others, fewer, s, v, below)
                    )


def either_left(b: Bool, xs: List[Nat], ys: List[Nat], v: Nat, fewer: Fn[Member[v, xs], Member[v, ys]], m: Member[v, xs if b else ys]) -> Member[
    v, ys
]:
    match b:
        case True:
            return fewer(m)
        case False:
            return m


def fewer_left(dead: Fn[Nat, Bool], bases: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]], fewer: Fewer(bases, refs)) -> Fewer(
    lambda u: left_with(dead, bases, refs, u), refs
):
    return lambda u: lambda v: lambda m: either_left(dead(u), bases(u), refs(u), v, fewer(u)(v), m)


def into_parts(o: Nat, n: Nat, a: Nat, k: Nat, h: Bool, e: Eq[n, a + k]) -> Eq[counted(o, n, h), counted(o + a, k, h)]:
    match h:
        case True:
            return linear(e)
        case False:
            return linear(e)


def paid_off(c: Nat, o: Nat, n: Nat, a: Nat, k: Nat, h: Bool, exact: Eq[c, counted(o, n, h)], e: Eq[n, a + k]) -> Eq[
    monus(c, k), counted(o, a, h)
]:
    return trans(cong(lambda x: monus(x, k), trans(exact, into_parts(o, n, a, k, h, e))), cancel_counted(o + a, k, h))


def Cleared(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], dead: Fn[Nat, Bool],
    refs: Fn[Nat, List[Nat]], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge],
) -> Heap:
    """The heap after the owned references of the dead objects are gone."""
    return State(
        live, owners, lambda v: monus(counts(v), refs_to(v, kids_of(dead, owned, items))), held, rooted,
        graph(lambda u: left_with(dead, bases, refs, u), items, others),
    )


def cleared_good(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], dead: Fn[Nat, Bool],
    refs: Fn[Nat, List[Nat]], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge],
    good: Sound[State(live, owners, counts, held, rooted, graph(refs, items, others))], split: Split(refs, owned, bases),
    fewer: Fewer(bases, refs),
) -> Sound[Cleared(live, owners, counts, held, rooted, dead, refs, owned, bases, items, others)]:
    match good:
        case Good(exact, sources, targets, named, borrowed, holds):
            return Good(
                lambda v: paid_off(
                    counts(v), owners(v), into(graph(refs, items, others), v),
                    into(graph(lambda u: left_with(dead, bases, refs, u), items, others), v), refs_to(v, kids_of(dead, owned, items)),
                    held(v), exact(v), cleared_graph(dead, refs, owned, bases, items, others, split, v),
                ),
                lambda s: lambda v: lambda m: sources(s)(v)(still_edge(
                    lambda u: left_with(dead, bases, refs, u), refs, items, others, fewer_left(dead, bases, refs, fewer), s, v, m
                )),
                lambda s: lambda v: lambda m: targets(s)(v)(still_edge(
                    lambda u: left_with(dead, bases, refs, u), refs, items, others, fewer_left(dead, bases, refs, fewer), s, v, m
                )),
                named, borrowed, holds,
            )


def Spares(bases: Fn[Nat, List[Nat]], freed: Fn[Nat, Bool]) -> Type:
    """A base reference names a class, and the loop frees no class."""
    return Pi[Nat, lambda u: Pi[Nat, lambda v: Fn[Member[v, bases(u)], Eq[freed(v), False]]]]


def not_left(
    dead: Fn[Nat, Bool], bases: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]], freed: Fn[Nat, Bool], s: Nat, v: Nat, b: Bool,
    here: Eq[dead(s), b], source: Eq[dead(s), True], spares: Spares(bases, freed), gone: Eq[freed(v), True],
    m: Member[v, bases(s) if b else refs(s)],
) -> Empty:
    match b:
        case True:
            return true_is_false(freed(v), gone, spares(s)(v)(m))
        case False:
            return true_is_false(dead(s), source, here)


def nobody_names(
    dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]],
    others: List[Edge], less: Pi[Nat, lambda u: Fn[Eq[freed(u), True], Eq[dead(u), True]]],
    chosen: Pi[Nat, lambda u: Fn[Eq[dead(u), True], Eq[listed(u, items), True]]],
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, items), others, v), 0]], fewer: Fewer(bases, refs), spares: Spares(bases, freed),
    closed: Pi[Nat, lambda s: Pi[Nat, lambda v: Fn[Member[Ref(s, v), graph(refs, items, others)], Eq[dead(v), True], Eq[dead(s), True]]]],
    s: Nat, v: Nat, m: Member[Ref(s, v), graph(lambda u: left_with(dead, bases, refs, u), items, others)], gone: Eq[freed(v), True],
) -> Empty:
    """After the clearing no reference names an object that the loop frees."""
    source = closed(s)(v)(still_edge(
        lambda u: left_with(dead, bases, refs, u), refs, items, others, fewer_left(dead, bases, refs, fewer), s, v, m
    ))(less(v)(gone))
    match graph_edge(lambda u: left_with(dead, bases, refs, u), items, others, s, v, m):
        case Inl(here):
            return not_left(dead, bases, refs, freed, s, v, dead(s), Refl(), source, spares, gone, here)
        case Inr(other):
            return not_zero(inside(lambda u: listed(u, items), others, v), counted_edge(
                lambda u: listed(u, items), others, s, v, other, chosen(s)(source)
            ), none(v))


# -- the holds are given up --------------------------------------------------

def unheld(h: Heap) -> Heap:
    """Each held object loses the count of the collection."""
    return State(h.live, h.owners, lambda v: monus(h.counts(v), 1) if h.held(v) else h.counts(v), lambda _: False, h.rooted, h.edges)


def one_less(c: Nat, o: Nat, i: Nat, h: Bool, e: Eq[c, counted(o, i, h)]) -> Eq[monus(c, 1) if h else c, o + i]:
    match h:
        case True:
            return cong(lambda n: monus(n, 1), e)
        case False:
            return e


def impossible_hold(live: Bool, e: Eq[False, True]) -> Eq[live, True]:
    return absurd(true_is_false(False, e, Refl()))


def unheld_good(h: Heap, good: Sound[h]) -> Sound[unheld(h)]:
    match good:
        case Good(exact, sources, targets, named, borrowed, holds):
            return Good(
                lambda v: one_less(h.counts(v), h.owners(v), into(h.edges, v), h.held(v), exact(v)), sources, targets, named, borrowed,
                lambda v: lambda e: impossible_hold(h.live(v), e),
            )


# -- the counts of the source ------------------------------------------------

def Once(items: List[Maybe[Nat]]) -> Type:
    """No object is in the batch twice."""
    match items:
        case Nil():
            return Eq[True, True]
        case Cons(Nothing(), rest):
            return Once(rest)
        case Cons(Just(u), rest):
            return And[Eq[listed(u, rest), False], Once(rest)]


def freed_out(freed: Fn[Nat, Bool], u: Nat, rest: List[Maybe[Nat]], yes: Eq[freed(u), True]) -> Eq[
    left_of(freed, Cons(Just(u), rest)), left_of(freed, rest)
]:
    return branch(yes, Refl())


def stays_in(freed: Fn[Nat, Bool], u: Nat, rest: List[Maybe[Nat]], no: Eq[freed(u), False]) -> Eq[
    left_of(freed, Cons(Just(u), rest)), Cons(u, left_of(freed, rest))
]:
    return otherwise(no, Refl())


def not_listed(freed: Fn[Nat, Bool], items: List[Maybe[Nat]], v: Nat, no: Eq[listed(v, items), False]) -> Eq[
    refs_to(v, left_of(freed, items)), 0
]:
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(), rest):
            return not_listed(freed, rest, v, no)
        case Cons(Just(u), rest):
            match look(freed(u)):
                case Inl(yes):
                    return trans(
                        cong(lambda xs: refs_to(v, xs), freed_out(freed, u, rest, yes)),
                        not_listed(freed, rest, v, rest_false(v == u, listed(v, rest), no)),
                    )
                case Inr(stays):
                    return trans(
                        cong(lambda xs: refs_to(v, xs), stays_in(freed, u, rest, stays)),
                        trans(
                            cong(lambda b: tally(b, refs_to(v, left_of(freed, rest))), head_false(v == u, listed(v, rest), no)),
                            not_listed(freed, rest, v, rest_false(v == u, listed(v, rest), no)),
                        ),
                    )


def is_here(a: Bool, l: Bool, e: Eq[a, True]) -> Eq[1, 1 if a or l else 0]:
    match e:
        case Refl():
            return Refl()


def is_later(a: Bool, l: Bool, e: Eq[a, False]) -> Eq[1 if l else 0, 1 if a or l else 0]:
    match e:
        case Refl():
            return Refl()


def held_once(freed: Fn[Nat, Bool], items: List[Maybe[Nat]], v: Nat, once: Once(items), stays: Eq[freed(v), False]) -> Eq[
    refs_to(v, left_of(freed, items)), 1 if listed(v, items) else 0
]:
    """Each member that is not freed gives up its hold once."""
    match items, once:
        case (Nil(), _):
            return Refl()
        case (Cons(Nothing(), rest), _):
            return held_once(freed, rest, v, once, stays)
        case (Cons(Just(u), rest), Both(alone, more)):
            match look(v == u):
                case Inl(same):
                    return trans(
                        cong(lambda xs: refs_to(v, xs), stays_in(freed, u, rest, trans(cong(lambda x: freed(x), sym(nat_eq_true(
                            v, u, same
                        ))), stays))),
                        trans(
                            tally_eq(v == u, True, refs_to(v, left_of(freed, rest)), 0, same, not_listed(freed, rest, v, trans(
                                cong(lambda x: listed(x, rest), nat_eq_true(v, u, same)), alone
                            ))),
                            is_here(v == u, listed(v, rest), same),
                        ),
                    )
                case Inr(other):
                    match look(freed(u)):
                        case Inl(yes):
                            return trans(
                                cong(lambda xs: refs_to(v, xs), freed_out(freed, u, rest, yes)),
                                trans(held_once(freed, rest, v, more, stays), is_later(v == u, listed(v, rest), other)),
                            )
                        case Inr(no):
                            return trans(
                                cong(lambda xs: refs_to(v, xs), stays_in(freed, u, rest, no)),
                                trans(cong(lambda b: tally(b, refs_to(v, left_of(freed, rest))), other), trans(
                                    held_once(freed, rest, v, more, stays), is_later(v == u, listed(v, rest), other)
                                )),
                            )


def after_all(
    dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], counts: Fn[Nat, Nat], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]],
    items: List[Maybe[Nat]],
) -> Fn[Nat, Nat]:
    """The counts after the source cleared, freed and released."""
    return drop(lambda v: every(v), drop(lambda v: every(v), drop(
        freed, counts, kids_of(dead, owned, items)
    ), kids_of(freed, bases, items)), left_of(freed, items))


def Settle(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], rooted: Fn[Nat, Bool], dead: Fn[Nat, Bool], freed: Fn[Nat, Bool],
    refs: Fn[Nat, List[Nat]], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge],
) -> Heap:
    """The model's heap after the disposal."""
    return unheld(retire(
        Cleared(live, owners, counts, lambda v: listed(v, items), rooted, dead, refs, owned, bases, items, others), freed
    ))


def settled_good(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], rooted: Fn[Nat, Bool], dead: Fn[Nat, Bool], freed: Fn[Nat, Bool],
    refs: Fn[Nat, List[Nat]], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge],
    good: Sound[State(live, owners, counts, lambda v: listed(v, items), rooted, graph(refs, items, others))],
    split: Split(refs, owned, bases), fewer: Fewer(bases, refs), spares: Spares(bases, freed),
    less: Pi[Nat, lambda u: Fn[Eq[freed(u), True], Eq[dead(u), True]]],
    chosen: Pi[Nat, lambda u: Fn[Eq[dead(u), True], Eq[listed(u, items), True]]],
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, items), others, v), 0]],
    unowned: Pi[Nat, lambda v: Fn[Eq[dead(v), True], Eq[owners(v), 0]]],
    unrooted: Pi[Nat, lambda v: Fn[Eq[dead(v), True], Eq[rooted(v), False]]],
    closed: Pi[Nat, lambda s: Pi[Nat, lambda v: Fn[Member[Ref(s, v), graph(refs, items, others)], Eq[dead(v), True], Eq[dead(s), True]]]],
) -> Sound[Settle(live, owners, counts, rooted, dead, freed, refs, owned, bases, items, others)]:
    """Every count that is left is exact, and nothing names an object whose storage ended."""
    return unheld_good(
        retire(Cleared(live, owners, counts, lambda v: listed(v, items), rooted, dead, refs, owned, bases, items, others), freed),
        retire_good(
            Cleared(live, owners, counts, lambda v: listed(v, items), rooted, dead, refs, owned, bases, items, others), freed,
            cleared_good(live, owners, counts, lambda v: listed(v, items), rooted, dead, refs, owned, bases, items, others, good, split, fewer),
            lambda v: lambda gone: unowned(v)(less(v)(gone)), lambda v: lambda gone: unrooted(v)(less(v)(gone)),
            lambda s: lambda v: lambda m: lambda gone: absurd(nobody_names(
                dead, freed, refs, bases, items, others, less, chosen, none, fewer, spares, closed, s, v, m, gone
            )),
        ),
    )


def last_step(a: Nat, b: Nat, freed: Bool, held: Bool, e: Eq[a, b], no: Eq[freed, False]) -> Eq[
    monus(a, 1 if held else 0), monus(b, 1) if not freed and held else b
]:
    match e, no, held:
        case (Refl(), Refl(), True):
            return Refl()
        case (Refl(), Refl(), False):
            return Refl()


def lives_on(freed: Bool, c: Nat, n: Nat, m: Nat, e: Eq[n, m], no: Eq[freed, False]) -> Eq[monus(c, m), released(freed, c, n)]:
    match e, no:
        case (Refl(), Refl()):
            return Refl()


def settled_counts(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], rooted: Fn[Nat, Bool], dead: Fn[Nat, Bool], freed: Fn[Nat, Bool],
    refs: Fn[Nat, List[Nat]], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge],
    less: Pi[Nat, lambda u: Fn[Eq[freed(u), True], Eq[dead(u), True]]],
    chosen: Pi[Nat, lambda u: Fn[Eq[dead(u), True], Eq[listed(u, items), True]]],
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, items), others, v), 0]], once: Once(items), v: Nat, stays: Eq[freed(v), False],
) -> Eq[
    after_all(dead, freed, counts, owned, bases, items)(v),
    Settle(live, owners, counts, rooted, dead, freed, refs, owned, bases, items, others).counts(v),
]:
    """The source and the model give each object that stays the same count."""
    return trans(
        live_counts(lambda v: every(v), drop(lambda v: every(v), drop(
            freed, counts, kids_of(dead, owned, items)
        ), kids_of(freed, bases, items)), left_of(freed, items), v, Refl()),
        trans(
            cong(lambda n: monus(drop(lambda v: every(v), drop(
                freed, counts, kids_of(dead, owned, items)
            ), kids_of(freed, bases, items))(v), n), held_once(freed, items, v, once, stays)),
            last_step(
                drop(lambda v: every(v), drop(freed, counts, kids_of(dead, owned, items)), kids_of(freed, bases, items))(v),
                released(freed(v), monus(counts(v), refs_to(v, kids_of(dead, owned, items))), inside(
                    freed, graph(lambda u: left_with(dead, bases, refs, u), items, others), v
                )),
                freed(v), listed(v, items),
                trans(
                    live_counts(lambda v: every(v), drop(freed, counts, kids_of(dead, owned, items)), kids_of(freed, bases, items), v, Refl()),
                    trans(
                        cong(lambda n: monus(n, refs_to(v, kids_of(freed, bases, items))), live_counts(
                            freed, counts, kids_of(dead, owned, items), v, stays
                        )),
                        lives_on(
                            freed(v), monus(counts(v), refs_to(v, kids_of(dead, owned, items))),
                            inside(freed, graph(lambda u: left_with(dead, bases, refs, u), items, others), v),
                            refs_to(v, kids_of(freed, bases, items)),
                            freed_graph(dead, freed, refs, bases, items, others, less, v, inside_fewer(
                                freed, lambda u: listed(u, items), others, v, lambda u: lambda gone: chosen(u)(less(u)(gone)), none(v)
                            )),
                            stays,
                        ),
                    ),
                ),
                stays,
            ),
        ),
    )
