"""P1 個資遮罩及 N1 數字查核，期望值皆直接取自需求。"""

import pytest

from core.numbers import unsupported_numbers
from core.redact import redact


@pytest.mark.parametrize(
    ("raw", "expected", "count"),
    [
        ("一般流程說明", "一般流程說明", 0),
        ("", "", 0),
        ("證號 A123456789", "證號 [身分證]", 1),
        ("證號 B223456789", "證號 [身分證]", 1),
        ("電話 0912345678", "電話 [手機]", 1),
        ("電話 0912-345-678", "電話 [手機]", 1),
        ("電話 09-1234-5678", "電話 [手機]", 1),
        ("信箱 demo.user+test@example.com", "信箱 [Email]", 1),
        (
            "A123456789、B223456789；0912345678、0912-345-678；demo@example.com",
            "[身分證]、[身分證]；[手機]、[手機]；[Email]",
            5,
        ),
        ("0912345678 再次 0912345678", "[手機] 再次 [手機]", 2),
        ("a123456789 C323456789", "a123456789 C323456789", 0),
    ],
)
def test_redact_patterns_and_occurrence_count(raw, expected, count):
    """P1：逐次將大寫字母+[12]+8碼、09開頭10碼(可帶-)及email替換；混合列2+2+1=5。"""
    assert redact(raw) == (expected, count)


def test_redact_is_idempotent():
    """P1：已遮罩文字不再含任何三種個資格式，第二次替換數為0且內容不變。"""
    clean, count = redact("A123456789 0912-345-678 demo@example.com")
    assert count == 3
    assert redact(clean) == (clean, 0)


@pytest.mark.parametrize(
    ("text", "allowed", "expected"),
    [
        ("無數字的敘述", set(), []),
        ("", set(), []),
        ("月省30小時，年省360小時，節省50%", {30.0, 360.0, 50.0}, []),
        ("月省30小時，額外省999小時", {30.0}, ["999"]),
        ("共1,200件、1,234.50元、12.5%", {1200.0}, ["1,234.50", "12.5"]),
        ("共1,200件、1,200.0件、1200件", {1200.0}, []),
        ("預估50%", {0.5}, ["50"]),
        ("預估50%", {50.0}, []),
        ("9、2.50、9、1,000", set(), ["9", "2.50", "9", "1,000"]),
        ("12個月與12.0個月", {12.0}, []),
    ],
)
def test_unsupported_numbers_preserves_spelling_and_order(text, allowed, expected):
    """N1：逗號與小數按數值查allowed；50%取50不取.5；未允許者依序保留原寫法及重複。"""
    assert unsupported_numbers(text, allowed) == expected
