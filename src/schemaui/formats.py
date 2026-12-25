"""String formats asserted by both the reference validator and the generated interfaces.

The functions are shared on purpose. The study measures whether a generated interface uses a format
keyword, not whether its format parsers are correct.
"""

from __future__ import annotations

import re
from datetime import date

from jsonschema import FormatChecker

_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_URI = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:[^\s]+$")
_IPV4 = re.compile(r"^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$")


def _is_date(s: str) -> bool:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return False
    try:
        date.fromisoformat(s)
    except ValueError:
        return False
    return True


def _is_datetime(s: str) -> bool:
    if not _DATETIME.match(s):
        return False
    return _is_date(s[:10])


CHECKS = {
    "date": _is_date,
    "date-time": _is_datetime,
    "email": lambda s: bool(_EMAIL.match(s)),
    "uuid": lambda s: bool(_UUID.match(s)),
    "uri": lambda s: bool(_URI.match(s)),
    "ipv4": lambda s: bool(_IPV4.match(s)),
}

HTML_INPUT_TYPE = {"date": "date", "email": "email", "uri": "url"}


def format_ok(fmt: str, value: object) -> bool:
    """Return True when value satisfies fmt. Unknown formats and non-strings pass, as in JSON Schema."""
    fn = CHECKS.get(fmt)
    if fn is None or not isinstance(value, str):
        return True
    return fn(value)


def reference_format_checker() -> FormatChecker:
    checker = FormatChecker(formats=())
    for name, fn in CHECKS.items():
        checker.checks(name)(lambda v, fn=fn: fn(v) if isinstance(v, str) else True)
    return checker
