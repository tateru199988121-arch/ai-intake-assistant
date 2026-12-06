/* 離線追問流程（移植自 agent/session.py 在 llm=None 時的行為；對應 docs/需求.md S2）。 */
(function (factory) {
  "use strict";
  var rules;
  if (typeof module !== "undefined" && module.exports && typeof require === "function") {
    rules = require("./rules.js");
  } else if (typeof window !== "undefined" && window) {
    rules = window.DemoRules;
  }
  var api = factory(rules);
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (typeof window !== "undefined" && window) {
    window.DemoSession = api;
  }
})(function (rules) {
  "use strict";

  var REQUIRED_FIELD_SET = new Set(rules.REQUIRED_FIELDS);
  var VALID_DATA_TYPES = new Set([
    "public",
    "internal",
    "personal",
    "credit_bureau",
    "trade_secret",
  ]);
  var VALID_AI_ACTIONS = new Set(["suggest", "draft", "execute"]);

  var QUESTIONS = {
    department: {
      field: "department",
      text: "請問提出此需求的業務或作業部門是？",
      type: "text",
      options: [],
    },
    monthly_cases: {
      field: "monthly_cases",
      text: "請問這項作業目前每月大約處理多少件？（請填 0 或以上整數）",
      type: "number",
      options: [],
    },
    minutes_per_case: {
      field: "minutes_per_case",
      text: "請問每件作業目前平均耗時幾分鐘？（請填 0 或以上數字）",
      type: "number",
      options: [],
    },
    expected_saving_ratio: {
      field: "expected_saving_ratio",
      text: "請問導入 AI 後預期可節省多少比例的時間？（請填 0 到 1 之間的小數，例如 0.3 代表 30%）",
      type: "number",
      options: [],
    },
    data_types: {
      field: "data_types",
      text: "請問此需求會涉及哪些資料類型？（可複選，至少一項）",
      type: "multi",
      options: [
        { value: "public", label: "公開資料" },
        { value: "internal", label: "內部一般資料" },
        { value: "personal", label: "個人資料" },
        { value: "credit_bureau", label: "聯徵資料" },
        { value: "trade_secret", label: "營業秘密" },
      ],
    },
    external_model: {
      field: "external_model",
      text: "請問資料是否會送往外部雲端模型處理？",
      type: "bool",
      options: [
        { value: true, label: "是" },
        { value: false, label: "否" },
      ],
    },
    ai_action: {
      field: "ai_action",
      text: "請問 AI 在流程中扮演的角色是？",
      type: "choice",
      options: [
        { value: "suggest", label: "提供建議（suggest）" },
        { value: "draft", label: "草擬內容（draft）" },
        { value: "execute", label: "直接執行（execute）" },
      ],
    },
    customer_facing: {
      field: "customer_facing",
      text: "請問 AI 輸出結果是否會直接面向外部客戶？",
      type: "bool",
      options: [
        { value: true, label: "是" },
        { value: false, label: "否" },
      ],
    },
    system_integration: {
      field: "system_integration",
      text: "請問此需求是否需要與既有內部系統整合串接？",
      type: "bool",
      options: [
        { value: true, label: "是" },
        { value: false, label: "否" },
      ],
    },
  };

  var DATA_TYPE_LABELS = {
    public: "公開資料",
    internal: "內部一般資料",
    personal: "個人資料",
    credit_bureau: "聯徵資料",
    trade_secret: "營業秘密",
  };

  var AI_ACTION_LABELS = {
    suggest: "提供建議（suggest）",
    draft: "草擬內容（draft）",
    execute: "直接執行（execute）",
  };

  function isStrictInt(value) {
    return typeof value === "number" && Number.isInteger(value);
  }

  function isStrictNumber(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  function parse_facts(raw) {
    var clean = {};
    var rejected = [];
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      return [clean, rejected];
    }

    var keys = Object.keys(raw);
    for (var i = 0; i < keys.length; i += 1) {
      var key = keys[i];
      var value = raw[key];

      if (!REQUIRED_FIELD_SET.has(key)) {
        rejected.push(key);
        continue;
      }
      if (value === null || value === undefined) {
        continue;
      }

      if (key === "department") {
        if (typeof value === "string") {
          clean[key] = value;
        } else {
          rejected.push(key);
        }
      } else if (key === "monthly_cases") {
        if (isStrictInt(value) && value >= 0) {
          clean[key] = value === 0 ? 0 : value;
        } else {
          rejected.push(key);
        }
      } else if (key === "minutes_per_case") {
        if (isStrictNumber(value) && value >= 0) {
          clean[key] = value === 0 ? 0 : value;
        } else {
          rejected.push(key);
        }
      } else if (key === "expected_saving_ratio") {
        if (isStrictNumber(value) && value >= 0.0 && value <= 1.0) {
          clean[key] = value === 0 ? 0 : value;
        } else {
          rejected.push(key);
        }
      } else if (key === "data_types") {
        if (Array.isArray(value) && value.length >= 1) {
          var allValid = true;
          var seen = new Set();
          var dedup = [];
          for (var j = 0; j < value.length; j += 1) {
            var item = value[j];
            if (typeof item !== "string" || !VALID_DATA_TYPES.has(item)) {
              allValid = false;
              break;
            }
            if (!seen.has(item)) {
              seen.add(item);
              dedup.push(item);
            }
          }
          if (allValid) {
            clean[key] = dedup;
          } else {
            rejected.push(key);
          }
        } else {
          rejected.push(key);
        }
      } else if (
        key === "external_model" ||
        key === "customer_facing" ||
        key === "system_integration"
      ) {
        if (typeof value === "boolean") {
          clean[key] = value;
        } else {
          rejected.push(key);
        }
      } else if (key === "ai_action") {
        if (typeof value === "string" && VALID_AI_ACTIONS.has(value)) {
          clean[key] = value;
        } else {
          rejected.push(key);
        }
      }
    }

    return [clean, rejected];
  }

  function cloneFacts(facts) {
    return {
      title: facts.title,
      pain: facts.pain,
      department: facts.department,
      monthly_cases: facts.monthly_cases,
      minutes_per_case: facts.minutes_per_case,
      expected_saving_ratio: facts.expected_saving_ratio,
      data_types: facts.data_types === null ? null : facts.data_types.slice(),
      external_model: facts.external_model,
      ai_action: facts.ai_action,
      customer_facing: facts.customer_facing,
      system_integration: facts.system_integration,
    };
  }

  function questionFor(field) {
    var base = QUESTIONS[field];
    var opts = [];
    for (var i = 0; i < base.options.length; i += 1) {
      opts.push({
        value: base.options[i].value,
        label: base.options[i].label,
      });
    }
    return {
      field: base.field,
      text: base.text,
      type: base.type,
      options: opts,
    };
  }

  /* 等同 Python 的 {value:g} 浮點數格式（預設有效位數 6）。 */
  function formatGeneralNumber(value) {
    if (value === 0) {
      return "0";
    }
    var sign = value < 0 ? "-" : "";
    var abs = Math.abs(value);
    var expStr = abs.toExponential(5);
    var parts = expStr.split("e");
    var digits = parts[0].replace(".", "");
    var exp = parseInt(parts[1], 10);

    if (exp >= -4 && exp < 6) {
      var fixed;
      if (exp < 0) {
        fixed = "0." + "0".repeat(-exp - 1) + digits;
      } else if (exp >= digits.length - 1) {
        fixed = digits + "0".repeat(exp - (digits.length - 1));
      } else {
        fixed = digits.slice(0, exp + 1) + "." + digits.slice(exp + 1);
      }
      if (fixed.indexOf(".") !== -1) {
        fixed = fixed.replace(/\.?0+$/, "");
      }
      return sign + fixed;
    }

    var frac = digits.slice(1).replace(/0+$/, "");
    var mant = frac ? digits[0] + "." + frac : digits[0];
    var expSign = exp >= 0 ? "+" : "-";
    var expAbs = String(Math.abs(exp));
    if (expAbs.length < 2) {
      expAbs = "0" + expAbs;
    }
    return sign + mant + "e" + expSign + expAbs;
  }

  function buildTemplateNarrative(facts, evaluation) {
    var dept = facts.department || "尚未提供部門";
    var title = facts.title || "未命名需求";
    var pain = facts.pain || "尚未說明痛點";

    var actionText =
      facts.ai_action !== null && facts.ai_action !== undefined
        ? AI_ACTION_LABELS[facts.ai_action] || facts.ai_action
        : "尚未確認 AI 執行層級";

    var dtypesText;
    if (facts.data_types && facts.data_types.length > 0) {
      var labels = [];
      for (var i = 0; i < facts.data_types.length; i += 1) {
        var d = facts.data_types[i];
        labels.push(DATA_TYPE_LABELS[d] || d);
      }
      dtypesText = labels.join("、");
    } else {
      dtypesText = "尚未確認資料類型";
    }

    var hasB1 = evaluation.blockers.indexOf("B1") !== -1;
    var modelText;
    if (hasB1) {
      modelText = "內部模型環境";
    } else if (facts.external_model === true) {
      modelText = "外部雲端模型";
    } else if (facts.external_model === false) {
      modelText = "內部模型環境";
    } else {
      modelText = "尚未確認模型部署方式";
    }

    var monthly = evaluation.monthly_hours;
    var annual = evaluation.annual_hours;
    var benefitText;
    if (monthly !== null && annual !== null) {
      benefitText =
        "預估每月可節省 " +
        formatGeneralNumber(monthly) +
        " 小時、每年約 " +
        formatGeneralNumber(annual) +
        " 小時。";
    } else {
      benefitText = "目前效益輸入資料尚不完整，待補齊後再行估算節省時數。";
    }

    var flowSteps = [
      "由" + dept + "輸入作業資料（涉及：" + dtypesText + "）",
      "透過" + modelText + "執行「" + actionText + "」",
    ];
    if (hasB1) {
      flowSteps.unshift("先調整方案，聯徵資料不送外部模型");
    }
    if (evaluation.checklist.indexOf("C3") !== -1) {
      flowSteps.push("經由人工覆核確認結果後再進行後續作業");
    }
    flowSteps.push("全程留存稽核紀錄（C4）以利追蹤與查核");

    var lines = [
      "一、問題陳述：" + dept + "提出「" + title + "」需求，現行痛點為：" + pain,
      "二、建議應用場景：建議採用" +
        modelText +
        "以「" +
        actionText +
        "」方式輔助作業，評估象限為「" +
        evaluation.quadrant +
        "」（風險等級：" +
        evaluation.risk_level +
        "）。" +
        benefitText,
      "三、導入後流程：" + flowSteps.join(" → ") + "。",
    ];
    return lines.join("\n");
  }

  function Session(title, pain) {
    this._facts = {
      title: title === undefined ? "" : title,
      pain: pain === undefined ? "" : pain,
      department: null,
      monthly_cases: null,
      minutes_per_case: null,
      expected_saving_ratio: null,
      data_types: null,
      external_model: null,
      ai_action: null,
      customer_facing: null,
      system_integration: null,
    };
    this.mode = "offline";
  }

  Session.prototype.answer = function (field, value) {
    if (value === null || value === undefined) {
      throw new Error("欄位 " + field + " 不可為 None");
    }
    var payload = {};
    payload[field] = value;
    var parsed = parse_facts(payload);
    var clean = parsed[0];
    var rejected = parsed[1];
    if (rejected.length > 0 || !Object.prototype.hasOwnProperty.call(clean, field)) {
      throw new Error("欄位 " + field + " 的值不合法");
    }
    var nextFacts = cloneFacts(this._facts);
    nextFacts[field] = Array.isArray(clean[field]) ? clean[field].slice() : clean[field];
    this._facts = nextFacts;
  };

  Session.prototype.state = function () {
    var missing = rules.missing_fields(this._facts);
    var question = missing.length > 0 ? questionFor(missing[0]) : null;
    return {
      facts: cloneFacts(this._facts),
      missing: missing,
      question: question,
      evaluation: rules.evaluate(this._facts),
      mode: this.mode,
    };
  };

  Session.prototype.report = function () {
    var evaluation = rules.evaluate(this._facts);
    var factsDict = cloneFacts(this._facts);
    var narrative = buildTemplateNarrative(this._facts, evaluation);
    return {
      narrative: narrative,
      narrative_source: "template",
      warnings: [],
      evaluation: evaluation,
      facts: factsDict,
    };
  };

  return {
    Session: Session,
    parse_facts: parse_facts,
  };
});
