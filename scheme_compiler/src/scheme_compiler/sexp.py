"""S-expression parser for Scheme subset.

Tokenizes Scheme source and parses it into Python representations:
  integer → Python int
  boolean → Python bool
  symbol  → Python str
  list    → Python list

Quote shorthand 'x is expanded to ['quote', 'x'].
Comments from ; to end-of-line are ignored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto
from typing import Iterator


# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

class TokenType(Enum):
    LPAREN = auto()   # (
    RPAREN = auto()   # )
    QUOTE = auto()    # '
    SYMBOL = auto()   # foo, +, set!
    INTEGER = auto()  # 42, -1
    BOOLEAN = auto()  # #t, #f


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: str | int | bool
    pos: int              # byte offset in source (for error reporting)


# Regex patterns matched left-to-right; order matters.
_TOKEN_SPEC: list[tuple[str, str]] = [
    ('COMMENT',     r';[^\n]*'),
    ('LPAREN',      r'\('),
    ('RPAREN',      r'\)'),
    ('QUOTE',       r"'"),
    ('BOOLEAN',     r'#t|#f'),
    ('INTEGER',     r'-?\d+'),
    ('SYMBOL',      r'[^\s();\'"#]+'),
    ('WHITESPACE',  r'\s+'),
]

_TOKEN_RE = re.compile(
    '|'.join(f'(?P<{name}>{pattern})' for name, pattern in _TOKEN_SPEC)
)


class ParseError(Exception):
    """Raised when the input cannot be parsed."""

    def __init__(self, msg: str, pos: int = 0) -> None:
        super().__init__(msg)
        self.pos = pos


def tokenize(source: str) -> Iterator[Token]:
    """Yield tokens from a Scheme source string.

    Comments (``;`` to end-of-line) and whitespace are silently dropped.
    """
    for m in _TOKEN_RE.finditer(source):
        kind = m.lastgroup
        text = m.group()
        pos = m.start()

        if kind == 'WHITESPACE' or kind == 'COMMENT':
            continue
        elif kind == 'LPAREN':
            yield Token(TokenType.LPAREN, '(', pos)
        elif kind == 'RPAREN':
            yield Token(TokenType.RPAREN, ')', pos)
        elif kind == 'QUOTE':
            yield Token(TokenType.QUOTE, "'", pos)
        elif kind == 'BOOLEAN':
            yield Token(TokenType.BOOLEAN, text == '#t', pos)
        elif kind == 'INTEGER':
            yield Token(TokenType.INTEGER, int(text), pos)
        elif kind == 'SYMBOL':
            yield Token(TokenType.SYMBOL, text, pos)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class _Parser:
    """Internal recursive-descent parser operating on a token list."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> Token | None:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def advance(self) -> Token:
        t = self.tokens[self.pos]
        self.pos += 1
        return t

    # ---- public entry points ------------------------------------------------

    def parse_one(self):
        """Parse exactly one S-expression; raise on trailing tokens."""
        if self.peek() is None:
            raise ParseError("Empty input", 0)
        expr = self._parse_expr()
        if self.peek() is not None:
            extra = self.peek()
            raise ParseError(
                f"Unexpected token after expression: {_token_repr(extra)}",
                extra.pos,
            )
        return expr

    def parse_many(self) -> list:
        """Parse zero or more S-expressions until token exhaustion."""
        exprs: list = []
        while self.peek() is not None:
            exprs.append(self._parse_expr())
        return exprs

    # ---- internal -----------------------------------------------------------

    def _parse_expr(self):
        t = self.peek()
        if t is None:
            raise ParseError("Unexpected end of input", 0)

        # Quote shorthand:  'x  →  (quote x)
        if t.type == TokenType.QUOTE:
            self.advance()
            datum = self._parse_expr()
            return ['quote', datum]

        # List:  (e1 e2 ...)
        if t.type == TokenType.LPAREN:
            open_pos = t.pos
            self.advance()
            items: list = []
            while self.peek() is not None and self.peek().type != TokenType.RPAREN:
                items.append(self._parse_expr())
            if self.peek() is None:
                raise ParseError("Unclosed parenthesis", open_pos)
            self.advance()  # consume )
            return items

        # Atom
        if t.type == TokenType.INTEGER:
            self.advance()
            return t.value               # Python int
        if t.type == TokenType.BOOLEAN:
            self.advance()
            return t.value               # Python bool
        if t.type == TokenType.SYMBOL:
            self.advance()
            return t.value               # Python str

        # Stray )
        if t.type == TokenType.RPAREN:
            self.advance()
            raise ParseError("Unexpected )", t.pos)

        self.advance()
        raise ParseError(f"Unexpected token: {_token_repr(t)}", t.pos)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse(source: str):
    """Parse a single S-expression from *source*.

    Returns a Python representation (int, bool, str, or list).

    Raises :exc:`ParseError` on malformed input or trailing tokens.
    """
    tokens = list(tokenize(source))
    return _Parser(tokens).parse_one()


def parse_many(source: str) -> list:
    """Parse zero or more S-expressions from *source*.

    Returns a list of Python representations.

    Raises :exc:`ParseError` on malformed input.
    """
    tokens = list(tokenize(source))
    return _Parser(tokens).parse_many()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _token_repr(t: Token) -> str:
    """Human-readable token representation for error messages."""
    val = t.value
    if t.type == TokenType.BOOLEAN:
        val = '#t' if val else '#f'
    return repr(val)
