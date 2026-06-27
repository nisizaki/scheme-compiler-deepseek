"""Desugaring pass for the Scheme AST.

Transforms higher-level or redundant AST constructs into simpler,
canonical forms so that the code generator sees a minimal AST.

Transformations applied
------------------------
* ``(begin e)`` → ``e``  (single-expression begin reduced)
* Walk the whole tree so nested sugar is also simplified.

Many desugarings that are conceptually part of this step are already
performed during S-expression → AST conversion in :mod:`scheme_compiler.ast`:

* ``cond`` → nested ``if``
* ``(define (f x) body)`` → ``(define f (lambda (x) body))``
* ``(lambda (x) e1 e2)`` → ``(lambda (x) (begin e1 e2))``
* ``'datum`` → ``(quote datum)``  (handled by the S-expression parser)

This module therefore focuses on post-AST normalisation.
"""

from __future__ import annotations

from scheme_compiler.ast import (
    Expr,
    IntLit,
    BoolLit,
    Var,
    Quote,
    If,
    Lambda,
    App,
    Define,
    LetRec,
    Begin,
    SetBang,
)


def desugar(expr: Expr) -> Expr:
    """Recursively desugar *expr* and return the simplified AST.

    The only structural transformation is reducing a single-expression
    :class:`Begin` to its sole child.  All other node types are
    reconstructed with desugared children.
    """
    # --- atoms (no children) ------------------------------------------------
    if isinstance(expr, (IntLit, BoolLit, Var)):
        return expr

    # --- Quote (datum is a raw Python value, not an AST) --------------------
    if isinstance(expr, Quote):
        return expr

    # --- If -----------------------------------------------------------------
    if isinstance(expr, If):
        return If(
            test=desugar(expr.test),
            conseq=desugar(expr.conseq),
            alt=desugar(expr.alt),
        )

    # --- Lambda -------------------------------------------------------------
    if isinstance(expr, Lambda):
        return Lambda(
            params=expr.params,
            body=desugar(expr.body),
        )

    # --- App ----------------------------------------------------------------
    if isinstance(expr, App):
        return App(
            func=desugar(expr.func),
            args=[desugar(a) for a in expr.args],
        )

    # --- Define -------------------------------------------------------------
    if isinstance(expr, Define):
        return Define(
            name=expr.name,
            value=desugar(expr.value),
        )

    # --- LetRec -------------------------------------------------------------
    if isinstance(expr, LetRec):
        bindings = [(name, desugar(val)) for name, val in expr.bindings]
        return LetRec(
            bindings=bindings,
            body=desugar(expr.body),
        )

    # --- Begin --------------------------------------------------------------
    if isinstance(expr, Begin):
        exprs = [desugar(e) for e in expr.exprs]
        if len(exprs) == 1:
            return exprs[0]
        return Begin(exprs)

    # --- Set! ---------------------------------------------------------------
    if isinstance(expr, SetBang):
        return SetBang(
            name=expr.name,
            value=desugar(expr.value),
        )

    raise TypeError(f"Unknown AST node type: {type(expr).__name__}")
