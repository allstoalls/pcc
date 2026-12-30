"""Ordered, nonduplicated terminal queue selection from directory edits."""
from __future__ import annotations
from pcc.proof.weak_directory_selection_source import remove,count,insert_after,select,restore_projection
from pcc.proof.lists import append,kept,kept_append,length
from pcc.proof.prelude import Eq,Refl,trans,cong,And,Both,sym,Inl,Inr
from pcc.proof.loops import known
from pcc.proof.runtime import impossible
from pcc.proof.runtime import Nat,Bool,Fn,Pi,linear,rewrite

def directory_or_fallback(main:list[Nat],late:list[Nat],bucket:list[Nat],enabled:Bool,test:Fn[Nat,Bool],
        exact:Eq[kept(bucket,test),kept(main,test)])->Eq[
        select(main,late,bucket,enabled,test),kept(append(late,main),test)]:
    match enabled:
        case False: return sym(kept_append(late,main,test))
        case True: return trans(cong(lambda rows:append(kept(late,test),rows),exact),
                                sym(kept_append(late,main,test)))

def crossing_basic_prefix(prefix:list[Nat],ref:Nat,suffix:list[Nat],test:Fn[Nat,Bool],
        silent:Eq[kept(prefix,test),[]])->Eq[
        kept(insert_after(prefix,ref,suffix),test),
        kept([ref,*append(prefix,suffix)],test)]:
    left:Eq[kept(insert_after(prefix,ref,suffix),test),kept([ref,*suffix],test)] = trans(kept_append(prefix,[ref,*suffix],test),
                 rewrite(silent,Refl()))
    right:Eq[kept(append(prefix,suffix),test),kept(suffix,test)] = trans(kept_append(prefix,suffix,test),rewrite(silent,Refl()))
    if test(ref):
        return trans(left,sym(cong(lambda tail:[ref,*tail],right)))
    return trans(left,sym(right))

def filter_remove(rows:list[Nat],ref:Nat,test:Fn[Nat,Bool])->Eq[
        kept(remove(rows,ref),test),remove(kept(rows,test),ref)]:
    match rows:
        case []: return Refl()
        case [first,*rest]:
            tail=filter_remove(rest,ref,test)
            match known(first==ref):
                case Inl(yes):
                    match known(test(first)):
                        case Inl(keep): return rewrite(keep,rewrite(yes,tail))
                        case Inr(skip): return rewrite(skip,rewrite(yes,tail))
                case Inr(no):
                    match known(test(first)):
                        case Inl(keep):
                            return rewrite(keep,rewrite(no,rewrite(keep,cong(lambda rows:[first,*rows],tail))))
                        case Inr(skip): return rewrite(skip,rewrite(no,rewrite(skip,tail)))


def unlink_projection(main:list[Nat],bucket:list[Nat],ref:Nat,test:Fn[Nat,Bool],
        same:Eq[kept(bucket,test),kept(main,test)])->Eq[
        kept(remove(bucket,ref),test),kept(remove(main,ref),test)]:
    return trans(filter_remove(bucket,ref,test),trans(cong(lambda rows:remove(rows,ref),same),
                 sym(filter_remove(main,ref,test))))


def restoration_filter(late:list[Nat],bucket:list[Nat],key:Fn[Nat,Bool],test:Fn[Nat,Bool],
        admissible:Pi[Nat,lambda ref:Fn[Eq[test(ref),True],Eq[key(ref),True]]])->Eq[
        kept(restore_projection(late,bucket,key),test),append(kept(late,test),kept(bucket,test))]:
    match late:
        case []: return Refl()
        case [ref,*rest]:
            tail=restoration_filter(rest,bucket,key,test,admissible)
            match known(test(ref)):
                case Inl(keep):
                    match known(key(ref)):
                        case Inl(yes):
                            return rewrite(yes,rewrite(keep,cong(lambda rows:[ref,*rows],tail)))
                        case Inr(no):
                            bad:Eq[True,False]=trans(sym(admissible(ref)(keep)),no)
                            return impossible(bad)
                case Inr(skip):
                    match known(key(ref)):
                        case Inl(yes): return rewrite(skip,rewrite(yes,rewrite(skip,tail)))
                        case Inr(no): return rewrite(skip,rewrite(no,tail))

