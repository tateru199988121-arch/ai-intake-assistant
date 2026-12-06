"""K8、K9 驗收：Node 最小 DOM 執行問答流程，以及假 LLM 等待上限。"""

from html.parser import HTMLParser
import inspect
import json
from pathlib import Path
import subprocess
import time

import pytest

from agent.qa import answer
from core.retrieval import Section


ROOT = Path(__file__).resolve().parents[1]
QUESTION = "聯徵資料可以送到外部雲端模型嗎？"
POLICY = Section("P05", "聯徵資料限制", "聯徵資料不得送往外部雲端模型。")
CITATION = {"id": POLICY.id, "title": POLICY.title, "text": POLICY.text}


class DomParser(HTMLParser):
    """保留實際 HTML 的階層、屬性與文字，供 Node 替身建立初始畫面。"""

    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__()
        self.root = {"tag": "root", "attrs": {}, "children": []}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = {"tag": tag, "attrs": dict(attrs), "children": []}
        self.stack[-1]["children"].append(node)
        if tag not in self.VOID_TAGS:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1]["children"].append(data)


NODE_RUNNER = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const ids = new Map();

class Element {
  constructor(tag, attrs = {}) {
    this.tagName = tag.toUpperCase();
    this.attrs = {...attrs};
    this.children = [];
    this.listeners = new Map();
    this.hidden = Object.hasOwn(attrs, 'hidden');
    this.disabled = Object.hasOwn(attrs, 'disabled');
    this.value = attrs.value || '';
    this.className = attrs.class || '';
    if (attrs.id) ids.set(attrs.id, this);
  }
  get textContent() {
    return this.children.map(child => typeof child === 'string' ? child : child.textContent).join('');
  }
  set textContent(value) { this.replaceChildren(String(value)); }
  get firstChild() { return this.children[0] || null; }
  appendChild(child) {
    this.children.push(child);
    return child;
  }
  removeChild(child) {
    const index = this.children.indexOf(child);
    if (index < 0) throw new Error('NotFoundError');
    this.children.splice(index, 1);
    return child;
  }
  replaceChildren(...children) { this.children = children; }
  setAttribute(name, value) {
    this.attrs[name] = String(value);
    if (name === 'hidden') this.hidden = true;
    if (name === 'class') this.className = String(value);
  }
  getAttribute(name) { return this.attrs[name] ?? null; }
  removeAttribute(name) {
    delete this.attrs[name];
    if (name === 'hidden') this.hidden = false;
  }
  addEventListener(name, callback) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(callback);
  }
  async dispatch(name) {
    const callbacks = this.listeners.get(name) || [];
    if (!callbacks.length) throw new Error(`未綁定事件：${name}`);
    for (const callback of callbacks) await callback({preventDefault() {}});
  }
}

function build(node) {
  if (typeof node === 'string') return node;
  const element = new Element(node.tag, node.attrs);
  node.children.forEach(child => element.appendChild(build(child)));
  return element;
}
const root = build(input.dom);
function elements(node) {
  return [node, ...node.children.filter(child => typeof child !== 'string').flatMap(elements)];
}
function visibleText(node) {
  if (typeof node === 'string') return node;
  if (node.hidden) return '';
  return node.children.map(visibleText).join('');
}
const document = {
  getElementById: id => ids.get(id) || null,
  createElement: tag => new Element(tag),
  createElementNS: (namespace, tag) => new Element(tag),
  querySelectorAll: selector => {
    if (!selector.startsWith('.')) throw new Error(`未支援的選擇器：${selector}`);
    return elements(root).filter(node => node.className.split(/\s+/).includes(selector.slice(1)));
  },
};
const requests = [];
let resolveFetch;
const responsePending = new Promise(resolve => { resolveFetch = resolve; });
const errors = [];
const context = vm.createContext({
  document,
  window: {},
  console: {log() {}, warn() {}, error: (...args) => errors.push(args.join(' '))},
  fetch: (url, options) => {
    requests.push({url, options});
    return responsePending;
  },
});

