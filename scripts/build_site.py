"""靜態展示網站建置腳本（docs/需求.md S1、S4、S5）。

只使用 Python 標準庫，不讀取本機 .env。
CLI：.venv/bin/python scripts/build_site.py <輸出資料夾>
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import html
import json
from pathlib import Path
import posixpath
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = ROOT / "web" / "static"
DEMO_SRC_DIR = ROOT / "web" / "demo"
POLICIES_PATH = ROOT / "knowledge" / "policies.md"
SLIDES_PATH = ROOT / "docs" / "簡報.html"
SPEC_PATH = ROOT / "docs" / "規格書.md"


def _load_demo_sources() -> tuple[list[dict], dict]:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from agent.interview import sample as interview_sample
    from core.retrieval import load_sections

    sections = [asdict(section) for section in load_sections(POLICIES_PATH)]
    return sections, interview_sample()

DEMO_JS_FILES = ("rules.js", "session.js", "retrieval.js", "demo-shim.js")
INJECT_JS_ORDER = ("rules.js", "session.js", "retrieval.js", "demo-data.js", "demo-shim.js")

_ATTR_ROOT_URL_RE = re.compile(
    r'(\b(?:href|src|action)\s*=\s*)(["\'])(/[^"\']*)\2',
    re.IGNORECASE,
)
_FIRST_SCRIPT_RE = re.compile(r"<script\b[^>]*\bsrc\s*=", re.IGNORECASE)
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_TABLE_SEP_RE = re.compile(r"^\|[\s:|-]+\|$")
_OL_ITEM_RE = re.compile(r"^\d+\.\s+(.+)$")


def _js_safe_json(value) -> str:
    text = json.dumps(value, ensure_ascii=False, indent=2)
    return text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def _build_demo_data_js() -> str:
    sections, sample_data = _load_demo_sources()
    payload = {
        "sections": sections,
        "interview_sample": sample_data,
    }
    serialized = _js_safe_json(payload)
    return (
        "/* 建置時自 knowledge/policies.md 與 agent.interview.sample() 產生（S1）。 */\n"
        "(function () {\n"
        '  "use strict";\n'
        f"  var data = {serialized};\n"
        '  if (typeof module !== "undefined" && module.exports) {\n'
        "    module.exports = data;\n"
        "  }\n"
        '  if (typeof window !== "undefined" && window) {\n'
        "    window.DemoData = data;\n"
        "  }\n"
        "})();\n"
    )


def _rewrite_demo_html(content: str, rel_prefix: str) -> str:
    def _replace_attr(match: re.Match[str]) -> str:
        attr_eq = match.group(1)
        quote = match.group(2)
        raw_url = match.group(3)
        if raw_url.startswith("//"):
            return match.group(0)
        if raw_url == "/":
            target = f"{rel_prefix}index.html"
        elif raw_url.startswith("/#"):
            target = f"{rel_prefix}index.html{raw_url[1:]}"
        elif raw_url.startswith("/?"):
            target = f"{rel_prefix}index.html{raw_url[1:]}"
        else:
            target = f"{rel_prefix}{raw_url.lstrip('/')}"
        return f"{attr_eq}{quote}{target}{quote}"

    updated = _ATTR_ROOT_URL_RE.sub(_replace_attr, content)

    script_tags = "\n".join(
        f'  <script src="{rel_prefix}{name}"></script>' for name in INJECT_JS_ORDER
    )

    match = _FIRST_SCRIPT_RE.search(updated)
    if match:
        idx = match.start()
        line_start = updated.rfind("\n", 0, idx) + 1
        updated = f"{updated[:line_start]}{script_tags}\n{updated[line_start:]}"
    else:
        body_close = re.search(r"</body>", updated, flags=re.IGNORECASE)
        if body_close:
            idx = body_close.start()
            updated = f"{updated[:idx]}{script_tags}\n{updated[idx:]}"
        else:
            updated = f"{updated}\n{script_tags}\n"

    return updated


def _format_inline(text: str, allow_br: bool = False) -> str:
    placeholders: list[str] = []

    def _stash_code(match: re.Match[str]) -> str:
        idx = len(placeholders)
        placeholders.append(f"<code>{html.escape(match.group(1))}</code>")
        return f"\x00CODE{idx}\x00"

    working = _INLINE_CODE_RE.sub(_stash_code, text)
    if allow_br:
        working = re.sub(r"<br\s*/?>", "\x00BR\x00", working, flags=re.IGNORECASE)
    escaped = html.escape(working)
    escaped = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    if allow_br:
        escaped = escaped.replace("\x00BR\x00", "<br>")
    for idx, snippet in enumerate(placeholders):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", snippet)
    return escaped


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _markdown_to_html_body(markdown: str) -> str:
    lines = markdown.splitlines()
    out: list[str] = []
    i = 0
    total = len(lines)

    while i < total:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # 程式碼區塊
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            i += 1
            code_lines: list[str] = []
            while i < total and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < total:
                i += 1
            code_body = html.escape("\n".join(code_lines), quote=False)
            if lang:
                out.append(
                    f'<pre><code class="language-{html.escape(lang, quote=True)}">{code_body}</code></pre>'
                )
            else:
                out.append(f"<pre><code>{code_body}</code></pre>")
            continue

        # 水平線
        if re.match(r"^-{3,}$", stripped):
            out.append("<hr>")
            i += 1
            continue

        # 標題
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            out.append(f"<h{level}>{_format_inline(heading_match.group(2))}</h{level}>")
            i += 1
            continue

        # 引言區塊
        if stripped.startswith(">"):
            quote_lines: list[str] = []
            while i < total and lines[i].strip().startswith(">"):
                q = lines[i].strip()[1:]
                quote_lines.append(q[1:] if q.startswith(" ") else q)
                i += 1
            inner = _markdown_to_html_body("\n".join(quote_lines))
            out.append(f"<blockquote>\n{inner}\n</blockquote>")
            continue

        # 表格
        if (
            stripped.startswith("|")
            and i + 1 < total
            and _TABLE_SEP_RE.match(lines[i + 1].strip())
        ):
            headers = _split_table_row(stripped)
            i += 2
            rows: list[list[str]] = []
            while i < total and lines[i].strip().startswith("|"):
                rows.append(_split_table_row(lines[i]))
                i += 1
            table_parts = ['<div class="table-wrap"><table>', "<thead><tr>"]
            for cell in headers:
                table_parts.append(f"<th>{_format_inline(cell, allow_br=True)}</th>")
            table_parts.append("</tr></thead><tbody>")
            for row in rows:
                table_parts.append("<tr>")
                for cell in row:
                    table_parts.append(f"<td>{_format_inline(cell, allow_br=True)}</td>")
                table_parts.append("</tr>")
            table_parts.append("</tbody></table></div>")
            out.append("".join(table_parts))
            continue

        # 無序清單
        if stripped.startswith("- "):
            items: list[str] = []
            while i < total and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:].strip())
                i += 1
            li_html = "".join(f"<li>{_format_inline(item)}</li>" for item in items)
            out.append(f"<ul>{li_html}</ul>")
            continue

        # 有序清單
        if _OL_ITEM_RE.match(stripped):
            items = []
            while i < total:
                ol_match = _OL_ITEM_RE.match(lines[i].strip())
                if not ol_match:
                    break
                items.append(ol_match.group(1).strip())
                i += 1
            li_html = "".join(f"<li>{_format_inline(item)}</li>" for item in items)
            out.append(f"<ol>{li_html}</ol>")
            continue

        # 一般段落
        para_lines: list[str] = []
        while i < total:
            cur = lines[i].strip()
            if (
                not cur
                or cur.startswith("```")
                or cur.startswith("#")
                or cur.startswith(">")
                or cur.startswith("- ")
                or re.match(r"^-{3,}$", cur)
                or _OL_ITEM_RE.match(cur)
                or (
                    cur.startswith("|")
                    and i + 1 < total
                    and _TABLE_SEP_RE.match(lines[i + 1].strip())
                )
            ):
                break
            para_lines.append(cur)
            i += 1
        out.append(f"<p>{_format_inline(' '.join(para_lines))}</p>")

    return "\n".join(out)


def _build_spec_html(markdown: str) -> str:
    body_html = _markdown_to_html_body(markdown)
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>系統與導入規劃規格書 — AI 需求評估助理</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: #f6f7f9;
      color: #0f172a;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif;
      font-size: 15px;
      line-height: 1.75;
    }}
    .topbar {{
      background: #14263c;
      color: #f8fafc;
      padding: 10px 20px;
      font-size: 13px;
    }}
    .topbar-inner {{
      max-width: 960px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
    }}
    .topbar a {{
      color: #e2e8f0;
      text-decoration: underline;
      text-underline-offset: 3px;
      font-weight: 600;
    }}
    .doc {{
      max-width: 960px;
      margin: 24px auto 48px;
      padding: 28px 32px;
      background: #ffffff;
      border: 1px solid #d5dde7;
      border-radius: 8px;
    }}
    h1 {{ font-size: 26px; line-height: 1.3; margin: 0 0 18px; color: #14263c; }}
    h2 {{ font-size: 20px; margin: 28px 0 12px; padding-bottom: 6px; border-bottom: 1px solid #d5dde7; color: #14263c; }}
    h3 {{ font-size: 16.5px; margin: 20px 0 8px; color: #1b4f72; }}
    h4 {{ font-size: 15px; margin: 16px 0 6px; color: #334155; }}
    p {{ margin: 0 0 12px; }}
    ul, ol {{ margin: 0 0 14px; padding-left: 22px; }}
    li {{ margin-bottom: 6px; }}
    hr {{ border: 0; border-top: 1px solid #d5dde7; margin: 24px 0; }}
    blockquote {{
      margin: 0 0 16px;
      padding: 12px 16px;
      background: #fffbeb;
      border-left: 4px solid #d97706;
      color: #78350f;
    }}
    blockquote p:last-child, blockquote ul:last-child {{ margin-bottom: 0; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 0.9em;
      background: #f1f5f9;
      padding: 1px 5px;
      border-radius: 4px;
    }}
    pre {{
      margin: 0 0 16px;
      padding: 14px 16px;
      background: #0f172a;
      color: #f8fafc;
      border-radius: 6px;
      overflow-x: auto;
      line-height: 1.5;
    }}
    pre code {{
      background: transparent;
      color: inherit;
      padding: 0;
      font-size: 13px;
    }}
    .table-wrap {{ overflow-x: auto; margin: 0 0 16px; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 14px;
    }}
    th, td {{
      border: 1px solid #cbd5e1;
      padding: 8px 10px;
      text-align: left;
      vertical-align: top;
    }}
    th {{
      background: #eef5fb;
      color: #0f172a;
      font-weight: 700;
    }}
    @media (max-width: 600px) {{
      .doc {{ margin: 12px; padding: 18px 16px; }}
    }}
  </style>
</head>
<body>
  <nav class="topbar" aria-label="文件導覽">
    <div class="topbar-inner">
      <span>AI 需求評估助理｜系統與導入規劃規格書</span>
      <span>
        <a href="index.html">返回展示首頁</a> ・
        <a href="demo/index.html">開啟單案評估</a> ・
        <a href="slides.html">檢視簡報</a>
      </span>
    </div>
  </nav>
  <main class="doc">
{body_html}
  </main>
</body>
</html>
"""


