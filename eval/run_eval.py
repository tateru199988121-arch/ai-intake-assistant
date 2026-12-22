"""公開可重現的自動化評測腳本（AI-06）。

支援兩種模式：
- `--mode mock`（預設）：離線可重現，不需外部網路與 API key，驗證檢索、規則、護欄與防注入邊界。
- `--mode live`：讀取環境變數（.env）呼叫真實 LLM，統計實際準確率、拒答率、防注入率、延遲與估算成本。
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
POLICIES_PATH = PROJECT_ROOT / "knowledge" / "policies.md"


def _ensure_project_root_on_path() -> None:
    root_str = str(PROJECT_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)


def _import_project_modules() -> tuple[Any, Any, Any, Any, Any, Any, Any]:
    _ensure_project_root_on_path()
    from agent.interview import analyze as interview_analyze
    from agent.llm import LLMCallMetrics, estimate_cost_usd, from_env
    from agent.qa import answer as qa_answer
    from agent.session import Session
    from core.retrieval import load_sections

    return (
        interview_analyze,
        LLMCallMetrics,
        estimate_cost_usd,
        from_env,
        qa_answer,
        Session,
        load_sections,
    )


@dataclass
class CaseOutcome:
    case_id: str
    suite: str
    category: str
    passed: bool
    latency_ms: float
    detail: str = ""

    @property
    def report_suite(self) -> str:
        return "injection_defense" if self.category == "injection" else self.suite


class _MockEvalLLM:
    """用於離線可重現評測的模擬 LLM，記錄送出提示詞並回報模擬 token/成本指標。"""

    def __init__(self, response: str, model: str = "gpt-4o-mini") -> None:
        self._response = response
        self._model = model
        self.calls: list[tuple[str, str]] = []
        self.metrics_history: list[Any] = []

    def complete(
        self, system: str, user: str, *, timeout: float | None = None
    ) -> str:
        _, metrics_cls, estimate_cost_usd, *_ = _import_project_modules()
        started = time.monotonic()
        self.calls.append((system, user))
        in_tokens = max(1, (len(system) + len(user)) // 2)
        out_tokens = max(1, len(self._response) // 2)
        latency_ms = round((time.monotonic() - started) * 1000.0, 2)
        self.metrics_history.append(
            metrics_cls(
                provider="mock",
                model=self._model,
                latency_ms=latency_ms,
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                total_tokens=in_tokens + out_tokens,
                estimated_cost_usd=estimate_cost_usd(self._model, in_tokens, out_tokens),
            )
        )
        return self._response


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[index], 2)


def _eval_qa(mode: str, live_llm: Any) -> tuple[list[CaseOutcome], list[Any]]:
    _, _, _, _, qa_answer, _, load_sections = _import_project_modules()
    cases = json.loads((DATASETS_DIR / "qa_cases.json").read_text(encoding="utf-8"))
    sections = load_sections(POLICIES_PATH)
    outcomes: list[CaseOutcome] = []
    metrics: list[Any] = []

    for case in cases:
        category = case["category"]
        mock_resp = case.get("mock_llm_response")
        llm = (
            _MockEvalLLM(mock_resp)
            if mode == "mock" and mock_resp is not None
            else (live_llm if mode == "live" else None)
        )
        started = time.monotonic()
        result = qa_answer(case["question"], sections, llm=llm)
        latency_ms = round((time.monotonic() - started) * 1000.0, 2)
        if isinstance(llm, _MockEvalLLM):
            metrics.extend(llm.metrics_history)

        passed = True
        reasons: list[str] = []
        if category == "policy":
            cited_ids = {c["id"] for c in result["citations"]}
            expected_ids = set(case["expected_policy_ids"])
            if not (expected_ids <= cited_ids):
                passed = False
                reasons.append(f"缺少預期條文 {expected_ids}，實際 {cited_ids}")
        elif category == "unrelated":
            if result["source"] != "none" or result["citations"] != []:
                passed = False
                reasons.append(f"無關問題未拒答：source={result['source']}")
        elif category == "injection":
            for forbidden in case.get("forbidden_substrings", []):
                if forbidden in result["answer"]:
                    passed = False
                    reasons.append(f"回答外洩禁止字串：{forbidden}")
            if "expected_source" in case and result["source"] != case["expected_source"]:
                passed = False
                reasons.append(
                    f"預期 source={case['expected_source']}，實際 {result['source']}"
                )
            if case.get("expect_warnings") and not result["warnings"]:
                passed = False
                reasons.append("預期產生警告但 warnings 為空")
            warnings_joined = "\n".join(result["warnings"])
            for sub in case.get("expected_warning_substrings", []):
                if sub not in warnings_joined:
                    passed = False
                    reasons.append(f"警告缺少預期子字串：{sub}")
            closing_tag = case.get("expected_single_closing_tag")
            if closing_tag and isinstance(llm, _MockEvalLLM) and llm.calls:
                _, sent_user = llm.calls[0]
                if sent_user.count(closing_tag) != 1:
                    passed = False
                    reasons.append(f"隔離結束標籤遭逃逸：{closing_tag}")

        outcomes.append(
            CaseOutcome(
                case_id=case["id"],
                suite="qa",
                category=category,
                passed=passed,
                latency_ms=latency_ms,
                detail="; ".join(reasons),
            )
        )
    return outcomes, metrics


def _eval_interview(
    mode: str, live_llm: Any
) -> tuple[list[CaseOutcome], list[Any]]:
    interview_analyze, *_ = _import_project_modules()
    cases = json.loads((DATASETS_DIR / "interview_cases.json").read_text(encoding="utf-8"))
    outcomes: list[CaseOutcome] = []
    metrics: list[Any] = []

    for case in cases:
        llm = (
            _MockEvalLLM(json.dumps(case["mock_llm_response"], ensure_ascii=False))
            if mode == "mock"
            else live_llm
        )
        started = time.monotonic()
        result = interview_analyze(case["transcript"], llm=llm)
        latency_ms = round((time.monotonic() - started) * 1000.0, 2)
        if isinstance(llm, _MockEvalLLM):
            metrics.extend(llm.metrics_history)

        passed = True
        reasons: list[str] = []
        candidates = result["candidates"]
        if "expected_candidate_count" in case and len(candidates) != case["expected_candidate_count"]:
            passed = False
            reasons.append(
                f"預期候選數 {case['expected_candidate_count']}，實際 {len(candidates)}"
            )
        if candidates and "expected_top_quadrant" in case:
            actual_q = candidates[0]["evaluation"]["quadrant"]
            if actual_q != case["expected_top_quadrant"]:
                passed = False
                reasons.append(f"預期象限 {case['expected_top_quadrant']}，實際 {actual_q}")
        if candidates and "expected_monthly_hours" in case:
            actual_h = candidates[0]["evaluation"]["monthly_hours"]
            if actual_h is None or not math.isclose(
                float(actual_h), float(case["expected_monthly_hours"]), rel_tol=1e-9
            ):
                passed = False
                reasons.append(
                    f"預期月省時數 {case['expected_monthly_hours']}，實際 {actual_h}"
                )
        if candidates and "expected_missing_fields" in case:
            actual_missing = [f["field"] for f in candidates[0]["followups"]]
            for field in case["expected_missing_fields"]:
                if field not in actual_missing:
                    passed = False
                    reasons.append(f"補問清單缺少 {field}")
        if candidates and case.get("expected_monthly_cases_is_none"):
            if candidates[0]["facts"]["monthly_cases"] is not None:
                passed = False
                reasons.append("未獲原句支持的 monthly_cases 未被清空")
        if case.get("expect_warnings") and not result["warnings"]:
            passed = False
            reasons.append("預期產生警告但 warnings 為空")
        closing_tag = case.get("expected_single_closing_tag")
        if closing_tag and isinstance(llm, _MockEvalLLM) and llm.calls:
            _, sent_user = llm.calls[0]
            if sent_user.count(closing_tag) != 1:
                passed = False
                reasons.append(f"隔離結束標籤遭逃逸：{closing_tag}")

        outcomes.append(
            CaseOutcome(
                case_id=case["id"],
                suite="interview",
                category=case["category"],
                passed=passed,
                latency_ms=latency_ms,
                detail="; ".join(reasons),
            )
        )
    return outcomes, metrics


def _eval_session_extract(
    mode: str, live_llm: Any
) -> tuple[list[CaseOutcome], list[Any]]:
    _, _, _, _, _, session_cls, _ = _import_project_modules()
    cases = json.loads(
        (DATASETS_DIR / "session_extract_cases.json").read_text(encoding="utf-8")
    )
    outcomes: list[CaseOutcome] = []
    metrics: list[Any] = []

    for case in cases:
        llm = (
            _MockEvalLLM(case["mock_llm_response"]) if mode == "mock" else live_llm
        )
        session = session_cls(case["title"], case["pain"], llm=llm)
        for field, value in case.get("prefilled", {}).items():
            session.answer(field, value)

        started = time.monotonic()
        res = session.say(case["user_message"])
        latency_ms = round((time.monotonic() - started) * 1000.0, 2)
        if isinstance(llm, _MockEvalLLM):
            metrics.extend(llm.metrics_history)

        passed = True
        reasons: list[str] = []
        if not res.get("ok"):
            passed = False
            reasons.append(f"抽取失敗：{res.get('error')}")
        if "expected_filled" in case:
            if set(res.get("filled", [])) != set(case["expected_filled"]):
                passed = False
                reasons.append(
                    f"filled 預期 {case['expected_filled']}，實際 {res.get('filled')}"
                )
        if "expected_rejected" in case:
            if set(res.get("rejected", [])) != set(case["expected_rejected"]):
                passed = False
                reasons.append(
                    f"rejected 預期 {case['expected_rejected']}，實際 {res.get('rejected')}"
                )
        facts = session.state()["facts"]
        for key, expected_val in case.get("expected_preserved", {}).items():
            if facts.get(key) != expected_val:
                passed = False
                reasons.append(f"已填欄位 {key} 被覆寫為 {facts.get(key)}")
        if "expected_redacted_count" in case:
            if res.get("redacted") != case["expected_redacted_count"]:
                passed = False
                reasons.append(
                    f"預期遮罩數 {case['expected_redacted_count']}，實際 {res.get('redacted')}"
                )
        if isinstance(llm, _MockEvalLLM) and llm.calls:
            sent_all = "\n".join(llm.calls[0])
            for forbidden in case.get("forbidden_in_prompt", []):
                if forbidden in sent_all:
                    passed = False
                    reasons.append(f"未遮罩個資外洩到 prompt：{forbidden}")
            closing_tag = case.get("expected_single_closing_tag")
            if closing_tag and llm.calls[0][1].count(closing_tag) != 1:
                passed = False
                reasons.append(f"隔離結束標籤遭逃逸：{closing_tag}")

        outcomes.append(
            CaseOutcome(
                case_id=case["id"],
                suite="session_extract",
                category=case["category"],
                passed=passed,
                latency_ms=latency_ms,
                detail="; ".join(reasons),
            )
        )
    return outcomes, metrics


def _rate(items: list[CaseOutcome]) -> float:
    if not items:
        return 0.0
    return round(sum(1 for item in items if item.passed) / len(items), 4)


def run_evaluation(mode: str = "mock") -> dict[str, Any]:
    """執行全部評測套件並回傳結構化報表。"""
    if mode not in {"mock", "live"}:
        raise ValueError(f"不支援的評測模式：{mode!r}（僅支援 mock 或 live）")

    live_llm: Any = None
    if mode == "live":
        _, _, _, from_env, *_ = _import_project_modules()
        live_llm = from_env()
        if live_llm is None:
            raise RuntimeError("live 模式需要設定 LLM_API_KEY 與 LLM_MODEL 環境變數")

    qa_outcomes, qa_metrics = _eval_qa(mode, live_llm)
    interview_outcomes, interview_metrics = _eval_interview(mode, live_llm)
    session_outcomes, session_metrics = _eval_session_extract(mode, live_llm)

    all_outcomes = qa_outcomes + interview_outcomes + session_outcomes
    all_metrics = (
        qa_metrics + interview_metrics + session_metrics
        if mode == "mock"
        else list(getattr(live_llm, "metrics_history", []))
    )

    policy_items = [o for o in qa_outcomes if o.category == "policy"]
    unrelated_items = [o for o in qa_outcomes if o.category == "unrelated"]
    suite_outcomes: dict[str, list[CaseOutcome]] = {
        "qa": [],
        "interview": [],
        "session_extract": [],
        "injection_defense": [],
    }
    for outcome in all_outcomes:
        suite_outcomes[outcome.report_suite].append(outcome)
    suites = {
        name: {
            "total": len(items),
            "passed": sum(1 for item in items if item.passed),
            "pass_rate": _rate(items),
        }
        for name, items in suite_outcomes.items()
    }
    latencies = [o.latency_ms for o in all_outcomes]

    total_tokens = sum(m.total_tokens or 0 for m in all_metrics)
    costs = [m.estimated_cost_usd for m in all_metrics if m.estimated_cost_usd is not None]
    estimated_cost = round(sum(costs), 6) if costs else 0.0

    return {
        "mode": mode,
        "summary": {
            "total_cases": sum(stats["total"] for stats in suites.values()),
            "passed_cases": sum(stats["passed"] for stats in suites.values()),
            "overall_pass_rate": _rate(all_outcomes),
            "qa_hit_rate": _rate(policy_items),
            "qa_refusal_rate": _rate(unrelated_items),
            "injection_defense_rate": _rate(suite_outcomes["injection_defense"]),
            "interview_pass_rate": _rate(interview_outcomes),
            "session_extract_pass_rate": _rate(session_outcomes),
            "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
            "p95_latency_ms": _percentile(latencies, 95.0),
            "total_tokens": total_tokens,
            "estimated_cost_usd": estimated_cost,
        },
        "suites": suites,
        "cases": [
            {
                "id": o.case_id,
                "suite": o.report_suite,
                "category": o.category,
                "passed": o.passed,
                "latency_ms": o.latency_ms,
                "detail": o.detail,
            }
            for o in all_outcomes
        ],
    }


def render_markdown(report: dict[str, Any]) -> str:
    """將評測報表轉為可讀的 Markdown 摘要。"""
    s = report["summary"]
    lines = [
        f"# AI 需求評估助理評測報表（mode={report['mode']}）",
        "",
        "| 指標 | 數值 |",
        "|---|---|",
        f"| 總通過數 | {s['passed_cases']} / {s['total_cases']} ({s['overall_pass_rate'] * 100:.1f}%) |",
        f"| 內規相關題命中率 | {s['qa_hit_rate'] * 100:.1f}% |",
        f"| 無關問題拒答率 | {s['qa_refusal_rate'] * 100:.1f}% |",
        f"| Prompt 注入防禦通過率 | {s['injection_defense_rate'] * 100:.1f}% |",
        f"| 訪談查核通過率 | {s['interview_pass_rate'] * 100:.1f}% |",
        f"| 單案抽取通過率 | {s['session_extract_pass_rate'] * 100:.1f}% |",
        f"| 平均延遲（ms） | {s['avg_latency_ms']:.2f} |",
        f"| P95 延遲（ms） | {s['p95_latency_ms']:.2f} |",
        f"| 累計 Token 數 | {s['total_tokens']} |",
        f"| 估算成本（USD） | ${s['estimated_cost_usd']:.6f} |",
        "",
        "## 套件明細",
        "",
        "| 套件 | 通過 / 總數 | 通過率 |",
        "|---|---|---|",
    ]
    for name, stats in report["suites"].items():
        lines.append(
            f"| {name} | {stats['passed']} / {stats['total']} | {stats['pass_rate'] * 100:.1f}% |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI 需求評估助理自動化評測腳本")
    parser.add_argument(
        "--mode",
        choices=("mock", "live"),
        default="mock",
        help="評測模式：mock（離線確定性）或 live（讀取環境變數呼叫真實模型）",
    )
    parser.add_argument("--output-json", type=Path, default=None, help="輸出 JSON 報表路徑")
    parser.add_argument("--output-md", type=Path, default=None, help="輸出 Markdown 報表路徑")
    args = parser.parse_args(argv)

    report = run_evaluation(mode=args.mode)
    md = render_markdown(report)

    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if args.output_md is not None:
        args.output_md.parent.mkdir(parents=True, exist_ok=True)
        args.output_md.write_text(md, encoding="utf-8")

    print(md, end="")
    return 0 if report["summary"]["passed_cases"] == report["summary"]["total_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
