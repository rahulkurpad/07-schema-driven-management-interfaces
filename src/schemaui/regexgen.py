"""Generate a string that matches a regular expression, for the sampler.

The generator walks the parse tree of Python's own regular expression parser and picks characters from the
classes it finds. It supports literals, character classes and ranges, the common escapes, groups, alternation,
and bounded repetition. Look-around, back-references and conditionals are not supported and raise Unsupported.
Every candidate is re-checked with re.search, so a wrong construction is rejected rather than returned.
"""

from __future__ import annotations

import random
import re
import string
from re import _constants as C
from re import _parser as P

CLASS_CATEGORIES = {
    C.CATEGORY_DIGIT: string.digits,
    C.CATEGORY_WORD: string.ascii_lowercase + string.digits + "_",
    C.CATEGORY_SPACE: " ",
    C.CATEGORY_NOT_DIGIT: string.ascii_lowercase,
    C.CATEGORY_NOT_WORD: "-.",
    C.CATEGORY_NOT_SPACE: string.ascii_lowercase,
}
PRINTABLE = string.ascii_lowercase + string.ascii_uppercase + string.digits + "-_."
MAX_REPEAT = 6


class Unsupported(Exception):
    pass


def _class_chars(items: list) -> list[str]:
    chars: list[str] = []
    negate = False
    for op, arg in items:
        if op is C.NEGATE:
            negate = True
        elif op is C.LITERAL:
            chars.append(chr(arg))
        elif op is C.RANGE:
            lo, hi = arg
            chars.extend(chr(c) for c in range(lo, min(hi, lo + 200) + 1))
        elif op is C.CATEGORY:
            chars.extend(CLASS_CATEGORIES.get(arg, ""))
        else:
            raise Unsupported(str(op))
    if negate:
        chars = [c for c in PRINTABLE if c not in set(chars)]
    if not chars:
        raise Unsupported("empty class")
    return chars


def _gen(tree, r: random.Random, groups: dict) -> str:
    out: list[str] = []
    for op, arg in tree:
        if op is C.LITERAL:
            out.append(chr(arg))
        elif op is C.NOT_LITERAL:
            out.append(r.choice([c for c in PRINTABLE if c != chr(arg)]))
        elif op is C.ANY:
            out.append(r.choice(PRINTABLE))
        elif op is C.IN:
            out.append(r.choice(_class_chars(arg)))
        elif op in (C.MAX_REPEAT, C.MIN_REPEAT):
            lo, hi, sub = arg
            hi = min(hi, lo + MAX_REPEAT) if hi is not C.MAXREPEAT and hi < 10**6 else lo + MAX_REPEAT
            for _ in range(r.randint(lo, max(lo, hi))):
                out.append(_gen(sub, r, groups))
        elif op is C.SUBPATTERN:
            idx, _, _, sub = arg
            s = _gen(sub, r, groups)
            if idx is not None:
                groups[idx] = s
            out.append(s)
        elif op is C.BRANCH:
            out.append(_gen(r.choice(arg[1]), r, groups))
        elif op is C.AT:
            continue
        elif op is C.GROUPREF:
            out.append(groups.get(arg, ""))
        else:
            raise Unsupported(str(op))
    return "".join(out)


def generate(pattern: str, r: random.Random, lo: int = 0, hi: int = 10**6, tries: int = 40) -> str | None:
    """Return a string that matches the pattern with length in [lo, hi], or None."""
    try:
        tree = P.parse(pattern)
        rx = re.compile(pattern)
    except (re.error, RecursionError, OverflowError):
        return None
    for _ in range(tries):
        try:
            s = _gen(tree, r, {})
        except Unsupported:
            return None
        if lo <= len(s) <= hi and rx.search(s):
            return s
    return None
