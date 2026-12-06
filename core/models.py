"""事實欄位（docs/需求.md）。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Facts:
    title: str = ""
    pain: str = ""
    department: str | None = None
    monthly_cases: int | None = None
    minutes_per_case: float | None = None
    expected_saving_ratio: float | None = None
    data_types: tuple[str, ...] | None = None
    external_model: bool | None = None
    ai_action: str | None = None
    customer_facing: bool | None = None
    system_integration: bool | None = None
