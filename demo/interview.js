(function () {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  const RISK_LEVEL_LABELS = {
    low: "低風險",
    medium: "中風險",
    high: "高風險",
    unknown: "資訊不足",
  };

  const RISK_RULE_LABELS = {
    H1: "H1 使用聯徵資料",
    H2: "H2 個人資料送外部雲端模型",
    H3: "H3 AI 直接執行",
    H4: "H4 直接面向客戶",
    M1: "M1 涉及內部、個資或營業秘密",
    M2: "M2 使用外部雲端模型",
    M3: "M3 需串接既有系統",
  };

  const BLOCKER_LABELS = {
    B1: "B1 聯徵資料與外部雲端模型不可並用（需調整方案）",
  };

  const CHECKLIST_LABELS = {
    C1: "C1 去識別化",
    C2: "C2 聯徵資料使用限制確認",
    C3: "C3 人工覆核",
    C4: "C4 稽核紀錄",
    C5: "C5 供應商資料保存條款",
    C6: "C6 權限控管",
  };

  const form = document.getElementById("interview-form");
  const transcriptInput = document.getElementById("interview-transcript");
  const sampleBtn = document.getElementById("interview-sample-btn");
  const analyzeBtn = document.getElementById("interview-analyze-btn");
  const statusEl = document.getElementById("interview-status");
  const errorEl = document.getElementById("interview-error");
  const resultEl = document.getElementById("interview-result");
  const warningsEl = document.getElementById("interview-warnings");
  const matrixEl = document.getElementById("interview-matrix");
  const unplottedEl = document.getElementById("interview-unplotted");
  const candidatesEl = document.getElementById("interview-candidates");

  function setBusy(busy) {
    if (analyzeBtn) analyzeBtn.disabled = busy;
    if (sampleBtn) sampleBtn.disabled = busy;
  }

  function showStatus(message) {
    if (!statusEl) return;
    statusEl.textContent = message;
    statusEl.hidden = !message;
  }

  function showError(message) {
    if (!errorEl) return;
    errorEl.textContent = message;
    errorEl.hidden = !message;
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      const keys = Object.keys(attrs);
      for (let i = 0; i < keys.length; i += 1) {
        node.setAttribute(keys[i], String(attrs[keys[i]]));
      }
    }
    return node;
  }

  function formatHours(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) {
      return "資訊不足";
    }
    const rounded = Math.round(value * 10) / 10;
    return String(rounded) + " 小時";
  }

  function renderWarnings(warnings) {
    if (!warningsEl) return;
    warningsEl.replaceChildren();
    if (!Array.isArray(warnings) || warnings.length === 0) {
      warningsEl.hidden = true;
      return;
    }
    const title = document.createElement("p");
    title.className = "warnings-title";
    title.textContent = "查核提醒";
    const list = document.createElement("ul");
    list.className = "warnings-list";
    for (let i = 0; i < warnings.length; i += 1) {
      const li = document.createElement("li");
      li.textContent = String(warnings[i]);
      list.appendChild(li);
    }
    warningsEl.appendChild(title);
    warningsEl.appendChild(list);
    warningsEl.hidden = false;
  }

  function renderMatrix(candidates) {
    if (!matrixEl) return;
    matrixEl.replaceChildren();

    const width = 640;
    const height = 360;
    const padLeft = 72;
    const padRight = 32;
    const padTop = 32;
    const padBottom = 56;
    const plotW = width - padLeft - padRight;
    const plotH = height - padTop - padBottom;

    const plotted = [];
    const unplotted = [];

    for (let i = 0; i < candidates.length; i += 1) {
      const c = candidates[i];
      const ev = c.evaluation || {};
      const hours = ev.monthly_hours;
      const risk = ev.risk_level;
      if (
        ev.quadrant === "資訊不足" ||
        typeof hours !== "number" ||
        !Number.isFinite(hours) ||
        (risk !== "low" && risk !== "medium" && risk !== "high")
      ) {
        unplotted.push(c);
      } else {
        plotted.push(c);
      }
    }

    let maxHours = 60;
    for (let i = 0; i < plotted.length; i += 1) {
      const h = plotted[i].evaluation.monthly_hours;
      if (h > maxHours) maxHours = h;
    }
    maxHours = Math.ceil(maxHours / 10) * 10;
    if (maxHours < 60) maxHours = 60;

    function yFor(hours) {
      const clamped = Math.max(0, Math.min(maxHours, hours));
      return padTop + plotH - (clamped / maxHours) * plotH;
    }

    const colCenters = {
      low: padLeft + plotW / 6,
      medium: padLeft + plotW / 2,
      high: padLeft + (plotW * 5) / 6,
    };

    const svg = svgEl("svg", {
      viewBox: "0 0 " + width + " " + height,
      role: "img",
      "aria-label": "風險與月省時數優先順序矩陣",
      class: "matrix-svg",
    });

    svg.appendChild(
      svgEl("rect", {
        x: padLeft,
        y: padTop,
        width: plotW,
        height: plotH,
        fill: "#ffffff",
        stroke: "#18181b",
        "stroke-width": 1.5,
      })
    );

    // 風險欄位垂直分隔線
    const split1 = padLeft + plotW / 3;
    const split2 = padLeft + (plotW * 2) / 3;
    svg.appendChild(
      svgEl("line", {
        x1: split1,
        y1: padTop,
        x2: split1,
        y2: padTop + plotH,
        stroke: "#d4d4d8",
        "stroke-width": 1,
      })
    );
    svg.appendChild(
      svgEl("line", {
        x1: split2,
        y1: padTop,
        x2: split2,
        y2: padTop + plotH,
        stroke: "#d4d4d8",
        "stroke-width": 1,
      })
    );

    // 30 小時門檻虛線
    const y30 = yFor(30);
    svg.appendChild(
      svgEl("line", {
        x1: padLeft,
        y1: y30,
        x2: padLeft + plotW,
        y2: y30,
        stroke: "#52525b",
        "stroke-width": 1.25,
        "stroke-dasharray": "6 4",
      })
    );

    const thresholdLabel = svgEl("text", {
      x: padLeft - 8,
      y: y30 + 4,
      "text-anchor": "end",
      "font-size": 12,
      fill: "#18181b",
      "font-weight": "700",
    });
    thresholdLabel.textContent = "30h";
    svg.appendChild(thresholdLabel);

    const maxLabel = svgEl("text", {
      x: padLeft - 8,
      y: padTop + 12,
      "text-anchor": "end",
      "font-size": 12,
      fill: "#52525b",
    });
    maxLabel.textContent = maxHours + "h";
    svg.appendChild(maxLabel);

    const zeroLabel = svgEl("text", {
      x: padLeft - 8,
      y: padTop + plotH,
      "text-anchor": "end",
      "font-size": 12,
      fill: "#52525b",
    });
    zeroLabel.textContent = "0h";
    svg.appendChild(zeroLabel);

    // 象限區域名稱
    const regionLabels = [
      { text: "優先試點", x: padLeft + plotW / 3, y: padTop + 20 },
      { text: "審慎規劃", x: colCenters.high, y: padTop + 20 },
      { text: "小型快贏", x: colCenters.low, y: padTop + plotH - 12 },
      { text: "暫緩", x: padLeft + (plotW * 2) / 3, y: padTop + plotH - 12 },
    ];
    for (let i = 0; i < regionLabels.length; i += 1) {
      const rl = regionLabels[i];
      const t = svgEl("text", {
        x: rl.x,
        y: rl.y,
        "text-anchor": "middle",
        "font-size": 12,
        fill: "#71717a",
        "font-weight": "700",
      });
      t.textContent = rl.text;
      svg.appendChild(t);
    }

    // X 軸標籤
    const xLabels = [
      { text: "低風險", x: colCenters.low },
      { text: "中風險", x: colCenters.medium },
      { text: "高風險", x: colCenters.high },
    ];
    for (let i = 0; i < xLabels.length; i += 1) {
      const xl = xLabels[i];
      const t = svgEl("text", {
        x: xl.x,
        y: padTop + plotH + 26,
        "text-anchor": "middle",
        "font-size": 13,
        fill: "#18181b",
        "font-weight": "700",
      });
      t.textContent = xl.text;
      svg.appendChild(t);
    }

    // 座標軸說明
    const yAxisTitle = svgEl("text", {
      x: 18,
      y: padTop + plotH / 2,
      "text-anchor": "middle",
      "font-size": 12,
      fill: "#3f3f46",
      transform: "rotate(-90 18 " + (padTop + plotH / 2) + ")",
    });
    yAxisTitle.textContent = "預估月省時數";
    svg.appendChild(yAxisTitle);

    // 繪製點位（同風險欄依序微調水平位置避免完全重疊）
    const riskCounts = { low: 0, medium: 0, high: 0 };
    for (let i = 0; i < plotted.length; i += 1) {
      const c = plotted[i];
      const risk = c.evaluation.risk_level;
      const idxInCol = riskCounts[risk];
      riskCounts[risk] += 1;
      const offsetX = (idxInCol % 2 === 0 ? 1 : -1) * Math.ceil(idxInCol / 2) * 26;
      const cx = colCenters[risk] + offsetX;
      const cy = yFor(c.evaluation.monthly_hours);
      const blocked = Array.isArray(c.evaluation.blockers) && c.evaluation.blockers.length > 0;

      if (blocked) {
        svg.appendChild(
          svgEl("circle", {
            cx: cx,
            cy: cy,
            r: 19,
            fill: "none",
            stroke: "#991b1b",
            "stroke-width": 2,
            "stroke-dasharray": "4 3",
          })
        );
      }

      svg.appendChild(
        svgEl("circle", {
          cx: cx,
          cy: cy,
          r: 14,
          fill: blocked ? "#991b1b" : "#18181b",
        })
      );

      const rankText = svgEl("text", {
        x: cx,
        y: cy + 5,
        "text-anchor": "middle",
        "font-size": 13,
        "font-weight": "700",
        fill: "#ffffff",
      });
      rankText.textContent = String(c.rank);
      svg.appendChild(rankText);
    }

    matrixEl.appendChild(svg);

    if (unplottedEl) {
      if (unplotted.length > 0) {
        const names = [];
        for (let i = 0; i < unplotted.length; i += 1) {
          names.push("#" + unplotted[i].rank + " " + unplotted[i].title);
        }
        unplottedEl.textContent = "未落點項目（資訊不足）：" + names.join("、");
        unplottedEl.hidden = false;
      } else {
        unplottedEl.textContent = "";
        unplottedEl.hidden = true;
      }
    }
  }

  function addDetailRow(dl, labelText, valueNodeOrText, valueClass) {
    const dt = document.createElement("dt");
    dt.textContent = labelText;
    const dd = document.createElement("dd");
    if (valueClass) {
      dd.className = valueClass;
    }
    if (typeof valueNodeOrText === "string") {
      dd.textContent = valueNodeOrText;
    } else if (valueNodeOrText) {
      dd.appendChild(valueNodeOrText);
    }
    dl.appendChild(dt);
    dl.appendChild(dd);
  }

  function renderCandidates(candidates) {
    if (!candidatesEl) return;
    candidatesEl.replaceChildren();

    if (!Array.isArray(candidates) || candidates.length === 0) {
      const empty = document.createElement("li");
      empty.className = "empty-message";
      empty.textContent = "目前沒有可排序的候選痛點。";
      candidatesEl.appendChild(empty);
      return;
    }

    for (let i = 0; i < candidates.length; i += 1) {
      const c = candidates[i];
      const ev = c.evaluation || {};

      const li = document.createElement("li");
      li.className = "candidate-item";

      const header = document.createElement("div");
      header.className = "candidate-header";

      const heading = document.createElement("div");
      heading.className = "candidate-heading";

      const rankSpan = document.createElement("span");
      rankSpan.className = "candidate-rank";
      rankSpan.textContent = "#" + String(c.rank);

      const titleEl = document.createElement("h3");
      titleEl.className = "candidate-title";
      titleEl.textContent = c.title || "未命名痛點";

      heading.appendChild(rankSpan);
      heading.appendChild(titleEl);

      const meta = document.createElement("div");
      meta.className = "candidate-summary-meta";
      const monthlyText = formatHours(ev.monthly_hours);
      meta.textContent =
        "象限：" + (ev.quadrant || "資訊不足") + " ｜ 月省 " + monthlyText;

      header.appendChild(heading);
      header.appendChild(meta);
      li.appendChild(header);

      const quoteBlock = document.createElement("blockquote");
      quoteBlock.className = "candidate-quote";
      const quoteLabel = document.createElement("span");
      quoteLabel.className = "quote-label";
      quoteLabel.textContent = "原句";
      const quoteBody = document.createElement("span");
      quoteBody.textContent = c.quote || "";
      quoteBlock.appendChild(quoteLabel);
      quoteBlock.appendChild(quoteBody);
      li.appendChild(quoteBlock);

      const dl = document.createElement("dl");
      dl.className = "candidate-details";

      const scenarioParts = [];
      if (c.scenario) scenarioParts.push(c.scenario);
      if (c.pain) scenarioParts.push("（痛點：" + c.pain + "）");
      addDetailRow(dl, "場景", scenarioParts.join(" ") || "尚未描述");

      addDetailRow(
        dl,
        "象限",
        (ev.quadrant || "資訊不足") +
          "（月省 " +
          formatHours(ev.monthly_hours) +
          "／年省 " +
          formatHours(ev.annual_hours) +
          "）"
      );

      const riskLabel = RISK_LEVEL_LABELS[ev.risk_level] || String(ev.risk_level || "資訊不足");
      const riskRules = Array.isArray(ev.risk_rules) ? ev.risk_rules : [];
      const riskRuleNames = [];
      for (let r = 0; r < riskRules.length; r += 1) {
        riskRuleNames.push(RISK_RULE_LABELS[riskRules[r]] || riskRules[r]);
      }
      const riskText =
        riskRuleNames.length > 0
          ? riskLabel + "（" + riskRuleNames.join("、") + "）"
          : riskLabel;
      addDetailRow(dl, "風險", riskText);

      const depts = Array.isArray(ev.departments) ? ev.departments : [];
      addDetailRow(dl, "會簽", depts.length > 0 ? depts.join("、") : "無");

      const blockers = Array.isArray(ev.blockers) ? ev.blockers : [];
      if (blockers.length > 0) {
        const blockerNames = [];
        for (let b = 0; b < blockers.length; b += 1) {
          blockerNames.push(BLOCKER_LABELS[blockers[b]] || blockers[b]);
        }
        addDetailRow(dl, "阻擋", blockerNames.join("；"), "blocker-alert");
      } else {
        addDetailRow(dl, "阻擋", "無");
      }

      const checklist = Array.isArray(ev.checklist) ? ev.checklist : [];
      if (checklist.length > 0) {
        const checkNames = [];
        for (let k = 0; k < checklist.length; k += 1) {
          checkNames.push(CHECKLIST_LABELS[checklist[k]] || checklist[k]);
        }
        addDetailRow(dl, "合規檢查", checkNames.join("、"));
      }

      const followups = Array.isArray(c.followups) ? c.followups : [];
      if (followups.length > 0) {
        const ul = document.createElement("ul");
        ul.className = "followup-list";
        for (let f = 0; f < followups.length; f += 1) {
          const item = document.createElement("li");
          item.textContent = followups[f].text || followups[f].field || "";
          ul.appendChild(item);
        }
        addDetailRow(dl, "下次訪談要問", ul);
      } else {
        addDetailRow(dl, "下次訪談要問", "資訊已齊全，無須補問");
      }

      li.appendChild(dl);
      candidatesEl.appendChild(li);
    }
  }

  function renderResult(result) {
    const candidates = Array.isArray(result.candidates) ? result.candidates : [];
    const warnings = Array.isArray(result.warnings) ? result.warnings : [];

    if (result.source === "sample") {
      showStatus("人工整理範例，非 AI 即時輸出（虛構訪談示範）");
    } else if (result.source === "llm") {
      showStatus("AI 抽取並經規則驗證與排序完成（共 " + candidates.length + " 案）");
    } else {
      showStatus("無法完成 AI 分析（未取得可排序結果）");
    }

    renderWarnings(warnings);
    renderMatrix(candidates);
    renderCandidates(candidates);
    if (resultEl) {
      resultEl.hidden = false;
    }
  }

  async function handleSampleClick() {
    showError("");
    showStatus("載入範例中…");
    setBusy(true);
    try {
      const response = await fetch("/api/interview/sample");
      const data = await response.json();
      if (!response.ok) {
        showError((data && data.error) || "讀取範例失敗");
        showStatus("");
        return;
      }
      if (transcriptInput && typeof data.transcript === "string") {
        transcriptInput.value = data.transcript;
        transcriptInput.scrollTop = 0;
      }
      if (data && data.result) {
        renderResult(data.result);
      }
    } catch (err) {
      showError("讀取範例時發生網路或系統錯誤。");
      showStatus("");
    } finally {
      setBusy(false);
    }
  }

  async function handleAnalyzeSubmit(event) {
    if (event && typeof event.preventDefault === "function") {
      event.preventDefault();
    }
    const transcript = transcriptInput ? transcriptInput.value : "";
    if (!transcript.trim()) {
      showError("請先貼上訪談逐字稿，或點選「看範例結果」。");
      return;
    }

    showError("");
    showStatus("分析中…（可能需要一到兩分鐘，請稍候）");
    setBusy(true);
    try {
      const response = await fetch("/api/interview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ transcript: transcript }),
      });
      const data = await response.json();
      if (!response.ok) {
        showError((data && data.error) || "分析失敗，請稍後再試。");
        showStatus("");
        return;
      }
      renderResult(data);
    } catch (err) {
      showError("送出分析請求時發生網路或系統錯誤。");
      showStatus("");
    } finally {
      setBusy(false);
    }
  }

  if (sampleBtn) {
    sampleBtn.addEventListener("click", handleSampleClick);
  }
  if (form) {
    form.addEventListener("submit", handleAnalyzeSubmit);
  }
})();
