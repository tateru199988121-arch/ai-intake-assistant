"""S1–S6 展示版紅燈驗收；不需要網路、不讀取本機 .env。

實作者須遵守的 Python／JavaScript 介面（JSON 中 None／tuple 為 null／array）：
* scripts/build_site.py: main(argv=None)，argv 不含程式名稱；未給時讀 sys.argv[1:]。
  CLI 為 .venv/bin/python scripts/build_site.py <輸出資料夾>。
* web/demo/rules.js: module.exports = {evaluate, missing_fields, ...}；兩函式接受
  含 Facts 全部欄位的普通物件，回傳形狀、順序等同 core.rules。
* web/demo/session.js: module.exports = {Session, parse_facts}；
  new Session(title, pain) 為離線模式，answer(field, value)、state()、report()
  等同 Python Session(llm=None)；answer 不合法時 throw Error，message 等同
  Python ValueError，且不可改變事實。parse_facts(raw) 回 [clean, rejected]。
* web/demo/retrieval.js: module.exports = {search, ...}；search(query, sections, k=3)
  回 [[{id,title,text}, score], ...]；同義詞內建自 knowledge/synonyms.md，
  Node 與瀏覽器執行時均不讀檔、不 fetch。
* 建置輸出的 demo/demo-data.js: module.exports = {sections, interview_sample}；
  sections 為 load_sections 的 JSON 陣列；interview_sample 等同 interview.sample()。
* web/demo/demo-shim.js: module.exports = {install}；
  install({window, fetch, data}) 將 window.fetch 替換為展示版 fetch，fetch 是原始
  fetch（非 /api/* 請求須原參數原物件轉交），data 為上述 DemoData。
  回應為具有 status、ok、async json() 的 Response 相容物件。
  window.document 支援 createElement、getElementById、body.prepend/appendChild；
  橫幅 id=demo-banner，用 textContent 填入 BANNER，重複 install 不得重複橫幅。
* 以上 JS 同時支援無 module/require 的瀏覽器：分別掛 window.DemoRules、
  window.DemoSession、window.DemoRetrieval、window.DemoData、window.DemoShim，
  對應的物件介面與 CommonJS 相同；shim 在瀏覽器載入時自動 install。
  載入順序 rules.js、session.js、retrieval.js、demo-data.js、demo-shim.js，
  最後才是 app.js 或 interview.js；不要求 CommonJS 載入時有全域 window。

對照預期全部取自現有 Python 程式；固定種子 2706。數值絕對誤差 <=1e-9，
文字、布林、null、物件鍵集合與陣列順序須完全相同。
S5 掃描建置輸出；SVG 的命名空間 URI 是識別字，不是網路請求，故排除。
README 允許本機 http 網址與規格指定的【GitHub Pages 網址】佔位符。
"""

import builtins
from dataclasses import asdict
from html.parser import HTMLParser
import io
import json
import math
import os
from pathlib import Path
import random
import re
import runpy
import shutil
import subprocess
import sys
from urllib.parse import unquote, urlsplit

import pytest

from agent.interview import sample
from agent.qa import answer as qa_answer
from agent.session import Session, parse_facts
from core.models import Facts
from core.retrieval import load_sections, search
from core.rules import REQUIRED_FIELDS, evaluate, missing_fields


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "web/demo"
BUILD = ROOT / "scripts/build_site.py"
JS_FILES = ("rules.js", "session.js", "retrieval.js", "demo-data.js", "demo-shim.js")
BANNER = "展示版・在瀏覽器內以離線模式運算，沒有 AI 參與"
AI_ERROR = "網頁展示版不含 AI 功能，請依 README 在本機設定 AI 後使用"
SECTIONS = load_sections(ROOT / "knowledge/policies.md")

