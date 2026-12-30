"""The two-argument entry binds the caller's dictionary twice.

The event sequence identifies the actual code, both namespaces, selected
builtins and fresh frame. A lookup, insertion or execution can observe the
entire prefix. The observable return of exec discards its expression value.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Fn, Nat


def general(code: Nat, globals_id: Nat, local: Nat, builtins_id: Nat, frame: Nat,
            missing: Bool) -> list[Nat]:
    locals_id = globals_id if local == 0 else local
    if missing:
        return [1, 2, 3, builtins_id, frame, code, globals_id, locals_id, 4, 5]
    return [1, 3, builtins_id, frame, code, globals_id, locals_id, 4, 5]


def direct(code: Nat, ns: Nat, builtins_id: Nat, frame: Nat, missing: Bool) -> list[Nat]:
    rest = [3, builtins_id, frame, code, ns, ns, 4, 5]
    if missing:
        return [1, 2, *rest]
    return [1, *rest]


def same_events(code: Nat, ns: Nat, selected: Nat, fresh: Nat, missing: Bool) -> Eq[
    direct(code, ns, selected, fresh, missing), general(code, ns, 0, selected, fresh, missing)
]:
    match missing:
        case True:
            return Refl()
        case False:
            return Refl()


def same_execution(code: Nat, ns: Nat, selected: Nat, fresh: Nat, missing: Bool,
                   execute: Fn[list[Nat], Nat]) -> Eq[
    execute(direct(code, ns, selected, fresh, missing)),
    execute(general(code, ns, 0, selected, fresh, missing))
]:
    return cong(execute, same_events(code, ns, selected, fresh, missing))


def fixed(run: Fn[list[Nat], list[Nat], Nat], positional: list[Nat], keywords: list[Nat],
          builtin: Bool) -> Nat:
    if builtin:
        match positional, keywords:
            case ([source, namespace], []):
                return run([source, namespace])([])
            case _:
                return run(positional)(keywords)
    return run(positional)(keywords)


def same_arguments(run: Fn[list[Nat], list[Nat], Nat], positional: list[Nat],
                   keywords: list[Nat], builtin: Bool) -> Eq[
    fixed(run, positional, keywords, builtin), run(positional)(keywords)
]:
    match builtin:
        case False:
            return Refl()
        case True:
            match positional:
                case []:
                    return Refl()
                case [_]:
                    return Refl()
                case [_, _]:
                    match keywords:
                        case []:
                            return Refl()
                        case [_, *_]:
                            return Refl()
                case [_, _, _, *_]:
                    return Refl()
