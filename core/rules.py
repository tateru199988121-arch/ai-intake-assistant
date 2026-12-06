"""確定性規則（docs/需求.md M1、R、D、B1、C、E、Q）。"""

from core.models import Facts

REQUIRED_FIELDS: tuple[str, ...] = (
    "department",
    "monthly_cases",
    "minutes_per_case",
    "expected_saving_ratio",
    "data_types",
    "external_model",
    "ai_action",
    "customer_facing",
    "system_integration",
)

RISK_FIELDS: tuple[str, ...] = (
    "data_types",
    "external_model",
    "ai_action",
    "customer_facing",
    "system_integration",
)

_MEDIUM_DATA_TYPES = frozenset({"internal", "personal", "trade_secret"})
_INFOSEC_DATA_TYPES = frozenset({"personal", "credit_bureau", "trade_secret"})
_COMPLIANCE_DATA_TYPES = frozenset({"personal", "credit_bureau"})


def _data_type_set(facts: Facts) -> set[str]:
    if facts.data_types is None:
        return set()
    return set(facts.data_types)


def missing_fields(facts: Facts) -> list[str]:
    return [field for field in REQUIRED_FIELDS if getattr(facts, field) is None]


def assess_risk(facts: Facts) -> tuple[str, list[str]]:
    dtypes = _data_type_set(facts)

    high_rules: list[str] = []
    if "credit_bureau" in dtypes:
        high_rules.append("H1")
    if "personal" in dtypes and facts.external_model is True:
        high_rules.append("H2")
    if facts.ai_action == "execute":
        high_rules.append("H3")
    if facts.customer_facing is True:
        high_rules.append("H4")

    medium_rules: list[str] = []
    if dtypes & _MEDIUM_DATA_TYPES:
        medium_rules.append("M1")
    if facts.external_model is True:
        medium_rules.append("M2")
    if facts.system_integration is True:
        medium_rules.append("M3")

    rules = high_rules + medium_rules

    if high_rules:
        level = "high"
    elif any(getattr(facts, field) is None for field in RISK_FIELDS):
        level = "unknown"
    elif medium_rules:
        level = "medium"
    else:
        level = "low"

    return level, rules


def required_departments(facts: Facts, level: str) -> list[str]:
    dtypes = _data_type_set(facts)
    departments = ["業務", "資訊"]

    if (
        facts.external_model is True
        or facts.system_integration is True
        or bool(dtypes & _INFOSEC_DATA_TYPES)
    ):
        departments.append("資安")

    if bool(dtypes & _COMPLIANCE_DATA_TYPES) or facts.customer_facing is True:
        departments.append("法遵")

    if level == "high":
        departments.append("風險管理")

    return departments


def blockers(facts: Facts) -> list[str]:
    dtypes = _data_type_set(facts)
    if "credit_bureau" in dtypes and facts.external_model is True:
        return ["B1"]
    return []


def checklist(facts: Facts) -> list[str]:
    dtypes = _data_type_set(facts)
    items: list[str] = []

    if "personal" in dtypes:
        items.append("C1")
    if "credit_bureau" in dtypes:
        items.append("C2")
    if facts.ai_action in ("draft", "execute") or facts.customer_facing is True:
        items.append("C3")
    items.append("C4")
    if facts.external_model is True:
        items.append("C5")
    if facts.system_integration is True or "personal" in dtypes:
        items.append("C6")

    return items


def benefit_hours(facts: Facts) -> tuple[float | None, float | None]:
    if facts.monthly_cases is not None and facts.monthly_cases < 0:
        raise ValueError("monthly_cases 不可為負數")
    if facts.minutes_per_case is not None and facts.minutes_per_case < 0:
        raise ValueError("minutes_per_case 不可為負數")
    if facts.expected_saving_ratio is not None and not (
        0.0 <= facts.expected_saving_ratio <= 1.0
    ):
        raise ValueError("expected_saving_ratio 必須介於 0 與 1 之間")

    if (
        facts.monthly_cases is None
        or facts.minutes_per_case is None
        or facts.expected_saving_ratio is None
    ):
        return None, None

    monthly = (
        facts.monthly_cases
        * facts.minutes_per_case
        * facts.expected_saving_ratio
        / 60.0
    )
    annual = monthly * 12.0
    return monthly, annual


def quadrant(monthly_hours: float | None, level: str, blocked: bool) -> str:
    if blocked:
        return "需調整方案"
    if monthly_hours is None or level == "unknown":
        return "資訊不足"
    if monthly_hours >= 30.0:
        return "審慎規劃" if level == "high" else "優先試點"
    return "小型快贏" if level == "low" else "暫緩"


def evaluate(facts: Facts) -> dict:
    level, risk_rules = assess_risk(facts)
    departments = required_departments(facts, level)
    pending = [field for field in RISK_FIELDS if getattr(facts, field) is None]
    blk = blockers(facts)
    chk = checklist(facts)
    monthly, annual = benefit_hours(facts)
    quad = quadrant(monthly, level, bool(blk))
    return {
        "risk_level": level,
        "risk_rules": risk_rules,
        "departments": departments,
        "pending": pending,
        "blockers": blk,
        "checklist": chk,
        "monthly_hours": monthly,
        "annual_hours": annual,
        "quadrant": quad,
    }