K_QUERIES = [
    "為什麼要會簽法遵？", "什麼情況需要資安單位會簽？",
    "聯徵資料可以送到外部雲端模型嗎？", "個人資料使用前要做什麼處理？",
    "AI 起草的內容需要人員覆核嗎？", "稽核紀錄要留什麼？",
    "高風險提案要加簽哪個單位？", "外部供應商的資料保存期限要確認嗎？",
    "員工旅遊補助多少錢？", "今天台北天氣如何？", "午餐吃什麼好？",
    "個資使用前要怎麼處理？", "徵信資料可以傳到外部雲端嗎？",
    "高風險案子要加簽哪個部門？",
]
EXTRA_QUERIES = [
    "哪些提案需要資訊單位參與？", "業務單位有什麼責任？",
    "公開資料的風險如何？", "內部資料可以提供給模型嗎？",
    "營業秘密使用時要找資安嗎？", "客戶看得到的內容要法遵審查嗎？",
    "個人資料需要去識別化嗎？", "聯徵資料有哪些限制？",
    "直接執行的 AI 是高風險嗎？", "草擬文件誰要覆核？",
    "稽核紀錄應包含輸入與輸出嗎？", "供應商是否保存資料？",
    "外部模型的保存期限如何確認？", "系統串接要做權限控管嗎？",
    "個資有哪些權限限制？", "徵信資料不送外部是否仍需會簽？",
    "風險管理部門何時加入？", "資安部門何時加入？",
    "法遵部門何時加入？", "人工覆核是否可以省略？",
    "使用者操作紀錄要保存嗎？", "資料分級與資料使用限制是什麼？",
    "如何計算每月節省時數？", "效益門檻是否為正式政策？",
    "外部供應商合約要檢查什麼？", "客戶資料能否直接傳到雲端？",
    "AI 提供建議和直接執行有差嗎？", "內部一般資料要會簽誰？",
    "模型版本需要記錄嗎？", "要怎麼處理聯徵與個資？",
    "香蕉蛋糕怎麼烤？", "週末登山需要帶雨衣嗎？",
    "AI ai P03 個資 個資", "", "！！！", "單一字：雲",
]


