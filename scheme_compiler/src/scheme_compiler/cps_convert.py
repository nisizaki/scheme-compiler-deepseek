"""CPS conversion with KLet for compound sub-expressions.

Transforms direct-style AST into CPS IR.  Every expression is compiled
relative to a named continuation.  Compound sub-expressions (if tests,
application function/args) are handled by binding their results to
fresh variables via KLet.
"""

from __future__ import annotations

from scheme_compiler.ast import (
    Expr, IntLit, BoolLit, Var, Quote,
    If, Lambda, App, Define, LetRec, Begin, SetBang,
)
from scheme_compiler.cps_ir import (
    KAtom, KVar, KLit, KQuote,
    KExpr, KAtomExpr, KIf, KApply, KPrim, KSetBang, KSeq, KLet, KFix, KHalt,
    KLambda, KCpsProgram,
)


class CpsConvertError(Exception):
    pass


_PRIMITIVES = {
    '+', '-', '*', '=', '<', 'cons', 'car', 'cdr',
    'null?', 'eq?', 'pair?', 'symbol?', 'number?',
    'set-car!', 'set-cdr!', 'apply', 'call/cc', '%define',
}


def convert_program(top_level: list[Expr]) -> KCpsProgram:
    return _Converter().convert(top_level)


class _Converter:
    def __init__(self):
        self._counter = 0

    def _fresh(self, prefix="t"):
        name = f"{prefix}{self._counter}"
        self._counter += 1
        return name

    def convert(self, top_level: list[Expr]) -> KCpsProgram:
        defs: list[tuple[str, KLambda | KAtom]] = []
        main: KExpr | None = None
        for i, ast in enumerate(top_level):
            if isinstance(ast, Define):
                defs.append(self._c_define(ast))
            elif isinstance(ast, LetRec):
                if main is not None:
                    raise CpsConvertError("Multiple letrec at top level")
                main = self._c_letrec(ast, "_halt")
            elif i == len(top_level) - 1:
                main = self._expr(ast, "_halt")
            else:
                raise CpsConvertError(
                    f"Non-define non-final: {type(ast).__name__}"
                )
        if main is None:
            main = KAtomExpr(KLit(False), KVar("_halt"))
        return KCpsProgram(defs=defs, main=main)

    def _c_define(self, ast: Define) -> tuple[str, KLambda | KAtom]:
        if isinstance(ast.value, Lambda):
            return (ast.name, self._c_lambda(ast.value))
        else:
            return (ast.name, self._to_atom(ast.value))

    # ================================================================
    # Expression → (atom is simple; otherwise KLet then atom)
    # ================================================================

    def _expr(self, ast: Expr, kont: str) -> KExpr:
        """Convert ast with continuation kont, returning a KExpr that
        applies kont to the result.  Uses KLet for compound sub-terms."""
        # Try atomic
        if isinstance(ast, (IntLit, BoolLit, Var, Quote)):
            return KAtomExpr(self._to_atom(ast), KVar(kont))

        # If: test may be compound → bind to fresh var
        if isinstance(ast, If):
            if isinstance(ast.test, (IntLit, BoolLit, Var, Quote)):
                test_a = self._to_atom(ast.test)
                c = self._expr(ast.conseq, kont)
                a = self._expr(ast.alt, kont)
                return KIf(test=test_a, conseq=c, alt=a)
            else:
                tv = self._fresh("t")
                return KLet(tv, self._expr(ast.test, tv),
                            KIf(test=KVar(tv),
                                conseq=self._expr(ast.conseq, kont),
                                alt=self._expr(ast.alt, kont)))

        # Begin → KSeq chain
        if isinstance(ast, Begin):
            return self._c_begin(ast.exprs, kont)

        # Set!
        if isinstance(ast, SetBang):
            if isinstance(ast.value, (IntLit, BoolLit, Var, Quote)):
                return KSetBang(var=ast.name,
                                value=self._to_atom(ast.value),
                                kont=KVar(kont))
            else:
                vv = self._fresh("v")
                return KLet(vv, self._expr(ast.value, vv),
                            KSetBang(var=ast.name, value=KVar(vv),
                                     kont=KVar(kont)))

        # App: function and args may be compound
        if isinstance(ast, App):
            return self._c_app(ast, kont)

        # Lambda (as expression)
        if isinstance(ast, Lambda):
            klam = self._c_lambda(ast)
            cv = self._fresh("clo")
            return KFix(bindings=[(cv, klam)],
                        body=KAtomExpr(KVar(cv), KVar(kont)))

        # LetRec
        if isinstance(ast, LetRec):
            return self._c_letrec(ast, kont)

        # Local define
        if isinstance(ast, Define):
            if isinstance(ast.value, Lambda):
                klam = self._c_lambda(ast.value)
                cv = self._fresh("clo")
                return KFix(
                    bindings=[(ast.name, klam)],
                    body=KAtomExpr(KVar(cv), KVar(kont)),
                )
            elif isinstance(ast.value, (IntLit, BoolLit, Var, Quote)):
                val_a = self._to_atom(ast.value)
                return KPrim(prim="%define",
                             args=[self._to_atom(Var(ast.name)), val_a],
                             kont=KVar(kont))
            else:
                vv = self._fresh("v")
                return KLet(vv, self._expr(ast.value, vv),
                            KPrim(prim="%define",
                                  args=[self._to_atom(Var(ast.name)), KVar(vv)],
                                  kont=KVar(kont)))

        raise CpsConvertError(f"Unknown AST: {type(ast).__name__}")

    def _c_app(self, ast: App, kont: str) -> KExpr:
        """Convert an application, using KLet for compound sub-terms."""
        # We need to CPS-convert: func, then each arg, then apply.
        # Build a KLet chain from right to left.
        args = ast.args
        # Build: let f = func_expr in
        #       let a1 = arg1 in ...
        #       apply/kprim(f, [a1..an], kont)
        all_terms = [ast.func] + list(args)
        param_names = [self._fresh("p") for _ in all_terms]

        # The innermost expression: apply
        f_var = KVar(param_names[0])
        arg_vars = [KVar(n) for n in param_names[1:]]

        # Check if func is a known primitive
        if isinstance(ast.func, Var) and ast.func.name in _PRIMITIVES:
            inner: KExpr = KPrim(prim=ast.func.name, args=arg_vars, kont=KVar(kont))
        else:
            inner = KApply(func=f_var, args=arg_vars, kont=KVar(kont))

        # Wrap with KLet from right to left
        result = inner
        for term, name in zip(reversed(all_terms), reversed(param_names)):
            result = KLet(name, self._expr(term, name), result)

        return result

    def _c_begin(self, exprs: list[Expr], kont: str) -> KExpr:
        assert len(exprs) >= 1
        result = self._expr(exprs[-1], kont)
        for e in reversed(exprs[:-1]):
            dummy = self._fresh("_")
            result = KLet(dummy, self._expr(e, dummy), result)
        return result

    # ================================================================
    # Atoms
    # ================================================================

    def _to_atom(self, ast: Expr) -> KAtom:
        if isinstance(ast, IntLit):
            return KLit(ast.value)
        if isinstance(ast, BoolLit):
            return KLit(ast.value)
        if isinstance(ast, Var):
            return KVar(ast.name)
        if isinstance(ast, Quote):
            return KQuote(ast.datum)
        raise CpsConvertError(f"Not an atom: {type(ast).__name__}")

    # ================================================================
    # Lambda
    # ================================================================

    def _c_lambda(self, ast: Lambda) -> KLambda:
        kp = self._fresh("k")
        return KLambda(params=ast.params, kont_param=kp,
                       body=self._expr(ast.body, kp))

    # ================================================================
    # LetRec
    # ================================================================

    def _c_letrec(self, ast: LetRec, kont: str) -> KExpr:
        bindings = []
        for name, val in ast.bindings:
            if isinstance(val, Lambda):
                bindings.append((name, self._c_lambda(val)))
            else:
                raise CpsConvertError("letrec bindings must be lambdas")
        return KFix(bindings=bindings, body=self._expr(ast.body, kont))
