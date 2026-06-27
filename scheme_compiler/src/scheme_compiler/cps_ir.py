"""CPS (Continuation-Passing Style) intermediate representation — v2.

After CPS conversion every expression names its continuation explicitly.
Functions receive an extra continuation parameter and never "return" in
the C sense — they apply the continuation.

This IR is designed to be:
* Simple to generate C from (no anonymous lambdas for continuations)
* Natural for call/cc (the current continuation is just a parameter)
* Supports begin via KSeq without runtime closure allocation
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ============================================================================
# Atoms
# ============================================================================

class KAtom:
    """Base class for CPS atoms (simple values)."""
    pass


@dataclass
class KVar(KAtom):
    """Variable reference."""
    name: str


@dataclass
class KLit(KAtom):
    """Integer or boolean literal."""
    value: int | bool


@dataclass
class KQuote(KAtom):
    """Quoted datum."""
    datum: Any


# ============================================================================
# Expressions
# ============================================================================

class KExpr:
    """Base class for CPS expressions."""
    pass


@dataclass
class KAtomExpr(KExpr):
    """An atom used as an expression — applies *kont* to *atom*."""
    atom: KAtom
    kont: KAtom


@dataclass
class KIf(KExpr):
    """Branch on *test* (an atom)."""
    test: KAtom
    conseq: KExpr
    alt: KExpr


@dataclass
class KApply(KExpr):
    """Apply *func* to *args* with continuation *kont*."""
    func: KAtom
    args: list[KAtom]
    kont: KAtom


@dataclass
class KPrim(KExpr):
    """Call primitive *prim*, pass result to *kont*."""
    prim: str
    args: list[KAtom]
    kont: KAtom


@dataclass
class KSetBang(KExpr):
    """``(set! var value)`` then apply *kont* to ``SCM_NIL``."""
    var: str
    value: KAtom
    kont: KAtom


@dataclass
class KSeq(KExpr):
    """Evaluate *first* for effect, then *second*."""
    first: KExpr
    second: KExpr


@dataclass
class KLet(KExpr):
    """Evaluate *value* with a fresh continuation, bind result to
    *var*, then evaluate *body*."""
    var: str
    value: KExpr
    body: KExpr


@dataclass
class KFix(KExpr):
    """``letrec`` — mutually-recursive function bindings, then *body*."""
    bindings: list[tuple[str, KLambda]]
    body: KExpr


@dataclass
class KHalt(KExpr):
    """Final state: return *value* to the runtime."""
    value: KAtom


# ============================================================================
# Lambda
# ============================================================================

@dataclass
class KLambda:
    """CPS lambda: ``(lambda (param ... kont-param) body)``."""
    params: list[str]
    kont_param: str
    body: KExpr


# ============================================================================
# Top-level program
# ============================================================================

@dataclass
class KCpsProgram:
    """Top-level CPS program.

    *defs*: ``(name, value)`` pairs — value is KLambda or KAtom.
    *main*: the entry-point KExpr.  The outermost continuation is
    the implicit *halt continuation* (which prints and exits).
    """
    defs: list[tuple[str, KLambda | KAtom]]
    main: KExpr
