"""依 docs/需求.md 手算的確定性規則案例。"""

from dataclasses import replace

import pytest

from core.models import Facts
from core.rules import (
    assess_risk,
    benefit_hours,
    blockers,
    checklist,
    evaluate,
    missing_fields,
    quadrant,
    required_departments,
)


REQUIRED_FIELDS = [
    "department",
    "monthly_cases",
    "minutes_per_case",
    "expected_saving_ratio",
    "data_types",
    "external_model",
    "ai_action",
    "customer_facing",
    "system_integration",
]
RISK_FIELDS = [
    "data_types",
    "external_model",
    "ai_action",
    "customer_facing",
    "system_integration",
]


@pytest.fixture
def complete_facts():
    return Facts(
        title="文件分類",
        pain="人工整理耗時",
        department="業務",
        monthly_cases=300,
        minutes_per_case=12.0,
        expected_saving_ratio=0.5,
        data_types=("public",),
        external_model=False,
        ai_action="suggest",
        customer_facing=False,
        system_integration=False,
    )


def test_missing_fields_returns_required_order():
    """M1：九個必填欄位全為 None，依需求所列順序回傳九個欄位。"""
    assert missing_fields(Facts(title="題目", pain="痛點")) == REQUIRED_FIELDS


def test_missing_fields_only_counts_none(complete_facts):
    """M1：0、0.0、False、空字串均非 None；僅 department、ai_action 缺漏。"""
    facts = replace(
        complete_facts,
        department=None,
        monthly_cases=0,
        minutes_per_case=0.0,
        expected_saving_ratio=0.0,
        ai_action=None,
        title="",
        pain="",
    )
    assert missing_fields(facts) == ["department", "ai_action"]
    assert missing_fields(replace(complete_facts, department="")) == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, ("low", [])),
        ({"data_types": ("internal",)}, ("medium", ["M1"])),
        ({"data_types": ("personal",)}, ("medium", ["M1"])),
        ({"data_types": ("trade_secret",)}, ("medium", ["M1"])),
        ({"external_model": True}, ("medium", ["M2"])),
        ({"system_integration": True}, ("medium", ["M3"])),
        ({"data_types": ("credit_bureau",)}, ("high", ["H1"])),
        (
            {"data_types": ("personal",), "external_model": True},
            ("high", ["H2", "M1", "M2"]),
        ),
        ({"ai_action": "execute"}, ("high", ["H3"])),
        ({"customer_facing": True}, ("high", ["H4"])),
        (
            {
                "data_types": ("internal", "personal", "trade_secret"),
                "external_model": True,
                "ai_action": "execute",
                "customer_facing": True,
                "system_integration": True,
            },
            ("high", ["H2", "H3", "H4", "M1", "M2", "M3"]),
        ),
        (
            {
                "data_types": ("credit_bureau", "personal", "internal"),
                "external_model": True,
                "ai_action": "execute",
                "customer_facing": True,
                "system_integration": True,
            },
            ("high", ["H1", "H2", "H3", "H4", "M1", "M2", "M3"]),
        ),
        (
            {"data_types": ("internal",), "system_integration": True},
            ("medium", ["M1", "M3"]),
        ),
    ],
)
def test_risk_rules_and_order(complete_facts, changes, expected):
    """R H1–H4、M1–M3：逐列依已成立條件手列代號；高風險仍保留中風險代號。"""
    assert assess_risk(replace(complete_facts, **changes)) == expected


@pytest.mark.parametrize("field", RISK_FIELDS)
def test_each_missing_risk_field_prevents_low(complete_facts, field):
    """R：無高風險但五個風險欄位任一缺漏，均應 unknown，不能判 low。"""
    assert assess_risk(replace(complete_facts, **{field: None})) == ("unknown", [])


def test_unknown_keeps_known_medium_rules(complete_facts):
    """R：customer_facing 缺漏使等級 unknown；internal、外部模型、串接仍列 M1–M3。"""
    facts = replace(
        complete_facts,
        data_types=("internal",),
        external_model=True,
        customer_facing=None,
        system_integration=True,
    )
    assert assess_risk(facts) == ("unknown", ["M1", "M2", "M3"])


