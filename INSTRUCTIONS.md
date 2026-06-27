# Scheme サブセット処理系実装のための生成AI向け指示書

## 1. 目的

Scheme の核心的な機能を持つサブセット処理系を実装する。コンパイラ本体は Python で書き、ターゲット言語は C とする。C 側では Boehm GC, すなわち `libgc` を利用して、pair, closure, environment などのヒープオブジェクトを管理する。

この指示書は、生成AI、Codex、ChatGPT、Claude などに渡して、段階的に処理系を実装させるための仕様である。

---

## 2. 対象とする Scheme サブセット

次の機能を含める。

```scheme
quote
if
lambda
application
define または letrec
cons
car
cdr
null?
eq?
pair?
symbol?
number?
set!
begin
cond
set-car!
set-cdr!
apply
```

テストのため、次の数値プリミティブも含める。

```scheme
+
-
*
=
<
```

第1段階では `call/cc` は実装しない。`call/cc` は第3段階で CPS IR を導入した後に検討する。

---

## 3. 実装方針

以前の議論における「8. 現実的な実装段階」に従い、以下の3段階で実装する。

```text
第1段階:
  direct style C + Boehm GC
  call/cc なし
  proper tail calls は限定的

第2段階:
  tail call trampoline

第3段階:
  CPS IR
  call/cc 対応の準備
```

まずは第1段階を完成させることを優先する。

---

## 4. 全体パイプライン

第1段階の処理系は以下の流れで動く。

```text
Scheme source
→ tokenizer
→ S-expression parser
→ Core Scheme AST
→ desugar
→ direct-style C code generation
→ gcc/clang + libgc
→ native executable
```

第2段階では、末尾呼び出しを trampoline へ変換する。

```text
Core Scheme AST
→ tail-position analysis
→ trampoline-aware IR
→ C code generation
```

第3段階では CPS IR を導入する。

```text
Core Scheme AST
→ desugar
→ CPS conversion
→ closure conversion
→ C code generation
```

---

## 5. ターゲット環境

Ubuntu では以下を使う。

```bash
sudo apt update
sudo apt install -y build-essential libgc-dev
```

C コードのビルド例は以下。

```bash
gcc -O2 out.c -lgc -o out
./out
```

生成AIは、生成された C コードがこの手順でビルドできるようにすること。

---

## 6. 入力構文

入力は Scheme の S式とする。

例:

```scheme
42
#t
#f
x
'abc
'(1 2 3)
(quote datum)

(if test conseq alt)

(lambda (x y) body1 body2 ...)

(f arg1 arg2)

(define x expr)
(define (f x y) body1 body2 ...)

(letrec ((f (lambda (x) body))
         (g (lambda (y) body)))
  body)

(begin e1 e2 ... en)

(cond
  (p1 e1)
  (p2 e2)
  (else e3))

(set! x expr)

(cons e1 e2)
(car e)
(cdr e)
(null? e)
(eq? e1 e2)
(pair? e)
(symbol? e)
(number? e)

(set-car! p v)
(set-cdr! p v)

(apply f args)
```

---

## 7. S-expression parser

Python で tokenizer と S-expression parser を実装する。

### token

以下を認識する。

```text
(
)
'
symbol
integer
#t
#f
```

`;` から行末まではコメントとして無視する。

文字列は第1段階では対応しなくてよい。

### S-expression の Python 表現

以下で表す。

```text
整数     → Python int
真偽値   → Python bool
symbol   → Python str
list     → Python list
```

quote 省略形は parser で展開する。

```scheme
'x
```

は、

```scheme
(quote x)
```

にする。Python 表現では以下。

```python
["quote", "x"]
```

---

## 8. AST 設計

Python の `dataclass` で AST を定義する。

```python
from dataclasses import dataclass
from typing import Any

class Expr:
    pass

@dataclass
class IntLit(Expr):
    value: int

@dataclass
class BoolLit(Expr):
    value: bool

@dataclass
class Var(Expr):
    name: str

@dataclass
class Quote(Expr):
    datum: Any

@dataclass
class If(Expr):
    test: Expr
    conseq: Expr
    alt: Expr

@dataclass
class Lambda(Expr):
    params: list[str]
    body: Expr

@dataclass
class App(Expr):
    func: Expr
    args: list[Expr]

@dataclass
class Define(Expr):
    name: str
    value: Expr

@dataclass
class LetRec(Expr):
    bindings: list[tuple[str, Expr]]
    body: Expr

@dataclass
class Begin(Expr):
    exprs: list[Expr]

@dataclass
class SetBang(Expr):
    name: str
    value: Expr
```

