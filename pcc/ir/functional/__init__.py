"""One middle layer for languages built from functions, closures and data.

A frontend translates its checked program into the terms of `terms`. This
package turns them into PCC IR for every target of the self backend:
`lifting` gives local functions explicit parameters, `emission` places every
clone and drop of a managed value, `runtime` holds calls of unknown functions,
laziness and object layout. A tail call always releases the frame.

OCaml, Scheme, Haskell, Prolog and TypeScript lower through it. What a
language alone defines, such as its types or its evaluation order, is settled
before a term exists.
"""
from .emission import compile_program
from .terms import (
    Call, Capture, Closure, Delay, Direct, Field, Float, Force, Global, Hole, If, Int, Join, Jump, Lambda, Let, LetRec, Make,
    Primitive, Program, Raise, Special, Spread, Steps, Stop, Suspend, Switch, Text, Try, Var,
)
