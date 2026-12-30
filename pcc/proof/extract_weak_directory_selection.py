"""Bind the weak directory's callback-selection projection."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_terminal_weakref_custody import translate as custody

ROOT=Path(extract.RUNTIME)
PINS = {'_callback_can_run': '6dd067f9b9e0043a80bb21c92ec00817265b1f4e7672ad64fa86fb5029cf2419',
 '_clear_gc0_late_targets': 'b86f7bbec1ad2dce91508e4a523adbc1e72f528ae1602e105c9a2bef472a50aa',
 '_defer_weakref': 'fe3919286b8591643ee41f1103df08fb72b3c7342be6b17f3db5352fe080a681',
 '_gc0_clear_entries': '84e2807e57ff5d072d16c3da5ae7df1b9fd98bfb60fe5e1439cab95bf8af1ab9',
 '_gc0_clear_target': 'b1e111df42fc58f51f8522bbd670798f6fc2a9effb7d6022c34523db90496fe2',
 '_gc0_hold_entry_callbacks': 'af9fe8f6b6f37663cbae8bb0b61bed92a06b9d0b293605ae504ee5a39a0fe667',
 '_gc0_hold_target_callbacks': 'adc60448988a4d56e15c8e3e66946d4121d91cb44123e70a694a139c82545fa0',
 '_link_late': 'b3633a91001166596c3b6eda179d225340fcf9447ce6acabfaa33dfe2571b548',
 '_link_late_raw': '3d33952ea69a6987a9ae52efc32ef08f5f99dd2bd8cb7b4c379b9c796e012e65',
 '_link_main': '0d1b5c674334d948214131a3b9cb0753ed69c46fc7c325531e0864c740741938',
 '_link_main_raw': '25e8f4bceffdf7f7f51123dcb6b168b5e56b7cec3b69a14fea6f73ddc84c51a8',
 '_restore_late_refs': '1b018b6ce029f96e2a14e4231f7fa9b93deae303fab6405b63241464628e0ff4',
 '_retarget_weak': '24ec4bc8ee959edcd5848054f63d5aed553bccec9aa67978093efd8bc6e01278',
 '_target_directory_available': '139dbc077d9409bbddaed16388d31eb6dbf6b648920d588468914a2eae0c33eb',
 '_target_directory_disable_locked': '3cb52ac14532cb7367dded61ce5921eee5179d5750f6f63b1afe18811d69d2ee',
 '_target_directory_drop_locked': '76e864628f5b662dd25075349590455e37256c078ef2511c2d62b8c99863d62f',
 '_target_directory_head': 'd5f54c2d1989c7262785592010a83d150d0ac620af209c5de83905cf176b7c6c',
 '_target_directory_link_locked': '4569ee6c8a55135433815da52ef3cf503d197db4fbad04d28050ade20211e22d',
 '_target_directory_set_head_locked': '2a8a3d3a3771171b9df6191c7f97c9dcd1866c3479d8bd51cd4b39868082d3b5',
 '_target_directory_step_back_locked': '9c64551fcc3badf7c26beed49747b95c2eef2ab9871b48c71b8afcdba94e92bd',
 '_target_directory_unlink_locked': '1db1f72e523d2caea1bdd3d9e654dc0070c199ac065bb15e177eaa953d733b65',
 '_unlink': '8d0b2c32dcc544fdcad3ffdfa88de179f31265b09e9ca0f4bdd292417e112413',
 '_unlink_raw': '4112e0313b221af9e343724269123ce7987bcc772e08a776e511526795a7001b',
 '_weakref_create': 'c829d280a81b630ba470a72da40b933d014806f1d1a0d49b8edc69aea0655dfa',
 '_weakref_invalidate_gc0_target': 'f6c5add0bb36bb2bca23f6d8a068e0a75932ddee9da3ddb49a1dadcebfa81dc5',
 '_weakref_kind': 'c31bcb1ce475a6bfa5a5003d7dfef16550b6a96558ebaa5a5342597edda5ef1c',
 'py_weakref_clear_gc0_candidates': '9528e30a66799e3734005d90f8289349212e1b21d4b95f9f06b75ceca7f338d6'}
BINDINGS = {'_BASIC_PROXY': 'ecb7873e83f5fd537948613361ee8a266038c0b6d30b219f9ce7e471d4fb4076',
 '_BASIC_REF': '23cb4a33a26e0d151b9922e3f4a3f824c37498506523de9de859f9b6641f8ec0',
 '_DIR_NEXT': '24822ef3817cbe71fd4309fc0aa5a41c3fb1af37e2c4d61ed465747c4a6fa8a1',
 '_DIR_PREV': '64dbe5907563a95b68a19026022eac8f6a795e22307c17ff7633c01e6345a98e',
 '_DIR_REF': '514cabf4c6e7ab381134f19369d09821b72ba57fbc3916aa80b10a69b242f719',
 '_DIR_TARGET': '8460220f5dc2710c5a05437518bd67e7ee9d5302be4f5cd98a582f5c30a9ea07',
 '_OTHER_REF': '92e4d0a7f154c93cd5509af389a437fd5579399742e91c3bbc86719551249e46',
 '_WEAKREF_CALLBACK': '4e1187173c0d2656fa4d925ad6fd0cad5b45f373d16a77c45c09bba346fbad50',
 '_WEAKREF_NEXT': 'f31b1b80151a0cd31a6de6902ebb45c93f4a925afa7eb1c93face5e17101ec95',
 '_WEAKREF_PREV': 'ce9d7b8a8addfbb4a8991474662bca172385043a690510b97862429c2f29ba43',
 '_WEAKREF_TARGET': '76e928456ce665c63bd1c64016daff37e4b29f97ff33d1e27e6281847dad77de',
 'pcc_gc_index_py_find': 'df5e04f0e243e1c93d975741dec92263cb11a7b8292855cc92d7f581dc4305c0',
 'pcc_gc_index_py_find_slot': 'c2df50c22a9a59e386b4428fd305b6008f9a940dcd0029ce862ae24a24addd21',
 'pcc_gc_index_py_insert': 'f56a0001d9286f3279ec0bfe9a94b7631cd7447ff96376aa8e90ce8c0067f82a',
 'pcc_gc_index_py_remove': 'e83135d088d9480158e9eba08c1bc45ef863c21384da5dbe9eafd0ce7717218c',
 'pcc_py_gc_minor_graph_lock': 'e6c2a060bfaf7e125b8282f7bb03f6688b6aac34bf0fe260f53c4caa98819d23',
 'pcc_py_gc_minor_graph_unlock': 'c621f2d98f7695cc64bf4426fdf010d39dc31b0ec908a4b507c700c44282ce55'}

def translate(root=ROOT):
    custody(root)
    tree=ast.parse((Path(root)/"py_weakref.py").read_text())
    validate_bindings(tree,{name:("function",name) for name in PINS})
    for name,digest in PINS.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
            raise ValueError("unsupported weak directory source: "+name)
    for name,digest in BINDINGS.items():
        found=[x for x in tree.body if
            (isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in x.targets))
            or (isinstance(x,ast.AnnAssign) and isinstance(x.target,ast.Name) and x.target.id==name)]
        if len(found)!=1 or hashlib.sha256(normalized(found[0]).encode()).hexdigest()!=digest:
            raise ValueError("unsupported weak directory binding: "+name)
    return r'''
"""Logical identity streams at the terminal target-directory cut.