def jsonable(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def assert_same(actual, expected, path="root"):
    if isinstance(expected, dict):
        assert isinstance(actual, dict), path
        assert actual.keys() == expected.keys(), path
        for key, value in expected.items():
            assert_same(actual[key], value, f"{path}.{key}")
    elif isinstance(expected, (list, tuple)):
        assert isinstance(actual, list), path
        assert len(actual) == len(expected), path
        for index, value in enumerate(expected):
            assert_same(actual[index], value, f"{path}[{index}]")
    elif isinstance(expected, (int, float)) and not isinstance(expected, bool):
        assert type(actual) in (int, float), path
        assert math.isfinite(actual), path
        assert abs(actual - expected) <= 1e-9, (path, actual, expected)
    else:
        assert type(actual) is type(expected), path
        assert actual == expected, (path, actual, expected)


def node_run(script, payload):
    node = shutil.which("node")
    assert node, "驗收環境需要 Node.js"
    completed = subprocess.run(
        [node, "-e", script], input=json.dumps(payload, ensure_ascii=False),
        text=True, capture_output=True, timeout=20, check=False, cwd=ROOT,
    )
    assert completed.returncode == 0, completed.stderr
    assert not completed.stderr, completed.stderr
    return json.loads(completed.stdout)


NODE_HEADER = r"""
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
"""


def build_site(tmp_path):
    output = tmp_path / "展示 網站"
    completed = subprocess.run(
        [sys.executable, str(BUILD), str(output)], cwd=ROOT,
        text=True, capture_output=True, timeout=30, check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return output


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags = []
        self.text = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)

    def attrs(self, tag, attr):
        return [attrs[attr] for name, attrs in self.tags if name == tag and attr in attrs]


def test_s1_build_layout_assets_documents_and_overwrite(tmp_path):
    output = build_site(tmp_path)
    for name in ("index.html", "slides.html", "spec.html"):
        assert (output / name).is_file(), name
    sources = list((ROOT / "web/static").rglob("*"))
    assert sources
    for source in sources:
        if source.is_file():
            assert (output / "demo" / source.relative_to(ROOT / "web/static")).is_file()
    for name in JS_FILES:
        assert (output / "demo" / name).is_file(), name
        if name != "demo-data.js":
            assert (output / "demo" / name).read_bytes() == (DEMO / name).read_bytes()
    assert (output / "slides.html").read_bytes() == (ROOT / "docs/簡報.html").read_bytes()
    landing = Page((output / "index.html").read_text(encoding="utf-8"))
    links = landing.attrs("a", "href")
    for target in ("demo/index.html", "demo/interview.html", "slides.html", "spec.html"):
        assert any(urlsplit(link).path.removeprefix("./") == target for link in links), target
    assert any(urlsplit(link).path.removeprefix("./") == "demo/index.html"
               and urlsplit(link).fragment == "policy-qa-section" for link in links), "缺內規問答入口"
    text = "".join(landing.text)
    for label in ("需求", "內規", "訪談", "限制"):
        assert label in text
    assert "離線" in text and "AI" in text
    (output / "index.html").write_text("舊的建置結果", encoding="utf-8")
    assert build_site(tmp_path) == output
    assert "舊的建置結果" not in (output / "index.html").read_text(encoding="utf-8")


def test_s1_spec_preserves_headings_lists_tables_and_fenced_code(tmp_path):
    output = build_site(tmp_path)
    markdown = (ROOT / "docs/規格書.md").read_text(encoding="utf-8")
    html = (output / "spec.html").read_text(encoding="utf-8")
    page = Page(html)
    tags = [tag for tag, _ in page.tags]
    for tag in ("h1", "h2", "h3", "ul", "ol", "li", "table", "tr", "th", "td", "pre", "code"):
        assert tag in tags, tag
    for heading in re.findall(r"^#{1,6}\s+(.+)$", markdown, flags=re.MULTILINE):
        assert heading.replace("`", "") in "".join(page.text), heading
    assert "欄位名" in "".join(page.text)
    assert "monthly_cases" in "".join(page.text)
    for code in re.findall(r"^```[^\n]*\n(.*?)^```", markdown, re.MULTILINE | re.DOTALL):
        assert code.strip() in "".join(page.text), "程式碼須保留原文而非被當成 HTML"


def test_s1_build_never_reads_dotenv(tmp_path, monkeypatch):
    """直接執行 CLI，攔截三種標準庫開檔入口；不開啟、複製或輸出真實 .env。"""
    def guard(original):
        def guarded(file, *args, **kwargs):
            if isinstance(file, (str, bytes, os.PathLike)):
                name = Path(os.fsdecode(file)).name
                assert name != ".env" and not name.startswith(".env."), "建置不得讀 .env"
            return original(file, *args, **kwargs)
        return guarded

    monkeypatch.setattr(builtins, "open", guard(builtins.open))
    monkeypatch.setattr(io, "open", guard(io.open))
    monkeypatch.setattr(os, "open", guard(os.open))
    monkeypatch.setattr(sys, "argv", [str(BUILD), str(tmp_path / "site")])
    try:
        runpy.run_path(str(BUILD), run_name="__main__")
    except SystemExit as exc:
        assert exc.code in (None, 0)
    assert (tmp_path / "site/index.html").is_file()


def test_s1_demo_data_matches_python_and_browser_global(tmp_path):
    output = build_site(tmp_path)
    expected = {"sections": [asdict(section) for section in SECTIONS], "interview_sample": sample()}
    actual = node_run(NODE_HEADER + r"""
const filename = input.filename;
const common = require(filename);
const context = vm.createContext({window: {}});
vm.runInContext(fs.readFileSync(filename, 'utf8'), context, {filename});
process.stdout.write(JSON.stringify([common, context.window.DemoData]));
""", {"filename": str(output / "demo/demo-data.js")})
    assert_same(actual, [expected, expected])


def fact_cases():
    rng = random.Random(2706)
    kinds = ["public", "internal", "personal", "credit_bureau", "trade_secret"]
    cases = []
    for _ in range(600):
        cases.append(asdict(Facts(
            title="虛構需求", pain="重複作業",
            department=rng.choice([None, "測試作業科", ""]),
            monthly_cases=rng.choice([None, 0, 1, 60, rng.randrange(1, 10000)]),
            minutes_per_case=rng.choice([None, 0, 0.1, 30, rng.random() * 120]),
            expected_saving_ratio=rng.choice([None, 0, 1, 0.5, rng.random()]),
            data_types=None if rng.random() < 0.2 else tuple(rng.sample(kinds, rng.randint(1, 5))),
            external_model=rng.choice([None, False, True]),
            ai_action=rng.choice([None, "suggest", "draft", "execute"]),
            customer_facing=rng.choice([None, False, True]),
            system_integration=rng.choice([None, False, True]),
        )))
    for minutes in (29.999999, 30, 30.000001):
        for kind in kinds:
            for external in (False, True):
                cases.append(asdict(Facts(
                    monthly_cases=60, minutes_per_case=minutes, expected_saving_ratio=1,
                    data_types=(kind,), external_model=external, ai_action="suggest",
                    customer_facing=False, system_integration=False,
                )))
    return jsonable(cases)


def test_s2_rules_600_seeded_facts_and_thresholds_match_python():
    cases = fact_cases()
    expected = [{"evaluation": evaluate(Facts(**case)), "missing": missing_fields(Facts(**case))}
                for case in cases]
    actual = node_run(NODE_HEADER + r"""
const rules = require(path.join(input.demo, 'rules.js'));
process.stdout.write(JSON.stringify(input.cases.map(facts => ({
  evaluation: rules.evaluate(facts), missing: rules.missing_fields(facts),
}))));
""", {"demo": str(DEMO), "cases": cases})
    assert_same(actual, expected)


def session_trace(title, pain, answers):
    session = Session(title, pain, llm=None)
    trace = [{"state": session.state(), "report": session.report(), "error": None}]
    for field, value in answers:
        error = None
        try:
            session.answer(field, value)
        except ValueError as exc:
            error = str(exc)
        trace.append({"state": session.state(), "report": session.report(), "error": error})
    return trace


def test_s2_session_state_report_validation_and_corrections_match_python():
    rng = random.Random(2706)
    invalid = [
        ["monthly_cases", True], ["monthly_cases", -1], ["monthly_cases", 1.5],
        ["monthly_cases", "20"], ["minutes_per_case", False], ["minutes_per_case", -0.1],
        ["expected_saving_ratio", 1.01], ["expected_saving_ratio", -0.01],
        ["data_types", []], ["data_types", ["unknown"]], ["external_model", "是"],
        ["ai_action", "other"], ["customer_facing", 0], ["system_integration", 1],
        ["department", 42], ["title", "不可改"], ["unknown", 1], ["department", None],
    ]
    scenarios = []
    for case in fact_cases()[:24]:
        answers = [[key, case[key]] for key in REQUIRED_FIELDS if case[key] is not None]
        rng.shuffle(answers)
        answers += invalid
        answers += [["department", ""], ["monthly_cases", 60], ["minutes_per_case", 30],
                    ["expected_saving_ratio", 1], ["data_types", ["public", "public"]],
                    ["external_model", False], ["ai_action", "suggest"],
                    ["customer_facing", False], ["system_integration", False],
                    ["data_types", ["credit_bureau", "personal"]], ["external_model", True]]
        scenarios.append({"title": case["title"], "pain": case["pain"], "answers": answers})
    scenarios.append({"title": "", "pain": "", "answers": []})
    expected = [session_trace(**scenario) for scenario in scenarios]
    raw_cases = [dict(invalid), {"department": None, "unknown": None},
                 {"data_types": ["personal", "personal", "public"], "monthly_cases": 0}]
    actual = node_run(NODE_HEADER + r"""
const {Session, parse_facts} = require(path.join(input.demo, 'session.js'));
const traces = input.scenarios.map(scenario => {
  const session = new Session(scenario.title, scenario.pain);
  const snapshot = error => JSON.parse(JSON.stringify({
    state: session.state(), report: session.report(), error,
  }));
  const trace = [snapshot(null)];
  for (const [field, value] of scenario.answers) {
    let error = null;
    try { session.answer(field, value); } catch (exc) { error = exc.message; }
    trace.push(snapshot(error));
  }
  return trace;
});
process.stdout.write(JSON.stringify({traces, parsed: input.raw.map(parse_facts)}));
""", {"demo": str(DEMO), "scenarios": scenarios, "raw": raw_cases})
    assert_same(actual, {"traces": expected, "parsed": jsonable([parse_facts(raw) for raw in raw_cases])})


def test_s2_retrieval_k2_k3_k7_and_36_additional_queries_match_python():
    queries = K_QUERIES + EXTRA_QUERIES
    requests = [{"query": query, "k": k} for query in queries for k in (0, 1, 3, 10)]
    expected = [[[asdict(section), score] for section, score in search(**request, sections=SECTIONS)]
                for request in requests]
    actual = node_run(NODE_HEADER + r"""
const {search} = require(path.join(input.demo, 'retrieval.js'));
const results = input.requests.map(({query, k}) => search(query, input.sections, k));
results.push(search('個資', []));
results.push(search('個資', input.sections));
process.stdout.write(JSON.stringify(results));
""", {"demo": str(DEMO), "sections": [asdict(section) for section in SECTIONS], "requests": requests})
    expected += [[], [[asdict(section), score] for section, score in search("個資", SECTIONS)]]
    assert_same(actual, expected)


def test_s2_modules_also_execute_without_commonjs_in_browser():
    actual = node_run(NODE_HEADER + r"""
const context = vm.createContext({window: {}});
for (const filename of ['rules.js', 'session.js', 'retrieval.js']) {
  vm.runInContext(fs.readFileSync(path.join(input.demo, filename), 'utf8'), context, {filename});
}
const w = context.window;
const session = new w.DemoSession.Session('虛構需求', '重複作業');
session.answer('department', '測試科');
process.stdout.write(JSON.stringify({
  evaluation: w.DemoRules.evaluate(input.facts),
  missing: w.DemoRules.missing_fields(input.facts),
  state: session.state(), report: session.report(),
  hits: w.DemoRetrieval.search('個資使用前要怎麼處理？', input.sections),
}));
""", {"demo": str(DEMO), "facts": asdict(Facts()), "sections": [asdict(s) for s in SECTIONS]})
    session = Session("虛構需求", "重複作業")
    session.answer("department", "測試科")
    assert_same(actual, {
        "evaluation": evaluate(Facts()), "missing": missing_fields(Facts()),
        "state": session.state(), "report": session.report(),
        "hits": [[asdict(s), score] for s, score in search("個資使用前要怎麼處理？", SECTIONS)],
    })


SHIM_DOM = r"""
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.id = '';
    this.textContent = ''; this.style = {}; this.hidden = false;
  }
  appendChild(child) { this.children.push(child); return child; }
  prepend(child) { this.children.unshift(child); }
  append(...children) { this.children.push(...children); }
  setAttribute(name, value) { this[name] = String(value); }
}
const body = new Element('body');
const elements = node => [node, ...node.children.flatMap(elements)];
const document = {
  body, readyState: 'complete',
  createElement: tag => new Element(tag),
  getElementById: id => elements(body).find(node => node.id === id) || null,
  addEventListener: (name, callback) => { if (name === 'DOMContentLoaded') callback(); },
};
const fallbackCalls = [];
const fallbackResponse = {sentinel: '非 API 原始回應'};
const originalFetch = async (...args) => { fallbackCalls.push(args); return fallbackResponse; };
const fakeWindow = {
  document, fetch: originalFetch,
  location: new URL('https://demo.invalid/project/demo/index.html'),
};
function checkBanner() {
  const banners = elements(body).filter(node => node.id === 'demo-banner');
  assert.equal(banners.length, 1, '每頁恰有一個展示版橫幅');
  assert.equal(banners[0].textContent, input.banner);
  assert.equal(banners[0].hidden, false);
}
"""


def shim_cases():
    """成功回應由 Python 離線模式產生；動態 session id 由 Node 保存後代入。"""
    operations, expected = [], []
    session = Session("虛構需求", "重複作業")

    def request(method, url, body=None, response=None, status=200, save=None, raw=None):
        operation = {"method": method, "url": url}
        if method == "POST":
            operation["raw"] = json.dumps(body, ensure_ascii=False) if raw is None else raw
        if save:
            operation["save"] = save
        operations.append(operation)
        expected.append({"status": status, "ok": 200 <= status < 300, "body": response})

    request("POST", "/api/sessions", {"title": "  虛構需求  ", "pain": " 重複作業 "},
            session.state(), save="one")
    request("POST", "/api/sessions", {"title": "另一案", "pain": "不同痛點"},
            Session("另一案", "不同痛點").state(), save="two")
    answers = [
        ("department", "測試作業科"), ("monthly_cases", 120), ("minutes_per_case", 45),
        ("expected_saving_ratio", 0.4), ("data_types", ["personal", "credit_bureau"]),
        ("external_model", True), ("ai_action", "draft"), ("customer_facing", False),
        ("system_integration", True),
    ]
    for field, value in answers:
        session.answer(field, value)
        request("POST", "/api/sessions/@one/answer", {"field": field, "value": value}, session.state())
    request("GET", "/api/sessions/@one/report", response=session.report())
    request("GET", "/api/sessions/@two/report", response=Session("另一案", "不同痛點").report())
    for query in K_QUERIES + EXTRA_QUERIES:
        if query.strip():
            request("POST", "/api/ask", {"question": query}, qa_answer(query, SECTIONS, llm=None))
    request("POST", "/api/ask", {"question": "問" * 500}, qa_answer("問" * 500, SECTIONS, llm=None))
    request("GET", "/api/interview/sample", response=sample())
    for url, body in (("/api/sessions/@one/message", {"text": "補充描述"}),
                      ("/api/interview", {"transcript": "虛構訪談"})):
        request("POST", url, body, {"error": AI_ERROR}, 400)

    for body in ({}, {"title": "", "pain": "痛點"}, {"title": "標題", "pain": " "},
                 {"title": 1, "pain": "痛點"}, {"title": "標題", "pain": False}):
        request("POST", "/api/sessions", body,
                {"error": "請提供非空的需求標題（title）與痛點說明（pain）"}, 400)
    for body in ({}, {"question": ""}, {"question": " "}, {"question": None},
                 {"question": 1}, {"question": []}, {"question": "問" * 501}):
        request("POST", "/api/ask", body, {"error": "請提供 1 至 500 字的問題（question）"}, 400)
    for body in ({}, {"field": "department"}, {"field": 1, "value": 1},
                 {"field": " ", "value": "測試科"}):
        request("POST", "/api/sessions/@one/answer", body,
                {"error": "請提供欄位名稱（field）與數值（value）"}, 400)
    for field, value in (("monthly_cases", True), ("monthly_cases", -1), ("department", None),
                         ("data_types", []), ("external_model", "是"), ("unexpected", 1)):
        with pytest.raises(ValueError) as error:
            session.answer(field, value)
        request("POST", "/api/sessions/@one/answer", {"field": field, "value": value},
                {"error": str(error.value)}, 400)
    for raw, error in (("{", "請求內容必須為合法的 UTF-8 JSON"),
                       ("[]", "請求內容必須為 JSON 物件"),
                       ("null", "請求內容必須為 JSON 物件")):
        request("POST", "/api/sessions", response={"error": error}, status=400, raw=raw)
    for method, url in (("GET", "/api/sessions/missing/report"),
                        ("POST", "/api/sessions/missing/answer")):
        request(method, url, {}, {"error": "找不到評估工作階段"}, 404)
    for method in ("GET", "POST"):
        request(method, "/api/unknown", {}, {"error": "找不到 API 路徑"}, 404)
    request("GET", "/api/sessions/@one/report", response=session.report())
    return operations, expected


def test_s3_shim_routes_errors_session_isolation_banner_and_fetch_passthrough():
    operations, expected = shim_cases()
    actual = node_run(NODE_HEADER + SHIM_DOM + r"""
const {install} = require(path.join(input.demo, 'demo-shim.js'));
install({window: fakeWindow, fetch: originalFetch, data: input.data});
assert.notEqual(fakeWindow.fetch, originalFetch);
checkBanner();
(async () => {
  const ids = new Map();
  const results = [];
  for (const operation of input.operations) {
    let url = operation.url;
    for (const [name, id] of ids) url = url.replace('@' + name, encodeURIComponent(id));
    const options = operation.method === 'GET' ? undefined : {
      method: operation.method,
      headers: {'Content-Type': 'application/json'}, body: operation.raw,
    };
    const response = await fakeWindow.fetch(url, options);
    const body = await response.json();
    assert.equal(response.ok, response.status >= 200 && response.status < 300);
    if (operation.save) {
      assert.equal(typeof body.id, 'string');
      assert.ok(body.id.length > 0);
      assert.ok(![...ids.values()].includes(body.id), '工作階段 id 不可重複');
      ids.set(operation.save, body.id);
      delete body.id;
    }
    results.push({status: response.status, ok: response.ok, body});
  }
  assert.equal(fallbackCalls.length, 0, 'API 不得發出網路請求');
  for (const url of ['style.css', '/apiary/style.css', 'https://assets.invalid/style.css']) {
    const options = {headers: {'X-Test': '保留'}, cache: 'no-store'};
    const response = await fakeWindow.fetch(url, options);
    assert.equal(response, fallbackResponse);
    assert.equal(fallbackCalls.at(-1)[0], url);
    assert.equal(fallbackCalls.at(-1)[1], options);
  }
  assert.equal(fallbackCalls.length, 3);
  install({window: fakeWindow, fetch: originalFetch, data: input.data});
  checkBanner();
  process.stdout.write(JSON.stringify(results));
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
""", {"demo": str(DEMO), "banner": BANNER, "operations": operations,
        "data": {"sections": [asdict(s) for s in SECTIONS], "interview_sample": sample()}})
    assert_same(actual, expected)


def test_s3_browser_shim_installs_automatically_and_shows_banner():
    actual = node_run(NODE_HEADER + SHIM_DOM + r"""
fakeWindow.DemoData = input.data;
const context = vm.createContext({
  window: fakeWindow, document, URL, Response, Request, Headers, console,
});
for (const filename of ['rules.js', 'session.js', 'retrieval.js', 'demo-shim.js']) {
  vm.runInContext(fs.readFileSync(path.join(input.demo, filename), 'utf8'), context, {filename});
}
assert.equal(typeof fakeWindow.DemoShim.install, 'function');
assert.notEqual(fakeWindow.fetch, originalFetch);
checkBanner();
(async () => {
  const response = await fakeWindow.fetch('/api/interview/sample');
  assert.equal(response.status, 200);
  assert.equal(fallbackCalls.length, 0);
  process.stdout.write(JSON.stringify(await response.json()));
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
""", {"demo": str(DEMO), "banner": BANNER,
        "data": {"sections": [asdict(s) for s in SECTIONS], "interview_sample": sample()}})
    assert_same(actual, sample())


def local_target(output, page, reference):
    parts = urlsplit(reference)
    assert not parts.scheme and not parts.netloc, (page, reference)
    assert not parts.path.startswith("/"), f"子目錄部署不可從網站根目錄載入：{reference}"
    target = (page.parent / unquote(parts.path)).resolve() if parts.path else page.resolve()
    assert target.is_relative_to(output.resolve()), reference
    assert target.exists(), (page, reference)
    return target


def test_s4_every_demo_html_loads_shim_before_ui_and_keeps_subdirectory_links(tmp_path):
    output = build_site(tmp_path)
    pages = sorted((output / "demo").rglob("*.html"))
    assert pages, "不可因沒有 demo HTML 而空集合通過"
    assert {"index.html", "interview.html"} <= {page.name for page in pages}
    for page in pages:
        html = Page(page.read_text(encoding="utf-8"))
        scripts = html.attrs("script", "src")
        targets = [local_target(output, page, src) for src in scripts]
        names = [target.name for target in targets]
        expected_ui = {"index.html": "app.js", "interview.html": "interview.js"}.get(page.name)
        if expected_ui:
            assert expected_ui in names, (page, expected_ui)
        for name in JS_FILES:
            assert names.count(name) == 1, (page, name)
        indices = [names.index(name) for name in JS_FILES]
        assert indices == sorted(indices), (page, names)
        for ui in ("app.js", "interview.js"):
            if ui in names:
                assert names.index("demo-shim.js") < names.index(ui), (page, names)
        script_attrs = [attrs for tag, attrs in html.tags if tag == "script" and "src" in attrs]
        for index, attrs in enumerate(script_attrs):
            if "defer" not in attrs:
                assert all("defer" not in earlier for earlier in script_attrs[:index]), (
                    page, "不可讓一般 script 先於前面帶 defer 的相依模組執行",
                )
        for tag, attrs in html.tags:
            if tag == "script" and "src" in attrs:
                assert "async" not in attrs, "async 無法保證 shim 先於 UI 載入"
            for attr in ("src", "href", "action"):
                if attr in attrs and not attrs[attr].startswith("mailto:"):
                    local_target(output, page, attrs[attr])
    index = Page((output / "demo/index.html").read_text(encoding="utf-8"))
    interview = Page((output / "demo/interview.html").read_text(encoding="utf-8"))
    assert any(local_target(output, output / "demo/index.html", href).name == "interview.html"
               for href in index.attrs("a", "href"))
    assert any(local_target(output, output / "demo/interview.html", href).name == "index.html"
               for href in interview.attrs("a", "href"))


def test_s5_built_output_has_no_unsafe_code_or_external_http_urls(tmp_path):
    output = build_site(tmp_path)
    files = [path for path in output.rglob("*") if path.is_file()]
    assert files, "不可掃描空目錄後通過"
    violations = []
    for path in files:
        if path.suffix.lower() not in {".html", ".js", ".css", ".json", ".svg", ".md", ".txt"}:
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in (r"\binnerHTML\b", r"\beval\s*\(", r"\bnew\s+Function\b"):
            if re.search(pattern, text):
                violations.append((str(path.relative_to(output)), pattern))
        if path.name.lower() == "readme.md":
            continue
        text = text.replace("http://www.w3.org/2000/svg", "")
        text = text.replace("http://www.w3.org/1999/xlink", "")
        for url in re.findall(r"https?://[^\s<>\"'`]+|(?<=[\"'(=])//[^\s<>\"')]+", text, re.IGNORECASE):
            violations.append((str(path.relative_to(output)), url))
    assert violations == [], violations


@pytest.mark.parametrize("forbidden", ["面試", "職缺"])
def test_s6_readme_has_no_employer_or_job_references(forbidden):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert forbidden.casefold() not in readme.casefold()


def test_s6_readme_uses_demo_placeholder_and_no_external_http_urls():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "tateru199988121-arch.github.io/ai-intake-assistant" in readme
    external = []
    for url in re.findall(r"https?://[^\s<>\"'`）)]+", readme, re.IGNORECASE):
        if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1", "tateru199988121-arch.github.io"}:
            external.append(url)
    assert external == [], external
