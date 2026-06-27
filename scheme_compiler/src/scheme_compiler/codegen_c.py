"""Direct-style C code generator for the Scheme subset compiler.

Phase 2 adds tail-call trampoline support:
* Tail-position analysis at compile time.
* Tail calls emit ``make_thunk(...)`` instead of ``apply_value(...)``;
  the runtime trampoline in ``apply_value`` unwinds thunks.
"""

from __future__ import annotations

from scheme_compiler.runtime_c import runtime_full, main_template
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


class CodeGenError(Exception):
    """Raised when code generation fails."""


class CodeGen:
    """Produces C source from a list of top-level AST nodes."""

    def __init__(self) -> None:
        self._tmp_counter = 0
        self._func_counter = 0
        self._lifted_funcs: list[str] = []

    # -- helpers ---------------------------------------------------------------

    def _fresh_tmp(self) -> str:
        name = f"tmp{self._tmp_counter}"
        self._tmp_counter += 1
        return name

    def _fresh_func_name(self) -> str:
        name = f"lambda_{self._func_counter}"
        self._func_counter += 1
        return name

    # -- main entry point -----------------------------------------------------

    def generate(self, top_level_asts: list[Expr]) -> str:
        """Return the complete ``out.c`` source for *top_level_asts*."""
        main_lines: list[str] = []
        last_var = "SCM_NIL"
        n = len(top_level_asts)

        for i, ast in enumerate(top_level_asts):
            is_tail = (i == n - 1)
            code, var = self._compile_top_level_stmt(ast, "global_env", is_tail)
            main_lines.append(code)
            if is_tail:
                last_var = var

        if top_level_asts:
            main_lines.append(f"result = {last_var};")

        main_body = "\n".join(main_lines)
        runtime = runtime_full()
        lifted = "\n".join(self._lifted_funcs)
        mt = main_template()
        mt = mt.replace(
            "/* --- GENERATED_CODE_PLACEHOLDER --- */",
            lifted,
        )
        mt = mt.replace(
            "/* --- SCHEME_MAIN_BODY_PLACEHOLDER --- */",
            main_body,
        )
        return runtime + mt

    # ========================================================================
    # Top-level statements
    # ========================================================================

    def _compile_top_level_stmt(
        self, ast: Expr, env_name: str, tail_position: bool
    ) -> tuple[str, str]:
        """Compile a top-level form."""
        if isinstance(ast, Define):
            return self._tl_define(ast, env_name)
        else:
            return self._compile_expr(ast, env_name, tail_position)

    def _tl_define(self, ast: Define, env_name: str) -> tuple[str, str]:
        val_code, val_var = self._compile_expr(ast.value, env_name, False)
        lines = [
            val_code,
            f'env_define({env_name}, "{ast.name}", {val_var});',
        ]
        return "\n".join(lines), "SCM_NIL"

    # ========================================================================
    # Expression compilation  (returns (c_code, result_var))
    # ========================================================================

    def _compile_expr(
        self, ast: Expr, env_name: str, tail_position: bool
    ) -> tuple[str, str]:
        if isinstance(ast, IntLit):
            return self._ce_int(ast)
        elif isinstance(ast, BoolLit):
            return self._ce_bool(ast)
        elif isinstance(ast, Var):
            return self._ce_var(ast, env_name)
        elif isinstance(ast, Quote):
            return self._ce_quote(ast)
        elif isinstance(ast, If):
            return self._ce_if(ast, env_name, tail_position)
        elif isinstance(ast, Begin):
            return self._ce_begin(ast, env_name, tail_position)
        elif isinstance(ast, SetBang):
            return self._ce_setbang(ast, env_name)
        elif isinstance(ast, App):
            return self._ce_app(ast, env_name, tail_position)
        elif isinstance(ast, Lambda):
            return self._ce_lambda(ast, env_name)
        elif isinstance(ast, LetRec):
            return self._ce_letrec(ast, env_name, tail_position)
        elif isinstance(ast, Define):
            return self._tl_define(ast, env_name)
        else:
            raise CodeGenError(f"Unknown AST node: {type(ast).__name__}")

    # -- atoms ----------------------------------------------------------------

    def _ce_int(self, ast: IntLit) -> tuple[str, str]:
        v = self._fresh_tmp()
        return f"value_t* {v} = make_int({ast.value});", v

    def _ce_bool(self, ast: BoolLit) -> tuple[str, str]:
        v = self._fresh_tmp()
        val = "SCM_TRUE" if ast.value else "SCM_FALSE"
        return f"value_t* {v} = {val};", v

    def _ce_var(self, ast: Var, env_name: str) -> tuple[str, str]:
        v = self._fresh_tmp()
        return f'value_t* {v} = env_lookup({env_name}, "{ast.name}");', v

    # -- quote ----------------------------------------------------------------

    def _ce_quote(self, ast: Quote) -> tuple[str, str]:
        expr_str = self._compile_quote_datum(ast.datum)
        v = self._fresh_tmp()
        return f"value_t* {v} = {expr_str};", v

    def _compile_quote_datum(self, datum: object) -> str:
        if isinstance(datum, bool):
            return "SCM_TRUE" if datum else "SCM_FALSE"
        if isinstance(datum, int):
            return f"make_int({datum})"
        if datum == []:
            return "SCM_NIL"
        if isinstance(datum, str):
            return f'make_symbol("{datum}")'
        if isinstance(datum, list):
            expr = "SCM_NIL"
            for item in reversed(datum):
                item_expr = self._compile_quote_datum(item)
                expr = f"make_pair({item_expr}, {expr})"
            return expr
        raise CodeGenError(f"Unsupported quote datum: {datum!r}")

    # -- if -------------------------------------------------------------------

    def _ce_if(
        self, ast: If, env_name: str, tail_position: bool
    ) -> tuple[str, str]:
        # Test is never in tail position
        test_code, test_var = self._compile_expr(ast.test, env_name, False)
        # Consequent and alternative inherit tail position
        cons_code, cons_var = self._compile_expr(ast.conseq, env_name, tail_position)
        alt_code, alt_var = self._compile_expr(ast.alt, env_name, tail_position)
        r = self._fresh_tmp()
        lines = [
            test_code,
            f"value_t* {r};",
            f"if (is_true({test_var})) {{",
            _indent(cons_code),
            f"    {r} = {cons_var};",
            "} else {",
            _indent(alt_code),
            f"    {r} = {alt_var};",
            "}",
        ]
        return "\n".join(lines), r

    # -- begin ----------------------------------------------------------------

    def _ce_begin(
        self, ast: Begin, env_name: str, tail_position: bool
    ) -> tuple[str, str]:
        assert len(ast.exprs) >= 1
        parts: list[str] = []
        last_var: str = ""
        n = len(ast.exprs)
        for i, e in enumerate(ast.exprs):
            is_tail = tail_position and (i == n - 1)
            code, var = self._compile_expr(e, env_name, is_tail)
            parts.append(code)
            last_var = var
        return "\n".join(parts), last_var

    # -- set! -----------------------------------------------------------------

    def _ce_setbang(self, ast: SetBang, env_name: str) -> tuple[str, str]:
        # set! value is never in tail position
        val_code, val_var = self._compile_expr(ast.value, env_name, False)
        r = self._fresh_tmp()
        lines = [
            val_code,
            f'env_set({env_name}, "{ast.name}", {val_var});',
            f"value_t* {r} = SCM_NIL;",
        ]
        return "\n".join(lines), r

    # -- application ----------------------------------------------------------

    def _ce_app(
        self, ast: App, env_name: str, tail_position: bool
    ) -> tuple[str, str]:
        # Function and arguments are never in tail position
        fn_code, fn_var = self._compile_expr(ast.func, env_name, False)

        arg_codes: list[str] = []
        arg_vars: list[str] = []
        for a in ast.args:
            ac, av = self._compile_expr(a, env_name, False)
            arg_codes.append(ac)
            arg_vars.append(av)

        argc = len(ast.args)
        r = self._fresh_tmp()
        arr_var = self._fresh_tmp()

        lines: list[str] = []
        lines.append(fn_code)
        for ac in arg_codes:
            lines.append(ac)
        lines.append(f"value_t** {arr_var} = GC_MALLOC(sizeof(value_t*) * {argc});")
        for i, av in enumerate(arg_vars):
            lines.append(f"{arr_var}[{i}] = {av};")

        if tail_position:
            # Tail call: emit thunk instead of direct call
            lines.append(
                f"value_t* {r} = make_thunk({fn_var}, {arr_var}, {argc});"
            )
        else:
            lines.append(
                f"value_t* {r} = apply_value({fn_var}, {arr_var}, {argc});"
            )

        return "\n".join(lines), r

    # -- lambda ---------------------------------------------------------------

    def _ce_lambda(self, ast: Lambda, env_name: str) -> tuple[str, str]:
        func_name = self._fresh_func_name()
        func_def = self._compile_lambda_func(func_name, ast)
        self._lifted_funcs.append(func_def)

        arity = len(ast.params)
        r = self._fresh_tmp()
        line = f"value_t* {r} = make_closure({func_name}, {env_name}, {arity});"
        return line, r

    def _compile_lambda_func(self, func_name: str, ast: Lambda) -> str:
        params = ast.params
        arity = len(params)

        header = (
            f"static value_t* {func_name}(closure_t* self, "
            f"value_t** args, int argc) {{"
        )

        arity_check = ""
        if arity > 0:
            arity_check = (
                f"    if (argc != {arity}) runtime_error(\"arity mismatch\");\n"
            )

        env_var = "env"
        bindings: list[str] = []
        bindings.append(f"    env_t* {env_var} = make_env(self->env);")
        for i, p in enumerate(params):
            bindings.append(f'    env_define({env_var}, "{p}", args[{i}]);')

        # Lambda body is always in tail position
        body_code, body_var = self._compile_expr(ast.body, env_var, True)

        footer = f"    return {body_var};\n}}"

        parts = (
            [header]
            + ([arity_check] if arity_check else [])
            + bindings
            + [_indent(body_code)]
            + [footer]
        )
        return "\n".join(parts)

    # -- letrec ---------------------------------------------------------------

    def _ce_letrec(
        self, ast: LetRec, env_name: str, tail_position: bool
    ) -> tuple[str, str]:
        bindings = ast.bindings
        letrec_env = self._fresh_tmp()

        lines: list[str] = []
        lines.append(f"env_t* {letrec_env} = make_env({env_name});")

        # Dummy bindings
        for name, _ in bindings:
            lines.append(f'env_define({letrec_env}, "{name}", SCM_NIL);')

        # Evaluate RHS (not in tail position)
        rhs_vars: list[str] = []
        for name, rhs_ast in bindings:
            rhs_code, rhs_var = self._compile_expr(rhs_ast, letrec_env, False)
            lines.append(rhs_code)
            rhs_vars.append(rhs_var)

        # Update bindings
        for (name, _), rhs_var in zip(bindings, rhs_vars):
            lines.append(f'env_set({letrec_env}, "{name}", {rhs_var});')

        # Body inherits tail position
        body_code, body_var = self._compile_expr(ast.body, letrec_env, tail_position)
        lines.append(body_code)

        return "\n".join(lines), body_var


# ============================================================================
# Helpers
# ============================================================================

def _indent(code: str, spaces: int = 4) -> str:
    prefix = " " * spaces
    return "\n".join(
        prefix + line if line.strip() else line
        for line in code.split("\n")
    )


# ============================================================================
# Convenience function
# ============================================================================

def generate_c(asts: list[Expr]) -> str:
    """One-shot: generate ``out.c`` source from a list of desugared ASTs."""
    return CodeGen().generate(asts)
