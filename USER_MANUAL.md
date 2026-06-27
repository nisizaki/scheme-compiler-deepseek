# Scheme Subset Compiler — User Manual

> **バージョン**: 0.1.0  
> **実装段階**: 第3段階（CPS IR + call/cc）まで実装済み  
> **コンパイラ**: Python 3.10+ → C (Boehm GC)  
> **テスト**: 251 tests (250 passed, 1 known limitation)

---

## 1. 前提環境

以下の環境で動作確認済み：

- **OS**: Ubuntu 20.04+ / WSL2 (Windows Subsystem for Linux)
- **Python**: 3.10 以上
- **C コンパイラ**: GCC
- **GC ライブラリ**: Boehm GC (`libgc`)

### 1.1 依存パッケージのインストール

```bash
sudo apt update
sudo apt install -y build-essential libgc-dev
```

### 1.2 Python 環境（オプション）

仮想環境 (venv) を使用する場合：

```bash
cd ~/prog/scheme-compiler-deepseek
python3 -m venv .venv
source .venv/bin/activate
pip install -e scheme_compiler/
```

仮想環境なしでも `PYTHONPATH` を設定すれば動作する。

---

## 2. プロジェクト構成

```
scheme-compiler-deepseek/
├── LANGUAGE.md              # 言語仕様書
├── USER_MANUAL.md           # 本マニュアル
├── scheme_compiler/
│   ├── pyproject.toml       # パッケージ設定
│   ├── src/scheme_compiler/
│   │   ├── sexp.py          # S式パーサ
│   │   ├── ast.py           # AST定義 + S式→AST変換
│   │   ├── desugar.py       # AST脱糖
│   │   ├── runtime_c.py     # Cランタイム
│   │   ├── codegen_c.py     # direct-style Cコード生成
│   │   ├── cps_ir.py        # CPS IR定義
│   │   ├── cps_convert.py   # CPS変換
│   │   ├── cps_codegen.py   # CPS Cコード生成
│   │   └── driver.py        # CLIドライバ
│   ├── tests/               # テストスイート (251 tests)
│   └── examples/
│       ├── fact.scm         # 階乗の例
│       └── list.scm         # リスト操作の例
```

---

## 3. クイックスタート

### 3.1 Scheme ソースを書く

```scheme
;; examples/hello.scm
(+ 1 2)
```

### 3.2 コンパイル（Scheme → C）

プロジェクトルート (`scheme-compiler-deepseek/`) で実行：

```bash
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver examples/hello.scm -o out.c
```

出力：
```
Wrote out.c
```

生成された `out.c` は約700行の C ソースコード。

### 3.3 C コードをビルドして実行

```bash
gcc -O2 out.c -lgc -o out
./out
```

出力：
```
3
```

### 3.4 ワンショット（コンパイル＋実行）

```bash
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver examples/fact.scm --run
```

出力：
```
120
```

---

## 4. CLI リファレンス

```
python3 -m scheme_compiler.driver <input.scm> [options]
```

### 4.1 引数

| 引数 | 説明 |
|---|---|
| `input` | 入力 `.scm` ファイル。`-` で標準入力 |

### 4.2 オプション

| オプション | 説明 |
|---|---|
| `-o FILE`, `--output FILE` | 出力 C ファイル（デフォルト: `out.c`） |
| `--compile` | `gcc` でコンパイルする |
| `--run` | コンパイルしたバイナリを実行して結果を表示 |
| `--exe PATH` | 実行ファイルのパス（デフォルト: `./out`） |

### 4.3 使用例

```bash
# Cコードのみ生成
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver input.scm -o out.c

# 生成 + コンパイル
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver input.scm -o out.c --compile

# 生成 + コンパイル + 実行
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver input.scm --run

# 標準入力から読み込み
echo '(+ 1 2)' | PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver - --run
# → 3
```

---

## 5. サンプルプログラム

### 5.1 階乗 (`examples/fact.scm`)

```scheme
(letrec ((fact
          (lambda (n)
            (if (= n 0)
                1
                (* n (fact (- n 1)))))))
  (fact 5))
```

実行：
```bash
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver examples/fact.scm --run
# → 120
```

### 5.2 リスト操作 (`examples/list.scm`)

```scheme
(define (length lst)
  (if (null? lst)
      0
      (+ 1 (length (cdr lst)))))

(define (sum lst)
  (if (null? lst)
      0
      (+ (car lst) (sum (cdr lst)))))

(define my-list (cons 1 (cons 2 (cons 3 '()))))

(+ (length my-list) (sum my-list))
```

