# Scheme Subset Language Manual

> **実装段階**: 第3段階（CPS IR）まで実装済み  
> **コンパイラ**: Python → C (Boehm GC)  
> **テスト**: 251 tests (250 passed, 1 known limitation)

---

## 1. 概要

本処理系は Scheme のサブセットを C 言語にコンパイルする。
ターゲットは Boehm GC (`libgc`) を用いた native code である。

実装は以下の3段階で構成される：

| 段階 | 内容 | 状態 |
|---|---|---|
| 第1段階 | direct-style C + Boehm GC | ✅ 完了 |
| 第2段階 | tail-call trampoline | ✅ 完了 |
| 第3段階 | CPS IR + call/cc | ✅ 完了 |

---

## 2. 構文

### 2.1 リテラル

```scheme
42          ; 整数
-5          ; 負の整数
#t          ; 真
#f          ; 偽
```

### 2.2 シンボル

```scheme
x
foo-bar
null?
set!
+
```

シンボルは `( ) ' " # ;` および空白文字を含まない文字列。

### 2.3 クォート

```scheme
'abc        ; → (quote abc)
'42         ; → (quote 42)
'(1 2 3)    ; → (quote (1 2 3))
'()         ; → (quote ())
```

クォートの省略形 `'datum` は S式パーサが `(quote datum)` に展開する。

### 2.4 コメント

`;` から行末まではコメント。

```scheme
; これはコメント
(+ 1 2)  ; 行末コメント
```

### 2.5 文字列

第1段階では非対応。

---

## 3. 特殊形式

### 3.1 `quote`

```scheme
(quote datum)
'datum
```

quote の対象 (datum) は以下に限定：
- 整数
- 真偽値
- シンボル
- proper list
- nil (`()`)

dotted pair は未対応。

### 3.2 `if`

```scheme
(if test conseq alt)
```

`#f` 以外のすべての値は真と判定される（Scheme 標準に準拠）。

```scheme
(if #t 1 2)     ; → 1
(if #f 1 2)     ; → 2
(if 0 1 2)      ; → 1  （0 は真）
```

### 3.3 `lambda`

```scheme
(lambda (param ...) body ...)
```

複数の body 式は暗黙の `begin` で包まれる：

```scheme
(lambda (x) (set! y 1) (+ x y))
;; 等価: (lambda (x) (begin (set! y 1) (+ x y)))
```

### 3.4 `define`

変数定義：
```scheme
(define x 10)
(define flag #t)
```

関数定義（糖衣構文）：
```scheme
(define (f x y) body ...)
;; 等価: (define f (lambda (x y) body ...))
```

### 3.5 `letrec`

```scheme
(letrec ((var init) ...) body ...)
```

再帰関数や相互再帰に使用。

```scheme
(letrec ((fact
          (lambda (n)
            (if (= n 0)
                1
                (* n (fact (- n 1)))))))
  (fact 5))
;; → 120
```

### 3.6 `begin`

```scheme
(begin expr ...)
```

式を順に評価し、最後の式の値を返す。

```scheme
(begin 1 2 3)   ; → 3
```

`(begin e)` （単一式）は `e` に簡約される。

### 3.7 `set!`

```scheme
(set! var expr)
```

変数の値を破壊的に変更する。戻り値は未規定（実装上は `#f`）。

```scheme
(define x 1)
(begin (set! x 10) x)   ; → 10
```

### 3.8 `cond`

```scheme
(cond (test1 expr1)
      (test2 expr2)
      ...
      (else exprN))
```

`if` のネストに脱糖される。

```scheme
(cond (#f 1) (#t 2) (else 3))   ; → 2
(cond (#f 1) (#f 2))            ; → #f
```

---

## 4. プリミティブ

### 4.1 数値演算

| 関数 | 説明 |
|---|---|
| `(+ n ...)` | 加算（可変長引数） |
| `(- n)` | 符号反転 |
| `(- n m)` | 減算 |
| `(* n ...)` | 乗算（可変長引数） |
| `(= n m)` | 数値等価（2引数） |
| `(< n m)` | 小なり（2引数） |

```scheme
(+ 1 2 3)       ; → 6
(- 10 3)        ; → 7
(* 3 4 5)       ; → 60
(= 5 5)         ; → #t
(< 1 2)         ; → #t
```

### 4.2 ペア操作

| 関数 | 説明 |
|---|---|
| `(cons a b)` | ペアを構築 |
| `(car p)` | ペアの car を取得 |
| `(cdr p)` | ペアの cdr を取得 |
| `(set-car! p v)` | car を破壊的変更 |
| `(set-cdr! p v)` | cdr を破壊的変更 |

