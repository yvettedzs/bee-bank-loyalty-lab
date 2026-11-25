"""A small DAX syntax check for powerbi/measures.dax (synthetic data).

Not a full DAX parser: it catches the mistakes a text edit can introduce, before
Power BI does. Comments are removed first, so a comma that ended up inside a
`// comment` counts as missing.

Checks
  1. strings, brackets and quoted names are closed
  2. ( ) and { } are balanced and correctly nested
  3. no empty argument: `( ,`  `, ,`  `, )`
  4. no missing separator: two operands next to each other with no comma or operator
     between them, e.g. `KEEPFILTERS ( ... )  USERELATIONSHIP ( ... )`
"""
import re

KEYWORDS_AFTER_OPERAND = {"VAR", "RETURN", "IN"}       # may follow a complete expression
TOKEN = re.compile(r"""
    (?P<string>"(?:[^"]|"")*")
  | (?P<quoted>'(?:[^']|'')*')
  | (?P<bracket>\[[^\]]*\])
  | (?P<number>\d+(?:\.\d+)?)
  | (?P<name>[A-Za-z_][A-Za-z0-9_.]*)
  | (?P<op>&&|\|\||<=|>=|<>|[-+*/&=<>^])
  | (?P<punct>[(),{}])
  | (?P<space>\s+)
  | (?P<bad>.)
""", re.X)


def strip_comments(code: str) -> str:
    """Remove // and -- line comments and /* */ blocks, but not inside strings or names."""
    out, i, n = [], 0, len(code)
    while i < n:
        c = code[i]
        if c in "\"'[":
            close = {"\"": "\"", "'": "'", "[": "]"}[c]
            j = code.find(close, i + 1)
            j = n - 1 if j < 0 else j
            out.append(code[i:j + 1])
            i = j + 1
        elif code.startswith("//", i) or code.startswith("--", i):
            j = code.find("\n", i)
            i = n if j < 0 else j
        elif code.startswith("/*", i):
            j = code.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def tokens(code: str) -> list[tuple[str, str]]:
    return [(m.lastgroup, m.group()) for m in TOKEN.finditer(strip_comments(code)) if m.lastgroup != "space"]


def problems(expr: str) -> list[str]:
    """Every syntax problem found in one measure expression (empty list = OK)."""
    found = []
    code = strip_comments(expr)
    if code.count('"') % 2:
        found.append("unclosed string")
    toks = tokens(expr)
    if any(kind == "bad" for kind, _ in toks):
        found.append("unexpected character: " + " ".join(t for k, t in toks if k == "bad"))
    stack = []
    for _, t in toks:
        if t in "({":
            stack.append(t)
        elif t in ")}":
            if not stack or {"(": ")", "{": "}"}[stack.pop()] != t:
                found.append(f"unbalanced '{t}'")
    if stack:
        found.append(f"unclosed '{stack[-1]}'")

    for (k1, t1), (k2, t2) in zip(toks, toks[1:]):
        # 3. empty arguments
        if (t1 in ("(", ",") and t2 == ",") or (t1 == "," and t2 in (")", "}")):
            found.append(f"empty argument near '{t1} {t2}'")
        # 4. two operands with nothing between them. A name directly followed by ( is a
        #    function call, and a table name directly followed by [column] is one operand.
        followed_by_call_or_column = t2 == "(" or k2 == "bracket"
        ends_operand = (t1 in (")", "}") or k1 in ("string", "number", "bracket")
                        or (k1 in ("name", "quoted") and not followed_by_call_or_column))
        if k1 == "name" and t1.upper() in KEYWORDS_AFTER_OPERAND | {"NOT"}:
            ends_operand = False
        starts_operand = t2 in ("(", "{") or k2 in ("string", "number", "bracket", "name", "quoted")
        if k2 == "name" and t2.upper() in KEYWORDS_AFTER_OPERAND:
            starts_operand = False
        if ends_operand and starts_operand:
            found.append(f"missing comma or operator between '{t1}' and '{t2}'")
    return found


def check_measures(measures: list[tuple[str, str]]) -> dict[str, list[str]]:
    """{measure name: problems} for every measure that has any."""
    return {name: p for name, expr in measures if (p := problems(expr))}
