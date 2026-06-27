"""Tests for scheme_compiler.desugar — AST desugaring pass."""

import pytest
from scheme_compiler.sexp import parse, parse_many
from scheme_compiler.ast import (
    s_expr_to_ast,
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
from scheme_compiler.desugar import desugar


# ============================================================================
# Atoms pass through
# ============================================================================

class TestAtomsPassThrough:
    def test_intlit(self):
        ast = IntLit(42)
        assert desugar(ast) == ast

    def test_boollit(self):
        ast = BoolLit(True)
        assert desugar(ast) == ast

    def test_var(self):
        ast = Var("x")
        assert desugar(ast) == ast

    def test_quote(self):
        ast = Quote([1, 2, 3])
        result = desugar(ast)
        assert isinstance(result, Quote)
        assert result.datum == [1, 2, 3]


# ============================================================================
# Begin simplification
# ============================================================================

class TestBeginSimplification:
    def test_single_expr_begin(self):
        """(begin 42) → 42"""
        ast = Begin([IntLit(42)])
        result = desugar(ast)
        assert isinstance(result, IntLit)
        assert result.value == 42

    def test_multi_expr_begin(self):
        """(begin 1 2 3) stays as Begin"""
        ast = Begin([IntLit(1), IntLit(2), IntLit(3)])
        result = desugar(ast)
        assert isinstance(result, Begin)
        assert len(result.exprs) == 3

    def test_nested_single_begin(self):
        """(begin (begin 42)) → 42"""
        ast = Begin([Begin([IntLit(42)])])
        result = desugar(ast)
        assert isinstance(result, IntLit)
        assert result.value == 42

    def test_nested_mixed_begin(self):
        """(begin (begin 1 2) 3) → (begin 1 2 3) — inner multi stays"""
        ast = Begin([Begin([IntLit(1), IntLit(2)]), IntLit(3)])
        result = desugar(ast)
        assert isinstance(result, Begin)
        assert len(result.exprs) == 2
        assert isinstance(result.exprs[0], Begin)
        assert len(result.exprs[0].exprs) == 2

    def test_deeply_nested_single_begin(self):
        """(begin (begin (begin 42))) → 42"""
        ast = Begin([Begin([Begin([IntLit(42)])])])
        result = desugar(ast)
        assert isinstance(result, IntLit)
        assert result.value == 42

    def test_empty_begin_passthrough(self):
        """Empty Begin is invalid but we pass it through."""
        ast = Begin([])
        result = desugar(ast)
        assert isinstance(result, Begin)
        assert result.exprs == []


# ============================================================================
# Recursion into compound forms
# ============================================================================

class TestRecursion:
    def test_if_children_desugared(self):
        """(if (begin 1) (begin 2) (begin 3)) → (if 1 2 3)"""
        ast = If(
            test=Begin([IntLit(1)]),
            conseq=Begin([IntLit(2)]),
            alt=Begin([IntLit(3)]),
        )
        result = desugar(ast)
        assert isinstance(result, If)
        assert isinstance(result.test, IntLit)
        assert result.test.value == 1
        assert isinstance(result.conseq, IntLit)
        assert result.conseq.value == 2
        assert isinstance(result.alt, IntLit)
        assert result.alt.value == 3

    def test_lambda_body_desugared(self):
        """(lambda (x) (begin 42)) → (lambda (x) 42)"""
        ast = Lambda(params=["x"], body=Begin([IntLit(42)]))
        result = desugar(ast)
        assert isinstance(result, Lambda)
        assert result.params == ["x"]
        assert isinstance(result.body, IntLit)
        assert result.body.value == 42

    def test_app_func_and_args_desugared(self):
        """((begin f) (begin 1)) → (f 1)"""
        ast = App(
            func=Begin([Var("f")]),
            args=[Begin([IntLit(1)])],
        )
        result = desugar(ast)
        assert isinstance(result, App)
        assert isinstance(result.func, Var)
        assert result.func.name == "f"
        assert len(result.args) == 1
        assert isinstance(result.args[0], IntLit)
        assert result.args[0].value == 1

    def test_define_value_desugared(self):
        """(define x (begin 42)) → (define x 42)"""
        ast = Define(name="x", value=Begin([IntLit(42)]))
        result = desugar(ast)
        assert isinstance(result, Define)
        assert result.name == "x"
        assert isinstance(result.value, IntLit)
        assert result.value.value == 42

    def test_letrec_bindings_desugared(self):
        """letrec bindings and body should be desugared."""
        ast = LetRec(
            bindings=[("x", Begin([IntLit(1)]))],
            body=Begin([Var("x")]),
        )
        result = desugar(ast)
        assert isinstance(result, LetRec)
        assert isinstance(result.bindings[0][1], IntLit)
        assert result.bindings[0][1].value == 1
        assert isinstance(result.body, Var)
        assert result.body.name == "x"

    def test_setbang_value_desugared(self):
        """(set! x (begin 42)) → (set! x 42)"""
        ast = SetBang(name="x", value=Begin([IntLit(42)]))
        result = desugar(ast)
        assert isinstance(result, SetBang)
        assert result.name == "x"
        assert isinstance(result.value, IntLit)
        assert result.value.value == 42


# ============================================================================
# Integration tests (parse → ast → desugar)
# ============================================================================

class TestIntegration:
    def test_simple_arithmetic(self):
        """(+ 1 2) unchanged."""
        sexp = parse("(+ 1 2)")
        ast = s_expr_to_ast(sexp)
        result = desugar(ast)
        assert isinstance(result, App)
        assert isinstance(result.func, Var)
        assert result.func.name == "+"

    def test_cond_desugared_properly(self):
        """cond → If and Begin should be fully simplified."""
        sexp = parse("(cond (#f 1) (else 2))")
        ast = s_expr_to_ast(sexp)
        result = desugar(ast)
        assert isinstance(result, If)
        assert isinstance(result.test, BoolLit)
        assert result.test.value is False
        assert isinstance(result.conseq, IntLit)
        assert result.conseq.value == 1
        assert isinstance(result.alt, IntLit)
        assert result.alt.value == 2

    def test_factorial_ast_unchanged(self):
        """Factorial program — desugar should not break it."""
        source = """
        (letrec ((fact
                  (lambda (n)
                    (if (= n 0)
                        1
                        (* n (fact (- n 1)))))))
          (fact 5))
        """
        sexp = parse(source)
        ast = s_expr_to_ast(sexp)
        result = desugar(ast)
        assert isinstance(result, LetRec)
        assert result.bindings[0][0] == "fact"

    def test_define_function_still_well_formed(self):
        """(define (add1 x) (+ x 1)) should be well-formed after desugar."""
        sexp = parse("(define (add1 x) (+ x 1))")
        ast = s_expr_to_ast(sexp)
        result = desugar(ast)
        assert isinstance(result, Define)
        assert result.name == "add1"
        assert isinstance(result.value, Lambda)
        assert result.value.params == ["x"]

    def test_begin_in_lambda_body_removed(self):
        """Lambda with begin body should simplify."""
        sexp = parse("(lambda (x) (begin (+ x 1)))")
        ast = s_expr_to_ast(sexp)
        result = desugar(ast)
        assert isinstance(result, Lambda)
        # The body should no longer be a Begin
        assert isinstance(result.body, App)

    def test_multiple_top_level(self):
        source = """
        (define x 10)
        (begin (+ x 5))
        """
        sexps = parse_many(source)
        asts = [s_expr_to_ast(s) for s in sexps]
        results = [desugar(a) for a in asts]
        # First: (define x 10) → unchanged
        assert isinstance(results[0], Define)
        # Second: (begin (+ x 5)) → (+ x 5)
        assert isinstance(results[1], App)


# ============================================================================
# Idempotence
# ============================================================================

class TestIdempotence:
    def test_desugar_twice_same_result(self):
        """Desugaring twice should give the same result."""
        sexp = parse("(begin (begin (begin 42)))")
        ast = s_expr_to_ast(sexp)
        once = desugar(ast)
        twice = desugar(once)
        assert once == twice

    def test_complex_expr_idempotent(self):
        sexp = parse("((lambda (x) (begin (+ x 1))) (begin 10))")
        ast = s_expr_to_ast(sexp)
        once = desugar(ast)
        twice = desugar(once)
        assert once == twice