def test_high_risk_precedes_missing_information(complete_facts):
    """R：execute 已符合 H3，即使其他風險欄位全缺，仍為 high、僅列 H3。"""
    facts = replace(
        complete_facts,
        data_types=None,
        external_model=None,
        ai_action="execute",
        customer_facing=None,
        system_integration=None,
    )
    assert assess_risk(facts) == ("high", ["H3"])


@pytest.mark.parametrize(
    ("changes", "level", "expected"),
    [
        ({}, "low", ["業務", "資訊"]),
        ({"external_model": True}, "medium", ["業務", "資訊", "資安"]),
        ({"system_integration": True}, "medium", ["業務", "資訊", "資安"]),
        ({"data_types": ("trade_secret",)}, "medium", ["業務", "資訊", "資安"]),
        ({"data_types": ("internal",)}, "medium", ["業務", "資訊"]),
        ({"data_types": ("personal",)}, "medium", ["業務", "資訊", "資安", "法遵"]),
        (
            {"data_types": ("credit_bureau",)},
            "high",
            ["業務", "資訊", "資安", "法遵", "風險管理"],
        ),
        ({"customer_facing": True}, "high", ["業務", "資訊", "法遵", "風險管理"]),
        ({"ai_action": "execute"}, "high", ["業務", "資訊", "風險管理"]),
        (
            {"data_types": ("personal", "credit_bureau"), "external_model": True},
            "high",
            ["業務", "資訊", "資安", "法遵", "風險管理"],
        ),
    ],
)
def test_departments_fixed_order_without_duplicates(complete_facts, changes, level, expected):
    """D：每列手列觸發的會簽部門，固定業務、資訊、資安、法遵、風險管理順序。"""
    assert required_departments(replace(complete_facts, **changes), level) == expected


def test_incomplete_facts_keep_unconditional_departments_and_checklist():
    """D、C4：全缺資料仍須業務、資訊會簽及稽核紀錄，不憑空加其他項目。"""
    assert required_departments(Facts(), "unknown") == ["業務", "資訊"]
    assert checklist(Facts()) == ["C4"]


@pytest.mark.parametrize(
    ("data_types", "external_model", "expected"),
    [
        (("credit_bureau",), True, ["B1"]),
        (("credit_bureau",), False, []),
        (("credit_bureau",), None, []),
        (("personal",), True, []),
        (None, True, []),
    ],
)
def test_blocker_requires_both_conditions(complete_facts, data_types, external_model, expected):
    """B1：僅聯徵資料且外部模型為真時阻擋；單一條件或未知不足以觸發。"""
    assert blockers(
        replace(complete_facts, data_types=data_types, external_model=external_model)
    ) == expected


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, ["C4"]),
        ({"data_types": ("personal",)}, ["C1", "C4", "C6"]),
        ({"data_types": ("credit_bureau",)}, ["C2", "C4"]),
        ({"ai_action": "draft"}, ["C3", "C4"]),
        ({"ai_action": "execute"}, ["C3", "C4"]),
        ({"customer_facing": True}, ["C3", "C4"]),
        ({"external_model": True}, ["C4", "C5"]),
        ({"system_integration": True}, ["C4", "C6"]),
        (
            {
                "data_types": ("personal", "credit_bureau"),
                "external_model": True,
                "ai_action": "draft",
                "customer_facing": True,
                "system_integration": True,
            },
            ["C1", "C2", "C3", "C4", "C5", "C6"],
        ),
    ],
)
def test_checklist_conditions_and_order(complete_facts, changes, expected):
    """C1–C6：按每列條件手列清單；C4 一律存在，多條件觸發同項不重複。"""
    assert checklist(replace(complete_facts, **changes)) == expected


@pytest.mark.parametrize(
    ("cases", "minutes", "ratio", "expected"),
    [
        (300, 12.0, 0.5, (30.0, 360.0)),
        (125, 7.5, 0.4, (6.25, 75.0)),
        (0, 12.0, 0.5, (0.0, 0.0)),
        (300, 0.0, 0.5, (0.0, 0.0)),
        (300, 12.0, 0.0, (0.0, 0.0)),
        (300, 12.0, 1.0, (60.0, 720.0)),
    ],
)
def test_benefit_hours_hand_calculated(complete_facts, cases, minutes, ratio, expected):
    """E：300×12×.5÷60=30、年360；125×7.5×.4÷60=6.25、年75；0得0，100%得60/720。"""
    actual = benefit_hours(
        replace(
            complete_facts,
            monthly_cases=cases,
            minutes_per_case=minutes,
            expected_saving_ratio=ratio,
        )
    )
    assert actual == pytest.approx(expected)