`set-car!`, `set-cdr!`, `cons`, `car`, `cdr`, `apply` などは、最初は通常の `App` として扱ってよい。

---

## 9. desugar

S-expression から AST へ変換した後、以下の糖衣を基本形へ変換する。

### quote 省略形

```scheme
'expr
```

は、

```scheme
(quote expr)
```

に変換する。

### 関数定義

```scheme
(define (f x y) body1 body2)
```

は、

```scheme
(define f
  (lambda (x y)
    (begin body1 body2)))
```

に変換する。

### lambda の複数 body

```scheme
(lambda (x) e1 e2 e3)
```

は、

```scheme
(lambda (x) (begin e1 e2 e3))
```

に変換する。

### cond

```scheme
(cond
  (p1 e1)
  (p2 e2)
  (else e3))
```

は、

```scheme
(if p1
    e1
    (if p2
        e2
        e3))
```

に変換する。

### begin

式が1個だけの begin は、その式に簡約してよい。

```scheme
(begin e)
```

は、

```scheme
e
```

としてよい。

---

## 10. C 側の値表現

第1段階では、性能より分かりやすさを優先し、タグ付き構造体で Scheme 値を表す。

```c
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <gc.h>

typedef struct value value_t;
typedef struct pair pair_t;
typedef struct closure closure_t;
typedef struct env env_t;

typedef enum {
    T_INT,
    T_BOOL,
    T_SYMBOL,
    T_NIL,
    T_PAIR,
    T_CLOSURE,
    T_PRIMITIVE
} tag_t;

struct pair {
    value_t* car;
    value_t* cdr;
};

typedef value_t* (*primitive_fun_t)(value_t** args, int argc);
typedef value_t* (*entry_fun_t)(closure_t* self, value_t** args, int argc);

struct closure {
    entry_fun_t entry;
    env_t* env;
    int arity;
};

struct value {
    tag_t tag;
    union {
        long integer;
        int boolean;
        const char* symbol;
        pair_t* pair;
        closure_t* closure;
        primitive_fun_t primitive;
    } as;
};
```

`nil`, `#t`, `#f` は singleton としてよい。

```c
value_t* SCM_NIL;
value_t* SCM_TRUE;
value_t* SCM_FALSE;
```

---

## 11. Boehm GC の利用

C runtime の初期化時に必ず `GC_INIT()` を呼ぶ。

```c
int main(void) {
    GC_INIT();
    init_runtime();
    value_t* result = scheme_main();
    print_value(result);
    printf("\n");
    return 0;
}
```

ヒープオブジェクトは `GC_MALLOC` で確保する。

```c
value_t* alloc_value(tag_t tag) {
    value_t* v = GC_MALLOC(sizeof(value_t));
    v->tag = tag;
    return v;
}
```

`pair_t`, `closure_t`, `env_t`, `binding_t` も `GC_MALLOC` で確保する。`free` は使わない。

---

## 12. 環境表現

第1段階では、環境を連想リストとして表す。

```c
typedef struct binding {
    const char* name;
    value_t* value;
    struct binding* next;
} binding_t;

struct env {
    binding_t* bindings;
    env_t* parent;
};
```

必要な関数:

```c
env_t* env_extend(env_t* parent);
void env_define(env_t* env, const char* name, value_t* value);
value_t* env_lookup(env_t* env, const char* name);
void env_set(env_t* env, const char* name, value_t* value);
```

`set!` は `env_set` に変換する。

---

## 13. 関数とクロージャ

すべての Scheme 関数は以下の C シグネチャにする。

```c
typedef value_t* (*entry_fun_t)(closure_t* self, value_t** args, int argc);
```

自由変数は `self->env` から参照する。

Scheme の lambda:

```scheme
(lambda (x y) body)
```

は、C の関数本体とクロージャ生成に分ける。

概念例:

```c
value_t* lambda_0(closure_t* self, value_t** args, int argc) {
    if (argc != 2) runtime_error("arity mismatch");
    env_t* env = env_extend(self->env);
    env_define(env, "x", args[0]);
    env_define(env, "y", args[1]);
    return compiled_body(env);
}
```

クロージャ生成:

