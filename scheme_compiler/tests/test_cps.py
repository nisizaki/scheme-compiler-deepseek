"""End-to-end tests for the CPS pipeline.

Each test: Scheme source → parse → AST → desugar → CPS convert →
CPS codegen → gcc compile → run → check output.
"""

import subprocess
import tempfile
import os
import pytest
from scheme_compiler.sexp import parse_many
from scheme_compiler.ast import s_expr_to_ast
from scheme_compiler.desugar import desugar
from scheme_compiler.cps_convert import convert_program
from scheme_compiler.cps_codegen import generate_cps


def _compile_and_run_cps(scheme_source: str, timeout: int = 30) -> tuple[int, str, str]:
    sexps = parse_many(scheme_source)
    asts = [desugar(s_expr_to_ast(s)) for s in sexps]
    program = convert_program(asts)
    c_source = generate_cps(program)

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
            return compile_result.returncode, "", "[COMPILE ERROR]\n" + compile_result.stderr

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


def check_cps(source: str, expected: str) -> None:
    exit_code, stdout, stderr = _compile_and_run_cps(source)
    assert exit_code == 0, f"CPS compile/run failed:\n{stderr}"
    assert stdout == expected, f"Expected '{expected}', got '{stdout}'"


class TestCpsBasics:
    @needs_toolchain
    def test_integer(self):
        check_cps("42", "42")

    @needs_toolchain
    def test_arithmetic(self):
        check_cps("(+ 1 2)", "3")

    @needs_toolchain
    def test_quote_symbol(self):
        check_cps("'abc", "abc")

    @needs_toolchain
    def test_if(self):
        check_cps("(if #t 1 2)", "1")

    @needs_toolchain
    def test_lambda_call(self):
        check_cps("((lambda (x) (+ x 1)) 10)", "11")

    @needs_toolchain
    def test_factorial(self):
        source = """(letrec ((fact
  (lambda (n)
    (if (= n 0)
        1
        (* n (fact (- n 1)))))))
  (fact 5))"""
        check_cps(source, "120")

    @needs_toolchain
    def test_tail_recursion(self):
        source = """(letrec ((loop
  (lambda (n acc)
    (if (= n 0)
        acc
        (loop (- n 1) (+ acc 1))))))
  (loop 100 0))"""
        check_cps(source, "100")


class TestCallCC:
    @needs_toolchain
    def test_callcc_simple_escape(self):
        """(call/cc (lambda (k) (k 42))) → 42"""
        check_cps("(call/cc (lambda (k) (k 42)))", "42")

    @needs_toolchain
    def test_callcc_escape_from_arithmetic(self):
        """(+ 1 (call/cc (lambda (k) (k 2)))) → 3"""
        check_cps("(+ 1 (call/cc (lambda (k) (k 2))))", "3")

    @needs_toolchain
    def test_callcc_no_escape(self):
        """(call/cc (lambda (k) 42)) — k is never used → 42"""
        check_cps("(call/cc (lambda (k) 42))", "42")

    @needs_toolchain
    def test_callcc_nested_escape(self):
        """(+ 1 (call/cc (lambda (k) (+ 2 (k 3))))) → 4"""
        check_cps("(+ 1 (call/cc (lambda (k) (+ 2 (k 3)))))", "4")

    @needs_toolchain
    def test_callcc_multi_args(self):
        """((call/cc (lambda (k) k)) 42) → 42"""
        check_cps("((call/cc (lambda (k) k)) 42)", "42")
