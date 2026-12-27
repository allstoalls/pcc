"""An import of a module that has run gives what sys.modules has.

``py_compiled_module_import_by_name`` answers most imports from its first
question: the program has the module, its code has run, and no finder is asked
for the name, or the module's spec says that importlib is not running it. ``same_import``: when it answers, the import that it stands for
gives the same entry of sys.modules. When it does not, nothing has happened
and that import goes on. ``import_known_source.py`` has both as the runtime has them.
"""
from __future__ import annotations

from pcc.proof.import_known_source import Entry, Import, Missing, Module, NoneThere, Same, quick, whole
from pcc.proof.orders import not_both
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Pi


def answered(given: Import) -> Bool:
    match given:
        case Same():
            return True
        case _:
            return False


def same_import(
    alone: Bool, linked: Bool, complete: Bool, component: Bool, started: Bool, support: Bool, settled: Bool, owned: Bool, running: Bool, entry: Entry,
    quiet: Pi[Eq[settled, True], lambda _: Eq[running, False]],
    yes: Eq[answered(quick(alone, linked, complete, component, started, support, settled, entry)), True],
) -> Eq[quick(alone, linked, complete, component, started, support, settled, entry), whole(linked, complete, component, started, support, owned, running, entry)]:
    """``quiet``: what the quick look reads in the module's spec is what the import reads there, by ``same_answer`` of ``attr_load.py``."""
    match entry:
        case Module():
            match linked, complete, alone:
                case (True, True, True):
                    match support, started, component:
                        case (True, _, _):
                            match started:
                                case True:
                                    return Refl()
                                case False:
                                    return Refl()
                        case (False, False, True):
                            return Refl()
                        case (False, False, False):
                            return Refl()
                        case (False, True, _):
                            match settled:
                                case True:
                                    match quiet(Refl()):
                                        case Refl():
                                            return Refl()
                                case False:
                                    return not_both(False, yes, Refl())
                case (False, _, _):
                    return not_both(False, yes, Refl())
                case (True, False, _):
                    return not_both(False, yes, Refl())
                case (True, True, False):
                    return not_both(False, yes, Refl())
        case _:
            match linked, complete, alone:
                case (True, True, True):
                    return not_both(False, yes, Refl())
                case (False, _, _):
                    return not_both(False, yes, Refl())
                case (True, False, _):
                    return not_both(False, yes, Refl())
                case (True, True, False):
                    return not_both(False, yes, Refl())
