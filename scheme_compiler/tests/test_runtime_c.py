"""Integration tests for the C runtime.

These tests generate a minimal C file using the runtime from
:mod:`scheme_compiler.runtime_c`, compile it with ``gcc -lgc``,
execute it, and verify the output.

The main template now provides ``value_t* result = SCM_NIL;``
and ``return result;`` so test bodies only assign to ``result``.
"""

import subprocess
import tempfile
import os
import pytest
from scheme_compiler.runtime_c import runtime_full, main_template


def _build_and_run(scheme_main_body: str, extra_code: str = "") -> tuple[int, str, str]:
    """Build a C file with the given scheme_main body, compile, and run it.

    Returns (exit_code, stdout, stderr).
    """
    runtime = runtime_full()
    maintmpl = main_template()

    maintmpl = maintmpl.replace(
        "/* --- GENERATED_CODE_PLACEHOLDER --- */",
        extra_code,
    )
    maintmpl = maintmpl.replace(
        "/* --- SCHEME_MAIN_BODY_PLACEHOLDER --- */",
        scheme_main_body,
    )

    full_source = runtime + maintmpl

    with tempfile.TemporaryDirectory() as tmpdir:
        c_file = os.path.join(tmpdir, "out.c")
        exe_file = os.path.join(tmpdir, "out")

        with open(c_file, "w") as f:
            f.write(full_source)

        compile_result = subprocess.run(
            ["gcc", "-O2", c_file, "-lgc", "-o", exe_file],
            capture_output=True, text=True,
        )
        if compile_result.returncode != 0:
            return compile_result.returncode, "", compile_result.stderr

        run_result = subprocess.run(
            [exe_file],
            capture_output=True, text=True, timeout=10,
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
    reason="gcc + libgc not available on this system",
)


class TestBasicRuntime:
    @needs_toolchain
    def test_returns_integer(self):
        body = "result = make_int(42);"
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "42"

    @needs_toolchain
    def test_returns_true(self):
        body = "result = SCM_TRUE;"
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#t"

    @needs_toolchain
    def test_returns_false(self):
        body = "result = SCM_FALSE;"
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#f"

    @needs_toolchain
    def test_returns_nil(self):
        body = "result = SCM_NIL;"
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "()"

    @needs_toolchain
    def test_returns_symbol(self):
        body = 'result = make_symbol("abc");'
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "abc"

    @needs_toolchain
    def test_make_pair_and_print(self):
        body = """
    value_t* p = make_pair(make_int(1), make_int(2));
    result = p;
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "(1 . 2)"

    @needs_toolchain
    def test_proper_list_print(self):
        body = """
    value_t* lst = make_pair(make_int(1),
                   make_pair(make_int(2),
                   make_pair(make_int(3), SCM_NIL)));
    result = lst;
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "(1 2 3)"