def _build_landing_html() -> str:
    return """<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>AI 需求評估助理 — 線上展示版</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      background: #f3f5f8;
      color: #0f172a;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang TC", "Noto Sans TC", "Microsoft JhengHei", sans-serif;
      font-size: 15px;
      line-height: 1.65;
    }
    .banner {
      background: #14263c;
      color: #f8fafc;
      text-align: center;
      padding: 9px 16px;
      font-size: 13px;
      font-weight: 600;
      letter-spacing: 0.02em;
    }
    .hero {
      background: #ffffff;
      border-bottom: 1px solid #d5dde7;
      padding: 36px 20px 32px;
    }
    .container {
      max-width: 1020px;
      margin: 0 auto;
    }
    .kicker {
      display: inline-block;
      font-size: 12px;
      font-weight: 700;
      color: #1b4f72;
      background: #eef5fb;
      border: 1px solid #8ab4d6;
      padding: 2px 10px;
      border-radius: 4px;
      margin-bottom: 10px;
    }
    h1 {
      margin: 0 0 10px;
      font-size: clamp(24px, 4vw, 34px);
      line-height: 1.25;
      color: #0f172a;
    }
    .lead {
      margin: 0 0 18px;
      max-width: 720px;
      color: #334155;
      font-size: 16px;
    }
    .hero-actions {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }
    .btn {
      display: inline-block;
      padding: 9px 16px;
      border-radius: 6px;
      text-decoration: none;
      font-weight: 600;
      font-size: 14px;
      border: 1px solid transparent;
    }
    .btn-primary {
      background: #1b4f72;
      color: #ffffff;
    }
    .btn-primary:hover { background: #143b56; }
    .btn-secondary {
      background: #ffffff;
      color: #1b4f72;
      border-color: #8ab4d6;
    }
    .btn-secondary:hover { background: #eef5fb; }
    main {
      padding: 28px 20px 48px;
    }
    .section {
      margin-bottom: 28px;
    }
    h2 {
      margin: 0 0 12px;
      font-size: 20px;
      color: #14263c;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
      gap: 16px;
    }
    .card {
      background: #ffffff;
      border: 1px solid #d5dde7;
      border-radius: 8px;
      padding: 20px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 12px;
    }
    .card h3 {
      margin: 0 0 6px;
      font-size: 17px;
      color: #0f172a;
    }
    .card p {
      margin: 0 0 8px;
      color: #334155;
      font-size: 14px;
    }
    .tag {
      display: inline-block;
      font-size: 12px;
      color: #475569;
      background: #f1f5f9;
      padding: 2px 8px;
      border-radius: 4px;
      margin-bottom: 8px;
    }
    .panel {
      background: #ffffff;
      border: 1px solid #d5dde7;
      border-radius: 8px;
      padding: 20px 22px;
    }
    .panel ol, .panel ul {
      margin: 8px 0 0;
      padding-left: 20px;
    }
    .panel li {
      margin-bottom: 6px;
      color: #334155;
    }
    .notice {
      background: #fffbeb;
      border: 1px solid #d97706;
      border-radius: 8px;
      padding: 18px 20px;
      color: #78350f;
    }
    .notice h2 {
      color: #78350f;
      font-size: 18px;
    }
    .notice ul {
      margin: 8px 0 0;
      padding-left: 20px;
    }
    .notice li { margin-bottom: 6px; }
    .doc-links {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
    }
    footer {
      border-top: 1px solid #d5dde7;
      padding: 18px 20px 28px;
      text-align: center;
      color: #475569;
      font-size: 13px;
    }
  </style>
</head>
<body>
  <div class="banner" role="status">展示版・在瀏覽器內以離線模式運算，沒有 AI 參與</div>

  <header class="hero">
    <div class="container">
      <span class="kicker">靜態線上展示・確定性規則引擎</span>
      <h1>AI 需求評估助理</h1>
      <p class="lead">
        把業務痛點與訪談紀錄轉成結構化的風險分級、會簽部門、阻擋條件、工時效益試算、導入優先順序與一頁式主管摘要。
        核心原則：AI 只負責自然語言整理與寫字；風險、會簽、阻擋、效益與排序完全由看得到的確定性程式規則判定，缺資料就明示「資訊不足」。
      </p>
      <div class="hero-actions">
        <a href="demo/index.html" class="btn btn-primary">開始體驗：單案需求評估</a>
        <a href="demo/index.html#policy-qa-section" class="btn btn-secondary">體驗內規問答</a>
        <a href="demo/interview.html" class="btn btn-secondary">體驗訪談優先排序</a>
        <a href="slides.html" class="btn btn-secondary">檢視簡報（5 頁）</a>
        <a href="spec.html" class="btn btn-secondary">閱讀系統規格書</a>
      </div>
    </div>
  </header>

  <main>
    <div class="container">
      <section class="section" aria-label="三個功能入口">
        <h2>三個核心功能入口</h2>
        <div class="grid">
          <article class="card">
            <div>
              <span class="tag">功能一・可完整離線操作</span>
              <h3>單案 AI 需求評估</h3>
              <p>輸入需求標題與痛點（或一鍵帶入 2 個虛構範例），依序回答 9 項事實欄位，右側即時更新風險三段量表、優先順序矩陣、工時對比、資料流向圖、會簽流程與合規檢查清單，最後產出可列印的一頁式主管摘要。</p>
            </div>
            <div>
              <a href="demo/index.html" class="btn btn-primary">進入單案需求評估</a>
            </div>
          </article>

          <article class="card">
            <div>
              <span class="tag">功能二・關鍵字檢索</span>
              <h3>內規問答（10 條虛構內規）</h3>
              <p>免建立評估即可查詢示範內規（P01–P10）。採用中文雙字詞＋BM25 關鍵字檢索與 3 組同義詞補詞（非向量檢索）；展示版以離線摘錄模式直接回傳命中條文與出處，查無相關條文則明示查不到。</p>
            </div>
            <div>
              <a href="demo/index.html#policy-qa-section" class="btn btn-primary">前往內規問答區塊</a>
            </div>
          </article>

          <article class="card">
            <div>
              <span class="tag">功能三・內建人工整理範例</span>
              <h3>訪談紀錄 → 導入優先順序</h3>
              <p>檢視虛構訪談紀錄如何整理為多筆候選痛點，經原句與數字查核並沿用同一套規則評估，繪製風險 × 月省時數矩陣（含紅色虛線阻擋點與未落點清單）並列出下次訪談補問項目。</p>
            </div>
            <div>
              <a href="demo/interview.html" class="btn btn-primary">進入訪談優先排序</a>
            </div>
          </article>
        </div>
      </section>

      <section class="section" aria-label="怎麼使用展示版">
        <h2>怎麼使用線上展示版</h2>
        <div class="panel">
          <ol>
            <li><strong>單案需求評估</strong>：點「進入單案需求評估」，按「範例一」或「範例二」帶入虛構需求，逐題作答後點「產生一頁式主管摘要」即可預覽與列印。</li>
            <li><strong>內規問答</strong>：捲動至單案頁下方「內規問答」，點任一範例問題或輸入「個資使用前要怎麼處理？」即可檢視命中條文與條號出處。</li>
            <li><strong>訪談優先排序</strong>：點「進入訪談優先排序」，按「看範例結果」即可載入虛構訪談全文與人工整理範例的排序結果與矩陣圖。</li>
            <li><strong>閱讀文件</strong>：可搭配瀏覽 <a href="slides.html">簡報</a>（鍵盤左右鍵換頁）與 <a href="spec.html">系統與導入規劃規格書</a>，完整了解規則設計與落地規劃。</li>
          </ol>
        </div>
      </section>

      <section class="section" aria-label="展示版與原型限制">
        <div class="notice">
          <h2>展示版說明與已知限制</h2>
          <ul>
            <li><strong>純離線運算、無 AI 參與</strong>：本靜態展示版將核心規則、離線工作階段與內規檢索移植為 JavaScript 於瀏覽器本地運算，不送出任何外部請求；需要 AI 的功能（自然語言自動抽欄位、AI 撰寫摘要、AI 回答內規、以 AI 即時分析新訪談）請依專案 README 在本機設定 AI 金鑰後執行。</li>
            <li><strong>示範假設與虛構資料</strong>：所有風險分級條件、30 小時／月效益門檻、象限排序、10 條內規與訪談範例均為示範假設與虛構資料，沒有訪談過任何真人、未上線、亦未經正式合規審查。</li>
            <li><strong>請勿輸入真實敏感資料</strong>：不論線上展示版或本機模式，請僅輸入虛構資料，勿輸入真實客戶個資或機密資訊。</li>
          </ul>
        </div>
      </section>

      <section class="section" aria-label="相關文件">
        <h2>專案文件</h2>
        <div class="doc-links">
          <a href="slides.html" class="btn btn-secondary">系統設計與規劃簡報（slides.html）</a>
          <a href="spec.html" class="btn btn-secondary">系統與導入規劃規格書（spec.html）</a>
        </div>
      </section>
    </div>
  </main>

  <footer>
    本頁面為靜態離線展示版，所有評估門檻、規則與範例資料皆為示範假設。
  </footer>
</body>
</html>
"""