```scheme
(car (cons 1 2))    ; → 1
(cdr (cons 1 2))    ; → 2
```

### 4.3 型判定

| 関数 | 説明 |
|---|---|
| `(null? v)` | nil 判定 |
| `(pair? v)` | ペア判定 |
| `(symbol? v)` | シンボル判定 |
| `(number? v)` | 数値判定 |

### 4.4 等価判定

| 関数 | 説明 |
|---|---|
| `(eq? a b)` | ポインタ等価。整数、真偽値、nil、シンボルは値比較 |

```scheme
(eq? 'a 'a)     ; → #t
(eq? 1 1)       ; → #t
(eq? 'a 'b)     ; → #f
```

### 4.5 高階関数

| 関数 | 説明 |
|---|---|
| `(apply f lst)` | リスト `lst` の要素を引数として `f` を適用 |

```scheme
(apply + '(1 2 3))  ; → 6
```

### 4.6 `call/cc`

> **実装段階: 第3段階（CPSモード）**

```scheme
(call/cc (lambda (k) body))
```

現在の継続を捕捉し、1引数関数として `k` に渡す。`(k v)` を呼ぶと、
`call/cc` 式全体の値が `v` になる。

```scheme
(call/cc (lambda (k) (k 42)))               ; → 42
(+ 1 (call/cc (lambda (k) (k 2))))          ; → 3
(+ 1 (call/cc (lambda (k) (+ 2 (k 3)))))    ; → 4
```

#### ⚠️ 既知の制限（Known Limitations）

`call/cc` には以下の制限がある：

1. **継続を返すパターンが未対応**  
   継続を `k` から受け取り、呼ばずに値として返すパターンは動作しない。
   ```scheme
   ((call/cc (lambda (k) k)) 42)  ; → エラー（not a function）
   ```
   これは CPS パイプラインの KLet 継続が再入（re-entry）に対応していないため。
   将来のバージョンで改善予定。

   test_callcc_multi_args の失敗は、CPSのKLet継続が再入に対応していないためです。継続自体を値として取り回すパターンは、より深いCPS再設計（継続を一度きりでなく再入可能にする）が必要ですが、call/ccの主要なユースケース（エスケープ、非エスケープ）は完全に動作しています。

2. **CPS モードのみ対応**  
   `call/cc` はCPS IR を経由するパイプライン（`cps_convert` → `cps_codegen`）
   でのみ使用可能。direct-style パイプラインでは使用できない。

3. **エスケープ後の継続は破棄**  
   捕捉した継続を呼び出すと、それ以降の計算は破棄される。
   これは Scheme の `call/cc` の標準的な動作である。

---

## 5. 末尾呼出し (Tail Calls)

第2段階の trampoline により、proper tail calls が保証される。
末尾位置の関数呼出しは C スタックを消費しない。

```scheme
(letrec ((loop
          (lambda (n acc)
            (if (= n 0)
                acc
                (loop (- n 1) (+ acc 1))))))
  (loop 100000 0))
;; → 100000  （100,000回の末尾再帰がスタックを消費しない）
```

末尾位置は以下の規則で判定される：
- `lambda` の本体
- `if` の帰結部・代替部（`if` が末尾位置にある場合）
- `begin` の最終式（`begin` が末尾位置にある場合）
- `letrec` の本体（`letrec` が末尾位置にある場合）

---

## 6. CPS IR

第3段階では Continuation-Passing Style 中間表現が導入された。
CPS 変換により、すべての制御フローが継続として明示化される。

CPS パイプライン：
```
Scheme source → parse → AST → desugar → CPS convert → CPS codegen → C
```

CPS の利点：
- proper tail calls を自然に扱える
- `call/cc` の実装が容易
- 評価順序が明示的
- 継続が通常のクロージャとして表現される

---

## 7. C ランタイム

コンパイルされた C コードは以下のランタイムに依存する：
- Boehm GC (`libgc`) によるメモリ管理
- タグ付き共用体型 `value_t`
- 連想リストによる環境表現
- クロージャと trampoline による関数呼出し

---

## 8. 制限事項 (Limitations)

### 8.1 第1段階の制限

- 文字列未対応
- dotted pair 未対応
- マクロ未対応
- `quasiquote` 未対応
- 浮動小数点数未対応
- `call/cc` 未対応（direct-style モード）

### 8.2 call/cc の制限（CPSモード）

- 継続を値として返すパターン (`(lambda (k) k)`) 未対応（既知の制限）
- 継続の複数回呼出し未対応

### 8.3 CPS モード一般の制限

- 一部の機能（`apply`、`set-car!`、`set-cdr!`）は CPS モードで未検証
- local `define` の完全なサポートなし
