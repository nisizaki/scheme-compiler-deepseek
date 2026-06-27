"""Tests for scheme_compiler.sexp – tokenizer and S-expression parser."""

import pytest
from scheme_compiler.sexp import (
    parse,
    parse_many,
    tokenize,
    ParseError,
    Token,
    TokenType,
)


# ============================================================================
# Tokenizer tests
# ============================================================================

class TestTokenizer:
    def test_empty_string(self):
        tokens = list(tokenize(""))
        assert tokens == []

    def test_whitespace_only(self):
        tokens = list(tokenize("   \n\t  "))
        assert tokens == []

    def test_comment_only(self):
        tokens = list(tokenize("; this is a comment"))
        assert tokens == []

    def test_comment_with_newline(self):
        tokens = list(tokenize("; comment\n42"))
        assert len(tokens) == 1
        assert tokens[0].type == TokenType.INTEGER
        assert tokens[0].value == 42

    def test_inline_comment(self):
        tokens = list(tokenize("x ; some comment"))
        assert len(tokens) == 1
        assert tokens[0].type == TokenType.SYMBOL
        assert tokens[0].value == "x"

    def test_lparen(self):
        tokens = list(tokenize("("))
        assert len(tokens) == 1
        assert tokens[0].type == TokenType.LPAREN

    def test_rparen(self):
        tokens = list(tokenize(")"))
        assert len(tokens) == 1
        assert tokens[0].type == TokenType.RPAREN

    def test_quote(self):
        tokens = list(tokenize("'"))
        assert len(tokens) == 1
        assert tokens[0].type == TokenType.QUOTE

    def test_boolean_true(self):
        tokens = list(tokenize("#t"))
        assert len(tokens) == 1
        assert tokens[0].type == TokenType.BOOLEAN
        assert tokens[0].value is True

    def test_boolean_false(self):
        tokens = list(tokenize("#f"))
        assert len(tokens) == 1
        assert tokens[0].type == TokenType.BOOLEAN
        assert tokens[0].value is False

    def test_integer_positive(self):
        tokens = list(tokenize("42"))
        assert len(tokens) == 1
        assert tokens[0].type == TokenType.INTEGER
        assert tokens[0].value == 42

    def test_integer_zero(self):
        tokens = list(tokenize("0"))
        assert tokens[0].type == TokenType.INTEGER
        assert tokens[0].value == 0

    def test_integer_negative(self):
        tokens = list(tokenize("-5"))
        assert tokens[0].type == TokenType.INTEGER
        assert tokens[0].value == -5

    def test_symbol_simple(self):
        tokens = list(tokenize("foo"))
        assert tokens[0].type == TokenType.SYMBOL
        assert tokens[0].value == "foo"

    def test_symbol_with_hyphen(self):
        tokens = list(tokenize("foo-bar"))
        assert tokens[0].type == TokenType.SYMBOL
        assert tokens[0].value == "foo-bar"

    def test_symbol_with_question(self):
        tokens = list(tokenize("null?"))
        assert tokens[0].type == TokenType.SYMBOL
        assert tokens[0].value == "null?"

    def test_symbol_with_exclamation(self):
        tokens = list(tokenize("set!"))
        assert tokens[0].type == TokenType.SYMBOL
        assert tokens[0].value == "set!"

    def test_symbol_plus(self):
        tokens = list(tokenize("+"))
        assert tokens[0].type == TokenType.SYMBOL
        assert tokens[0].value == "+"

    def test_symbol_minus(self):
        """Just '-' should be a symbol, not an integer."""
        tokens = list(tokenize("-"))
        assert tokens[0].type == TokenType.SYMBOL
        assert tokens[0].value == "-"

    def test_symbol_asterisk(self):
        tokens = list(tokenize("*"))
        assert tokens[0].type == TokenType.SYMBOL
        assert tokens[0].value == "*"

    def test_mixed_tokens(self):
        tokens = list(tokenize("(+ 1 2)"))
        expected = [
            (TokenType.LPAREN, '('),
            (TokenType.SYMBOL, '+'),
            (TokenType.INTEGER, 1),
            (TokenType.INTEGER, 2),
            (TokenType.RPAREN, ')'),
        ]
        assert len(tokens) == len(expected)
        for tok, (etype, evalue) in zip(tokens, expected):
            assert tok.type == etype
            assert tok.value == evalue

    def test_token_positions(self):
        tokens = list(tokenize("  (x 1)"))
        # space, space, (, x, space, 1, )
        assert tokens[0].pos == 2   # (
        assert tokens[1].pos == 3   # x
        assert tokens[2].pos == 5   # 1
        assert tokens[3].pos == 6   # )

    def test_comment_does_not_eat_s_expr(self):
        tokens = list(tokenize("; header\n(a 1)"))
        # COMMENT regex r';[^\n]*' stops before the newline;
        # newline is WHITESPACE and dropped.
        # Expected: LPAREN, SYMBOL(a), INTEGER(1), RPAREN = 4 tokens
        assert len(tokens) == 4
        assert tokens[0].type == TokenType.LPAREN
        assert tokens[1].value == "a"
        assert tokens[2].value == 1
        assert tokens[3].type == TokenType.RPAREN


