"""Rust crates as whole programs: expansion, resolution, inference, MIR, instances and PCC's IR.

The modules follow the order of the work:

- `tokens`, `syntax`, `parser`: token trees and the syntax of Rust 2015 to 2024.
- `expansion`: configuration, `macro_rules!`, the built-in macros and derives.
- `names`: the modules of a crate, imports and paths.
- `types`, `items`, `traits`: types, the signatures of items, and the selection of implementations.
- `inference`, `bodies`: the types in the body of a function.
- `mir`, `lowering`, `matching`, `drops`: bodies as control flow with explicit destruction.
- `evaluation`: constant expressions, run on the MIR.
- `layout`, `instances`, `machine`, `codegen`: what the program needs of each generic item, and its code in PCC's IR.
- `packages`, `scripts`, `procedural`, `foreign`: Cargo's packages, build scripts, procedural macros and C in a package.
- `interfaces`: crates that describe Python's C interface take it from pcc's header.
- `builds`: programs and extension modules from all of it, with pcc's back end and linker.

Every function of the crate that is built is checked. In a dependency that holds only for what the program reaches.

There is no borrow checker: a program that `rustc` refuses for its lifetimes, borrows or moves is compiled all the same.
So what comes out is only as safe as the check that `rustc` made of the same sources elsewhere.
"""
