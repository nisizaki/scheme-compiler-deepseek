"""End-to-end tests for the Scheme compiler.

Each test parses Scheme source, converts it to AST, desugars,
generates C code, compiles with gcc, runs the binary, and
checks stdout.
"""

import subprocess
import tempfile
import os
import pytest
from scheme_compiler.sexp import parse_many
from scheme_compiler.ast import s_expr_to_ast
from scheme_compiler.desugar import desugar
from scheme_compiler.codegen_c import generate_c


# ============================================================================
# Infrastructure
# ============================================================================

def _compile_and_run(scheme_source: str, timeout: int = 10) -> tuple[int, str, str]:
    """Full pipeline: Scheme source → executable → (exit_code, stdout, stderr)."""
    # Parse → AST → desugar → generate C
    sexps = parse_many(scheme_source)
    asts = [desugar(s_expr_to_ast(s)) for s in sexps]
    c_source = generate_c(asts)

    with tempfile.TemporaryDirectory() as tmpdir:
        c_file = os.path.join(tmpdir, "out.c")
        exe_file = os.path.join(tmpdir, "out")

        with open(c_file, "w") as f:
            f.write(c_source)

        compile_result = subprocess.run(
            ["gcc", "-O2", c_file, "-lgc", "-o", exe_file],
            capture_output=True, text=True,
        )
        if compile_result.returncode != 0:
            return compile_result.returncode, "", compile_result.stderr

        run_result = subprocess.run(
            [exe_file],
            capture_output=True, text=True, timeout=timeout,
        )
        return run_result.returncode, run_result.stdout.strip(), run_result.stderr


def _has_toolchain() -> bool:
    try:
        result = subprocess.run(
            ["gcc", "-lgc", "-x", "c", "-"],
            input="int main(){return 0;}", text=True,
            capture_output=True,
        )
        return result.returncode == 0
    except FileNotFoundError:
        return False


needs_toolchain = pytest.mark.skipif(
    not _has_toolchain(),
    reason="gcc + libgc not available",
)


def check(source: str, expected: str) -> None:
    """Assert that *source* compiles and prints *expected*."""
    exit_code, stdout, stderr = _compile_and_run(source)
    assert exit_code == 0, f"Compile/run failed:\n{stderr}"
    assert stdout == expected, f"Expected '{expected}', got '{stdout}'"


# ============================================================================
# Section 23 — Required tests
# ============================================================================

class TestNumeric:
    @needs_toolchain
    def test_add(self):
        check("(+ 1 2)", "3")

    @needs_toolchain
    def test_sub(self):
        check("(- 10 3)", "7")

    @needs_toolchain
    def test_mul(self):
        check("(* 3 4)", "12")

    @needs_toolchain
    def test_nested_arithmetic(self):
        check("(+ (* 2 3) (- 10 5))", "11")


class TestIf:
    @needs_toolchain
    def test_if_false(self):
        check("(if #f 1 2)", "2")

    @needs_toolchain
    def test_if_true(self):
        check("(if #t 1 2)", "1")

    @needs_toolchain
    def test_if_nested(self):
        check("(if (= 1 2) 10 20)", "20")


class TestQuote:
    @needs_toolchain
    def test_quote_symbol(self):
        check("'abc", "abc")

    @needs_toolchain
    def test_quote_list(self):
        check("'(1 2 3)", "(1 2 3)")

    @needs_toolchain
    def test_quote_nested_list(self):
        check("'(1 (a) 3)", "(1 (a) 3)")

    @needs_toolchain
    def test_quote_nil(self):
        check("'()", "()")


class TestConsCarCdr:
    @needs_toolchain
    def test_car_cons(self):
        check("(car (cons 1 2))", "1")

    @needs_toolchain
    def test_cdr_cons(self):
        check("(cdr (cons 1 2))", "2")


class TestNullP:
    @needs_toolchain
    def test_null_true(self):
        check("(null? '())", "#t")

    @needs_toolchain
    def test_null_false(self):
        check("(null? '(1))", "#f")


class TestPairP:
    @needs_toolchain
    def test_pairp_true(self):
        check("(pair? (cons 1 2))", "#t")

    @needs_toolchain
    def test_pairp_false(self):
        check("(pair? 42)", "#f")


class TestSymbolP:
    @needs_toolchain
    def test_symbolp_true(self):
        check("(symbol? 'abc)", "#t")

    @needs_toolchain
    def test_symbolp_false(self):
        check("(symbol? 123)", "#f")


class TestNumberP:
    @needs_toolchain
    def test_numberp_true(self):
        check("(number? 123)", "#t")

    @needs_toolchain
    def test_numberp_false(self):
        check("(number? #t)", "#f")