class TestPrimitives:
    @needs_toolchain
    def test_primitive_add(self):
        body = """
    value_t* fn = env_lookup(global_env, "+");
    value_t* args[] = { make_int(1), make_int(2) };
    result = apply_value(fn, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "3"

    @needs_toolchain
    def test_primitive_sub(self):
        body = """
    value_t* fn = env_lookup(global_env, "-");
    value_t* args[] = { make_int(10), make_int(3) };
    result = apply_value(fn, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "7"

    @needs_toolchain
    def test_primitive_negate(self):
        body = """
    value_t* fn = env_lookup(global_env, "-");
    value_t* args[] = { make_int(5) };
    result = apply_value(fn, args, 1);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "-5"

    @needs_toolchain
    def test_primitive_mul(self):
        body = """
    value_t* fn = env_lookup(global_env, "*");
    value_t* args[] = { make_int(3), make_int(4), make_int(5) };
    result = apply_value(fn, args, 3);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "60"

    @needs_toolchain
    def test_primitive_num_eq_true(self):
        body = """
    value_t* fn = env_lookup(global_env, "=");
    value_t* args[] = { make_int(5), make_int(5) };
    result = apply_value(fn, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#t"

    @needs_toolchain
    def test_primitive_num_eq_false(self):
        body = """
    value_t* fn = env_lookup(global_env, "=");
    value_t* args[] = { make_int(1), make_int(2) };
    result = apply_value(fn, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#f"

    @needs_toolchain
    def test_primitive_lt_true(self):
        body = """
    value_t* fn = env_lookup(global_env, "<");
    value_t* args[] = { make_int(1), make_int(2) };
    result = apply_value(fn, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#t"

    @needs_toolchain
    def test_primitive_lt_false(self):
        body = """
    value_t* fn = env_lookup(global_env, "<");
    value_t* args[] = { make_int(2), make_int(1) };
    result = apply_value(fn, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#f"

    @needs_toolchain
    def test_primitive_cons(self):
        body = """
    value_t* fn = env_lookup(global_env, "cons");
    value_t* args[] = { make_int(1), make_int(2) };
    result = apply_value(fn, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "(1 . 2)"

    @needs_toolchain
    def test_primitive_car(self):
        body = """
    value_t* pair = make_pair(make_int(1), make_int(2));
    value_t* fn = env_lookup(global_env, "car");
    value_t* args[] = { pair };
    result = apply_value(fn, args, 1);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "1"

    @needs_toolchain
    def test_primitive_cdr(self):
        body = """
    value_t* pair = make_pair(make_int(1), make_int(2));
    value_t* fn = env_lookup(global_env, "cdr");
    value_t* args[] = { pair };
    result = apply_value(fn, args, 1);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "2"

    @needs_toolchain
    def test_primitive_nullp(self):
        body = """
    value_t* fn = env_lookup(global_env, "null?");
    value_t* args[] = { SCM_NIL };
    result = apply_value(fn, args, 1);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#t"

    @needs_toolchain
    def test_eq_symbol(self):
        body = """
    value_t* a1 = make_symbol("a");
    value_t* a2 = make_symbol("a");
    value_t* fn = env_lookup(global_env, "eq?");
    value_t* args[] = { a1, a2 };
    result = apply_value(fn, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#t"

    @needs_toolchain
    def test_pairp_true(self):
        body = """
    value_t* pair = make_pair(make_int(1), make_int(2));
    value_t* fn = env_lookup(global_env, "pair?");
    value_t* args[] = { pair };
    result = apply_value(fn, args, 1);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#t"

    @needs_toolchain
    def test_symbolp_true(self):
        body = """
    value_t* sym = make_symbol("abc");
    value_t* fn = env_lookup(global_env, "symbol?");
    value_t* args[] = { sym };
    result = apply_value(fn, args, 1);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#t"

    @needs_toolchain
    def test_numberp_true(self):
        body = """
    value_t* fn = env_lookup(global_env, "number?");
    value_t* args[] = { make_int(42) };
    result = apply_value(fn, args, 1);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "#t"

    @needs_toolchain
    def test_set_car(self):
        body = """
    value_t* pair = make_pair(make_int(1), make_int(2));
    value_t* sc = env_lookup(global_env, "set-car!");
    value_t* sc_args[] = { pair, make_int(10) };
    apply_value(sc, sc_args, 2);
    result = pair_car(pair);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "10"

    @needs_toolchain
    def test_set_cdr(self):
        body = """
    value_t* pair = make_pair(make_int(1), make_int(2));
    value_t* sc = env_lookup(global_env, "set-cdr!");
    value_t* sc_args[] = { pair, make_int(20) };
    apply_value(sc, sc_args, 2);
    result = pair_cdr(pair);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "20"

    @needs_toolchain
    def test_apply(self):
        body = """
    value_t* fn = env_lookup(global_env, "+");
    value_t* lst = make_pair(make_int(1),
                   make_pair(make_int(2),
                   make_pair(make_int(3), SCM_NIL)));
    value_t* ap = env_lookup(global_env, "apply");
    value_t* args[] = { fn, lst };
    result = apply_value(ap, args, 2);
"""
        exit_code, stdout, stderr = _build_and_run(body)
        assert exit_code == 0, stderr
        assert stdout == "6"