```c
value_t* make_closure(entry_fun_t entry, env_t* env, int arity) {
    value_t* v = alloc_value(T_CLOSURE);
    closure_t* c = GC_MALLOC(sizeof(closure_t));
    c->entry = entry;
    c->env = env;
    c->arity = arity;
    v->as.closure = c;
    return v;
}
```

---

## 14. application

Scheme の関数適用:

```scheme
(f a b)
```

は、以下のような C に変換する。

```c
value_t* fn = ...;
value_t** args = GC_MALLOC(sizeof(value_t*) * 2);
args[0] = ...;
args[1] = ...;
value_t* result = apply_value(fn, args, 2);
```

`apply_value` は closure と primitive を区別する。

```c
value_t* apply_value(value_t* fn, value_t** args, int argc) {
    if (fn->tag == T_CLOSURE) {
        closure_t* c = fn->as.closure;
        if (c->arity >= 0 && c->arity != argc) {
            runtime_error("arity mismatch");
        }
        return c->entry(c, args, argc);
    }

    if (fn->tag == T_PRIMITIVE) {
        return fn->as.primitive(args, argc);
    }

    runtime_error("not a function");
    return SCM_NIL;
}
```

---

## 15. apply

Scheme の:

```scheme
(apply f args)
```

を実装する。最初は `args` が proper list であることを仮定してよい。

C 側プリミティブ例:

```c
value_t* prim_apply(value_t** args, int argc) {
    if (argc != 2) runtime_error("apply expects 2 args");

    value_t* fn = args[0];
    value_t* list = args[1];

    int n = list_length(list);
    value_t** argv = GC_MALLOC(sizeof(value_t*) * n);

    for (int i = 0; i < n; i++) {
        argv[i] = pair_car(list);
        list = pair_cdr(list);
    }

    return apply_value(fn, argv, n);
}
```

---

## 16. quote

`quote` は C runtime の値構築コードに変換する。

例:

```scheme
'abc
```

は、

```c
make_symbol("abc")
```

へ変換する。

```scheme
'(1 2 3)
```

は、

```c
make_pair(make_int(1),
  make_pair(make_int(2),
    make_pair(make_int(3), SCM_NIL)))
```

へ変換する。

第1段階の quote datum は以下に限定する。

```text
integer
boolean
symbol
proper list
nil
```

dotted pair は後回しでもよい。

---

## 17. プリミティブ関数

以下を runtime に実装し、global env に登録する。

```scheme
+
-
*
=
<
cons
car
cdr
null?
eq?
pair?
symbol?
number?
set-car!
set-cdr!
apply
```

### Scheme の真偽値規則

Scheme では `#f` だけが偽であり、それ以外は真とする。

```c
int is_true(value_t* v) {
    return v != SCM_FALSE;
}
```

### eq?

最初は pointer identity でよい。ただし、整数、真偽値、nil については値比較してもよい。

---

## 18. C コード生成方針

第1段階では可読性を優先する。

単一の `out.c` に以下を出してよい。

```text
includes
runtime definitions
generated lambda functions
scheme_main
main
```

後で分割してもよい。

### 一時変数

式の評価結果は C の一時変数に束縛する。

```c
value_t* tmp0 = ...;
value_t* tmp1 = ...;
```

### if

```c
value_t* test = ...;
if (is_true(test)) {
    result = ...;
} else {
    result = ...;
}
```

### begin

式列を順に評価し、最後の値を返す。

```c
value_t* tmp0 = ...;
value_t* tmp1 = ...;
value_t* result = tmp1;
```

### set!

```scheme
(set! x 10)
```

は、

```c
env_set(env, "x", make_int(10));
```

へ変換する。戻り値は `SCM_NIL` でよい。

### define

トップレベルの `define` は、global env への束縛として扱う。

```scheme
(define x 10)
(+ x 5)
```

は、`scheme_main` の中で以下のように処理する。

```c
env_define(global_env, "x", make_int(10));
...
```

---

## 19. letrec

`letrec` は再帰関数を定義するために使う。

例:

```scheme
(letrec ((fact
          (lambda (n)
            (if (= n 0)
                1
                (* n (fact (- n 1)))))))
  (fact 5))
```

第1段階では以下の方式で実装する。

1. 新しい環境 `env2` を作る
2. 各束縛名に一旦ダミー値を入れる
3. 各右辺を `env2` のもとで評価する
4. ダミー束縛を実値に更新する
5. 本体を `env2` のもとで評価する

---

## 20. 推奨ファイル構成

