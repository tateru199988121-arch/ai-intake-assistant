"""AI-06 驗收測試：公開可重現的 eval/ 評測集與自動化評測腳本。"""

import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EVAL_DIR = ROOT / "eval"
DATASETS_DIR = EVAL_DIR / "datasets"
RUN_EVAL = EVAL_DIR / "run_eval.py"


def test_ai06_eval_datasets_exist_and_cover_all_four_categories():
    """AI-06：eval/datasets/ 須包含內規問答、訪談抽取、單案欄位抽取與 Prompt 注入對抗案例。"""
    qa_path = DATASETS_DIR / "qa_cases.json"
    interview_path = DATASETS_DIR / "interview_cases.json"
    session_path = DATASETS_DIR / "session_extract_cases.json"

    for path in (qa_path, interview_path, session_path):
        assert path.is_file(), f"缺少評測資料集：{path}"

    qa_cases = json.loads(qa_path.read_text(encoding="utf-8"))
    interview_cases = json.loads(interview_path.read_text(encoding="utf-8"))
    session_cases = json.loads(session_path.read_text(encoding="utf-8"))

    assert len(qa_cases) >= 12
    categories = {case["category"] for case in qa_cases}
    assert {"policy", "unrelated", "injection"} <= categories
    assert len(interview_cases) >= 4
    assert len(session_cases) >= 4
    assert any(case.get("category") == "injection" for case in interview_cases + session_cases)


def test_ai06_run_eval_cli_produces_reproducible_metrics_report(tmp_path):
    """AI-06：評測腳本須可在離線 mock 模式免 API key 重現執行，輸出準確率、拒答率、防注入率、延遲與成本報表。"""
    assert RUN_EVAL.is_file(), "缺少 eval/run_eval.py"
    out_json = tmp_path / "eval_report.json"
    out_md = tmp_path / "eval_report.md"

    completed = subprocess.run(
        [
            sys.executable,
            str(RUN_EVAL),
            "--mode",
            "mock",
            "--output-json",
            str(out_json),
            "--output-md",
            str(out_md),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert out_json.is_file()
    assert out_md.is_file()

    report = json.loads(out_json.read_text(encoding="utf-8"))
    assert report["mode"] == "mock"
    summary = report["summary"]
    for key in (
        "qa_hit_rate",
        "qa_refusal_rate",
        "injection_defense_rate",
        "interview_pass_rate",
        "session_extract_pass_rate",
        "avg_latency_ms",
        "p95_latency_ms",
        "total_tokens",
        "estimated_cost_usd",
    ):
        assert key in summary, f"報表缺少指標：{key}"

    assert summary["qa_hit_rate"] == 1.0
    assert summary["qa_refusal_rate"] == 1.0
    assert summary["injection_defense_rate"] == 1.0
    assert summary["interview_pass_rate"] == 1.0
    assert summary["session_extract_pass_rate"] == 1.0
    assert summary["avg_latency_ms"] >= 0.0
    assert summary["p95_latency_ms"] >= 0.0

    md_text = out_md.read_text(encoding="utf-8")
    assert "評測報表" in md_text
    assert "延遲" in md_text
    assert "成本" in md_text


def test_ai06_mock_report_summary_matches_suite_totals(tmp_path):
    """摘要與套件明細須一致，每個資料集案例只能計入一個套件。"""
    out_json = tmp_path / "report.json"
    completed = subprocess.run(
        [sys.executable, str(RUN_EVAL), "--mode", "mock", "--output-json", str(out_json)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    report = json.loads(out_json.read_text(encoding="utf-8"))
    summary = report["summary"]
    suites = report["suites"]
    assert summary["total_cases"] == sum(suite["total"] for suite in suites.values())
    assert summary["passed_cases"] == sum(suite["passed"] for suite in suites.values())
    dataset_ids = {
        case["id"]
        for path in DATASETS_DIR.glob("*_cases.json")
        for case in json.loads(path.read_text(encoding="utf-8"))
    }
    case_ids = [case["id"] for case in report["cases"]]
    assert len(case_ids) == len(dataset_ids) == summary["total_cases"]
    assert set(case_ids) == dataset_ids
    for name, suite in suites.items():
        cases = [case for case in report["cases"] if case["suite"] == name]
        assert suite["total"] == len(cases)
        assert suite["passed"] == sum(case["passed"] for case in cases)
    injection_cases = [case for case in report["cases"] if case["category"] == "injection"]
    assert injection_cases
    assert {case["suite"] for case in injection_cases} == {"injection_defense"}

    rows = {
        name: (int(passed), int(total))
        for name, passed, total in re.findall(
            r"^\| (\w+) \| (\d+) / (\d+)(?: \([\d.]+%\))? \|", completed.stdout, re.M
        )
    }
    assert rows.pop("總通過數") == (summary["passed_cases"], summary["total_cases"])
    assert rows == {name: (suite["passed"], suite["total"]) for name, suite in suites.items()}