def count_filter(rows:list[Nat],ref:Nat,test:Fn[Nat,Bool])->Eq[
        count(kept(rows,test),ref)<=count(rows,ref),True]:
    match rows:
        case []: return Refl()
        case [first,*rest]:
            tail=count_filter(rest,ref,test)
            match known(test(first)):
                case Inl(keep): return rewrite(keep,linear(tail))
                case Inr(skip): return rewrite(skip,linear(tail))

def queue_once(main:list[Nat],late:list[Nat],bucket:list[Nat],enabled:Bool,test:Fn[Nat,Bool],ref:Nat,
        exact:Eq[kept(bucket,test),kept(main,test)],
        distinct:Eq[count(append(late,main),ref)<=1,True])->Eq[
        count(select(main,late,bucket,enabled,test),ref)<=1,True]:
    filtered=count_filter(append(late,main),ref,test)
    selected=cong(lambda rows:count(rows,ref),directory_or_fallback(main,late,bucket,enabled,test,exact))
    return linear(filtered,distinct,selected)

def restore_preserves_projection(main:list[Nat],late:list[Nat],bucket:list[Nat],key:Fn[Nat,Bool],test:Fn[Nat,Bool],
        admissible:Pi[Nat,lambda ref:Fn[Eq[test(ref),True],Eq[key(ref),True]]],
        exact:Eq[kept(bucket,test),kept(main,test)])->Eq[
        kept(restore_projection(late,bucket,key),test),kept(append(late,main),test)]:
    return trans(restoration_filter(late,bucket,key,test,admissible),
        trans(cong(lambda rows:append(kept(late,test),rows),exact),
              sym(kept_append(late,main,test))))

def prepend_projection(main:list[Nat],bucket:list[Nat],ref:Nat,test:Fn[Nat,Bool],
        exact:Eq[kept(bucket,test),kept(main,test)])->Eq[
        kept([ref,*bucket],test),kept([ref,*main],test)]:
    match known(test(ref)):
        case Inl(yes): return rewrite(yes,cong(lambda rows:[ref,*rows],exact))
        case Inr(no): return rewrite(no,exact)

def when_disabled(main:list[Nat],late:list[Nat],bucket:list[Nat],test:Fn[Nat,Bool])->Eq[
        select(main,late,bucket,False,test),kept(append(late,main),test)]:
    return sym(kept_append(late,main,test))

def insert_keyed_projection(main:list[Nat],bucket:list[Nat],ref:Nat,key:Bool,test:Fn[Nat,Bool],
        admissible:Fn[Eq[test(ref),True],Eq[key,True]],
        exact:Eq[kept(bucket,test),kept(main,test)])->Eq[
        kept([ref,*bucket] if key else bucket,test),kept([ref,*main],test)]:
    match key:
        case True: return prepend_projection(main,bucket,ref,test,exact)
        case False:
            match known(test(ref)):
                case Inl(yes):
                    bad:Eq[False,True]=admissible(yes)
                    return impossible(bad)
                case Inr(no): return rewrite(no,exact)

def deferral_preserves_projection(main:list[Nat],late:list[Nat],bucket:list[Nat],ref:Nat,test:Fn[Nat,Bool],
        exact:Eq[kept(bucket,test),kept(main,test)])->Eq[
        select(remove(main,ref),append(late,[ref]),remove(bucket,ref),True,test),
        kept(append(append(late,[ref]),remove(main,ref)),test)]:
    return directory_or_fallback(remove(main,ref),append(late,[ref]),remove(bucket,ref),True,test,
        unlink_projection(main,bucket,ref,test,exact))

def matching_link_after_basic(main:list[Nat],prefix:list[Nat],suffix:list[Nat],ref:Nat,test:Fn[Nat,Bool],
        silent:Eq[kept(prefix,test),[]],
        exact:Eq[kept(append(prefix,suffix),test),kept(main,test)])->Eq[
        kept(insert_after(prefix,ref,suffix),test),kept([ref,*main],test)]:
    return trans(crossing_basic_prefix(prefix,ref,suffix,test,silent),
                 prepend_projection(main,append(prefix,suffix),ref,test,exact))