```text
scheme_compiler/
  README.md
  pyproject.toml
  src/
    scheme_compiler/
      __init__.py
      sexp.py
      ast.py
      desugar.py
      codegen_c.py
      runtime_c.py
      driver.py
  tests/
    test_sexp.py
    test_desugar.py
    test_codegen.py
  examples/
    fact.scm
    list.scm
```

---

## 21. CLI

最低限、以下の CLI を用意する。

```bash
python -m scheme_compiler.driver examples/fact.scm -o out.c
gcc -O2 out.c -lgc -o out
./out
```

可能なら、compile, build, run をまとめる。

```bash
python -m scheme_compiler.driver examples/fact.scm --run
```

---

## 22. 実装手順

生成AIは以下の順に実装すること。

### Step 1: S式 parser

1. `sexp.py` を作る
2. tokenizer を実装する
3. `;` コメントに対応する
4. quote 省略形に対応する
5. `parse_many(source)` を実装する
6. 単体テストを書く

### Step 2: AST 変換

1. `ast.py` に AST dataclass を定義する
2. S式から AST へ変換する
3. special form を判定する
4. application を AST 化する
5. エラー時に分かりやすいメッセージを出す

### Step 3: desugar

1. `cond` を `if` に変換する
2. 関数形式の `define` を `lambda` に変換する
3. 複数 body を `begin` に変換する
4. quote datum を runtime value 生成対象として保持する

### Step 4: C runtime

1. `runtime_c.py` に C runtime の文字列を置く
2. `value_t`, `pair_t`, `closure_t`, `env_t` を定義する
3. `make_int`, `make_bool`, `make_symbol`, `make_pair` を実装する
4. `car`, `cdr`, `set_car`, `set_cdr` を実装する
5. `print_value` を実装する
6. `apply_value` を実装する
7. primitive を global env に登録する

### Step 5: direct-style C code generator

1. `codegen_c.py` を作る
2. AST から C 式と C 文を生成する
3. 一時変数生成器を作る
4. lambda を C 関数として持ち上げる
5. クロージャ生成コードを生成する
6. top-level define を global env への登録に変換する
7. `scheme_main` を生成する

### Step 6: ビルドと実行

1. `driver.py` を作る
2. `.scm` ファイルを読み込む
3. `out.c` を生成する
4. `--run` 指定時は `gcc -O2 out.c -lgc -o out` を実行する
5. 実行結果を表示する

### Step 7: テスト整備

1. 基本機能のテストを作る
2. factorial を通す
3. quote list を通す
4. mutation を通す
5. apply を通す

---

## 23. 必須テスト

### 数値

```scheme
(+ 1 2)
```

期待値:

```text
3
```

### if

```scheme
(if #f 1 2)
```

期待値:

```text
2
```

### quote symbol

```scheme
'abc
```

期待値:

```text
abc
```

### quote list

```scheme
'(1 2 3)
```

期待値:

```text
(1 2 3)
```

### cons/car/cdr

```scheme
(car (cons 1 2))
```

期待値:

```text
1
```

```scheme
(cdr (cons 1 2))
```

期待値:

```text
2
```

### null?

```scheme
(null? '())
```

期待値:

```text
#t
```

### pair?

```scheme
(pair? (cons 1 2))
```

期待値:

```text
#t
```

### symbol?

```scheme
(symbol? 'abc)
```

期待値:

```text
#t
```

### number?

```scheme
(number? 123)
```

期待値:

```text
#t
```

### eq?

```scheme
(eq? 'a 'a)
```

期待値:

```text
#t
```

### lambda application

```scheme
((lambda (x) (+ x 1)) 10)
```

期待値:

```text
11
```

### define

```scheme
(define x 10)
(+ x 5)
```

期待値:

```text
15
```

### function define

```scheme
(define (add1 x) (+ x 1))
(add1 10)
```

期待値:

```text
11
```

### begin

```scheme
(begin
  1
  2
  3)
```

期待値:

```text
3
```

### set!

```scheme
(define x 1)
(begin
  (set! x 10)
  x)
```

期待値:

```text
10
```

### cond

```scheme
(cond
  (#f 1)
  (#f 2)
  (else 3))
```

期待値:

```text
3
```

### set-car!

```scheme
(define p (cons 1 2))
(begin
  (set-car! p 10)
  (car p))
```

期待値:

```text
10
```

### set-cdr!

```scheme
(define p (cons 1 2))
(begin
  (set-cdr! p 20)
  (cdr p))
```