(async () => {
  vm.runInContext(input.script, context, {filename: 'app.js'});
  ids.get('policy-qa-input').value = input.question;
  const submitted = ids.get('policy-qa-form').dispatch('submit');
  const section = ids.get('policy-qa-section');
  const result = ids.get('policy-qa-result');
  const loading = {
    text: visibleText(section),
    resultHidden: result.hidden,
    disabled: ids.get('policy-qa-submit-btn').disabled,
  };
  resolveFetch({ok: true, status: 200, json: async () => input.response});
  await submitted;
  process.stdout.write(JSON.stringify({
    loading, requests, errors,
    error: ids.get('policy-qa-error').textContent,
    answer: ids.get('policy-qa-answer').textContent,
    resultHidden: result.hidden,
    visibleResult: visibleText(result),
    citations: ids.get('policy-qa-citations').textContent,
    citationsHidden: ids.get('policy-qa-citations-wrap').hidden,
  }));
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
"""


def run_qa_ui(response):
    page = DomParser()
    page.feed((ROOT / "web/static/index.html").read_text(encoding="utf-8"))
    completed = subprocess.run(
        ["/usr/local/bin/node", "-e", NODE_RUNNER],
        input=json.dumps({
            "dom": page.root,
            "script": (ROOT / "web/static/app.js").read_text(encoding="utf-8"),
            "question": QUESTION,
            "response": response,
        }, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=5,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert not completed.stderr, completed.stderr
    state = json.loads(completed.stdout)
    assert len(state["requests"]) == 1
    request = state["requests"][0]
    assert request["url"] == "/api/ask"
    assert request["options"]["method"] == "POST"
    assert json.loads(request["options"]["body"]) == {"question": QUESTION}
    return state


@pytest.mark.parametrize("source,text", [
    ("llm", "依內規，聯徵資料禁止外送。"),
    ("extract", POLICY.text),
    ("none", "查不到與問題相關的條文。"),
], ids=["llm", "extract", "none"])
def test_k8_success_renders_answer_without_javascript_errors(source, text):
    """三種成功回應實際經過表單、fetch 與渲染，錯誤也不可被 catch 後藏在畫面。"""
    citations = [] if source == "none" else [CITATION]
    state = run_qa_ui({"source": source, "answer": text, "citations": citations, "warnings": []})
    assert state["error"] == "", f"問答流程出現 JavaScript 錯誤：{state['error']}"
    assert state["errors"] == []
    assert state["answer"] == text
    assert not state["resultHidden"]
    assert text in state["visibleResult"]
    if citations:
        assert not state["citationsHidden"]
        for value in CITATION.values():
            assert value in state["citations"]
            assert value in state["visibleResult"]
    else:
        assert state["citationsHidden"]
        assert state["citations"] == ""


def test_k8_pending_request_shows_loading_without_empty_result():
    """fetch 尚未完成時就檢查可見文字，不能只在回應後檢查靜態字串。"""
    state = run_qa_ui({"source": "extract", "answer": POLICY.text, "citations": [CITATION], "warnings": []})
    assert "查詢中…" in state["loading"]["text"]
    assert state["loading"]["resultHidden"], "等待回應時不應顯示空結果框"
    assert state["loading"]["disabled"]


class SlowLLM:
    def complete(self, system, user):
        time.sleep(1.5)
        return json.dumps({"answer": "聯徵資料不得外送。", "cited": [POLICY.id]})


def test_k9_default_timeout_is_twenty_seconds():
    parameter = inspect.signature(answer).parameters.get("timeout_s")
    assert parameter is not None, "answer() 缺少 timeout_s 參數"
    assert parameter.default == 20
    assert parameter.annotation is float


def test_k9_slow_llm_returns_extract_with_timeout_warning_within_one_second():
    started = time.monotonic()
    result = answer(QUESTION, [POLICY], llm=SlowLLM(), timeout_s=0.2)
    elapsed = time.monotonic() - started
    assert elapsed < 1, f"逾時退回花費 {elapsed:.3f} 秒，應在 1 秒內返回"
    assert result["source"] == "extract"
    assert POLICY.text in result["answer"]
    assert result["citations"] == [CITATION]
    assert any("逾時" in warning for warning in result["warnings"])


def test_k10_style_css_hides_hidden_elements_globally():
    import re

    css = (ROOT / "web/static/style.css").read_text(encoding="utf-8")
    assert re.search(r"\[hidden\]\s*\{[^}]*display\s*:\s*none\s*!important\s*;?", css), (
        "web/static/style.css 缺少 [hidden] { display: none !important; } 全域規則"
    )
