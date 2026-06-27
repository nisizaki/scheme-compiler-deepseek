"""Tests for scheme_compiler.ast — AST nodes and S-expression → AST conversion."""

import pytest
from scheme_compiler.sexp import parse, parse_many
from scheme_compiler.ast import (
    # AST nodes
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
    # converter
    s_expr_to_ast,
    ASTBuildError,
)


# ============================================================================
# Atom tests
# ============================================================================

class TestAtoms:
    def test_integer(self):
        ast = s_expr_to_ast(42)
        assert isinstance(ast, IntLit)
        assert ast.value == 42

    def test_negative_integer(self):
        ast = s_expr_to_ast(-5)
        assert isinstance(ast, IntLit)
        assert ast.value == -5

    def test_boolean_true(self):
        ast = s_expr_to_ast(True)
        assert isinstance(ast, BoolLit)
        assert ast.value is True

    def test_boolean_false(self):
        ast = s_expr_to_ast(False)
        assert isinstance(ast, BoolLit)
        assert ast.value is False

    def test_symbol(self):
        ast = s_expr_to_ast("foo")
        assert isinstance(ast, Var)
        assert ast.name == "foo"


# ============================================================================
# Quote tests
# ============================================================================

class TestQuote:
    def test_quote_integer(self):
        sexp = parse("(quote 42)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Quote)
        assert ast.datum == 42

    def test_quote_symbol(self):
        sexp = parse("(quote foo)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Quote)
        assert ast.datum == "foo"

    def test_quote_list(self):
        sexp = parse("(quote (1 2 3))")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Quote)
        assert ast.datum == [1, 2, 3]

    def test_quote_nil(self):
        sexp = parse("(quote ())")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Quote)
        assert ast.datum == []

    def test_quote_shorthand_integer(self):
        """'42 should parse as (quote 42) and become Quote(42)."""
        sexp = parse("'42")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Quote)
        assert ast.datum == 42

    def test_quote_shorthand_symbol(self):
        sexp = parse("'abc")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Quote)
        assert ast.datum == "abc"

    def test_quote_shorthand_list(self):
        sexp = parse("'(1 2 3)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Quote)
        assert ast.datum == [1, 2, 3]

    def test_quote_too_many_args(self):
        with pytest.raises(ASTBuildError, match="quote requires exactly 1"):
            s_expr_to_ast(["quote", 1, 2])

    def test_quote_no_args(self):
        with pytest.raises(ASTBuildError, match="quote requires exactly 1"):
            s_expr_to_ast(["quote"])


# ============================================================================
# If tests
# ============================================================================

class TestIf:
    def test_simple_if(self):
        sexp = parse("(if #t 1 2)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, If)
        assert isinstance(ast.test, BoolLit)
        assert ast.test.value is True
        assert isinstance(ast.conseq, IntLit)
        assert ast.conseq.value == 1
        assert isinstance(ast.alt, IntLit)
        assert ast.alt.value == 2

    def test_nested_if(self):
        sexp = parse("(if a (if b 1 2) 3)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, If)
        assert isinstance(ast.test, Var)
        assert ast.test.name == "a"
        assert isinstance(ast.conseq, If)
        assert isinstance(ast.conseq.test, Var)
        assert ast.conseq.test.name == "b"
        assert isinstance(ast.alt, IntLit)
        assert ast.alt.value == 3

    def test_if_wrong_arg_count(self):
        with pytest.raises(ASTBuildError, match="if requires exactly 3"):
            s_expr_to_ast(["if", True, 1])

    def test_if_wrong_arg_count_too_many(self):
        with pytest.raises(ASTBuildError, match="if requires exactly 3"):
            s_expr_to_ast(["if", True, 1, 2, 3])


# ============================================================================
# Lambda tests
# ============================================================================

class TestLambda:
    def test_simple_lambda(self):
        sexp = parse("(lambda (x) x)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Lambda)
        assert ast.params == ["x"]
        assert isinstance(ast.body, Var)
        assert ast.body.name == "x"

    def test_lambda_multi_params(self):
        sexp = parse("(lambda (x y) (+ x y))")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Lambda)
        assert ast.params == ["x", "y"]
        assert isinstance(ast.body, App)

    def test_lambda_multi_body(self):
        """Multiple body expressions should be wrapped in Begin."""
        sexp = parse("(lambda (x) 1 2 3)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Lambda)
        assert ast.params == ["x"]
        assert isinstance(ast.body, Begin)
        assert len(ast.body.exprs) == 3
        assert isinstance(ast.body.exprs[0], IntLit)
        assert ast.body.exprs[0].value == 1
        assert isinstance(ast.body.exprs[2], IntLit)
        assert ast.body.exprs[2].value == 3

    def test_lambda_no_params(self):
        sexp = parse("(lambda () 42)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Lambda)
        assert ast.params == []
        assert isinstance(ast.body, IntLit)
        assert ast.body.value == 42

    def test_lambda_missing_params(self):
        with pytest.raises(ASTBuildError, match="lambda requires a parameter list"):
            s_expr_to_ast(["lambda", 42])

    def test_lambda_missing_body(self):
        with pytest.raises(ASTBuildError, match="lambda requires a parameter list"):
            s_expr_to_ast(["lambda"])

    def test_lambda_params_not_list(self):
        with pytest.raises(ASTBuildError, match="lambda parameters must be a list"):
            s_expr_to_ast(["lambda", "x", 1])

    def test_lambda_param_not_symbol(self):
        with pytest.raises(ASTBuildError, match="lambda parameter must be a symbol"):
            s_expr_to_ast(["lambda", [1], "x"])


# ============================================================================
# Define tests
# ============================================================================

class TestDefine:
    def test_simple_define(self):
        sexp = parse("(define x 10)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Define)
        assert ast.name == "x"
        assert isinstance(ast.value, IntLit)
        assert ast.value.value == 10

    def test_define_function_form(self):
        sexp = parse("(define (f x) (+ x 1))")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Define)
        assert ast.name == "f"
        assert isinstance(ast.value, Lambda)
        assert ast.value.params == ["x"]
        assert isinstance(ast.value.body, App)

    def test_define_function_multi_body(self):
        sexp = parse("(define (f x) 1 2 3)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Define)
        assert ast.name == "f"
        assert isinstance(ast.value, Lambda)
        assert isinstance(ast.value.body, Begin)
        assert len(ast.value.body.exprs) == 3

    def test_define_missing_value(self):
        with pytest.raises(ASTBuildError, match="define: variable form requires exactly 2"):
            s_expr_to_ast(["define", "x"])

    def test_define_too_many_values(self):
        with pytest.raises(ASTBuildError, match="define: variable form requires exactly 2"):
            s_expr_to_ast(["define", "x", 1, 2])

    def test_define_name_not_symbol(self):
        with pytest.raises(ASTBuildError, match="define: variable name must be a symbol"):
            s_expr_to_ast(["define", 1, 2])

    def test_define_function_empty_name(self):
        with pytest.raises(ASTBuildError, match="define: function name is missing"):
            s_expr_to_ast(["define", [], 1])

    def test_define_function_param_not_symbol(self):
        with pytest.raises(ASTBuildError, match="define: parameter must be a symbol"):
            s_expr_to_ast(["define", ["f", 1], "x"])


# ============================================================================
# LetRec tests
# ============================================================================

class TestLetRec:
    def test_simple_letrec(self):
        sexp = parse("(letrec ((x 1)) x)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, LetRec)
        assert len(ast.bindings) == 1
        assert ast.bindings[0][0] == "x"
        assert isinstance(ast.bindings[0][1], IntLit)
        assert ast.bindings[0][1].value == 1
        assert isinstance(ast.body, Var)
        assert ast.body.name == "x"

    def test_letrec_multiple_bindings(self):
        sexp = parse("(letrec ((x 1) (y 2)) (+ x y))")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, LetRec)
        assert len(ast.bindings) == 2
        assert ast.bindings[0][0] == "x"
        assert ast.bindings[1][0] == "y"
        assert isinstance(ast.body, App)

    def test_letrec_factorial(self):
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
        assert isinstance(ast, LetRec)
        assert ast.bindings[0][0] == "fact"
        assert isinstance(ast.bindings[0][1], Lambda)
        assert isinstance(ast.body, App)

    def test_letrec_multi_body(self):
        sexp = parse("(letrec ((x 1)) 1 2 3)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast.body, Begin)
        assert len(ast.body.exprs) == 3

    def test_letrec_bindings_not_list(self):
        with pytest.raises(ASTBuildError, match="letrec bindings must be a list"):
            s_expr_to_ast(["letrec", "x", 1])

    def test_letrec_binding_malformed(self):
        with pytest.raises(ASTBuildError, match="letrec: each binding must be"):
            s_expr_to_ast(["letrec", [["x"]], 1])

    def test_letrec_binding_name_not_symbol(self):
        with pytest.raises(ASTBuildError, match="letrec: binding name must be a symbol"):
            s_expr_to_ast(["letrec", [[1, 2]], 1])

    def test_letrec_no_body(self):
        with pytest.raises(ASTBuildError, match="letrec requires a binding list"):
            s_expr_to_ast(["letrec", [["x", 1]]])


# ============================================================================
# Begin tests
# ============================================================================

class TestBegin:
    def test_begin_single(self):
        sexp = parse("(begin 42)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Begin)
        assert len(ast.exprs) == 1
        assert isinstance(ast.exprs[0], IntLit)
        assert ast.exprs[0].value == 42

    def test_begin_multiple(self):
        sexp = parse("(begin 1 2 3)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, Begin)
        assert len(ast.exprs) == 3

    def test_begin_empty(self):
        with pytest.raises(ASTBuildError, match="begin requires at least 1"):
            s_expr_to_ast(["begin"])


# ============================================================================
# Set! tests
# ============================================================================

class TestSetBang:
    def test_setbang(self):
        sexp = parse("(set! x 10)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, SetBang)
        assert ast.name == "x"
        assert isinstance(ast.value, IntLit)
        assert ast.value.value == 10

    def test_setbang_wrong_arg_count(self):
        with pytest.raises(ASTBuildError, match="set! requires exactly 2"):
            s_expr_to_ast(["set!", "x"])

    def test_setbang_name_not_symbol(self):
        with pytest.raises(ASTBuildError, match="set!: variable name must be a symbol"):
            s_expr_to_ast(["set!", 1, 2])


# ============================================================================
# Cond tests (desugars to If)
# ============================================================================

class TestCond:
    def test_simple_cond(self):
        sexp = parse("(cond (#f 1) (else 2))")
        ast = s_expr_to_ast(sexp)
        # Should become: (if #f 1 2)
        assert isinstance(ast, If)
        assert isinstance(ast.test, BoolLit)
        assert ast.test.value is False
        assert isinstance(ast.conseq, IntLit)
        assert ast.conseq.value == 1
        assert isinstance(ast.alt, IntLit)
        assert ast.alt.value == 2

    def test_cond_three_clauses(self):
        sexp = parse("(cond (#f 1) (#t 2) (else 3))")
        ast = s_expr_to_ast(sexp)
        # (if #f 1 (if #t 2 3))
        assert isinstance(ast, If)
        assert ast.test.value is False  # type: ignore[attr-defined]
        assert ast.conseq.value == 1   # type: ignore[attr-defined]
        assert isinstance(ast.alt, If)
        assert ast.alt.test.value is True  # type: ignore[attr-defined]
        assert ast.alt.conseq.value == 2   # type: ignore[attr-defined]
        assert ast.alt.alt.value == 3      # type: ignore[attr-defined]

    def test_cond_no_else(self):
        """cond without else — last alt should be #f."""
        sexp = parse("(cond (#f 1) (#t 2))")
        ast = s_expr_to_ast(sexp)
        # (if #f 1 (if #t 2 #f))
        assert isinstance(ast, If)
        assert isinstance(ast.alt, If)
        assert isinstance(ast.alt.alt, BoolLit)
        assert ast.alt.alt.value is False

    def test_cond_single_clause(self):
        sexp = parse("(cond (#t 42))")
        ast = s_expr_to_ast(sexp)
        # (if #t 42 #f)
        assert isinstance(ast, If)
        assert ast.test.value is True  # type: ignore[attr-defined]
        assert ast.conseq.value == 42  # type: ignore[attr-defined]
        assert isinstance(ast.alt, BoolLit)
        assert ast.alt.value is False

    def test_cond_empty(self):
        with pytest.raises(ASTBuildError, match="cond requires at least one"):
            s_expr_to_ast(["cond"])

    def test_cond_else_not_last(self):
        with pytest.raises(ASTBuildError, match="else clause must be the last"):
            s_expr_to_ast(["cond", ["else", 1], ["#f", 2]])

    def test_cond_clause_malformed(self):
        with pytest.raises(ASTBuildError, match="cond: each clause must be"):
            s_expr_to_ast(["cond", ["#t"]])


# ============================================================================
# Application tests
# ============================================================================

class TestApplication:
    def test_simple_app(self):
        sexp = parse("(+ 1 2)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, App)
        assert isinstance(ast.func, Var)
        assert ast.func.name == "+"
        assert len(ast.args) == 2
        assert isinstance(ast.args[0], IntLit)
        assert ast.args[0].value == 1
        assert isinstance(ast.args[1], IntLit)
        assert ast.args[1].value == 2

    def test_zero_arg_app(self):
        """(f) is a valid zero-argument application."""
        sexp = parse("(f)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, App)
        assert isinstance(ast.func, Var)
        assert ast.func.name == "f"
        assert ast.args == []

    def test_lambda_application(self):
        """((lambda (x) (+ x 1)) 10)"""
        sexp = parse("((lambda (x) (+ x 1)) 10)")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, App)
        assert isinstance(ast.func, Lambda)
        assert ast.func.params == ["x"]
        assert len(ast.args) == 1
        assert isinstance(ast.args[0], IntLit)
        assert ast.args[0].value == 10

    def test_nested_app(self):
        sexp = parse("(f (g 1) (h 2))")
        ast = s_expr_to_ast(sexp)
        assert isinstance(ast, App)
        assert ast.func.name == "f"  # type: ignore[attr-defined]
        assert len(ast.args) == 2
        assert isinstance(ast.args[0], App)
        assert isinstance(ast.args[1], App)

    def test_primitives_are_apps(self):
        """cons, car, cdr, apply etc. are ordinary App nodes."""
        for form in ["(cons 1 2)", "(car x)", "(cdr x)", "(apply f args)",
                     "(set-car! p v)", "(set-cdr! p v)",
                     "(null? x)", "(eq? a b)", "(pair? x)", "(symbol? x)", "(number? x)"]:
            sexp = parse(form)
            ast = s_expr_to_ast(sexp)
            assert isinstance(ast, App), f"{form} should be App, got {type(ast).__name__}"


# ============================================================================
# Integration tests
# ============================================================================

class TestIntegration:
    def test_factorial_program(self):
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
        assert isinstance(ast, LetRec)
        assert ast.bindings[0][0] == "fact"
        lam = ast.bindings[0][1]
        assert isinstance(lam, Lambda)
        assert lam.params == ["n"]
        # body should be If
        assert isinstance(lam.body, If)

    def test_multiple_top_level_forms(self):
        source = "(define x 10)\n(+ x 5)"
        sexps = parse_many(source)
        asts = [s_expr_to_ast(s) for s in sexps]
        assert len(asts) == 2
        assert isinstance(asts[0], Define)
        assert asts[0].name == "x"
        assert isinstance(asts[1], App)

    def test_define_and_set(self):
        source = """
        (define x 1)
        (begin (set! x 10) x)
        """
        sexps = parse_many(source)
        asts = [s_expr_to_ast(s) for s in sexps]
        assert isinstance(asts[0], Define)
        assert isinstance(asts[1], Begin)
        assert isinstance(asts[1].exprs[0], SetBang)


# ============================================================================
# Error message quality tests
# ============================================================================

class TestErrorMessages:
    def test_empty_list_error(self):
        with pytest.raises(ASTBuildError, match="Empty list"):
            s_expr_to_ast([])

    def test_unexpected_type(self):
        with pytest.raises(ASTBuildError, match="Unexpected S-expression type"):
            s_expr_to_ast(3.14)

    def test_quote_too_many_message(self):
        with pytest.raises(ASTBuildError, match="got 2"):
            s_expr_to_ast(["quote", 1, 2])

    def test_if_wrong_count_message(self):
        with pytest.raises(ASTBuildError, match="got 2"):
            s_expr_to_ast(["if", True, 1])
