#!/usr/bin/env python3
"""Scheme subset compiler — driver (CLI).

Usage::

    python -m scheme_compiler.driver input.scm -o out.c
    python -m scheme_compiler.driver input.scm --run
    python -m scheme_compiler.driver input.scm -o out.c --compile --run
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from scheme_compiler.sexp import parse_many
from scheme_compiler.ast import s_expr_to_ast
from scheme_compiler.desugar import desugar
from scheme_compiler.codegen_c import generate_c


def _read_source(path: str) -> str:
    """Read Scheme source from *path* (``-`` for stdin)."""
    if path == "-":
        return sys.stdin.read()
    with open(path, "r") as f:
        return f.read()


def compile_source(source: str) -> str:
    """Run the full pipeline on *source* and return C code as a string."""
    sexps = parse_many(source)
    asts = [desugar(s_expr_to_ast(s)) for s in sexps]
    return generate_c(asts)


def _build_and_run(c_source: str, exe_path: str | None = None) -> tuple[int, str, str]:
    """Compile *c_source* with gcc and optionally run it.

    Returns (exit_code, stdout, stderr).
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        c_file = os.path.join(tmpdir, "out.c")
        exe_file = exe_path or os.path.join(tmpdir, "out")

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
            capture_output=True, text=True, timeout=30,
        )
        return run_result.returncode, run_result.stdout, run_result.stderr


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scheme subset compiler (target: C + Boehm GC)",
    )
    parser.add_argument(
        "input",
        help="Input .scm file (use '-' for stdin)",
    )
    parser.add_argument(
        "-o", "--output",
        default=None,
        help="Output C file (default: out.c)",
    )
    parser.add_argument(
        "--compile",
        action="store_true",
        default=False,
        help="Compile the generated C code with gcc",
    )
    parser.add_argument(
        "--run",
        action="store_true",
        default=False,
        help="Run the compiled binary and print its output",
    )
    parser.add_argument(
        "--exe",
        default=None,
        help="Executable path (default: ./out)",
    )

    args = parser.parse_args(argv)

    # Read source
    try:
        source = _read_source(args.input)
    except FileNotFoundError:
        print(f"Error: file not found: {args.input}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"Error reading {args.input}: {e}", file=sys.stderr)
        return 1

    # Compile Scheme → C
    try:
        c_source = compile_source(source)
    except Exception as e:
        print(f"Compilation error: {e}", file=sys.stderr)
        return 1

    # Write C output
    output_path = args.output or "out.c"
    try:
        with open(output_path, "w") as f:
            f.write(c_source)
        if not args.compile and not args.run:
            print(f"Wrote {output_path}")
    except OSError as e:
        print(f"Error writing {output_path}: {e}", file=sys.stderr)
        return 1

    # Build & run
    if args.compile or args.run:
        exe_path = args.exe or (
            os.path.splitext(output_path)[0]
            if output_path != "out.c"
            else "./out"
        )
        exit_code, stdout, stderr = _build_and_run(c_source, exe_path)

        if exit_code != 0:
            if stderr:
                print(stderr, file=sys.stderr)
            else:
                print(f"Build/run failed with exit code {exit_code}", file=sys.stderr)
            return exit_code or 1

        if args.run:
            sys.stdout.write(stdout)

    return 0


if __name__ == "__main__":
    sys.exit(main())
