"""Core Scheme AST definitions and S-expression → AST conversion.

AST nodes are Python dataclasses inheriting from ``Expr``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# AST node definitions
# ---------------------------------------------------------------------------

class Expr:
    """Base class for all AST nodes."""
    pass


@dataclass
class IntLit(Expr):
    """Integer literal."""
    value: int


@dataclass
class BoolLit(Expr):
    """Boolean literal (#t / #f)."""
    value: bool


@dataclass
class Var(Expr):
    """Variable reference."""
    name: str


@dataclass
class Quote(Expr):
    """(quote datum) — the datum is kept as a Python value
    (int, bool, str, list, or ``[]`` for nil)."""
    datum: Any


@dataclass
class If(Expr):
    """(if test conseq alt)."""
    test: Expr
    conseq: Expr
    alt: Expr


@dataclass
class Lambda(Expr):
    """(lambda (param ...) body).

    *params* is a list of parameter names (str).
    *body* is a single :class:`Expr` (multiple body forms are wrapped
    in :class:`Begin` during conversion).
    """
    params: list[str]
    body: Expr


@dataclass
class App(Expr):
    """Function application (func arg ...)."""
    func: Expr
    args: list[Expr]


@dataclass
class Define(Expr):
    """(define name value).

    Function-form ``(define (f x) body)`` is desugared to
    ``Define(name, Lambda(params, body))`` during conversion.
    """
    name: str
    value: Expr


@dataclass
class LetRec(Expr):
    """(letrec ((var init) ...) body)."""
    bindings: list[tuple[str, Expr]]
    body: Expr


@dataclass
class Begin(Expr):
    """(begin expr ...)."""
    exprs: list[Expr]


@dataclass
class SetBang(Expr):
    """(set! name value)."""
    name: str
    value: Expr


# ---------------------------------------------------------------------------
# S-expression → AST conversion
# ---------------------------------------------------------------------------

class ASTBuildError(Exception):
    """Raised when an S-expression cannot be converted to AST."""

    def __init__(self, msg: str) -> None:
        super().__init__(msg)


def s_expr_to_ast(sexp: Any) -> Expr:
    """Convert a parsed S-expression into an AST node.

    The input *sexp* is a Python value returned by :func:`scheme_compiler.sexp.parse`
    or an element thereof: ``int``, ``bool``, ``str``, or ``list``.

    Returns an :class:`Expr` subclass.

    Raises :exc:`ASTBuildError` for malformed input.
    """
    # --- atoms ---------------------------------------------------------------
    # bool must be checked before int because bool is a subclass of int.
    if isinstance(sexp, bool):
        return BoolLit(sexp)
    if isinstance(sexp, int):
        return IntLit(sexp)
    if isinstance(sexp, str):
        return Var(sexp)

    # --- lists ---------------------------------------------------------------
    if isinstance(sexp, list):
        if len(sexp) == 0:
            raise ASTBuildError("Empty list () is not a valid expression")
        head = sexp[0]

        # The head must be a symbol naming the special form / function.
        if not isinstance(head, str):
            # e.g. ((lambda (x) x) 1) — head is a list, not a symbol.
            # This is a valid application: the function position is an expression.
            return _build_app(sexp)

        # ---- special forms --------------------------------------------------
        if head == 'quote':
            return _build_quote(sexp)
        elif head == 'if':
            return _build_if(sexp)
        elif head == 'lambda':
            return _build_lambda(sexp)
        elif head == 'define':
            return _build_define(sexp)
        elif head == 'letrec':
            return _build_letrec(sexp)
        elif head == 'begin':
            return _build_begin(sexp)
        elif head == 'set!':
            return _build_setbang(sexp)
        elif head == 'cond':
            return _build_cond(sexp)
        else:
            # Ordinary application
            return _build_app(sexp)

    raise ASTBuildError(f"Unexpected S-expression type: {type(sexp).__name__}")


# ---------------------------------------------------------------------------
# Special-form builders
# ---------------------------------------------------------------------------

def _build_quote(sexp: list) -> Quote:
    if len(sexp) != 2:
        raise ASTBuildError(
            f"quote requires exactly 1 argument, got {len(sexp) - 1}"
        )
    return Quote(sexp[1])


def _build_if(sexp: list) -> If:
    if len(sexp) != 4:
        raise ASTBuildError(
            f"if requires exactly 3 arguments (test, conseq, alt), "
            f"got {len(sexp) - 1}"
        )
    return If(
        test=s_expr_to_ast(sexp[1]),
        conseq=s_expr_to_ast(sexp[2]),
        alt=s_expr_to_ast(sexp[3]),
    )


def _build_lambda(sexp: list) -> Lambda:
    if len(sexp) < 3:
        raise ASTBuildError(
            f"lambda requires a parameter list and at least one body expression, "
            f"got {len(sexp) - 1} form(s)"
        )
    params_raw = sexp[1]
    if not isinstance(params_raw, list):
        raise ASTBuildError(
            f"lambda parameters must be a list, got {type(params_raw).__name__}"
        )
    # Validate that all params are symbols
    params: list[str] = []
    for p in params_raw:
        if not isinstance(p, str):
            raise ASTBuildError(
                f"lambda parameter must be a symbol, got {type(p).__name__}"
            )
        params.append(p)

    body_exprs = sexp[2:]
    if len(body_exprs) == 1:
        body = s_expr_to_ast(body_exprs[0])
    else:
        body = Begin([s_expr_to_ast(e) for e in body_exprs])
    return Lambda(params, body)


def _build_define(sexp: list) -> Define:
    # (define name value)  or  (define (name param ...) body ...)
    if len(sexp) < 2:
        raise ASTBuildError("define: missing name")

    first = sexp[1]
    if isinstance(first, list):
        # Function form: (define (name param ...) body ...)
        if len(first) == 0:
            raise ASTBuildError("define: function name is missing in (define () ...)")
        name = first[0]
        if not isinstance(name, str):
            raise ASTBuildError(
                f"define: function name must be a symbol, got {type(name).__name__}"
            )
        params = first[1:]
        for p in params:
            if not isinstance(p, str):
                raise ASTBuildError(
                    f"define: parameter must be a symbol, got {type(p).__name__}"
                )

        body_exprs = sexp[2:]
        if len(body_exprs) == 0:
            raise ASTBuildError(
                f"define: function form requires at least 1 body expression, "
                f"got 0"
            )
        if len(body_exprs) == 1:
            body = s_expr_to_ast(body_exprs[0])
        else:
            body = Begin([s_expr_to_ast(e) for e in body_exprs])

        return Define(name, Lambda(params, body))
    else:
        # Variable form: (define name value)
        if not isinstance(first, str):
            raise ASTBuildError(
                f"define: variable name must be a symbol, got {type(first).__name__}"
            )
        if len(sexp) != 3:
            raise ASTBuildError(
                f"define: variable form requires exactly 2 arguments, "
                f"got {len(sexp) - 1}"
            )
        return Define(first, s_expr_to_ast(sexp[2]))


def _build_letrec(sexp: list) -> LetRec:
    if len(sexp) < 3:
        raise ASTBuildError(
            f"letrec requires a binding list and at least one body expression, "
            f"got {len(sexp) - 1} form(s)"
        )

    bindings_raw = sexp[1]
    if not isinstance(bindings_raw, list):
        raise ASTBuildError(
            f"letrec bindings must be a list, got {type(bindings_raw).__name__}"
        )

    bindings: list[tuple[str, Expr]] = []
    for b in bindings_raw:
        if not isinstance(b, list) or len(b) != 2:
            raise ASTBuildError(
                f"letrec: each binding must be (name init), got {b!r}"
            )
        if not isinstance(b[0], str):
            raise ASTBuildError(
                f"letrec: binding name must be a symbol, got {type(b[0]).__name__}"
            )
        bindings.append((b[0], s_expr_to_ast(b[1])))

    body_exprs = sexp[2:]
    if len(body_exprs) == 1:
        body = s_expr_to_ast(body_exprs[0])
    else:
        body = Begin([s_expr_to_ast(e) for e in body_exprs])

    return LetRec(bindings, body)


def _build_begin(sexp: list) -> Begin:
    if len(sexp) < 2:
        raise ASTBuildError("begin requires at least 1 expression")
    return Begin([s_expr_to_ast(e) for e in sexp[1:]])


def _build_setbang(sexp: list) -> SetBang:
    if len(sexp) != 3:
        raise ASTBuildError(
            f"set! requires exactly 2 arguments (name, value), "
            f"got {len(sexp) - 1}"
        )
    name = sexp[1]
    if not isinstance(name, str):
        raise ASTBuildError(
            f"set!: variable name must be a symbol, got {type(name).__name__}"
        )
    return SetBang(name, s_expr_to_ast(sexp[2]))


def _build_cond(sexp: list) -> If:
    """Desugar (cond (p1 e1) (p2 e2) ... (else en)) into nested If."""
    clauses = sexp[1:]
    if len(clauses) == 0:
        raise ASTBuildError("cond requires at least one clause")

    # Build nested If from the inside out.
    result: Expr | None = None

    for clause in reversed(clauses):
        if not isinstance(clause, list) or len(clause) != 2:
            raise ASTBuildError(
                f"cond: each clause must be (test expr), got {clause!r}"
            )
        test_raw, expr_raw = clause[0], clause[1]

        if isinstance(test_raw, str) and test_raw == 'else':
            if result is not None:
                raise ASTBuildError("cond: else clause must be the last clause")
            result = s_expr_to_ast(expr_raw)
        else:
            alt = result if result is not None else BoolLit(False)
            result = If(
                test=s_expr_to_ast(test_raw),
                conseq=s_expr_to_ast(expr_raw),
                alt=alt,
            )

    assert result is not None
    return result  # type: ignore[return-value]


def _build_app(sexp: list) -> App:
    """Build an application from a list whose head may be any expression.

    Zero-argument applications like ``(f)`` are valid Scheme.
    """
    func = s_expr_to_ast(sexp[0])
    args = [s_expr_to_ast(e) for e in sexp[1:]]
    return App(func, args)
