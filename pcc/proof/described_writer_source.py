"""Projection of the two public retaining field transactions for v1 layouts.

Mode is the frozen container-mode word. The lone-success branch requires
the separately proved counts-alone word. The active worker admits only
atomic counts and container mode. The mode false path has the graph lease
and cannot admit this concurrent worker; counted v2 objects permanently
bar the worker before publication.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat

def store_route(container:Bool,alone:Bool,lone_success:Bool)->Nat:
    if alone and lone_success:
        return 0
    return 3 if container else 2

def conditional_route(container:Bool)->Nat:
    return 3 if container else 2

def worker_gate(atomic:Bool,container:Bool,threads:Bool)->Bool:
    return atomic and container and threads
