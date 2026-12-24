"""個資遮罩（docs/需求.md P1）。"""

import re

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_TW_ID_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z][1289]\d{8}(?!\d)")
_MOBILE_RE = re.compile(r"(?<!\d)(?:\+?886[- ]?0?9|09)(?:[- ]?\d){8}(?!\d)")


def redact(text: str) -> tuple[str, int]:
    total = 0
    clean, n = _EMAIL_RE.subn("[Email]", text)
    total += n
    clean, n = _TW_ID_RE.subn("[身分證]", clean)
    total += n
    clean, n = _MOBILE_RE.subn("[手機]", clean)
    total += n
    return clean, total