class TestEqP:
    @needs_toolchain
    def test_eq_symbols(self):
        check("(eq? 'a 'a)", "#t")

    @needs_toolchain
    def test_eq_different(self):
        check("(eq? 'a 'b)", "#f")

    @needs_toolchain
    def test_eq_integers(self):
        check("(eq? 1 1)", "#t")


class TestLambda:
    @needs_toolchain
    def test_lambda_application(self):
        check("((lambda (x) (+ x 1)) 10)", "11")

    @needs_toolchain
    def test_lambda_multi_params(self):
        check("((lambda (x y) (+ x y)) 3 4)", "7")

    @needs_toolchain
    def test_lambda_no_params(self):
        check("((lambda () 42))", "42")


class TestDefine:
    @needs_toolchain
    def test_define_and_use(self):
        check("(define x 10)\n(+ x 5)", "15")

    @needs_toolchain
    def test_define_function(self):
        check("(define (add1 x) (+ x 1))\n(add1 10)", "11")

    @needs_toolchain
    def test_define_function_multi_body(self):
        check("(define (f x) 1 2 x)\n(f 99)", "99")


class TestBegin:
    @needs_toolchain
    def test_begin_returns_last(self):
        check("(begin 1 2 3)", "3")


class TestSetBang:
    @needs_toolchain
    def test_setbang(self):
        check("(define x 1)\n(begin (set! x 10) x)", "10")


class TestCond:
    @needs_toolchain
    def test_cond_else(self):
        check("(cond (#f 1) (else 3))", "3")

    @needs_toolchain
    def test_cond_multiple(self):
        check("(cond (#f 1) (#t 2) (else 3))", "2")

    @needs_toolchain
    def test_cond_no_else_false(self):
        check("(cond (#f 1) (#f 2))", "#f")


class TestMutation:
    @needs_toolchain
    def test_set_car(self):
        check("(define p (cons 1 2))\n(begin (set-car! p 10) (car p))", "10")

    @needs_toolchain
    def test_set_cdr(self):
        check("(define p (cons 1 2))\n(begin (set-cdr! p 20) (cdr p))", "20")


class TestApply:
    @needs_toolchain
    def test_apply_add(self):
        check("(apply + '(1 2 3))", "6")


class TestLetRec:
    @needs_toolchain
    def test_letrec_factorial(self):
        source = """(letrec ((fact
  (lambda (n)
    (if (= n 0)
        1
        (* n (fact (- n 1)))))))
  (fact 5))"""
        check(source, "120")

    @needs_toolchain
    def test_letrec_mutual(self):
        """Mutual recursion: even? / odd?"""
        source = """
        (letrec ((even?
                  (lambda (n)
                    (if (= n 0)
                        #t
                        (odd? (- n 1)))))
                 (odd?
                  (lambda (n)
                    (if (= n 0)
                        #f
                        (even? (- n 1))))))
          (even? 4))
        """
        check(source, "#t")

    @needs_toolchain
    def test_letrec_simple(self):
        check("(letrec ((x 42)) x)", "42")


# ============================================================================
# Smoke tests — the program compiles and runs without error
# ============================================================================

class TestSmoke:
    @needs_toolchain
    def test_empty_program(self):
        """Empty program should compile and print nothing useful."""
        exit_code, stdout, stderr = _compile_and_run("")
        assert exit_code == 0
        # scheme_main returns SCM_NIL by default → prints ()
        assert stdout == "()"

    @needs_toolchain
    def test_large_arithmetic(self):
        check("(+ 1 2 3 4 5 6 7 8 9 10)", "55")

    @needs_toolchain
    def test_lambda_capture_env(self):
        """Closure captures its defining environment."""
        source = """
        (define (make-adder x)
          (lambda (y) (+ x y)))
        (define add5 (make-adder 5))
        (add5 10)
        """
        check(source, "15")

    @needs_toolchain
    def test_deep_recursion(self):
        """Recursive sum 1..100."""
        source = """
        (letrec ((sum
                  (lambda (n)
                    (if (= n 0)
                        0
                        (+ n (sum (- n 1)))))))
          (sum 100))
        """
        check(source, "5050")

    @needs_toolchain
    def test_tail_recursion_small(self):
        """Small tail recursion to verify the mechanism works."""
        source = """
        (letrec ((loop
                  (lambda (n acc)
                    (if (= n 0)
                        acc
                        (loop (- n 1) (+ acc 1))))))
          (loop 10 0))
        """
        check(source, "10")

    @needs_toolchain
    def test_tail_recursion_does_not_overflow(self):
        """Deep tail recursion (100,000 iterations) — must not stack-overflow."""
        source = """
        (letrec ((loop
                  (lambda (n acc)
                    (if (= n 0)
                        acc
                        (loop (- n 1) (+ acc 1))))))
          (loop 100000 0))
        """
        exit_code, stdout, stderr = _compile_and_run(source, timeout=120)
        assert exit_code == 0, f"Compile/run failed:\n{stderr}"
        assert stdout == "100000"
