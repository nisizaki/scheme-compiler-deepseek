# Scheme Subset Compiler

A Scheme subset compiler written in Python, targeting C with Boehm GC.

## Overview

This compiler implements a core subset of Scheme and compiles it to
native code via C.  Memory management is handled by Boehm GC (`libgc`),
so the generated code never calls `free`.

### Implementation Phases

| Phase | Description | Status |
|-------|-------------|--------|
| 1 | Direct-style C code generation + Boehm GC | ✅ |
| 2 | Tail-call trampoline (proper tail calls) | ✅ |
| 3 | CPS IR + `call/cc` support | ✅ |

### Pipeline

```
Scheme source → tokenizer → S-expression parser → AST → desugar
    → C code generation → gcc + libgc → native executable
```

## Quick Start

### Prerequisites

```bash
sudo apt install -y build-essential libgc-dev
```

### Compile & Run

```bash
cd scheme-compiler-deepseek

# Compile Scheme → C
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver examples/fact.scm -o out.c

# Build & run
gcc -O2 out.c -lgc -o out && ./out
# → 120

# Or one-shot
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver examples/fact.scm --run
# → 120
```

## Example

```scheme
;; factorial
(letrec ((fact
          (lambda (n)
            (if (= n 0)
                1
                (* n (fact (- n 1)))))))
  (fact 5))
;; → 120

;; deep tail recursion (no stack overflow)
(letrec ((loop
          (lambda (n acc)
            (if (= n 0)
                acc
                (loop (- n 1) (+ acc 1))))))
  (loop 100000 0))
;; → 100000
```

## Supported Features

- Integers, booleans (`#t` / `#f`), symbols, pairs, closures
- `quote`, `if`, `lambda`, `define`, `letrec`, `begin`, `set!`, `cond`
- Primitives: `+`, `-`, `*`, `=`, `<`, `cons`, `car`, `cdr`, `null?`, `eq?`, `pair?`, `symbol?`, `number?`, `set-car!`, `set-cdr!`, `apply`
- Proper tail calls (trampoline)
- `call/cc` (CPS mode)

## Tests

```bash
PYTHONPATH=scheme_compiler/src python3 -m pytest scheme_compiler/tests/ -v
# 251 tests (250 passed)
```

## Documentation

- [LANGUAGE.md](LANGUAGE.md) — Language specification
- [USER_MANUAL.md](USER_MANUAL.md) — Installation & usage guide
- [INSTRUCTIONS.md](INSTRUCTIONS.md) — Implementation notes (Japanese)
