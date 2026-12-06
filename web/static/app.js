"use strict";

(() => {
  const SVG_NS = "http://www.w3.org/2000/svg";

  // ===== 代號與欄位中文對照（依 docs/需求.md） =====
  const RISK_LEVEL_LABELS = {
    high: "高風險",
    medium: "中風險",
    low: "低風險",
    unknown: "待確認",
  };

  const RISK_RULE_SHORT = {
    H1: { code: "H1", tier: "high", label: "使用聯徵資料" },
    H2: { code: "H2", tier: "high", label: "個資送外部模型" },
    H3: { code: "H3", tier: "high", label: "AI 直接執行" },
    H4: { code: "H4", tier: "high", label: "直接面向客戶" },
    M1: { code: "M1", tier: "medium", label: "含內部／個資／營業秘密" },
    M2: { code: "M2", tier: "medium", label: "送外部雲端模型" },
    M3: { code: "M3", tier: "medium", label: "需既有系統整合" },
  };

  const RISK_RULE_LABELS = {
    H1: "H1：使用聯徵資料（高風險）",
    H2: "H2：含個人資料且送外部雲端模型（高風險）",
    H3: "H3：AI 直接執行動作 execute（高風險）",
    H4: "H4：直接面向外部客戶（高風險）",
    M1: "M1：含內部、個人資料或營業秘密（中風險）",
    M2: "M2：資料送外部雲端模型（中風險）",
    M3: "M3：需與既有系統整合（中風險）",
  };

  const BLOCKER_LABELS = {
    B1: "B1：使用聯徵資料且資料送外部雲端模型（阻擋：聯徵資料不送外部模型，需調整方案）",
  };

  const CHECKLIST_META = {
    C1: { code: "C1", title: "去識別化", reason: "涉及個人資料", icon: "lock", tone: "warning" },
    C2: { code: "C2", title: "聯徵資料使用限制確認", reason: "涉及聯徵資料", icon: "shield", tone: "danger" },
    C3: { code: "C3", title: "人工覆核", reason: "草擬／執行或面向客戶", icon: "eye", tone: "warning" },
    C4: { code: "C4", title: "稽核紀錄", reason: "所有案件一律必備", icon: "file", tone: "primary" },
    C5: { code: "C5", title: "供應商資料保存條款", reason: "資料送外部雲端模型", icon: "cloud", tone: "warning" },
    C6: { code: "C6", title: "權限控管", reason: "系統整合或涉及個人資料", icon: "key", tone: "primary" },
  };

  const FIELD_LABELS = {
    title: "需求標題",
    pain: "痛點說明",
    department: "提案部門",
    monthly_cases: "每月案件數",
    minutes_per_case: "每件處理分鐘數",
    expected_saving_ratio: "預期節省比例",
    data_types: "涉及資料類型",
    external_model: "是否送外部雲端模型",
    ai_action: "AI 執行層級",
    customer_facing: "是否直接面向客戶",
    system_integration: "是否需既有系統整合",
  };

  const DATA_TYPE_LABELS = {
    public: "公開資料",
    internal: "內部一般資料",
    personal: "個人資料",
    credit_bureau: "聯徵資料",
    trade_secret: "營業秘密",
  };

  const DATA_TYPE_SHORT = {
    public: "公開",
    internal: "內部一般",
    personal: "個人資料",
    credit_bureau: "聯徵資料",
    trade_secret: "營業秘密",
  };

  const AI_ACTION_LABELS = {
    suggest: "提供建議（suggest）",
    draft: "草擬內容（draft）",
    execute: "直接執行（execute）",
  };

  const AI_ACTION_SHORT = {
    suggest: "提供建議",
    draft: "草擬內容",
    execute: "直接執行",
  };

  const FACT_DISPLAY_ORDER = [
    "department",
    "monthly_cases",
    "minutes_per_case",
    "expected_saving_ratio",
    "data_types",
    "external_model",
    "ai_action",
    "customer_facing",
    "system_integration",
  ];

  const ALL_DEPARTMENTS = ["業務", "資訊", "資安", "法遵", "風險管理"];

  const EXAMPLES = {
    1: {
      title: "內部規章與作業手冊問答查詢",
      pain: "營運與客服同仁每日需翻查數十份內部作業規範與公告文件，平均每件耗時 15 分鐘，希望導入檢索問答助理快速定位條文與引用出處。",
    },
    2: {
      title: "徵審案件資料摘要與初審意見輔助",
      pain: "徵審人員每件需人工整理申請人資料、財務報表與聯徵查詢結果並撰寫初審意見，單件耗時約 45 分鐘，希望以雲端模型自動整理並產出核准建議。",
    },
  };

  // ===== 狀態 =====
  let currentSessionId = null;
  let currentState = null;
  let selectedBoolValue = null;

  // ===== DOM 參照 =====
  const el = {
    modeBadge: document.getElementById("mode-badge"),
    evalModeTag: document.getElementById("eval-mode-tag"),

    setupCard: document.getElementById("setup-card"),
    createSessionForm: document.getElementById("create-session-form"),
    inputTitle: document.getElementById("input-title"),
    inputPain: document.getElementById("input-pain"),
    setupError: document.getElementById("setup-error"),
    startBtn: document.getElementById("start-btn"),
    example1Btn: document.getElementById("example-1-btn"),
    example2Btn: document.getElementById("example-2-btn"),

    chatCard: document.getElementById("chat-card"),
    sessionTitleHeading: document.getElementById("session-title-heading"),
    sessionProgressText: document.getElementById("session-progress-text"),
    resetSessionBtn: document.getElementById("reset-session-btn"),
    offlineBanner: document.getElementById("offline-banner"),
    chatLog: document.getElementById("chat-log"),

    questionBox: document.getElementById("question-box"),
    questionFieldLabel: document.getElementById("question-field-label"),
    questionText: document.getElementById("question-text"),
    questionHint: document.getElementById("question-hint"),
    answerForm: document.getElementById("answer-form"),
    answerInputArea: document.getElementById("answer-input-area"),
    answerError: document.getElementById("answer-error"),
    answerSubmitBtn: document.getElementById("answer-submit-btn"),

    completedBox: document.getElementById("completed-box"),
    freeMessageBox: document.getElementById("free-message-box"),
    freeMessageForm: document.getElementById("free-message-form"),
    freeMessageInput: document.getElementById("free-message-input"),
    messageError: document.getElementById("message-error"),
    messageSubmitBtn: document.getElementById("message-submit-btn"),

    generateReportBtn: document.getElementById("generate-report-btn"),
    reportError: document.getElementById("report-error"),

    // 右欄即時評估卡視覺容器
    evalEmpty: document.getElementById("eval-empty"),
    evalContent: document.getElementById("eval-content"),
    evalProgress: document.getElementById("eval-progress"),
    evalVerdict: document.getElementById("eval-verdict"),
    evalRiskBadge: document.getElementById("eval-risk-badge"),
    evalRiskGauge: document.getElementById("eval-risk-gauge"),
    evalMatrix: document.getElementById("eval-matrix"),
    evalHours: document.getElementById("eval-hours"),
    evalDataflow: document.getElementById("eval-dataflow"),
    evalDeptCount: document.getElementById("eval-dept-count"),
    evalDepartments: document.getElementById("eval-departments"),
    evalChecklistCount: document.getElementById("eval-checklist-count"),
    evalChecklist: document.getElementById("eval-checklist"),
    evalRulesDetail: document.getElementById("eval-rules-detail"),
    evalFactsDl: document.getElementById("eval-facts-dl"),

    // 一頁式主管摘要視覺容器
    reportSection: document.getElementById("report-section"),
    printReportBtn: document.getElementById("print-report-btn"),
    closeReportBtn: document.getElementById("close-report-btn"),
    reportTitle: document.getElementById("report-title"),
    reportMeta: document.getElementById("report-meta"),
    reportSourceBadge: document.getElementById("report-source-badge"),
    reportWarningsBox: document.getElementById("report-warnings-box"),
    reportWarningsList: document.getElementById("report-warnings-list"),
    reportVerdict: document.getElementById("report-verdict"),
    reportRiskBadge: document.getElementById("report-risk-badge"),
    reportRiskGauge: document.getElementById("report-risk-gauge"),
    reportMatrix: document.getElementById("report-matrix"),
    reportHours: document.getElementById("report-hours"),
    reportDataflow: document.getElementById("report-dataflow"),
    reportDeptCount: document.getElementById("report-dept-count"),
    reportDepartments: document.getElementById("report-departments"),
    reportProgress: document.getElementById("report-progress"),
    reportChecklistCount: document.getElementById("report-checklist-count"),
    reportChecklist: document.getElementById("report-checklist"),
    reportNarrativeHint: document.getElementById("report-narrative-hint"),
    reportNarrative: document.getElementById("report-narrative"),
    reportFactsDl: document.getElementById("report-facts-dl"),
    reportRulesDetail: document.getElementById("report-rules-detail"),
    reportBenefitFormula: document.getElementById("report-benefit-formula"),

    // 內規問答區塊（K6）
    policyQaForm: document.getElementById("policy-qa-form"),
    policyQaInput: document.getElementById("policy-qa-input"),
    policyQaSubmitBtn: document.getElementById("policy-qa-submit-btn"),
    policyQaError: document.getElementById("policy-qa-error"),
    policyQaResult: document.getElementById("policy-qa-result"),
    policyQaSourceBadge: document.getElementById("policy-qa-source-badge"),
    policyQaWarningsBox: document.getElementById("policy-qa-warnings-box"),
    policyQaWarningsList: document.getElementById("policy-qa-warnings-list"),
    policyQaAnswer: document.getElementById("policy-qa-answer"),
    policyQaCitationsWrap: document.getElementById("policy-qa-citations-wrap"),
    policyQaCitations: document.getElementById("policy-qa-citations"),
    policyExampleBtns: document.querySelectorAll(".policy-example-btn"),
  };

  // ===== 基礎工具（純 DOM API、SVG createElementNS 與 textContent） =====
  function svgEl(tag, attrs, text) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [key, val] of Object.entries(attrs)) {
        if (val !== undefined && val !== null) {
          node.setAttribute(key, String(val));
        }
      }
    }
    if (text !== undefined && text !== null) {
      node.textContent = String(text);
    }
    return node;
  }

  function createIconSvg(kind, size) {
    const s = size || 16;
    const svg = svgEl("svg", {
      width: s,
      height: s,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      "stroke-width": 2.2,
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      "aria-hidden": "true",
    });

    if (kind === "block") {
      svg.appendChild(svgEl("circle", { cx: 12, cy: 12, r: 9 }));
      svg.appendChild(svgEl("line", { x1: 8.5, y1: 8.5, x2: 15.5, y2: 15.5 }));
      svg.appendChild(svgEl("line", { x1: 15.5, y1: 8.5, x2: 8.5, y2: 15.5 }));
    } else if (kind === "check") {
      svg.appendChild(svgEl("circle", { cx: 12, cy: 12, r: 9 }));
      svg.appendChild(svgEl("polyline", { points: "8 12.5 11 15.5 16.5 9" }));
    } else if (kind === "warn") {
      svg.appendChild(svgEl("polygon", { points: "12 3 22 20 2 20" }));
      svg.appendChild(svgEl("line", { x1: 12, y1: 9.5, x2: 12, y2: 14 }));
      svg.appendChild(svgEl("circle", { cx: 12, cy: 17.2, r: 0.9, fill: "currentColor" }));
    } else if (kind === "star") {
      svg.appendChild(
        svgEl("polygon", {
          points: "12 2.5 15 8.8 21.8 9.6 16.8 14.3 18.1 21 12 17.7 5.9 21 7.2 14.3 2.2 9.6 9 8.8 12 2.5",
        })
      );
    } else if (kind === "pause") {
      svg.appendChild(svgEl("circle", { cx: 12, cy: 12, r: 9 }));
      svg.appendChild(svgEl("line", { x1: 9.5, y1: 8.5, x2: 9.5, y2: 15.5 }));
      svg.appendChild(svgEl("line", { x1: 14.5, y1: 8.5, x2: 14.5, y2: 15.5 }));
    } else if (kind === "help") {
      svg.appendChild(svgEl("circle", { cx: 12, cy: 12, r: 9 }));
      svg.appendChild(svgEl("path", { d: "M9.5 9.5a2.6 2.6 0 0 1 5 .8c0 1.8-2.5 2-2.5 3.6" }));
      svg.appendChild(svgEl("circle", { cx: 12, cy: 17.2, r: 0.9, fill: "currentColor" }));
    } else if (kind === "minus") {
      svg.appendChild(svgEl("circle", { cx: 12, cy: 12, r: 9 }));
      svg.appendChild(svgEl("line", { x1: 8, y1: 12, x2: 16, y2: 12 }));
    } else if (kind === "shield") {
      svg.appendChild(svgEl("path", { d: "M12 3l7.5 3v6c0 4.5-3.2 7.8-7.5 9-4.3-1.2-7.5-4.5-7.5-9V6L12 3z" }));
      svg.appendChild(svgEl("line", { x1: 12, y1: 8.5, x2: 12, y2: 13 }));
      svg.appendChild(svgEl("circle", { cx: 12, cy: 16, r: 0.8, fill: "currentColor" }));
    } else if (kind === "lock") {
      svg.appendChild(svgEl("rect", { x: 5, y: 11, width: 14, height: 10, rx: 2 }));
      svg.appendChild(svgEl("path", { d: "M8 11V8a4 4 0 0 1 8 0v3" }));
    } else if (kind === "eye") {
      svg.appendChild(svgEl("path", { d: "M2.5 12s3.5-6 9.5-6 9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z" }));
      svg.appendChild(svgEl("circle", { cx: 12, cy: 12, r: 2.8 }));
    } else if (kind === "file") {
      svg.appendChild(svgEl("path", { d: "M6 3h8l4 4v14H6z" }));
      svg.appendChild(svgEl("line", { x1: 9, y1: 12, x2: 15, y2: 12 }));
      svg.appendChild(svgEl("line", { x1: 9, y1: 16, x2: 15, y2: 16 }));
    } else if (kind === "cloud") {
      svg.appendChild(
        svgEl("path", { d: "M6.5 18h11a4 4 0 0 0 .8-7.9A5.5 5.5 0 0 0 7.6 8.8 3.6 3.6 0 0 0 6.5 18z" })
      );
    } else if (kind === "key") {
      svg.appendChild(svgEl("circle", { cx: 8.5, cy: 12, r: 3.5 }));
      svg.appendChild(svgEl("line", { x1: 12, y1: 12, x2: 20.5, y2: 12 }));
      svg.appendChild(svgEl("line", { x1: 17.5, y1: 12, x2: 17.5, y2: 15.5 }));
      svg.appendChild(svgEl("line", { x1: 20.5, y1: 12, x2: 20.5, y2: 15.5 }));
    } else if (kind === "diamond") {
      svg.appendChild(svgEl("polygon", { points: "12 3 21 12 12 21 3 12" }));
    }

    return svg;
  }

  function showError(node, message) {
    if (!message) {
      node.textContent = "";
      node.hidden = true;
      return;
    }
    node.textContent = message;
    node.hidden = false;
  }

  function fieldLabel(field) {
    return FIELD_LABELS[field] || field;
  }

  function isFiniteNumber(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  function formatNum(value, decimals) {
    if (!isFiniteNumber(value)) return "待確認";
    const d = decimals === undefined ? 1 : decimals;
    return String(Number(value.toFixed(d)));
  }

  function formatFactValue(field, value) {
    if (value === null || value === undefined) {
      return "待確認";
    }
    if (field === "expected_saving_ratio" && isFiniteNumber(value)) {
      return `${value}（${formatNum(value * 100, 1)}%）`;
    }
    if (field === "data_types" && Array.isArray(value)) {
      if (value.length === 0) return "待確認";
      return value.map((v) => DATA_TYPE_LABELS[v] || v).join("、");
    }
    if (field === "ai_action") {
      return AI_ACTION_LABELS[value] || String(value);
    }
    if (typeof value === "boolean") {
      return value ? "是" : "否";
    }
    return String(value);
  }

  function computeMissingFields(facts, explicitMissing) {
    if (Array.isArray(explicitMissing)) {
      return explicitMissing.slice();
    }
    const safeFacts = facts || {};
    return FACT_DISPLAY_ORDER.filter(
      (field) => safeFacts[field] === null || safeFacts[field] === undefined
    );
  }

  function buildBenefitFormulaText(facts, evaluation) {
    const cases = facts ? facts.monthly_cases : null;
    const mins = facts ? facts.minutes_per_case : null;
    const ratio = facts ? facts.expected_saving_ratio : null;
    const monthly = evaluation ? evaluation.monthly_hours : null;
    const annual = evaluation ? evaluation.annual_hours : null;

    if (
      isFiniteNumber(cases) &&
      isFiniteNumber(mins) &&
      isFiniteNumber(ratio) &&
      isFiniteNumber(monthly) &&
      isFiniteNumber(annual)
    ) {
      const before = (cases * mins) / 60;
      const after = Math.max(0, before - monthly);
      return (
        `算式：導入前 ${cases} 件 × ${mins} 分鐘 ÷ 60 = ${formatNum(before, 2)} 小時／月；` +
        `節省 × ${ratio}（${formatNum(ratio * 100, 1)}%）= ${formatNum(monthly, 2)} 小時／月（導入後 ${formatNum(after, 2)} 小時／月）；` +
        `年省 × 12 = ${formatNum(annual, 2)} 小時／年`
      );
    }

    const missingParts = [];
    if (!isFiniteNumber(cases)) missingParts.push("每月案件數");
    if (!isFiniteNumber(mins)) missingParts.push("每件處理分鐘數");
    if (!isFiniteNumber(ratio)) missingParts.push("預期節省比例");

    if (isFiniteNumber(cases) && isFiniteNumber(mins) && !isFiniteNumber(ratio)) {
      const before = (cases * mins) / 60;
      return `導入前：${cases} 件 × ${mins} 分鐘 ÷ 60 = ${formatNum(before, 2)} 小時／月；導入後與節省時數待確認（尚缺：預期節省比例）`;
    }

    return `算式：導入前 = 件數 × 分鐘 ÷ 60；導入後 = 導入前 − 每月節省（尚缺：${missingParts.join("、")}）`;
  }

  function renderListItems(ulNode, items, emptyText) {
    ulNode.replaceChildren();
    if (!items || items.length === 0) {
      const li = document.createElement("li");
      li.textContent = emptyText;
      ulNode.appendChild(li);
      return;
    }
    for (const item of items) {
      const li = document.createElement("li");
      li.textContent = item;
      ulNode.appendChild(li);
    }
  }

  function renderFactsDl(dlNode, facts) {
    dlNode.replaceChildren();
    const safeFacts = facts || {};
    for (const key of FACT_DISPLAY_ORDER) {
      const row = document.createElement("div");
      row.className = "facts-row";

      const dt = document.createElement("dt");
      dt.textContent = fieldLabel(key);

      const dd = document.createElement("dd");
      dd.textContent = formatFactValue(key, safeFacts[key]);

      row.appendChild(dt);
      row.appendChild(dd);
      dlNode.appendChild(row);
    }
  }

  function renderRulesDetailList(ulNode, evaluation) {
    const items = [];
    const blockers = Array.isArray(evaluation.blockers) ? evaluation.blockers : [];
    const riskRules = Array.isArray(evaluation.risk_rules) ? evaluation.risk_rules : [];
    const pending = Array.isArray(evaluation.pending) ? evaluation.pending : [];
    const riskLevel = evaluation.risk_level || "unknown";

    for (const code of blockers) {
      items.push(BLOCKER_LABELS[code] || `${code}：阻擋項目`);
    }
    for (const code of riskRules) {
      items.push(RISK_RULE_LABELS[code] || code);
    }
    if (pending.length > 0) {
      items.push(`尚待確認之風險欄位：${pending.map(fieldLabel).join("、")}`);
    }

    const emptyText = riskLevel === "low" ? "無觸發中高風險規則或阻擋項目" : "尚無已觸發規則";
    renderListItems(ulNode, items, emptyText);
  }

  // ===== 視覺元件 1：結論橫幅 =====
  function getVerdictMeta(evaluation, missing) {
    const quadrant = evaluation.quadrant || "資訊不足";
    const blockers = Array.isArray(evaluation.blockers) ? evaluation.blockers : [];
    const depts = Array.isArray(evaluation.departments) ? evaluation.departments : [];
    const chk = Array.isArray(evaluation.checklist) ? evaluation.checklist : [];
    const deptText = depts.length > 0 ? depts.join("、") : "業務、資訊";
    const missingCount = missing.length;
    const nextFields = missing.slice(0, 3).map(fieldLabel).join("、");

    if (quadrant === "需調整方案" || blockers.length > 0) {
      const hasB1 = blockers.includes("B1");
      return {
        quadrant: "需調整方案",
        tone: "danger",
        icon: "block",
        tag: "觸發阻擋",
        summary: hasB1
          ? "目前方案不可直接推進：聯徵資料不得送外部雲端模型，請先調整架構。"
          : "目前方案觸發阻擋規則，須先排除阻擋條件後方可推動。",
        next: hasB1
          ? `下一步：改採內部模型處理聯徵資料並重新評估，確認 ${deptText} 會簽與 ${chk.length} 項控管。`
          : `下一步：調整方案排除阻擋後，再送 ${deptText} 會簽。`,
      };
    }

    if (quadrant === "優先試點") {
      return {
        quadrant: "優先試點",
        tone: "success",
        icon: "check",
        tag: "建議推進",
        summary: "效益達標（≥30 小時／月）且風險可控，建議列為優先試點案件。",
        next: `下一步：安排 ${deptText}（共 ${depts.length} 部門）會簽，並落實 ${chk.length} 項合規檢查。`,
      };
    }

    if (quadrant === "審慎規劃") {
      return {
        quadrant: "審慎規劃",
        tone: "warning",
        icon: "warn",
        tag: "高風險高價值",
        summary: "預估效益顯著但屬高風險案件，須完善風控機制並經跨部門嚴謹審查。",
        next: `下一步：啟動 ${deptText}（共 ${depts.length} 部門）會簽審查，逐項確認 ${chk.length} 項控管。`,
      };
    }

    if (quadrant === "小型快贏") {
      return {
        quadrant: "小型快贏",
        tone: "success",
        icon: "star",
        tag: "低風險快試",
        summary: "風險低且導入門檻小，可作為小型快贏案件快速試行驗證。",
        next: `下一步：由 ${deptText} 確認後小規模試辦，並完成 ${chk.length} 項基本檢查。`,
      };
    }

    if (quadrant === "暫緩") {
      return {
        quadrant: "暫緩",
        tone: "warning",
        icon: "pause",
        tag: "投資報酬偏低",
        summary: "每月節省未達 30 小時且具中高風險，建議暫緩或縮小風險範圍。",
        next: "下一步：先聚焦高工時痛點或降低系統／資料風險後，再重新提出評估。",
      };
    }

    return {
      quadrant: "資訊不足",
      tone: "neutral",
      icon: "help",
      tag: "待確認",
      summary: "關鍵風險或效益欄位尚未填齊，目前無法判定優先順序。",
      next:
        missingCount > 0
          ? `下一步：請補齊尚缺 ${missingCount} 項欄位（如：${nextFields}${missingCount > 3 ? " 等" : ""}）。`
          : "下一步：請確認所有風險與效益欄位是否完整。",
    };
  }

  function renderVerdictBanner(container, evaluation, missing) {
    container.replaceChildren();
    const meta = getVerdictMeta(evaluation, missing);

    const banner = document.createElement("div");
    banner.className = `verdict-banner tone-${meta.tone}`;
    banner.setAttribute("role", "status");

    const iconWrap = document.createElement("div");
    iconWrap.className = "verdict-icon-wrap";
    iconWrap.appendChild(createIconSvg(meta.icon, 22));

    const body = document.createElement("div");
    body.className = "verdict-body";

    const topRow = document.createElement("div");
    topRow.className = "verdict-top-row";

    const quadEl = document.createElement("strong");
    quadEl.className = "verdict-quadrant";
    quadEl.textContent = meta.quadrant;

    const tagEl = document.createElement("span");
    tagEl.className = "verdict-tag";
    tagEl.textContent = meta.tag;

    topRow.appendChild(quadEl);
    topRow.appendChild(tagEl);

    const summaryEl = document.createElement("p");
    summaryEl.className = "verdict-summary";
    summaryEl.textContent = meta.summary;

    const nextEl = document.createElement("p");
    nextEl.className = "verdict-next";
    nextEl.textContent = meta.next;

    body.appendChild(topRow);
    body.appendChild(summaryEl);
    body.appendChild(nextEl);

    banner.appendChild(iconWrap);
    banner.appendChild(body);
    container.appendChild(banner);
  }

  // ===== 視覺元件 2：風險等級三段量表 + 規則小標籤 =====
  function updateRiskPill(pillNode, riskLevel) {
    pillNode.replaceChildren();
    let cls = "status-pill status-neutral";
    let icon = "help";
    let text = "待確認";

    if (riskLevel === "high") {
      cls = "status-pill status-danger";
      icon = "warn";
      text = "高風險";
    } else if (riskLevel === "medium") {
      cls = "status-pill status-warning";
      icon = "diamond";
      text = "中風險";
    } else if (riskLevel === "low") {
      cls = "status-pill status-success";
      icon = "check";
      text = "低風險";
    }

    pillNode.className = cls;
    pillNode.appendChild(createIconSvg(icon, 13));
    const span = document.createElement("span");
    span.textContent = text;
    pillNode.appendChild(span);
  }

  function renderRiskGauge(container, badgeNode, evaluation) {
    container.replaceChildren();
    const riskLevel = evaluation.risk_level || "unknown";
    const riskRules = Array.isArray(evaluation.risk_rules) ? evaluation.risk_rules : [];
    const pending = Array.isArray(evaluation.pending) ? evaluation.pending : [];

    if (badgeNode) {
      updateRiskPill(badgeNode, riskLevel);
    }

    const wrap = document.createElement("div");
    wrap.className = "risk-gauge-wrap";

    // 三段量表（低 / 中 / 高）
    const meter = document.createElement("div");
    meter.className = "risk-meter";
    meter.setAttribute("role", "group");
    meter.setAttribute("aria-label", "風險等級三段量表");

    const segments = [
      { key: "low", label: "低風險", icon: "check" },
      { key: "medium", label: "中風險", icon: "diamond" },
      { key: "high", label: "高風險", icon: "warn" },
    ];

    for (const seg of segments) {
      const box = document.createElement("div");
      const active = riskLevel === seg.key;
      box.className = active ? `risk-seg is-active-${seg.key}` : "risk-seg";
      if (active) {
        box.appendChild(createIconSvg(seg.icon, 14));
      }
      const txt = document.createElement("span");
      txt.textContent = active ? `${seg.label}（目前）` : seg.label;
      box.appendChild(txt);
      meter.appendChild(box);
    }
    wrap.appendChild(meter);

    // 未知另示（待確認）
    if (riskLevel === "unknown") {
      const unknownBar = document.createElement("div");
      unknownBar.className = "risk-unknown-bar";
      unknownBar.appendChild(createIconSvg("help", 14));
      const msg = document.createElement("span");
      msg.textContent =
        pending.length > 0
          ? `風險等級待確認：尚缺 ${pending.map(fieldLabel).join("、")}`
          : "風險等級待確認（資訊不足）";
      unknownBar.appendChild(msg);
      wrap.appendChild(unknownBar);
    }

    // 觸發規則小標籤
    const chipList = document.createElement("div");
    chipList.className = "chip-list";

    if (riskRules.length > 0) {
      for (const code of riskRules) {
        const meta = RISK_RULE_SHORT[code] || { code, tier: "neutral", label: code };
        const chip = document.createElement("span");
        chip.className = `rule-chip rule-chip-${meta.tier}`;
        chip.appendChild(createIconSvg(meta.tier === "high" ? "warn" : "diamond", 12));
        const txt = document.createElement("span");
        txt.textContent = `${meta.code} ${meta.label}`;
        chip.appendChild(txt);
        chipList.appendChild(chip);
      }
    } else if (riskLevel === "low") {
      const chip = document.createElement("span");
      chip.className = "rule-chip rule-chip-low";
      chip.appendChild(createIconSvg("check", 12));
      const txt = document.createElement("span");
      txt.textContent = "未觸發中高風險規則";
      chip.appendChild(txt);
      chipList.appendChild(chip);
    } else {
      const chip = document.createElement("span");
      chip.className = "rule-chip rule-chip-neutral";
      chip.appendChild(createIconSvg("help", 12));
      const txt = document.createElement("span");
      txt.textContent = "尚無已觸發風險規則";
      chip.appendChild(txt);
      chipList.appendChild(chip);
    }

    if (riskLevel !== "unknown" && pending.length > 0) {
      const pChip = document.createElement("span");
      pChip.className = "rule-chip rule-chip-neutral";
      pChip.appendChild(createIconSvg("help", 12));
      const txt = document.createElement("span");
      txt.textContent = `尚待確認：${pending.map(fieldLabel).join("、")}`;
      pChip.appendChild(txt);
      chipList.appendChild(pChip);
    }

    wrap.appendChild(chipList);
    container.appendChild(wrap);
  }

  // ===== 視覺元件 3：優先順序矩陣（SVG createElementNS） =====
  function renderPriorityMatrix(container, evaluation) {
    container.replaceChildren();
    const riskLevel = evaluation.risk_level || "unknown";
    const monthly = evaluation.monthly_hours;
    const blockers = Array.isArray(evaluation.blockers) ? evaluation.blockers : [];
    const hasBlocker = blockers.length > 0;
    const hasHours = isFiniteNumber(monthly);
    const knownRisk = riskLevel === "low" || riskLevel === "medium" || riskLevel === "high";
    const canPlot = hasHours && knownRisk;

    const svg = svgEl("svg", {
      viewBox: "0 0 420 206",
      role: "img",
      "aria-label": "優先順序矩陣：橫軸風險低中高，縱軸月節省效益以 30 小時為界",
    });

    const leftX = 76;
    const topY = 14;
    const cellW = 108;
    const cellH = 66;

    // 依 docs/需求.md Q 規則建立 2x3 格定義
    const cells = [
      // Row 0: >= 30 小時/月
      { row: 0, col: 0, name: "優先試點", fill: "#f0fdf4", stroke: "#86efac", text: "#14532d" },
      { row: 0, col: 1, name: "優先試點", fill: "#f0fdf4", stroke: "#86efac", text: "#14532d" },
      { row: 0, col: 2, name: "審慎規劃", fill: "#fffbeb", stroke: "#fcd34d", text: "#78350f" },
      // Row 1: < 30 小時/月
      { row: 1, col: 0, name: "小型快贏", fill: "#f0fdf4", stroke: "#86efac", text: "#14532d" },
      { row: 1, col: 1, name: "暫緩", fill: "#fffbeb", stroke: "#fcd34d", text: "#78350f" },
      { row: 1, col: 2, name: "暫緩", fill: "#fef2f2", stroke: "#fca5a5", text: "#7f1d1d" },
    ];

    const targetCol = riskLevel === "low" ? 0 : riskLevel === "medium" ? 1 : riskLevel === "high" ? 2 : -1;
    const targetRow = hasHours ? (monthly >= 30 ? 0 : 1) : -1;

    // 繪製 6 格
    for (const c of cells) {
      const x = leftX + c.col * cellW;
      const y = topY + c.row * cellH;
      const isTarget = canPlot && c.row === targetRow && c.col === targetCol;

      svg.appendChild(
        svgEl("rect", {
          x,
          y,
          width: cellW,
          height: cellH,
          fill: isTarget && hasBlocker ? "#fee2e2" : c.fill,
          stroke: isTarget ? (hasBlocker ? "#b91c1c" : "#1b4f72") : c.stroke,
          "stroke-width": isTarget ? 2.5 : 1.2,
          rx: 3,
        })
      );

      svg.appendChild(
        svgEl(
          "text",
          {
            x: x + cellW / 2,
            y: y + 20,
            "text-anchor": "middle",
            fill: c.text,
            "font-size": 12.5,
            "font-weight": 700,
          },
          c.name
        )
      );
    }

    // 門檻分隔線（30 小時/月）
    svg.appendChild(
      svgEl("line", {
        x1: leftX - 4,
        y1: topY + cellH,
        x2: leftX + cellW * 3 + 4,
        y2: topY + cellH,
        stroke: "#475569",
        "stroke-width": 1.2,
        "stroke-dasharray": "4 3",
      })
    );

    // Y 軸標籤（效益）
    svg.appendChild(
      svgEl(
        "text",
        {
          x: leftX - 8,
          y: topY + cellH * 0.5 + 4,
          "text-anchor": "end",
          fill: "#1e293b",
          "font-size": 11.5,
          "font-weight": 700,
        },
        "≥30h/月"
      )
    );
    svg.appendChild(
      svgEl(
        "text",
        {
          x: leftX - 8,
          y: topY + cellH * 1.5 + 4,
          "text-anchor": "end",
          fill: "#1e293b",
          "font-size": 11.5,
          "font-weight": 700,
        },
        "<30h/月"
      )
    );
    svg.appendChild(
      svgEl(
        "text",
        {
          x: 14,
          y: topY + cellH,
          "text-anchor": "middle",
          fill: "#475569",
          "font-size": 11,
          "font-weight": 700,
          transform: `rotate(-90 14 ${topY + cellH})`,
        },
        "月節省效益"
      )
    );

    // X 軸標籤（風險低、中、高）
    const riskCols = ["低風險", "中風險", "高風險"];
    for (let i = 0; i < riskCols.length; i += 1) {
      svg.appendChild(
        svgEl(
          "text",
          {
            x: leftX + i * cellW + cellW / 2,
            y: topY + cellH * 2 + 17,
            "text-anchor": "middle",
            fill: "#1e293b",
            "font-size": 11.5,
            "font-weight": 700,
          },
          riskCols[i]
        )
      );
    }

    // 落點（資訊不足不打點；阻擋時點變紅叉並說明）
    if (canPlot) {
      const px = leftX + targetCol * cellW + cellW / 2;
      const py = topY + targetRow * cellH + 45;

      if (hasBlocker) {
        // 紅叉標記
        svg.appendChild(
          svgEl("circle", {
            cx: px,
            cy: py,
            r: 12,
            fill: "#b91c1c",
            stroke: "#ffffff",
            "stroke-width": 2,
          })
        );
        svg.appendChild(
          svgEl("line", {
            x1: px - 5.5,
            y1: py - 5.5,
            x2: px + 5.5,
            y2: py + 5.5,
            stroke: "#ffffff",
            "stroke-width": 2.6,
            "stroke-linecap": "round",
          })
        );
        svg.appendChild(
          svgEl("line", {
            x1: px + 5.5,
            y1: py - 5.5,
            x2: px - 5.5,
            y2: py + 5.5,
            stroke: "#ffffff",
            "stroke-width": 2.6,
            "stroke-linecap": "round",
          })
        );
      } else {
        const dotColor =
          riskLevel === "high" ? "#b45309" : riskLevel === "low" ? "#15803d" : "#1b4f72";
        svg.appendChild(
          svgEl("circle", {
            cx: px,
            cy: py,
            r: 11,
            fill: "#ffffff",
            stroke: dotColor,
            "stroke-width": 2.5,
          })
        );
        svg.appendChild(
          svgEl("circle", {
            cx: px,
            cy: py,
            r: 5.5,
            fill: dotColor,
          })
        );
        svg.appendChild(
          svgEl(
            "text",
            {
              x: px + 16,
              y: py + 4,
              "text-anchor": "start",
              fill: "#0f172a",
              "font-size": 10.5,
              "font-weight": 800,
            },
            `${formatNum(monthly, 1)}h`
          )
        );
      }
    }

    // 底部狀態說明條
    const noteY = 175;
    let noteFill = "#f1f5f9";
    let noteStroke = "#94a3b8";
    let noteTextFill = "#334155";
    let noteMsg = "資訊不足：待補齊風險與效益欄位後打點（目前不落點）";

    if (canPlot && hasBlocker) {
      noteFill = "#fef2f2";
      noteStroke = "#dc2626";
      noteTextFill = "#7f1d1d";
      noteMsg = `✕ 紅叉阻擋（需調整方案）：月省 ${formatNum(monthly, 1)}h，但聯徵資料不得送外部模型`;
    } else if (canPlot) {
      noteFill = "#eef5fb";
      noteStroke = "#8ab4d6";
      noteTextFill = "#0f172a";
      noteMsg = `● 落點：${RISK_LEVEL_LABELS[riskLevel]} × 每月節省 ${formatNum(monthly, 1)} 小時 → ${evaluation.quadrant}`;
    } else if (hasBlocker) {
      noteFill = "#fef2f2";
      noteStroke = "#dc2626";
      noteTextFill = "#7f1d1d";
      noteMsg = "✕ 已觸發 B1 阻擋（需調整方案）；效益尚待確認，暫不打點";
    }

    svg.appendChild(
      svgEl("rect", {
        x: 8,
        y: noteY,
        width: 404,
        height: 24,
        rx: 4,
        fill: noteFill,
        stroke: noteStroke,
        "stroke-width": 1.2,
      })
    );
    svg.appendChild(
      svgEl(
        "text",
        {
          x: 210,
          y: noteY + 16,
          "text-anchor": "middle",
          fill: noteTextFill,
          "font-size": 11,
          "font-weight": 700,
        },
        noteMsg
      )
    );

    container.appendChild(svg);
  }

  // ===== 視覺元件 4：資料流向圖（SVG createElementNS） =====
  function renderDataFlowDiagram(container, facts, evaluation) {
    container.replaceChildren();
    const safeFacts = facts || {};
    const blockers = Array.isArray(evaluation.blockers) ? evaluation.blockers : [];
    const checklist = Array.isArray(evaluation.checklist) ? evaluation.checklist : [];
    const hasB1 = blockers.includes("B1");

    const dtypes = Array.isArray(safeFacts.data_types) ? safeFacts.data_types : null;
    const extModel = safeFacts.external_model;
    const aiAction = safeFacts.ai_action;
    const custFacing = safeFacts.customer_facing;
    const sysInt = safeFacts.system_integration;

    // 1) 資料類型節點
    let dataLine1 = "待確認";
    let dataLine2 = "尚未填寫";
    let dataTone = "neutral";
    if (dtypes && dtypes.length > 0) {
      const names = dtypes.map((d) => DATA_TYPE_SHORT[d] || d);
      if (names.length <= 2) {
        dataLine1 = names.join("、");
        dataLine2 = `共 ${names.length} 類資料`;
      } else {
        dataLine1 = names.slice(0, 2).join("、");
        dataLine2 = `＋ ${names.slice(2).join("、")}`;
      }
      if (dtypes.includes("credit_bureau")) {
        dataTone = "danger";
      } else if (
        dtypes.includes("personal") ||
        dtypes.includes("trade_secret") ||
        dtypes.includes("internal")
      ) {
        dataTone = "warning";
      } else {
        dataTone = "success";
      }
    }

    // 2) AI 模型節點
    let modelLine1 = "待確認";
    let modelLine2 = "部署未定";
    let modelTone = "neutral";
    if (extModel === true) {
      modelLine1 = "外部雲端模型";
      modelLine2 = hasB1 ? "B1 阻擋禁止" : "需簽保存條款(C5)";
      modelTone = hasB1 ? "danger" : "warning";
    } else if (extModel === false) {
      modelLine1 = "內部模型環境";
      modelLine2 = "資料不外送";
      modelTone = "success";
    }

    // 3) 人工覆核節點
    let reviewLine1 = "待確認";
    let reviewLine2 = "視角色與對象";
    let reviewTone = "neutral";
    if (checklist.includes("C3")) {
      reviewLine1 = "強制人工覆核";
      reviewLine2 = "規則 C3 必備";
      reviewTone = "warning";
    } else if (aiAction === "suggest" && custFacing === false) {
      reviewLine1 = "依業務自審";
      reviewLine2 = "未觸發強制 C3";
      reviewTone = "success";
    }

    // 4) 產出節點（依 ai_action）
    let outLine1 = "待確認";
    let outLine2 = custFacing === true ? "對外部客戶(H4)" : custFacing === false ? "限內部使用" : "對象待確認";
    let outTone = "neutral";
    if (aiAction) {
      outLine1 = AI_ACTION_SHORT[aiAction] || aiAction;
      if (aiAction === "execute" || custFacing === true) {
        outTone = "danger";
      } else if (aiAction === "draft") {
        outTone = "warning";
      } else {
        outTone = custFacing === false ? "success" : "neutral";
      }
    } else if (custFacing === true) {
      outTone = "danger";
    }

    const palette = {
      danger: { fill: "#fef2f2", stroke: "#dc2626", title: "#7f1d1d", sub: "#991b1b" },
      warning: { fill: "#fffbeb", stroke: "#d97706", title: "#78350f", sub: "#92400e" },
      success: { fill: "#f0fdf4", stroke: "#16a34a", title: "#14532d", sub: "#166534" },
      neutral: { fill: "#f1f5f9", stroke: "#94a3b8", title: "#334155", sub: "#475569" },
    };

    const svg = svgEl("svg", {
      viewBox: "0 0 560 154",
      role: "img",
      "aria-label": hasB1
        ? "資料流向圖：聯徵資料送往外部雲端模型之連線已標示紅叉阻擋"
        : "資料流向圖：資料類型至 AI 模型、人工覆核與產出",
    });

    // 箭頭定義
    const defs = svgEl("defs");
    const mkMarker = (id, color) => {
      const m = svgEl("marker", {
        id,
        viewBox: "0 0 10 10",
        refX: 8,
        refY: 5,
        markerWidth: 6,
        markerHeight: 6,
        orient: "auto-start-reverse",
      });
      m.appendChild(svgEl("path", { d: "M 0 1 L 10 5 L 0 9 z", fill: color }));
      return m;
    };
    const uid = Math.random().toString(36).slice(2, 7);
    const arrowStdId = `arr-std-${uid}`;
    const arrowRedId = `arr-red-${uid}`;
    defs.appendChild(mkMarker(arrowStdId, "#475569"));
    defs.appendChild(mkMarker(arrowRedId, "#b91c1c"));
    svg.appendChild(defs);

    const nodes = [
      { x: 6, header: "1. 資料類型", l1: dataLine1, l2: dataLine2, tone: dataTone },
      { x: 152, header: "2. AI 模型", l1: modelLine1, l2: modelLine2, tone: modelTone },
      { x: 298, header: "3. 人工覆核", l1: reviewLine1, l2: reviewLine2, tone: reviewTone },
      { x: 444, header: "4. 產出", l1: outLine1, l2: outLine2, tone: outTone },
    ];
    const boxW = 110;
    const boxH = 74;
    const boxY = 38;
    const midY = boxY + boxH / 2;

    // 先畫連線
    for (let i = 0; i < nodes.length - 1; i += 1) {
      const x1 = nodes[i].x + boxW;
      const x2 = nodes[i + 1].x - 3;
      const isBlockedEdge = i === 0 && hasB1;
      const isPendingEdge = nodes[i].tone === "neutral" || nodes[i + 1].tone === "neutral";

      svg.appendChild(
        svgEl("line", {
          x1,
          y1: midY,
          x2,
          y2: midY,
          stroke: isBlockedEdge ? "#b91c1c" : isPendingEdge ? "#94a3b8" : "#475569",
          "stroke-width": isBlockedEdge ? 2.8 : 2,
          "stroke-dasharray": isBlockedEdge ? "5 3" : isPendingEdge ? "4 3" : null,
          "marker-end": `url(#${isBlockedEdge ? arrowRedId : arrowStdId})`,
        })
      );

      if (isBlockedEdge) {
        const cx = (x1 + x2) / 2;
        svg.appendChild(
          svgEl("circle", {
            cx,
            cy: midY,
            r: 11,
            fill: "#b91c1c",
            stroke: "#ffffff",
            "stroke-width": 2,
          })
        );
        svg.appendChild(
          svgEl("line", {
            x1: cx - 4.8,
            y1: midY - 4.8,
            x2: cx + 4.8,
            y2: midY + 4.8,
            stroke: "#ffffff",
            "stroke-width": 2.4,
            "stroke-linecap": "round",
          })
        );
        svg.appendChild(
          svgEl("line", {
            x1: cx + 4.8,
            y1: midY - 4.8,
            x2: cx - 4.8,
            y2: midY + 4.8,
            stroke: "#ffffff",
            "stroke-width": 2.4,
            "stroke-linecap": "round",
          })
        );

        // 上方明確標示「聯徵資料不送外部模型」
        svg.appendChild(
          svgEl("line", {
            x1: cx,
            y1: midY - 12,
            x2: cx,
            y2: 26,
            stroke: "#b91c1c",
            "stroke-width": 1.6,
          })
        );
        svg.appendChild(
          svgEl("rect", {
            x: 16,
            y: 4,
            width: 236,
            height: 22,
            rx: 4,
            fill: "#b91c1c",
          })
        );
        svg.appendChild(
          svgEl(
            "text",
            {
              x: 134,
              y: 19,
              "text-anchor": "middle",
              fill: "#ffffff",
              "font-size": 11.5,
              "font-weight": 800,
            },
            "✕ 阻擋 B1：聯徵資料不送外部模型"
          )
        );
      }
    }

    // 畫 4 個節點方框
    for (const n of nodes) {
      const p = palette[n.tone] || palette.neutral;
      svg.appendChild(
        svgEl("rect", {
          x: n.x,
          y: boxY,
          width: boxW,
          height: boxH,
          rx: 6,
          fill: p.fill,
          stroke: p.stroke,
          "stroke-width": n.tone === "danger" ? 2.2 : 1.5,
          "stroke-dasharray": n.tone === "neutral" ? "4 3" : null,
        })
      );

      // 節點標題列
      svg.appendChild(
        svgEl(
          "text",
          {
            x: n.x + boxW / 2,
            y: boxY + 18,
            "text-anchor": "middle",
            fill: "#475569",
            "font-size": 10.5,
            "font-weight": 700,
          },
          n.header
        )
      );

      // 主內容
      svg.appendChild(
        svgEl(
          "text",
          {
            x: n.x + boxW / 2,
            y: boxY + 41,
            "text-anchor": "middle",
            fill: p.title,
            "font-size": 12,
            "font-weight": 800,
          },
          n.l1
        )
      );

      // 副內容
      svg.appendChild(
        svgEl(
          "text",
          {
            x: n.x + boxW / 2,
            y: boxY + 60,
            "text-anchor": "middle",
            fill: p.sub,
            "font-size": 10,
            "font-weight": 600,
          },
          n.l2
        )
      );
    }

    // 底部附加狀態（系統整合與稽核紀錄）
    const footerParts = ["全程留存稽核紀錄（C4）"];
    if (sysInt === true) {
      footerParts.push("需整合既有內部系統（M3／C6 權限控管）");
    } else if (sysInt === false) {
      footerParts.push("無需既有系統整合");
    } else {
      footerParts.push("系統整合：待確認");
    }

    svg.appendChild(
      svgEl("rect", {
        x: 6,
        y: 124,
        width: 548,
        height: 24,
        rx: 4,
        fill: "#f8fafc",
        stroke: "#cbd5e1",
        "stroke-width": 1,
      })
    );
    svg.appendChild(
      svgEl(
        "text",
        {
          x: 280,
          y: 140,
          "text-anchor": "middle",
          fill: "#334155",
          "font-size": 10.8,
          "font-weight": 600,
        },
        footerParts.join(" ｜ ")
      )
    );

    container.appendChild(svg);
  }

  // ===== 視覺元件 5：工時對比長條 + 每月／每年節省大數字 =====
  function renderWorkHoursComparison(container, facts, evaluation) {
    container.replaceChildren();
    const safeFacts = facts || {};
    const cases = safeFacts.monthly_cases;
    const mins = safeFacts.minutes_per_case;
    const ratio = safeFacts.expected_saving_ratio;
    const monthly = evaluation.monthly_hours;
    const annual = evaluation.annual_hours;

    const hasBefore = isFiniteNumber(cases) && isFiniteNumber(mins);
    const hasSavings = hasBefore && isFiniteNumber(ratio) && isFiniteNumber(monthly) && isFiniteNumber(annual);

    const wrap = document.createElement("div");
    wrap.className = "hours-wrap";

    // 大數字：每月節省 & 每年節省
    const kpiRow = document.createElement("div");
    kpiRow.className = "hours-kpi-row";

    const makeKpi = (label, numVal, unitText) => {
      const box = document.createElement("div");
      box.className = hasSavings ? "hours-kpi-box is-ready" : "hours-kpi-box is-pending";

      const lbl = document.createElement("span");
      lbl.className = "hours-kpi-label";
      lbl.textContent = label;

      const val = document.createElement("strong");
      val.className = "hours-kpi-value";
      if (hasSavings) {
        val.textContent = formatNum(numVal, 1);
        const unit = document.createElement("span");
        unit.className = "hours-kpi-unit";
        unit.textContent = unitText;
        val.appendChild(unit);
      } else {
        val.textContent = "待確認";
      }

      box.appendChild(lbl);
      box.appendChild(val);
      return box;
    };

    kpiRow.appendChild(makeKpi("每月預估節省", monthly, "小時／月"));
    kpiRow.appendChild(makeKpi("每年預估節省", annual, "小時／年"));
    wrap.appendChild(kpiRow);

    // 導入前 vs 導入後長條（缺資料不可畫成 0）
    if (!hasBefore) {
      const pendingCard = document.createElement("div");
      pendingCard.className = "hours-pending-card";
      pendingCard.appendChild(createIconSvg("help", 16));
      const missingFields = [];
      if (!isFiniteNumber(cases)) missingFields.push("每月案件數");
      if (!isFiniteNumber(mins)) missingFields.push("每件處理分鐘數");
      if (!isFiniteNumber(ratio)) missingFields.push("預期節省比例");
      const txt = document.createElement("span");
      txt.textContent = `工時對比長條待確認（尚缺：${missingFields.join("、")}）`;
      pendingCard.appendChild(txt);
      wrap.appendChild(pendingCard);
    } else {
      const beforeHours = (cases * mins) / 60;
      const svgHost = document.createElement("div");
      svgHost.className = "svg-host";

      const svg = svgEl("svg", {
        viewBox: "0 0 420 92",
        role: "img",
        "aria-label": "導入前與導入後每月工時對比長條圖",
      });

      const labelX = 52;
      const barX = 58;
      const maxBarW = 262;
      const barH = 26;
      const yBefore = 12;
      const yAfter = 52;

      // 導入前
      svg.appendChild(
        svgEl(
          "text",
          {
            x: labelX,
            y: yBefore + 17,
            "text-anchor": "end",
            fill: "#1e293b",
            "font-size": 12,
            "font-weight": 700,
          },
          "導入前"
        )
      );
      svg.appendChild(
        svgEl("rect", {
          x: barX,
          y: yBefore,
          width: maxBarW,
          height: barH,
          rx: 4,
          fill: "#f1f5f9",
          stroke: "#cbd5e1",
          "stroke-width": 1,
        })
      );
      const beforeW = beforeHours > 0 ? maxBarW : 4;
      svg.appendChild(
        svgEl("rect", {
          x: barX,
          y: yBefore,
          width: beforeW,
          height: barH,
          rx: 4,
          fill: "#475569",
        })
      );
      svg.appendChild(
        svgEl(
          "text",
          {
            x: barX + maxBarW + 8,
            y: yBefore + 17,
            "text-anchor": "start",
            fill: "#0f172a",
            "font-size": 12,
            "font-weight": 700,
          },
          `${formatNum(beforeHours, 1)} h/月`
        )
      );

      // 導入後
      svg.appendChild(
        svgEl(
          "text",
          {
            x: labelX,
            y: yAfter + 17,
            "text-anchor": "end",
            fill: "#1e293b",
            "font-size": 12,
            "font-weight": 700,
          },
          "導入後"
        )
      );

      if (hasSavings) {
        const afterHours = Math.max(0, beforeHours - monthly);
        const afterRatio = beforeHours > 0 ? Math.max(0, Math.min(1, afterHours / beforeHours)) : 0;
        const afterW = beforeHours > 0 ? Math.round(maxBarW * afterRatio) : 4;
        const savedW = Math.max(0, maxBarW - afterW);

        // 節省區段背景（綠框虛線標示省下的工時）
        svg.appendChild(
          svgEl("rect", {
            x: barX,
            y: yAfter,
            width: maxBarW,
            height: barH,
            rx: 4,
            fill: "#f0fdf4",
            stroke: "#16a34a",
            "stroke-width": 1.2,
            "stroke-dasharray": "4 3",
          })
        );

        if (afterW > 0) {
          svg.appendChild(
            svgEl("rect", {
              x: barX,
              y: yAfter,
              width: afterW,
              height: barH,
              rx: 4,
              fill: "#1b4f72",
            })
          );
        }

        // 在節省區間內顯示百分比文字（空間足夠時）
        const pctText = `省 ${formatNum(ratio * 100, 1)}%`;
        if (savedW >= 58) {
          svg.appendChild(
            svgEl(
              "text",
              {
                x: barX + afterW + savedW / 2,
                y: yAfter + 17,
                "text-anchor": "middle",
                fill: "#14532d",
                "font-size": 11,
                "font-weight": 800,
              },
              pctText
            )
          );
        }

        svg.appendChild(
          svgEl(
            "text",
            {
              x: barX + maxBarW + 8,
              y: yAfter + 17,
              "text-anchor": "start",
              fill: "#1b4f72",
              "font-size": 12,
              "font-weight": 800,
            },
            `${formatNum(afterHours, 1)} h/月`
          )
        );
      } else {
        // 缺少預期節省比例：不可畫成 0，明確顯示待確認
        svg.appendChild(
          svgEl("rect", {
            x: barX,
            y: yAfter,
            width: maxBarW,
            height: barH,
            rx: 4,
            fill: "#f1f5f9",
            stroke: "#94a3b8",
            "stroke-width": 1.2,
            "stroke-dasharray": "4 3",
          })
        );
        svg.appendChild(
          svgEl(
            "text",
            {
              x: barX + maxBarW / 2,
              y: yAfter + 17,
              "text-anchor": "middle",
              fill: "#475569",
              "font-size": 11,
              "font-weight": 700,
            },
            "待確認（尚缺預期節省比例）"
          )
        );
        svg.appendChild(
          svgEl(
            "text",
            {
              x: barX + maxBarW + 8,
              y: yAfter + 17,
              "text-anchor": "start",
              fill: "#475569",
              "font-size": 11.5,
              "font-weight": 700,
            },
            "待確認"
          )
        );
      }

      svgHost.appendChild(svg);
      wrap.appendChild(svgHost);
    }

    // 附算式
    const formula = document.createElement("p");
    formula.className = "formula-text";
    formula.textContent = buildBenefitFormulaText(safeFacts, evaluation);
    wrap.appendChild(formula);

    container.appendChild(wrap);
  }

  // ===== 視覺元件 6：會簽部門流程（5 部門節點） =====
  function isDeptPending(dept, facts, evaluation) {
    const safeFacts = facts || {};
    if (dept === "資安") {
      return (
        safeFacts.external_model === null ||
        safeFacts.external_model === undefined ||
        safeFacts.system_integration === null ||
        safeFacts.system_integration === undefined ||
        !Array.isArray(safeFacts.data_types)
      );
    }
    if (dept === "法遵") {
      return (
        !Array.isArray(safeFacts.data_types) ||
        safeFacts.customer_facing === null ||
        safeFacts.customer_facing === undefined
      );
    }
    if (dept === "風險管理") {
      return (evaluation.risk_level || "unknown") === "unknown";
    }
    return false;
  }

  function renderDepartmentFlow(container, countNode, facts, evaluation) {
    container.replaceChildren();
    const requiredSet = new Set(Array.isArray(evaluation.departments) ? evaluation.departments : []);

    if (countNode) {
      countNode.textContent = `需會簽 ${requiredSet.size} / ${ALL_DEPARTMENTS.length} 部門`;
    }

    const flow = document.createElement("div");
    flow.className = "dept-flow";
    flow.setAttribute("role", "list");
    flow.setAttribute("aria-label", "五個會簽部門流程");

    ALL_DEPARTMENTS.forEach((dept, idx) => {
      const active = requiredSet.has(dept);
      const pending = !active && isDeptPending(dept, facts, evaluation);

      const node = document.createElement("div");
      node.setAttribute("role", "listitem");
      if (active) {
        node.className = dept === "風險管理" ? "dept-step is-active-risk" : "dept-step is-active";
      } else {
        node.className = "dept-step is-inactive";
      }

      const iconKind = active ? (dept === "風險管理" ? "warn" : "check") : pending ? "help" : "minus";
      node.appendChild(createIconSvg(iconKind, 15));

      const nameEl = document.createElement("span");
      nameEl.className = "dept-name";
      nameEl.textContent = dept;

      const stateEl = document.createElement("span");
      stateEl.className = "dept-state";
      if (active) {
        stateEl.textContent = dept === "風險管理" ? "高風險必簽" : "需會簽";
      } else {
        stateEl.textContent = pending ? "待確認" : "免會簽";
      }

      node.appendChild(nameEl);
      node.appendChild(stateEl);
      flow.appendChild(node);

      if (idx < ALL_DEPARTMENTS.length - 1) {
        const arrow = document.createElement("span");
        arrow.className = "dept-arrow";
        arrow.setAttribute("aria-hidden", "true");
        arrow.textContent = "→";
        flow.appendChild(arrow);
      }
    });

    container.appendChild(flow);
  }

  // ===== 視覺元件 7a：檢查清單卡片 =====
  function renderChecklistCards(container, countNode, evaluation) {
    container.replaceChildren();
    const list = Array.isArray(evaluation.checklist) ? evaluation.checklist : [];

    if (countNode) {
      countNode.textContent = `共 ${list.length} 項必備控管`;
    }

    if (list.length === 0) {
      const empty = document.createElement("span");
      empty.className = "viz-subhint";
      empty.textContent = "尚無檢查項目";
      container.appendChild(empty);
      return;
    }

    for (const code of list) {
      const meta = CHECKLIST_META[code] || {
        code,
        title: code,
        reason: "依規則觸發",
        icon: "check",
        tone: "primary",
      };

      const card = document.createElement("div");
      card.className = `check-card tone-${meta.tone}`;

      const iconWrap = document.createElement("div");
      iconWrap.className = "check-card-icon";
      iconWrap.appendChild(createIconSvg(meta.icon, 16));

      const body = document.createElement("div");
      body.className = "check-card-body";

      const head = document.createElement("div");
      head.className = "check-card-head";

      const codeBadge = document.createElement("span");
      codeBadge.className = "check-code";
      codeBadge.textContent = meta.code;

      const titleEl = document.createElement("strong");
      titleEl.className = "check-title";
      titleEl.textContent = meta.title;

      head.appendChild(codeBadge);
      head.appendChild(titleEl);

      const reasonEl = document.createElement("span");
      reasonEl.className = "check-reason";
      reasonEl.textContent = meta.reason;

      body.appendChild(head);
      body.appendChild(reasonEl);

      card.appendChild(iconWrap);
      card.appendChild(body);
      container.appendChild(card);
    }
  }

  // ===== 視覺元件 7b：填答完成度進度條（9 欄） =====
  function renderCompletionProgress(container, facts, missing) {
    container.replaceChildren();
    const missingSet = new Set(missing);
    const total = FACT_DISPLAY_ORDER.length;
    const filled = total - missingSet.size;
    const pct = Math.round((filled / total) * 100);

    const wrap = document.createElement("div");
    wrap.className = "progress-wrap";

    const head = document.createElement("div");
    head.className = "progress-head";

    const lbl = document.createElement("span");
    lbl.className = "progress-label";
    lbl.textContent = "填答完成度（9 項必填欄位）";

    const stat = document.createElement("span");
    stat.className = filled === total ? "progress-stat is-complete" : "progress-stat";
    stat.textContent = `${filled} / ${total} 欄（${pct}%）`;

    head.appendChild(lbl);
    head.appendChild(stat);

    const segs = document.createElement("div");
    segs.className = "progress-segments";
    segs.setAttribute("role", "progressbar");
    segs.setAttribute("aria-valuemin", "0");
    segs.setAttribute("aria-valuemax", String(total));
    segs.setAttribute("aria-valuenow", String(filled));
    segs.setAttribute("aria-label", `填答完成度 ${filled} / ${total} 欄`);

    for (const field of FACT_DISPLAY_ORDER) {
      const seg = document.createElement("span");
      const isFilled = !missingSet.has(field);
      seg.className = isFilled ? "progress-seg is-filled" : "progress-seg";
      seg.title = `${fieldLabel(field)}：${isFilled ? "已填寫" : "待確認"}`;
      segs.appendChild(seg);
    }

    const row = document.createElement("div");
    row.className = "progress-missing-row";
    if (missing.length === 0) {
      const ok = document.createElement("span");
      ok.className = "complete-pill";
      ok.appendChild(createIconSvg("check", 13));
      const t = document.createElement("span");
      t.textContent = "9 項必填欄位已全部確認";
      ok.appendChild(t);
      row.appendChild(ok);
    } else {
      const prefix = document.createElement("span");
      prefix.textContent = "待確認：";
      row.appendChild(prefix);
      for (const field of missing) {
        const pill = document.createElement("span");
        pill.className = "missing-pill";
        pill.textContent = fieldLabel(field);
        row.appendChild(pill);
      }
    }

    wrap.appendChild(head);
    wrap.appendChild(segs);
    wrap.appendChild(row);
    container.appendChild(wrap);
  }

  // ===== 視覺元件 8：AI / 範本摘要分三段加小標 =====
  function parseNarrativeSections(narrative) {
    const raw = (narrative || "").trim();
    if (!raw) {
      return [
        { num: "01", title: "問題陳述", body: "待確認" },
        { num: "02", title: "建議應用場景", body: "待確認" },
        { num: "03", title: "導入後流程", body: "待確認" },
      ];
    }

    const definitions = [
      { num: "01", title: "問題陳述", pattern: /(?:^|\n)\s*(?:[一1]\s*[、.)．]?\s*)?問題陳述\s*[：:]?\s*/ },
      { num: "02", title: "建議應用場景", pattern: /(?:^|\n)\s*(?:[二2]\s*[、.)．]?\s*)?建議應用場景\s*[：:]?\s*/ },
      { num: "03", title: "導入後流程", pattern: /(?:^|\n)\s*(?:[三3]\s*[、.)．]?\s*)?導入後流程\s*[：:]?\s*/ },
    ];

    const matches = [];
    for (const def of definitions) {
      const m = def.pattern.exec(raw);
      if (m) {
        matches.push({
          num: def.num,
          title: def.title,
          start: m.index,
          contentStart: m.index + m[0].length,
        });
      }
    }

    if (matches.length >= 2) {
      matches.sort((a, b) => a.start - b.start);
      const sections = [];
      for (let i = 0; i < matches.length; i += 1) {
        const cur = matches[i];
        const nextStart = i + 1 < matches.length ? matches[i + 1].start : raw.length;
        const body = raw.slice(cur.contentStart, nextStart).trim();
        sections.push({
          num: cur.num,
          title: cur.title,
          body: body || "待確認",
        });
      }
      return sections;
    }

    // 退回：依換行分段（確保原文不遺失）
    const paragraphs = raw
      .split(/\n+/)
      .map((p) => p.trim())
      .filter(Boolean);

    if (paragraphs.length >= 3) {
      return [
        { num: "01", title: "問題陳述", body: paragraphs[0] },
        { num: "02", title: "建議應用場景", body: paragraphs[1] },
        { num: "03", title: "導入後流程", body: paragraphs.slice(2).join("\n") },
      ];
    }

    return [{ num: "01", title: "摘要內容", body: raw }];
  }

  function renderNarrativeSections(container, narrative) {
    container.replaceChildren();
    const sections = parseNarrativeSections(narrative);
    for (const sec of sections) {
      const card = document.createElement("article");
      card.className = "narrative-card";

      const head = document.createElement("div");
      head.className = "narrative-card-head";

      const num = document.createElement("span");
      num.className = "narrative-num";
      num.textContent = sec.num;

      const h = document.createElement("h4");
      h.className = "narrative-heading";
      h.textContent = sec.title;

      head.appendChild(num);
      head.appendChild(h);

      const text = document.createElement("p");
      text.className = "narrative-text";
      text.textContent = sec.body;

      card.appendChild(head);
      card.appendChild(text);
      container.appendChild(card);
    }
  }

  // ===== 對話紀錄與 API =====
  function appendChatMessage(role, author, text) {
    const item = document.createElement("div");
    item.className = role === "user" ? "chat-item chat-item-user" : "chat-item chat-item-system";

    const meta = document.createElement("div");
    meta.className = "chat-item-meta";
    meta.textContent = author;

    const body = document.createElement("div");
    body.textContent = text;

    item.appendChild(meta);
    item.appendChild(body);
    el.chatLog.appendChild(item);
    el.chatLog.scrollTop = el.chatLog.scrollHeight;
  }

  async function apiRequest(url, options) {
    const response = await fetch(url, options);
    let data = null;
    try {
      data = await response.json();
    } catch (_err) {
      data = null;
    }
    if (!response.ok) {
      const message = data && data.error ? String(data.error) : `請求失敗（HTTP ${response.status}）`;
      throw new Error(message);
    }
    return data;
  }

  // ===== 渲染模式徽章 =====
  function renderModeBadges(mode) {
    const isOffline = mode === "offline";
    const text = isOffline ? "離線模式（未使用 AI）" : "AI 輔助模式";
    const cls = isOffline ? "badge badge-offline" : "badge badge-llm";

    el.modeBadge.textContent = text;
    el.modeBadge.className = cls;

    el.evalModeTag.textContent = text;
    el.evalModeTag.className = cls;

    el.offlineBanner.hidden = !isOffline;
    el.freeMessageBox.hidden = isOffline;
  }

  // ===== 渲染右側即時評估卡（全部 8 項視覺元件） =====
  function renderEvaluation(state) {
    const evaluation = state.evaluation || {};
    const facts = state.facts || {};
    const missing = computeMissingFields(facts, state.missing);

    el.evalEmpty.hidden = true;
    el.evalContent.hidden = false;

    renderCompletionProgress(el.evalProgress, facts, missing);
    renderVerdictBanner(el.evalVerdict, evaluation, missing);
    renderRiskGauge(el.evalRiskGauge, el.evalRiskBadge, evaluation);
    renderPriorityMatrix(el.evalMatrix, evaluation);
    renderWorkHoursComparison(el.evalHours, facts, evaluation);
    renderDataFlowDiagram(el.evalDataflow, facts, evaluation);
    renderDepartmentFlow(el.evalDepartments, el.evalDeptCount, facts, evaluation);
    renderChecklistCards(el.evalChecklist, el.evalChecklistCount, evaluation);
    renderRulesDetailList(el.evalRulesDetail, evaluation);
    renderFactsDl(el.evalFactsDl, facts);
  }

  // ===== 渲染當前追問表單 =====
  function renderQuestion(state) {
    const question = state.question;
    const missing = computeMissingFields(state.facts, state.missing);

    if (missing.length === 0) {
      el.sessionProgressText.textContent = "已完成 9 / 9 欄";
    } else {
      el.sessionProgressText.textContent = `已完成 ${9 - missing.length} / 9 欄（尚缺 ${missing.length} 項）`;
    }

    showError(el.answerError, "");
    selectedBoolValue = null;
    el.answerInputArea.replaceChildren();

    if (!question) {
      el.questionBox.hidden = true;
      el.completedBox.hidden = false;
      return;
    }

    el.completedBox.hidden = true;
    el.questionBox.hidden = false;
    el.questionFieldLabel.textContent = fieldLabel(question.field);
    el.questionText.textContent = question.text || `請填寫「${fieldLabel(question.field)}」`;

    let hintText = "";
    if (question.field === "monthly_cases") {
      hintText = "請輸入 0 或以上的整數，例如：300";
    } else if (question.field === "minutes_per_case") {
      hintText = "請輸入 0 或以上的數字（單位：分鐘），例如：15";
    } else if (question.field === "expected_saving_ratio") {
      hintText = "請輸入 0 到 1 之間的小數（例如 0.3 代表節省 30%）";
    } else if (question.type === "multi") {
      hintText = "可複選，請至少勾選一項";
    }

    if (hintText) {
      el.questionHint.textContent = hintText;
      el.questionHint.hidden = false;
    } else {
      el.questionHint.textContent = "";
      el.questionHint.hidden = true;
    }

    const qType = question.type;
    const options = Array.isArray(question.options) ? question.options : [];

    if (qType === "text") {
      const input = document.createElement("input");
      input.type = "text";
      input.id = "dynamic-answer-input";
      input.className = "form-control";
      input.placeholder = "請輸入回答";
      input.required = true;
      el.answerInputArea.appendChild(input);
      input.focus();
      return;
    }

    if (qType === "number") {
      const input = document.createElement("input");
      input.type = "number";
      input.id = "dynamic-answer-input";
      input.className = "form-control";
      input.min = "0";
      if (question.field === "monthly_cases") {
        input.step = "1";
        input.placeholder = "例如：300";
      } else if (question.field === "expected_saving_ratio") {
        input.max = "1";
        input.step = "0.01";
        input.placeholder = "例如：0.3";
      } else {
        input.step = "any";
        input.placeholder = "請輸入數字";
      }
      input.required = true;
      el.answerInputArea.appendChild(input);
      input.focus();
      return;
    }

    if (qType === "multi") {
      const list = document.createElement("div");
      list.className = "option-list";
      for (const opt of options) {
        const label = document.createElement("label");
        label.className = "option-row";

        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.name = "dynamic-multi";
        checkbox.value = String(opt.value);

        const span = document.createElement("span");
        span.textContent = opt.label || DATA_TYPE_LABELS[opt.value] || String(opt.value);

        label.appendChild(checkbox);
        label.appendChild(span);
        list.appendChild(label);
      }
      el.answerInputArea.appendChild(list);
      return;
    }

    if (qType === "choice") {
      const list = document.createElement("div");
      list.className = "option-list";
      for (const opt of options) {
        const label = document.createElement("label");
        label.className = "option-row";

        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "dynamic-choice";
        radio.value = String(opt.value);

        const span = document.createElement("span");
        span.textContent = opt.label || AI_ACTION_LABELS[opt.value] || String(opt.value);

        label.appendChild(radio);
        label.appendChild(span);
        list.appendChild(label);
      }
      el.answerInputArea.appendChild(list);
      return;
    }

    if (qType === "bool") {
      const group = document.createElement("div");
      group.className = "bool-group";

      const boolOptions =
        options.length > 0
          ? options
          : [
              { value: true, label: "是" },
              { value: false, label: "否" },
            ];

      for (const opt of boolOptions) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-secondary bool-btn";
        btn.textContent = opt.label || (opt.value ? "是" : "否");
        btn.addEventListener("click", () => {
          selectedBoolValue = Boolean(opt.value);
          for (const sibling of group.querySelectorAll(".bool-btn")) {
            sibling.classList.remove("is-selected");
          }
          btn.classList.add("is-selected");
          showError(el.answerError, "");
        });
        group.appendChild(btn);
      }
      el.answerInputArea.appendChild(group);
      return;
    }

    const fallbackInput = document.createElement("input");
    fallbackInput.type = "text";
    fallbackInput.id = "dynamic-answer-input";
    fallbackInput.className = "form-control";
    fallbackInput.required = true;
    el.answerInputArea.appendChild(fallbackInput);
  }

  function applyState(state) {
    currentState = state;
    renderModeBadges(state.mode || "offline");
    renderEvaluation(state);
    renderQuestion(state);
  }

  // ===== 渲染一頁式主管摘要 =====
  function renderReport(report) {
    const facts = report.facts || {};
    const evaluation = report.evaluation || {};
    const warnings = Array.isArray(report.warnings) ? report.warnings : [];
    const source = report.narrative_source || "template";
    const isOffline = (currentState && currentState.mode === "offline") || source === "template";
    const missing = computeMissingFields(facts, null);

    el.reportTitle.textContent = facts.title || "AI 需求評估摘要";
    const deptText = facts.department ? `提案部門：${facts.department}` : "提案部門：待確認";
    const modeText =
      currentState && currentState.mode === "offline"
        ? "評估模式：離線模式（未使用 AI）"
        : "評估模式：AI 輔助模式";
    el.reportMeta.textContent = `${deptText} ｜ ${modeText}`;

    if (source === "llm") {
      el.reportSourceBadge.textContent = "摘要來源：AI 生成";
      el.reportSourceBadge.className = "badge badge-llm";
      el.reportNarrativeHint.textContent = "AI 依確認事實生成（已檢查數值一致性）";
    } else {
      el.reportSourceBadge.textContent = isOffline
        ? "摘要來源：範本生成（未使用 AI）"
        : "摘要來源：範本生成";
      el.reportSourceBadge.className = "badge badge-offline";
      el.reportNarrativeHint.textContent = "依確定性規則範本生成（未使用 AI）";
    }

    if (warnings.length > 0) {
      el.reportWarningsBox.hidden = false;
      renderListItems(el.reportWarningsList, warnings.map(String), "");
    } else {
      el.reportWarningsBox.hidden = true;
      el.reportWarningsList.replaceChildren();
    }

    renderVerdictBanner(el.reportVerdict, evaluation, missing);
    renderRiskGauge(el.reportRiskGauge, el.reportRiskBadge, evaluation);
    renderPriorityMatrix(el.reportMatrix, evaluation);
    renderWorkHoursComparison(el.reportHours, facts, evaluation);
    renderDataFlowDiagram(el.reportDataflow, facts, evaluation);
    renderDepartmentFlow(el.reportDepartments, el.reportDeptCount, facts, evaluation);
    renderCompletionProgress(el.reportProgress, facts, missing);
    renderChecklistCards(el.reportChecklist, el.reportChecklistCount, evaluation);
    renderNarrativeSections(el.reportNarrative, report.narrative);

    renderFactsDl(el.reportFactsDl, facts);
    renderRulesDetailList(el.reportRulesDetail, evaluation);
    el.reportBenefitFormula.textContent = buildBenefitFormulaText(facts, evaluation);

    el.reportSection.hidden = false;
    el.reportSection.scrollIntoView({ behavior: "auto", block: "start" });
  }

  // ===== 事件綁定 =====
  el.example1Btn.addEventListener("click", () => {
    el.inputTitle.value = EXAMPLES[1].title;
    el.inputPain.value = EXAMPLES[1].pain;
    showError(el.setupError, "");
  });

  el.example2Btn.addEventListener("click", () => {
    el.inputTitle.value = EXAMPLES[2].title;
    el.inputPain.value = EXAMPLES[2].pain;
    showError(el.setupError, "");
  });

  el.createSessionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showError(el.setupError, "");

    const title = el.inputTitle.value.trim();
    const pain = el.inputPain.value.trim();
    if (!title || !pain) {
      showError(el.setupError, "請填寫需求標題與現行痛點。");
      return;
    }

    el.startBtn.disabled = true;
    try {
      const data = await apiRequest("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title, pain }),
      });

      currentSessionId = data.id;
      el.setupCard.hidden = true;
      el.chatCard.hidden = false;
      el.reportSection.hidden = true;
      el.sessionTitleHeading.textContent = title;
      el.chatLog.replaceChildren();

      appendChatMessage("user", "提案人", `需求：${title}\n痛點：${pain}`);
      if (data.mode === "offline") {
        appendChatMessage(
          "system",
          "評估助理",
          "已建立評估（離線模式，未使用 AI）。請依序回答以下問題，右側評估卡將即時更新視覺化結果。"
        );
      } else {
        appendChatMessage(
          "system",
          "評估助理",
          "已建立評估（AI 輔助模式）。您可以逐題回答，或在下方以自然語言一次補充多項資訊。"
        );
      }
      if (data.question && data.question.text) {
        appendChatMessage("system", "評估助理", data.question.text);
      }

      applyState(data);
    } catch (err) {
      showError(el.setupError, err.message);
    } finally {
      el.startBtn.disabled = false;
    }
  });

  el.resetSessionBtn.addEventListener("click", () => {
    currentSessionId = null;
    currentState = null;
    selectedBoolValue = null;
    el.setupCard.hidden = false;
    el.chatCard.hidden = true;
    el.reportSection.hidden = true;
    el.evalEmpty.hidden = false;
    el.evalContent.hidden = true;
    el.modeBadge.textContent = "尚未建立評估";
    el.modeBadge.className = "badge badge-neutral";
    el.evalModeTag.textContent = "待建立";
    el.evalModeTag.className = "badge badge-neutral";
    showError(el.setupError, "");
    showError(el.reportError, "");
  });

  el.answerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showError(el.answerError, "");

    if (!currentSessionId || !currentState || !currentState.question) {
      return;
    }

    const question = currentState.question;
    let value;
    let displayAnswer;

    if (question.type === "text") {
      const input = document.getElementById("dynamic-answer-input");
      const raw = input ? input.value.trim() : "";
      if (!raw) {
        showError(el.answerError, "請輸入回答內容。");
        return;
      }
      value = raw;
      displayAnswer = raw;
    } else if (question.type === "number") {
      const input = document.getElementById("dynamic-answer-input");
      const raw = input ? input.value.trim() : "";
      if (!raw) {
        showError(el.answerError, "請輸入數字。");
        return;
      }
      const num = Number(raw);
      if (Number.isNaN(num)) {
        showError(el.answerError, "請輸入有效的數字。");
        return;
      }
      if (question.field === "monthly_cases" && !Number.isInteger(num)) {
        showError(el.answerError, "每月案件數必須為整數。");
        return;
      }
      value = num;
      displayAnswer = formatFactValue(question.field, num);
    } else if (question.type === "multi") {
      const checked = Array.from(
        el.answerInputArea.querySelectorAll('input[name="dynamic-multi"]:checked')
      ).map((node) => node.value);
      if (checked.length === 0) {
        showError(el.answerError, "請至少勾選一項。");
        return;
      }
      value = checked;
      displayAnswer = formatFactValue(question.field, checked);
    } else if (question.type === "choice") {
      const selected = el.answerInputArea.querySelector('input[name="dynamic-choice"]:checked');
      if (!selected) {
        showError(el.answerError, "請選擇一個項目。");
        return;
      }
      value = selected.value;
      displayAnswer = formatFactValue(question.field, value);
    } else if (question.type === "bool") {
      if (typeof selectedBoolValue !== "boolean") {
        showError(el.answerError, "請選擇「是」或「否」。");
        return;
      }
      value = selectedBoolValue;
      displayAnswer = value ? "是" : "否";
    } else {
      const input = document.getElementById("dynamic-answer-input");
      value = input ? input.value.trim() : "";
      displayAnswer = String(value);
    }

    el.answerSubmitBtn.disabled = true;
    try {
      const nextState = await apiRequest(
        `/api/sessions/${encodeURIComponent(currentSessionId)}/answer`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ field: question.field, value }),
        }
      );

      appendChatMessage("user", "提案人", `${fieldLabel(question.field)}：${displayAnswer}`);
      if (nextState.question && nextState.question.text) {
        appendChatMessage("system", "評估助理", nextState.question.text);
      } else {
        appendChatMessage(
          "system",
          "評估助理",
          "所有必填欄位均已完成，可點擊下方「產生一頁式主管摘要」。"
        );
      }

      applyState(nextState);
    } catch (err) {
      showError(el.answerError, err.message);
    } finally {
      el.answerSubmitBtn.disabled = false;
    }
  });

  el.freeMessageForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    showError(el.messageError, "");

    if (!currentSessionId) return;
    const text = el.freeMessageInput.value.trim();
    if (!text) {
      showError(el.messageError, "請輸入補充說明。");
      return;
    }

    el.messageSubmitBtn.disabled = true;
    try {
      const data = await apiRequest(
        `/api/sessions/${encodeURIComponent(currentSessionId)}/message`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text }),
        }
      );

      el.freeMessageInput.value = "";
      appendChatMessage("user", "提案人", text);

      const res = data.result || {};
      if (res.ok) {
        const parts = [];
        if (Array.isArray(res.filled) && res.filled.length > 0) {
          parts.push(`已自動填入：${res.filled.map(fieldLabel).join("、")}`);
        } else {
          parts.push("未偵測到新的可填入欄位。");
        }
        if (typeof res.redacted === "number" && res.redacted > 0) {
          parts.push(`送出前已自動遮罩 ${res.redacted} 筆敏感個資。`);
        }
        if (Array.isArray(res.rejected) && res.rejected.length > 0) {
          parts.push(`以下項目格式不符已略過：${res.rejected.join("、")}`);
        }
        appendChatMessage("system", "評估助理", parts.join("\n"));
      } else {
        const reason = res.error
          ? `AI 解析失敗：${res.error}`
          : "AI 暫時無法解析此段說明，請改用上方逐題作答。";
        appendChatMessage("system", "評估助理", reason);
      }

      if (data.state) {
        if (data.state.question && data.state.question.text) {
          appendChatMessage("system", "評估助理", data.state.question.text);
        }
        applyState(data.state);
      }
    } catch (err) {
      showError(el.messageError, err.message);
    } finally {
      el.messageSubmitBtn.disabled = false;
    }
  });

  el.generateReportBtn.addEventListener("click", async () => {
    if (!currentSessionId) return;
    showError(el.reportError, "");
    el.generateReportBtn.disabled = true;

    try {
      const report = await apiRequest(
        `/api/sessions/${encodeURIComponent(currentSessionId)}/report`,
        {
          method: "GET",
        }
      );
      renderReport(report);
    } catch (err) {
      showError(el.reportError, err.message);
    } finally {
      el.generateReportBtn.disabled = false;
    }
  });

  el.printReportBtn.addEventListener("click", () => {
    window.print();
  });

  el.closeReportBtn.addEventListener("click", () => {
    el.reportSection.hidden = true;
  });

  // ===== 內規問答（K6） =====
  function renderPolicyQaResult(data) {
    if (!el.policyQaResult) return;

    const source = data && typeof data.source === "string" ? data.source : "none";
    if (source === "llm") {
      el.policyQaSourceBadge.textContent = "AI 摘要回答（依引用條文）";
      el.policyQaSourceBadge.className = "badge badge-llm";
    } else if (source === "extract") {
      el.policyQaSourceBadge.textContent = "原文摘錄（未使用 AI）";
      el.policyQaSourceBadge.className = "badge badge-offline";
    } else {
      el.policyQaSourceBadge.textContent = "查無相關條文";
      el.policyQaSourceBadge.className = "badge badge-neutral";
    }

    el.policyQaWarningsList.replaceChildren();
    const warnings = Array.isArray(data && data.warnings) ? data.warnings : [];
    if (warnings.length > 0) {
      el.policyQaWarningsBox.hidden = false;
      warnings.forEach((msg) => {
        const li = document.createElement("li");
        li.textContent = String(msg);
        el.policyQaWarningsList.appendChild(li);
      });
    } else {
      el.policyQaWarningsBox.hidden = true;
    }

    el.policyQaAnswer.textContent =
      data && typeof data.answer === "string" ? data.answer : "";

    el.policyQaCitations.replaceChildren();
    const citations = Array.isArray(data && data.citations) ? data.citations : [];
    if (citations.length > 0) {
      el.policyQaCitationsWrap.hidden = false;
      citations.forEach((item) => {
        const li = document.createElement("li");
        li.className = "policy-citation-item";

        const head = document.createElement("div");
        head.className = "policy-citation-head";

        const idSpan = document.createElement("span");
        idSpan.className = "policy-citation-id";
        idSpan.textContent = item && item.id ? String(item.id) : "";

        const titleSpan = document.createElement("span");
        titleSpan.className = "policy-citation-title";
        titleSpan.textContent = item && item.title ? String(item.title) : "";

        const textP = document.createElement("p");
        textP.className = "policy-citation-text";
        textP.textContent = item && item.text ? String(item.text) : "";

        head.appendChild(idSpan);
        head.appendChild(titleSpan);
        li.appendChild(head);
        li.appendChild(textP);
        el.policyQaCitations.appendChild(li);
      });
    } else {
      el.policyQaCitationsWrap.hidden = true;
    }

    el.policyQaResult.hidden = false;
  }

  function setPolicyQaLoading(isLoading) {
    if (el.policyQaSubmitBtn) {
      el.policyQaSubmitBtn.disabled = isLoading;
      el.policyQaSubmitBtn.textContent = isLoading ? "查詢中…" : "查詢內規";
    }
    if (el.policyExampleBtns) {
      el.policyExampleBtns.forEach((btn) => {
        btn.disabled = isLoading;
      });
    }
  }

  async function submitPolicyQuestion(rawQuestion) {
    if (!el.policyQaForm) return;
    showError(el.policyQaError, "");

    const question = typeof rawQuestion === "string" ? rawQuestion.trim() : "";
    if (!question) {
      showError(el.policyQaError, "請輸入 1 至 500 字的內規問題。");
      return;
    }
    if (question.length > 500) {
      showError(el.policyQaError, "問題長度不可超過 500 字。");
      return;
    }

    if (el.policyQaResult) {
      el.policyQaResult.hidden = true;
    }
    setPolicyQaLoading(true);
    try {
      const data = await apiRequest("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      renderPolicyQaResult(data);
    } catch (err) {
      showError(el.policyQaError, err.message);
    } finally {
      setPolicyQaLoading(false);
    }
  }

  if (el.policyQaForm) {
    el.policyQaForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      await submitPolicyQuestion(el.policyQaInput.value);
    });
  }

  if (el.policyExampleBtns) {
    el.policyExampleBtns.forEach((btn) => {
      btn.addEventListener("click", async () => {
        const example = btn.getAttribute("data-policy-example") || btn.textContent.trim();
        if (el.policyQaInput) {
          el.policyQaInput.value = example;
        }
        await submitPolicyQuestion(example);
      });
    });
  }
})();