For a fixed dying target and stable callback admission, eligible is the
current target equality AND _callback_can_run. The raw bucket may retain
stale records after early clear; these fail current-target equality.
Only callback-free basic records can be crossed by step_back, so that
reordering leaves the ordered eligible projection unchanged. The main
and late linked lists are the fallback; indexed terminal processing takes
the late stream first and one target's filtered bucket second.

This projection models successful list/bucket edits with valid distinct
identities, exact hash lookups and valid reciprocal linked-list geometry.
It does not assert those low-level premises from arbitrary memory.
The disabled directory always takes the main-list fallback. Restore
prepends the late chain; each admitted entry is inserted oldest first.
"""
from __future__ import annotations
from pcc.proof.lists import append, kept
from pcc.proof.runtime import Nat, Bool, Fn

def remove(rows:list[Nat],ref:Nat)->list[Nat]:
    match rows:
        case []: return []
        case [first,*rest]:
            return remove(rest,ref) if first==ref else [first,*remove(rest,ref)]

def count(rows:list[Nat],ref:Nat)->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return (1 if first==ref else 0)+count(rest,ref)

def insert_after(prefix:list[Nat],ref:Nat,suffix:list[Nat])->list[Nat]:
    return append(prefix,[ref,*suffix])

def select(main:list[Nat],late:list[Nat],bucket:list[Nat],enabled:Bool,test:Fn[Nat,Bool])->list[Nat]:
    return append(kept(late,test),kept(bucket if enabled else main,test))

def restore_projection(late:list[Nat],bucket:list[Nat],key:Fn[Nat,Bool])->list[Nat]:
    match late:
        case []: return bucket
        case [ref,*rest]:
            old=restore_projection(rest,bucket,key)
            return [ref,*old] if key(ref) else old
'''

if __name__=='__main__':
    sys.stdout.write(translate())
