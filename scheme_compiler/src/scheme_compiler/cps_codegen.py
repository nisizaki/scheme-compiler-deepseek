"""CPS C code generator — v2.

Generates C code from CPS IR using the existing runtime with
CPS calling conventions.  Every compiled expression returns
(code, result_var) where result_var holds the thunk for the
continuation application.
"""

from __future__ import annotations

from scheme_compiler.runtime_c import runtime_full, main_template
from scheme_compiler.cps_ir import (
    KAtom, KVar, KLit, KQuote,
    KExpr, KAtomExpr, KIf, KApply, KPrim, KSetBang, KSeq, KLet, KFix, KHalt,
    KLambda, KCpsProgram,
)


class CpsCodeGenError(Exception):
    pass


class CpsCodeGen:
    def __init__(self) -> None:
        self._tmp_counter = 0
        self._func_counter = 0
        self._lifted_funcs: list[str] = []
        self._env_stack: list[str] = ["env"]

    def _fresh_tmp(self) -> str:
        name = f"tmp{self._tmp_counter}"
        self._tmp_counter += 1
        return name

    def _fresh_func_name(self) -> str:
        name = f"lambda_{self._func_counter}"
        self._func_counter += 1
        return name

    # ================================================================
    # Main entry
    # ================================================================

    def generate(self, program: KCpsProgram) -> str:
        # Pre-lift all defined functions, tracking (name, func_name, arity)
        lifted_defs: list[tuple[str, str, int]] = []
        for name, val in program.defs:
            if isinstance(val, KLambda):
                func_name = self._fresh_func_name()
                func_def = self._compile_lambda_func(func_name, val)
                self._lifted_funcs.append(func_def)
                arity = len(val.params) + 1
                lifted_defs.append((name, func_name, arity))
            elif isinstance(val, KAtom):
                lifted_defs.append((name, "", 0))  # marker for atom

        body_code, body_var = self._compile_expr(program.main)

        main_lines: list[str] = [
            "env_t* env = global_env;",
            'env_define(global_env, "_halt", make_halt_kont());',
        ]
        for name, val in program.defs:
            if isinstance(val, KAtom):
                atom_code, atom_var = self._load_atom(val)
                main_lines.append(atom_code)
                main_lines.append(
                    f'env_define(global_env, "{name}", {atom_var});'
                )

        # KLambda defs: make_closure and define in global_env
        for name, func_name, arity in lifted_defs:
            if func_name:  # not an atom marker
                main_lines.append(
                    f'env_define(global_env, "{name}", '
                    f'make_closure({func_name}, global_env, {arity}));'
                )

        main_lines.append(body_code)
        main_lines.append(f"return {body_var};")
        main_body = "\n".join(main_lines)

        runtime = runtime_full()
        lifted = "\n".join(self._lifted_funcs)
        mt = main_template()
        mt = mt.replace("/* --- GENERATED_CODE_PLACEHOLDER --- */", lifted)
        mt = mt.replace("/* --- SCHEME_MAIN_BODY_PLACEHOLDER --- */", main_body)
        return runtime + mt

    # ================================================================
    # Expression compilation → (c_code, result_var)
    # ================================================================

    def _compile_expr(self, expr: KExpr) -> tuple[str, str]:
        if isinstance(expr, KAtomExpr):
            return self._c_atom_expr(expr)
        elif isinstance(expr, KIf):
            return self._c_if(expr)
        elif isinstance(expr, KApply):
            return self._c_apply(expr)
        elif isinstance(expr, KPrim):
            return self._c_prim(expr)
        elif isinstance(expr, KSetBang):
            return self._c_setbang(expr)
        elif isinstance(expr, KSeq):
            return self._c_seq(expr)
        elif isinstance(expr, KLet):
            return self._c_let(expr)
        elif isinstance(expr, KFix):
            return self._c_fix(expr)
        elif isinstance(expr, KHalt):
            return self._c_halt(expr)
        else:
            raise CpsCodeGenError(f"Unknown CPS expr: {type(expr).__name__}")

    # -- AtomExpr ----------------------------------------------------

    def _c_atom_expr(self, expr: KAtomExpr) -> tuple[str, str]:
        val_code, val_var = self._load_atom(expr.atom)
        kont_code, kont_var = self._load_atom(expr.kont)
        r = self._fresh_tmp()
        lines = [
            val_code,
            kont_code,
            f"value_t** {r}_args = GC_MALLOC(sizeof(value_t*) * 1);",
            f"{r}_args[0] = {val_var};",
            f"value_t* {r} = make_thunk({kont_var}, {r}_args, 1);",
        ]
        return "\n".join(lines), r

    # -- If -----------------------------------------------------------

    def _c_if(self, expr: KIf) -> tuple[str, str]:
        test_code, test_var = self._load_atom(expr.test)
        r = self._fresh_tmp()
        cons_code, cons_var = self._compile_expr(expr.conseq)
        alt_code, alt_var = self._compile_expr(expr.alt)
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

    # -- Apply --------------------------------------------------------

    def _c_apply(self, expr: KApply) -> tuple[str, str]:
        func_code, func_var = self._load_atom(expr.func)
        kont_code, kont_var = self._load_atom(expr.kont)
        arg_codes: list[str] = [func_code, kont_code]
        arg_vars: list[str] = []
        for a in expr.args:
            ac, av = self._load_atom(a)
            arg_codes.append(ac)
            arg_vars.append(av)

        total = len(expr.args) + 1
        r = self._fresh_tmp()
        arr = self._fresh_tmp()
        lines = arg_codes
        lines.append(f"value_t** {arr} = GC_MALLOC(sizeof(value_t*) * {total});")
        for i, av in enumerate(arg_vars):
            lines.append(f"{arr}[{i}] = {av};")
        lines.append(f"{arr}[{total - 1}] = {kont_var};")
        lines.append(f"value_t* {r} = make_thunk({func_var}, {arr}, {total});")
        return "\n".join(lines), r

    # -- Primitive ----------------------------------------------------

    def _c_prim(self, expr: KPrim) -> tuple[str, str]:
        kont_code, kont_var = self._load_atom(expr.kont)
        arg_codes: list[str] = [kont_code]
        arg_vars: list[str] = []
        for a in expr.args:
            ac, av = self._load_atom(a)
            arg_codes.append(ac)
            arg_vars.append(av)

        argc = len(expr.args)
        prim_var = self._fresh_tmp()
        lines = arg_codes
        cur_env = self._env_stack[-1]
        lines.append(
            f'value_t* {prim_var} = env_lookup({cur_env}, "{expr.prim}");'
        )

        if expr.prim == "call/cc":
            # call/cc takes (fn, kont) — pass the current continuation
            total = argc + 1
            lines.append(
                f"value_t** {prim_var}_args = "
                f"GC_MALLOC(sizeof(value_t*) * {total});"
            )
            for i, av in enumerate(arg_vars):
                lines.append(f"{prim_var}_args[{i}] = {av};")
            lines.append(f"{prim_var}_args[{argc}] = {kont_var};")
            # call/cc returns the result of (f kont); kont is applied internally
            r = self._fresh_tmp()
            lines.append(
                f"value_t* {r} = apply_value({prim_var}, "
                f"{prim_var}_args, {total});"
            )
            return "\n".join(lines), r
        else:
            lines.append(
                f"value_t** {prim_var}_args = "
                f"GC_MALLOC(sizeof(value_t*) * {argc});"
            )
            for i, av in enumerate(arg_vars):
                lines.append(f"{prim_var}_args[{i}] = {av};")
            result_tmp = self._fresh_tmp()
            lines.append(
                f"value_t* {result_tmp} = apply_value"
                f"({prim_var}, {prim_var}_args, {argc});"
            )
            # Apply kont to result
            r = self._fresh_tmp()
            lines.append(
                f"value_t** {r}_kargs = GC_MALLOC(sizeof(value_t*) * 1);"
            )
            lines.append(f"{r}_kargs[0] = {result_tmp};")
            lines.append(
                f"value_t* {r} = make_thunk({kont_var}, {r}_kargs, 1);"
            )
            return "\n".join(lines), r

    # -- Set! ---------------------------------------------------------

    def _c_setbang(self, expr: KSetBang) -> tuple[str, str]:
        val_code, val_var = self._load_atom(expr.value)
        kont_code, kont_var = self._load_atom(expr.kont)
        cur_env = self._env_stack[-1]
        r = self._fresh_tmp()
        lines = [
            val_code,
            kont_code,
            f'env_set({cur_env}, "{expr.var}", {val_var});',
            f"value_t** {r}_args = GC_MALLOC(sizeof(value_t*) * 1);",
            f"{r}_args[0] = SCM_NIL;",
            f"value_t* {r} = make_thunk({kont_var}, {r}_args, 1);",
        ]
        return "\n".join(lines), r

    # -- Seq ----------------------------------------------------------

    def _c_seq(self, expr: KSeq) -> tuple[str, str]:
        first_code, _ = self._compile_expr(expr.first)
        second_code, second_var = self._compile_expr(expr.second)
        return first_code + "\n" + second_code, second_var

    # -- Let ----------------------------------------------------------

    def _c_let(self, expr: KLet) -> tuple[str, str]:
        """KLet(var, value, body):
        Create a small kont closure that binds *var* and runs *body*,
        define it as *var* in env, then compile *value*.
        """
        kont_name = self._fresh_func_name()

        # Compile body in the kont function's env context ("env")
        saved_stack = list(self._env_stack)
        self._env_stack = ["env"]
        body_code, body_var = self._compile_expr(expr.body)
        self._env_stack = saved_stack
        kont_func = (
            f"static value_t* {kont_name}"
            f"(closure_t* self, value_t** args, int argc) {{\n"
            f"    env_t* env = make_env(self->env);\n"
            f'    env_define(env, "{expr.var}", args[0]);\n'
            f"{_indent(body_code)}\n"
            f"    return {body_var};\n"
            f"}}"
        )
        self._lifted_funcs.append(kont_func)

        kont_var = self._fresh_tmp()
        cur_env = self._env_stack[-1]
        lines = [
            f"value_t* {kont_var} = make_closure({kont_name}, {cur_env}, -1);",
            f'env_define({cur_env}, "{expr.var}", {kont_var});',
        ]

        value_code, value_var = self._compile_expr(expr.value)
        lines.append(value_code)
        return "\n".join(lines), value_var

    # -- Fix ----------------------------------------------------------

    def _c_fix(self, expr: KFix) -> tuple[str, str]:
        letrec_env = self._fresh_tmp()
        parent_env = self._env_stack[-1]
        lines = [f"env_t* {letrec_env} = make_env({parent_env});"]

        for name, _ in expr.bindings:
            lines.append(f'env_define({letrec_env}, "{name}", SCM_NIL);')

        for name, klam in expr.bindings:
            func_name = self._fresh_func_name()
            func_def = self._compile_lambda_func(func_name, klam)
            self._lifted_funcs.append(func_def)
            arity = len(klam.params) + 1
            closure_var = self._fresh_tmp()
            lines.append(
                f"value_t* {closure_var} = make_closure("
                f"{func_name}, {letrec_env}, {arity});"
            )
            lines.append(f'env_set({letrec_env}, "{name}", {closure_var});')

        self._env_stack.append(letrec_env)
        body_code, body_var = self._compile_expr(expr.body)
        self._env_stack.pop()
        lines.append(body_code)
        return "\n".join(lines), body_var

    # -- Halt ---------------------------------------------------------

    def _c_halt(self, expr: KHalt) -> tuple[str, str]:
        val_code, val_var = self._load_atom(expr.value)
        r = self._fresh_tmp()
        lines = [
            val_code,
            f"value_t** {r}_args = GC_MALLOC(sizeof(value_t*) * 1);",
            f"{r}_args[0] = {val_var};",
            f"value_t* {r} = make_thunk(halt_kont, {r}_args, 1);",
        ]
        return "\n".join(lines), r

    # ================================================================
    # Lambda function generation
    # ================================================================

    def _compile_lambda_func(self, func_name: str, klam: KLambda) -> str:
        params = klam.params
        kont_param = klam.kont_param
        user_arity = len(params)
        total_arity = user_arity + 1

        header = (
            f"static value_t* {func_name}(closure_t* self, "
            f"value_t** args, int argc) {{"
        )
        arity_check = (
            f"    if (argc != {total_arity}) "
            f'runtime_error("arity mismatch");\n'
        )

        env_var = "env"
        bindings: list[str] = []
        bindings.append(f"    env_t* {env_var} = make_env(self->env);")
        for i, p in enumerate(params):
            bindings.append(f'    env_define({env_var}, "{p}", args[{i}]);')
        bindings.append(
            f'    env_define({env_var}, "{kont_param}", args[{user_arity}]);'
        )

        body_code, body_var = self._compile_expr(klam.body)

        footer = f"    return {body_var};\n}}"
        parts = [header, arity_check] + bindings + [_indent(body_code)] + [footer]
        return "\n".join(parts)

    # ================================================================
    # Atom loading → (c_code, var_name)
    # ================================================================

    def _load_atom(self, atom: KAtom) -> tuple[str, str]:
        if isinstance(atom, KVar):
            v = self._fresh_tmp()
            cur_env = self._env_stack[-1]
            return f'value_t* {v} = env_lookup({cur_env}, "{atom.name}");', v
        elif isinstance(atom, KLit):
            v = self._fresh_tmp()
            if isinstance(atom.value, bool):
                val = "SCM_TRUE" if atom.value else "SCM_FALSE"
                return f"value_t* {v} = {val};", v
            else:
                return f"value_t* {v} = make_int({atom.value});", v
        elif isinstance(atom, KQuote):
            v = self._fresh_tmp()
            expr_str = self._compile_quote_datum(atom.datum)
            return f"value_t* {v} = {expr_str};", v
        else:
            raise CpsCodeGenError(f"Unknown atom: {type(atom).__name__}")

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
        raise CpsCodeGenError(f"Unsupported quote datum: {datum!r}")


def _indent(code: str, spaces: int = 4) -> str:
    prefix = " " * spaces
    return "\n".join(
        prefix + line if line.strip() else line
        for line in code.split("\n")
    )


def generate_cps(program: KCpsProgram) -> str:
    return CpsCodeGen().generate(program)
