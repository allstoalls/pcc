"""An import of a module that has run gives what sys.modules has.

``py_compiled_module_import_by_name`` answers most imports from its first
question: the program has the module, its code has run, and no finder is asked
for the name. ``same_import``: when it answers, the import that it stands for
gives the same entry of sys.modules. When it does not, nothing has happened
and that import goes on. ``import_known_source.py`` has both as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.import_known_source import Entry, Import, Missing, Module, NoneThere, Same, quick, whole
from pcc.proof.orders import not_both
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool


def answered(given: Import) -> Bool:
    match given:
        case Same():
            return True
        case _:
            return False


def same_import(
    alone: Bool, linked: Bool, complete: Bool, component: Bool, started: Bool, support: Bool, entry: Entry,
    yes: Eq[answered(quick(alone, linked, complete, component, started, support, entry)), True],
) -> Eq[quick(alone, linked, complete, component, started, support, entry), whole(linked, complete, component, started, support, entry)]:
    match entry:
        case Module():
            if linked:
                if complete:
                    if alone:
                        if support:
                            if started:
                                return Refl()
                            return Refl()
                        if started:
                            return not_both(False, yes, Refl())
                        if component:
                            return Refl()
                        return Refl()
                    return not_both(False, yes, Refl())
                return not_both(False, yes, Refl())
            return not_both(False, yes, Refl())
        case _:
            if linked:
                if complete:
                    if alone:
                        if support:
                            if started:
                                return not_both(False, yes, Refl())
                            return not_both(False, yes, Refl())
                        if started:
                            return not_both(False, yes, Refl())
                        return not_both(False, yes, Refl())
                    return not_both(False, yes, Refl())
                return not_both(False, yes, Refl())
            return not_both(False, yes, Refl())