# ============================================================================
# Parser tests – simple atoms
# ============================================================================

class TestParseAtoms:
    def test_integer(self):
        assert parse("42") == 42

    def test_negative_integer(self):
        assert parse("-10") == -10

    def test_bool_true(self):
        assert parse("#t") is True

    def test_bool_false(self):
        assert parse("#f") is False

    def test_symbol(self):
        assert parse("foo") == "foo"

    def test_symbol_set(self):
        assert parse("set!") == "set!"


# ============================================================================
# Parser tests – lists
# ============================================================================

class TestParseLists:
    def test_empty_list(self):
        assert parse("()") == []

    def test_single_element(self):
        assert parse("(42)") == [42]

    def test_multiple_elements(self):
        assert parse("(1 2 3)") == [1, 2, 3]

    def test_nested_list(self):
        assert parse("(1 (2 3) 4)") == [1, [2, 3], 4]

    def test_deeply_nested(self):
        assert parse("(((())))") == [[[[]]]]

    def test_mixed_types(self):
        assert parse("(foo 42 #t)") == ["foo", 42, True]


# ============================================================================
# Parser tests – quote shorthand
# ============================================================================

class TestParseQuote:
    def test_quote_symbol(self):
        assert parse("'x") == ["quote", "x"]

    def test_quote_integer(self):
        assert parse("'42") == ["quote", 42]

    def test_quote_list(self):
        assert parse("'(1 2 3)") == ["quote", [1, 2, 3]]

    def test_quote_nested_list(self):
        result = parse("'(1 (a) 3)")
        assert result == ["quote", [1, ["a"], 3]]

    def test_quote_quote(self):
        """' 'x  →  (quote (quote x))"""
        result = parse("''x")
        assert result == ["quote", ["quote", "x"]]

    def test_quote_in_list(self):
        result = parse("(a 'b c)")
        assert result == ["a", ["quote", "b"], "c"]


# ============================================================================
# Parser tests – Scheme forms
# ============================================================================

class TestParseSchemeForms:
    def test_arithmetic(self):
        assert parse("(+ 1 2)") == ["+", 1, 2]

    def test_if_form(self):
        result = parse("(if #f 1 2)")
        assert result == ["if", False, 1, 2]

    def test_lambda_form(self):
        result = parse("(lambda (x y) (+ x y))")
        assert result == ["lambda", ["x", "y"], ["+", "x", "y"]]

    def test_define_simple(self):
        result = parse("(define x 10)")
        assert result == ["define", "x", 10]

    def test_define_function(self):
        result = parse("(define (f x) (+ x 1))")
        assert result == ["define", ["f", "x"], ["+", "x", 1]]

    def test_cond(self):
        result = parse("(cond (#f 1) (else 2))")
        assert result == ["cond", [False, 1], ["else", 2]]

    def test_begin(self):
        result = parse("(begin 1 2 3)")
        assert result == ["begin", 1, 2, 3]

    def test_letrec(self):
        source = "(letrec ((f (lambda (x) x))) (f 1))"
        result = parse(source)
        assert result == ["letrec", [["f", ["lambda", ["x"], "x"]]], ["f", 1]]

    def test_apply(self):
        result = parse("(apply + args)")
        assert result == ["apply", "+", "args"]

    def test_factorial_source(self):
        source = """(letrec ((fact
          (lambda (n)
            (if (= n 0)
                1
                (* n (fact (- n 1)))))))
  (fact 5))"""
        result = parse(source)
        assert result[0] == "letrec"
        assert result[1][0][0] == "fact"