@pytest.mark.parametrize("field", ["monthly_cases", "minutes_per_case", "expected_saving_ratio"])
def test_missing_benefit_input_returns_two_none(complete_facts, field):
    """E：三個乘數任一為 None，月、年效益均不可計算，因此皆 None。"""
    assert benefit_hours(replace(complete_facts, **{field: None})) == (None, None)


@pytest.mark.parametrize(
    "changes",
    [
        {"monthly_cases": -1},
        {"minutes_per_case": -0.1},
        {"expected_saving_ratio": -0.01},
        {"expected_saving_ratio": 1.01},
    ],
)
def test_invalid_benefit_input_raises(complete_facts, changes):
    """E：件數或分鐘負值、比例低於0或高於1均違反範圍，應 ValueError。"""
    with pytest.raises(ValueError):
        benefit_hours(replace(complete_facts, **changes))


@pytest.mark.parametrize(
    ("hours", "level", "expected"),
    [
        (None, "low", "資訊不足"),
        (None, "high", "資訊不足"),
        (30.0, "unknown", "資訊不足"),
        (0.0, "unknown", "資訊不足"),
        (29.99, "low", "小型快贏"),
        (29.99, "medium", "暫緩"),
        (29.99, "high", "暫緩"),
        (30.0, "low", "優先試點"),
        (30.0, "medium", "優先試點"),
        (30.0, "high", "審慎規劃"),
        (30.01, "low", "優先試點"),
        (30.01, "medium", "優先試點"),
        (30.01, "high", "審慎規劃"),
        (0.0, "low", "小型快贏"),
    ],
)
def test_quadrant_threshold_and_unknown(hours, level, expected):
    """Q：未知先回資訊不足；29.99<30、30與30.01≥30，依 low/medium/high 手列象限。"""
    assert quadrant(hours, level, False) == expected


@pytest.mark.parametrize(
    ("hours", "level"),
    [(None, "unknown"), (None, "high"), (0.0, "low"), (29.99, "medium"), (30.0, "high")],
)
def test_blocking_precedes_every_quadrant(hours, level):
    """Q、B1：阻擋優先於缺資料、低效益與30小時門檻，所有列皆需調整方案。"""
    assert quadrant(hours, level, True) == "需調整方案"


def test_evaluate_complete_low_risk_at_exactly_thirty_hours(complete_facts):
    """evaluate、R/D/C/E/Q：公開內部建議無其他風險；300×12×.5÷60=30，年360，優先試點。"""
    assert evaluate(complete_facts) == {
        "risk_level": "low",
        "risk_rules": [],
        "departments": ["業務", "資訊"],
        "pending": [],
        "blockers": [],
        "checklist": ["C4"],
        "monthly_hours": 30.0,
        "annual_hours": 360.0,
        "quadrant": "優先試點",
    }


def test_evaluate_missing_information():
    """evaluate、M1/R/E/Q：全缺時五風險欄位依序 pending，效益皆 None、等級 unknown、資訊不足。"""
    assert evaluate(Facts()) == {
        "risk_level": "unknown",
        "risk_rules": [],
        "departments": ["業務", "資訊"],
        "pending": RISK_FIELDS,
        "blockers": [],
        "checklist": ["C4"],
        "monthly_hours": None,
        "annual_hours": None,
        "quadrant": "資訊不足",
    }


def test_evaluate_blocked_incomplete_case():
    """evaluate、H1/M2/B1：聯徵送外部為 high 且阻擋；效益缺漏仍先需調整，待補三風險欄位。"""
    facts = Facts(data_types=("credit_bureau",), external_model=True)
    assert evaluate(facts) == {
        "risk_level": "high",
        "risk_rules": ["H1", "M2"],
        "departments": ["業務", "資訊", "資安", "法遵", "風險管理"],
        "pending": ["ai_action", "customer_facing", "system_integration"],
        "blockers": ["B1"],
        "checklist": ["C2", "C4", "C5"],
        "monthly_hours": None,
        "annual_hours": None,
        "quadrant": "需調整方案",
    }
