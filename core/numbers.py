"""數字查核（docs/需求.md N1、N2）。"""

import math
import re

_NUMBER_RE = re.compile(
    r"(?:(?<![A-Za-z0-9)])-)?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
)
_LIST_MARKER_RE = re.compile(
    r"^[ \t]*(\d+)(?:\.[ \t]+|、(?!\d)|\)[ \t]+)", re.MULTILINE
)


def unsupported_numbers(text: str, allowed: set[float]) -> list[str]:
    result: list[str] = []
    marker_starts = {match.start(1) for match in _LIST_MARKER_RE.finditer(text)}
    for match in _NUMBER_RE.finditer(text):
        start = match.start()
        if start in marker_starts or (
            start > 0 and text[start - 1] in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
        ):
            continue
        token = match.group(0)
        value = float(token.replace(",", ""))
        if not any(
            math.isclose(value, ref, rel_tol=1e-9, abs_tol=1e-9)
            for ref in allowed
        ):
            result.append(token)
    return result
