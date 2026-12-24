"""AI-02 驗收測試：擴充個資遮罩（新式外來證號、空白/國碼手機）與負數查核。"""

import pytest

from core.numbers import unsupported_numbers
from core.redact import redact


@pytest.mark.parametrize(
    ("raw", "expected", "count"),
    [
        ("外來人口證號 A812345678", "外來人口證號 [身分證]", 1),
        ("外來人口證號 B987654321", "外來人口證號 [身分證]", 1),
        ("空白手機 0912 345 678", "空白手機 [手機]", 1),
        ("空白手機 09 1234 5678", "空白手機 [手機]", 1),
        ("國際手機 +886-912-345-678", "國際手機 [手機]", 1),
        ("國際手機 +886 912 345 678", "國際手機 [手機]", 1),
        ("國際手機 +886912345678", "國際手機 [手機]", 1),
        ("國碼手機 886-912-345-678", "國碼手機 [手機]", 1),
        ("國碼手機 886912345678", "國碼手機 [手機]", 1),
        (
            "A812345678、0912 345 678、+886-912-345-678、demo@example.com",
            "[身分證]、[手機]、[手機]、[Email]",
            4,
        ),
    ],
)
def test_ai02_redact_arc_and_mobile_variants(raw, expected, count):
    """AI-02 安全原則：新式外來人口統一證號（第2碼8/9）、空白分隔與+886/886手機皆須遮罩。

    期望值由台灣證號與電信門號格式推導：
    - 新式外來人口統一證號為 1 位大寫英文字母 + 8或9 + 8 碼數字。
    - 台灣手機包含 09xxxxxxxx（允許 - 或空白分隔）及 +886/886 接 9xxxxxxxx（允許 - 或空白分隔）。
    """
    assert redact(raw) == (expected, count)


def test_ai02_redact_variants_idempotent():
    """AI-02：擴充個資格式遮罩後再執行一次 redact，替換數為 0 且內容不變。"""
    clean, count = redact("A812345678 0912 345 678 +886-912-345-678")
    assert count == 3
    assert redact(clean) == (clean, 0)


@pytest.mark.parametrize(
    ("text", "allowed", "expected"),
    [
        ("預估節省 -50 小時", {50.0}, ["-50"]),
        ("差異為 -1,200.5 小時", {1200.5}, ["-1,200.5"]),
        ("淨變化 -50 小時", {-50.0}, []),
        ("變動 -10% 至 50%", {10.0, 50.0}, ["-10"]),
        ("範圍 1-500 字", {1.0, 500.0}, []),
        ("條文 P01-P10 規則", set(), []),
    ],
)
def test_ai02_unsupported_numbers_checks_negative_sign(text, allowed, expected):
    """AI-02 安全原則：負號代表數值方向反轉，-50 不可偽裝成正數 50 通過查核；連字號範圍 1-500 不應誤判為負數。"""
    assert unsupported_numbers(text, allowed) == expected