def build_site(output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    demo_dir = output_dir / "demo"
    demo_dir.mkdir(parents=True, exist_ok=True)

    # 1. 複製 web/static 全部檔案至 demo/
    for source in sorted(STATIC_DIR.rglob("*")):
        rel = source.relative_to(STATIC_DIR)
        target = demo_dir / rel
        if source.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    # 2. 複製展示用 JS 至 demo/
    for name in DEMO_JS_FILES:
        shutil.copyfile(DEMO_SRC_DIR / name, demo_dir / name)

    # 3. 產生 demo/demo-data.js
    (demo_dir / "demo-data.js").write_text(_build_demo_data_js(), encoding="utf-8")

    # 4. 改寫 demo/ 內全部 HTML：改為相對路徑並依序載入展示用 JS
    for html_path in sorted(demo_dir.rglob("*.html")):
        rel_dir = posixpath.relpath(demo_dir.as_posix(), html_path.parent.as_posix())
        rel_prefix = "" if rel_dir == "." else f"{rel_dir}/"
        original = html_path.read_text(encoding="utf-8")
        rewritten = _rewrite_demo_html(original, rel_prefix)
        html_path.write_text(rewritten, encoding="utf-8")

    # 5. 複製簡報、轉換規格書、寫入展示首頁
    shutil.copyfile(SLIDES_PATH, output_dir / "slides.html")

    spec_markdown = SPEC_PATH.read_text(encoding="utf-8")
    (output_dir / "spec.html").write_text(_build_spec_html(spec_markdown), encoding="utf-8")

    (output_dir / "index.html").write_text(_build_landing_html(), encoding="utf-8")

    return output_dir


def main(argv=None):
    """讀取命令列的輸出資料夾；argv 不含程式名稱。"""
    parser = argparse.ArgumentParser(description="建置靜態展示網站")
    parser.add_argument("output", help="輸出資料夾")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    build_site(Path(args.output))


if __name__ == "__main__":
    main()