# ============================================================================
# parse_many tests
# ============================================================================

class TestParseMany:
    def test_empty_string(self):
        assert parse_many("") == []

    def test_whitespace_only(self):
        assert parse_many("  \n  ") == []

    def test_single_expr(self):
        assert parse_many("42") == [42]

    def test_multiple_exprs(self):
        result = parse_many("42 #t foo")
        assert result == [42, True, "foo"]

    def test_mixed_with_lists(self):
        result = parse_many("(a 1) (b 2)")
        assert result == [["a", 1], ["b", 2]]

    def test_define_then_expr(self):
        source = "(define x 10)\n(+ x 5)"
        result = parse_many(source)
        assert result == [["define", "x", 10], ["+", "x", 5]]

    def test_with_comments(self):
        source = """
        ; first expression
        (a 1)
        ; second expression
        (b 2)
        """
        result = parse_many(source)
        assert result == [["a", 1], ["b", 2]]


# ============================================================================
# Error cases
# ============================================================================

class TestParseErrors:
    def test_empty_input_for_parse(self):
        with pytest.raises(ParseError, match="Empty input"):
            parse("")

    def test_unclosed_paren(self):
        with pytest.raises(ParseError, match="Unclosed parenthesis"):
            parse("(1 2")

    def test_stray_rparen(self):
        with pytest.raises(ParseError, match=r"Unexpected \)"):
            parse(")")

    def test_stray_rparen_after_expr(self):
        with pytest.raises(ParseError, match="Unexpected token after expression"):
            parse("42 )")

    def test_trailing_token(self):
        with pytest.raises(ParseError, match="Unexpected token after expression"):
            parse("42 99")

    def test_missing_close_nested(self):
        with pytest.raises(ParseError, match="Unclosed parenthesis"):
            parse("((a)")

    def test_error_position(self):
        try:
            parse("(1 )")
        except ParseError as e:
            # Should NOT raise; this is valid
            pass

        try:
            parse("(1 2")
        except ParseError as e:
            # Position should point to the opening paren
            assert e.pos == 0


# ============================================================================
# Edge cases
# ============================================================================

class TestEdgeCases:
    def test_extra_whitespace(self):
        assert parse("  42  ") == 42

    def test_newlines_in_list(self):
        source = """(
          1
          2
          3
        )"""
        assert parse(source) == [1, 2, 3]

    def test_comment_inside_list(self):
        source = "(1 ; comment\n 2)"
        assert parse(source) == [1, 2]

    def test_very_nested(self):
        # 51 levels of nesting: 1 outer + 50 extra = 51
        source = "(" + "(" * 50 + "42" + ")" * 50 + ")"
        result = parse(source)
        for _ in range(51):
            assert isinstance(result, list)
            assert len(result) == 1
            result = result[0]
        assert result == 42

    def test_complex_program(self):
        source = """
        (define (fact n)
          (if (= n 0)
              1
              (* n (fact (- n 1)))))
        (fact 5)
        """
        result = parse_many(source)
        assert len(result) == 2
        assert result[0][0] == "define"
        assert result[1][0] == "fact"

    def test_quasiquote_not_supported_yet(self):
        """Backtick is not defined in Phase 1 but should parse as symbol."""
        result = parse("`x")
        # With current SYMBOL pattern, backtick is not excluded,
        # so it'll be a symbol.
        assert result == "`x"


# ============================================================================
# Roundtrip-like consistency checks
# ============================================================================

class TestConsistency:
    def test_parse_many_returns_list_of_lists(self):
        """parse_many of a single list returns a list containing that list."""
        result = parse_many("(a b)")
        assert result == [["a", "b"]]

    def test_parse_does_not_wrap_list(self):
        """parse of a single list returns the list directly."""
        result = parse("(a b)")
        assert result == ["a", "b"]

    def test_empty_list_roundtrip(self):
        assert parse("()") == []
        assert parse("( )") == []

    def test_quote_of_empty_list(self):
        result = parse("'()")
        assert result == ["quote", []]