実行：
```bash
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver examples/list.scm --run
# → 9
```

### 5.3 末尾再帰（スタックオーバーフローなし）

```scheme
(letrec ((loop
          (lambda (n acc)
            (if (= n 0)
                acc
                (loop (- n 1) (+ acc 1))))))
  (loop 100000 0))
```

実行：
```bash
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver tail.scm --run
# → 100000  （100,000回の末尾再帰がスタックを消費しない）
```

### 5.4 call/cc（CPS モード）

`call/cc` を使用するプログラムは、CPS 変換パイプラインを通す必要がある。
現在の `driver.py` は direct-style パイプラインを使用するため、
CPS モードのプログラムは直接 `cps_convert` → `cps_codegen` を呼ぶ
テスト用スクリプトで動作確認済み。

```scheme
;; CPS モードのみ対応
(call/cc (lambda (k) (k 42)))               ; → 42
(+ 1 (call/cc (lambda (k) (k 2))))          ; → 3
```

> **既知の制限**: `((call/cc (lambda (k) k)) 42)` のような
> 継続を値として返すパターンは未対応。

---

## 6. テストの実行

### 6.1 全テスト実行

```bash
cd ~/prog/scheme-compiler-deepseek
PYTHONPATH=scheme_compiler/src python3 -m pytest scheme_compiler/tests/ -v
```

### 6.2 特定のテストのみ実行

```bash
# S式パーサのテスト
PYTHONPATH=scheme_compiler/src python3 -m pytest scheme_compiler/tests/test_sexp.py -v

# AST変換のテスト
PYTHONPATH=scheme_compiler/src python3 -m pytest scheme_compiler/tests/test_ast.py -v

# コード生成（エンドツーエンド）
PYTHONPATH=scheme_compiler/src python3 -m pytest scheme_compiler/tests/test_codegen.py -v

# CPSパイプラインのテスト
PYTHONPATH=scheme_compiler/src python3 -m pytest scheme_compiler/tests/test_cps.py -v

# Cランタイムのテスト
PYTHONPATH=scheme_compiler/src python3 -m pytest scheme_compiler/tests/test_runtime_c.py -v
```

### 6.3 テスト結果サマリ

```
=========================== 251 tests ===========================
test_ast.py         67 passed
test_codegen.py     46 passed
test_cps.py         12 passed  (1 known failure: call/cc multi-args)
test_desugar.py     24 passed
test_runtime_c.py   26 passed
test_sexp.py        75 passed
========================= 250 passed ============================
```

---

## 7. 生成される C コードの構造

コンパイル後の `out.c` は以下のセクションで構成される：

```c
#include <gc.h>           // Boehm GC
// 型定義 (value_t, pair_t, closure_t, env_t)
// コンストラクタ (make_int, make_bool, make_pair, ...)
// プリミティブ (prim_add, prim_cons, prim_car, ...)
// init_runtime() — グローバル環境の初期化

// --- リフトされたラムダ関数 ---
static value_t* lambda_0(closure_t* self, value_t** args, int argc) { ... }
static value_t* lambda_1(...) { ... }

// scheme_main — プログラムのエントリポイント
value_t* scheme_main(void) { ... }

// main — GC_INIT + scheme_main + print + trampoline
int main(void) { ... }
```

---

## 8. トラブルシューティング

### 8.1 `gcc: error: lgcb: No such file or directory`

Boehm GC がインストールされていない。

```bash
sudo apt install -y libgc-dev
```

### 8.2 `ModuleNotFoundError: No module named 'scheme_compiler'`

`PYTHONPATH` が正しく設定されていない。

```bash
export PYTHONPATH=scheme_compiler/src
# または毎回指定
PYTHONPATH=scheme_compiler/src python3 -m scheme_compiler.driver ...
```

### 8.3 実行時エラー `Runtime error: arity mismatch`

関数の引数の数が一致していない。関数定義と関数呼出しを確認すること。

### 8.4 実行時エラー `Warning: unbound variable 'x'`

変数 `x` が定義されていない。`define` や `lambda` の引数で定義されているか確認すること。

### 8.5 `call/cc` 使用時に `not a function` エラー

CPS モードで `((call/cc (lambda (k) k)) 42)` のようなパターンを使用していないか確認。
これは既知の制限。代わりに `(call/cc (lambda (k) (k 42)))` の形式を使用すること。

---

## 9. 関連ドキュメント

- [LANGUAGE.md](LANGUAGE.md) — 言語仕様の詳細
- [INSTRUCTIONS.md](INSTRUCTIONS.md) — 実装指示書（開発者向け）