期待値:

```text
20
```

### apply

```scheme
(apply + '(1 2 3))
```

期待値:

```text
6
```

### letrec factorial

```scheme
(letrec ((fact
          (lambda (n)
            (if (= n 0)
                1
                (* n (fact (- n 1)))))))
  (fact 5))
```

期待値:

```text
120
```

---

## 24. 第2段階: tail call trampoline

第1段階が動いた後、第2段階で proper tail calls に近づける。

### 問題

Scheme では末尾呼び出しはスタックを増やしてはいけない。しかし、C に素直に変換すると C スタックが増える。

### 方針

末尾位置の関数呼び出しを、直接 C call せず、次に実行すべき call object を返す形にする。

```c
typedef struct thunk {
    value_t* fn;
    value_t** args;
    int argc;
} thunk_t;
```

実行器は以下のようなループにする。

```c
while (is_thunk(v)) {
    v = run_thunk(v);
}
```

### 実装要件

1. AST において tail position を解析する
2. tail call を特別な IR に変換する
3. C 側で trampoline loop を用意する
4. 非末尾呼び出しは通常通り C call でよい
5. 深い末尾再帰が C スタックを消費しないことを確認する

### テスト

```scheme
(letrec ((loop
          (lambda (n acc)
            (if (= n 0)
                acc
                (loop (- n 1) (+ acc 1))))))
  (loop 1000000 0))
```

期待値:

```text
1000000
```

---

## 25. 第3段階: CPS IR

第3段階では CPS IR を導入する。

### 目的

CPS によって、制御フローを明示化する。

```text
direct style:
  式は値を返す

CPS:
  式は値を継続に渡す
```

### 利点

```text
proper tail calls を自然に扱える
call/cc の導入が容易になる
評価順序が明示される
継続が通常のクロージャとして扱える
```

### CPS 後の関数シグネチャ案

```c
value_t* f(closure_t* self, value_t** args, int argc, value_t* k);
```

または、関数と継続を同じ closure 型で扱い、引数配列で渡してもよい。

```c
value_t* apply_cps(value_t* fn, value_t** args, int argc, value_t* k);
```

### 追加課題

1. CPS AST を定義する
2. direct AST から CPS AST への変換を実装する
3. administrative redex を削減する
4. CPS 後に closure conversion を行う
5. C code generator を CPS 用に拡張する
6. `call/cc` を追加する準備をする

---

## 26. 実装時の制約

生成AIは以下を守ること。

1. 1ファイルが巨大になりすぎる場合は分割する
2. 各段階にテストを追加する
3. 例外時は分かりやすいエラーを出す
4. AST と IR は `dataclass` で明示する
5. parser, desugar, codegen, runtime を分離する
6. README に実行手順を書く
7. 第1段階では性能より正しさと見通しを優先する
8. `malloc` ではなく `GC_MALLOC` を使う
9. `set-car!` と `set-cdr!` を入れるため、pair は mutable にする
10. Scheme では `#f` 以外は真であることに注意する

---

## 27. 受け入れ条件

第1段階の受け入れ条件は以下。

1. `(+ 1 2)` が `3` を出す
2. `'(1 2 3)` が `(1 2 3)` を出す
3. `(car (cons 1 2))` が `1` を出す
4. `(cdr (cons 1 2))` が `2` を出す
5. `((lambda (x) (+ x 1)) 10)` が `11` を出す
6. `(define (add1 x) (+ x 1)) (add1 10)` が `11` を出す
7. `set!` が動く
8. `set-car!` と `set-cdr!` が動く
9. `cond` が動く
10. `apply` が動く
11. `letrec` factorial が `120` を出す
12. 生成 C コードが `gcc -O2 out.c -lgc -o out` でビルドできる
13. Boehm GC を使い、手動 `free` に依存しない

---

## 28. 最終的な発展目標

第1段階が動いたら、以下へ進める。

```text
1. lexical address conversion
2. environment lookup の高速化
3. tail call trampoline
4. CPS IR
5. call/cc
6. quasiquote
7. macro の一部
8. self-hosted または meta-circular evaluator の実行
```

meta-circular evaluator を動かすには、以下が重要になる。

```scheme
quote
lambda
application
if
define
set!
begin
cons
car
cdr
null?
eq?
pair?
symbol?
number?
apply
```

したがって、このサブセットは meta-circular evaluator へ進むための土台として設計されている。
