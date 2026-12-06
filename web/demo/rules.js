/* 確定性規則（移植自 core/rules.py；對應 docs/需求.md M1、R、D、B1、C、E、Q、S2）。 */
(function (factory) {
  "use strict";
  var api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (typeof window !== "undefined" && window) {
    window.DemoRules = api;
  }
})(function () {
  "use strict";

  var REQUIRED_FIELDS = Object.freeze([
    "department",
    "monthly_cases",
    "minutes_per_case",
    "expected_saving_ratio",
    "data_types",
    "external_model",
    "ai_action",
    "customer_facing",
    "system_integration",
  ]);

  var RISK_FIELDS = Object.freeze([
    "data_types",
    "external_model",
    "ai_action",
    "customer_facing",
    "system_integration",
  ]);

  var MEDIUM_DATA_TYPES = new Set(["internal", "personal", "trade_secret"]);
  var INFOSEC_DATA_TYPES = new Set(["personal", "credit_bureau", "trade_secret"]);
  var COMPLIANCE_DATA_TYPES = new Set(["personal", "credit_bureau"]);

  function isNull(value) {
    return value === null || value === undefined;
  }

  function dataTypeSet(facts) {
    if (!facts || isNull(facts.data_types)) {
      return new Set();
    }
    return new Set(facts.data_types);
  }

  function hasAny(setA, setB) {
    var found = false;
    setA.forEach(function (item) {
      if (setB.has(item)) {
        found = true;
      }
    });
    return found;
  }

  function missing_fields(facts) {
    var result = [];
    for (var i = 0; i < REQUIRED_FIELDS.length; i += 1) {
      var field = REQUIRED_FIELDS[i];
      if (!facts || isNull(facts[field])) {
        result.push(field);
      }
    }
    return result;
  }

  function assess_risk(facts) {
    var dtypes = dataTypeSet(facts);

    var highRules = [];
    if (dtypes.has("credit_bureau")) {
      highRules.push("H1");
    }
    if (dtypes.has("personal") && facts.external_model === true) {
      highRules.push("H2");
    }
    if (facts.ai_action === "execute") {
      highRules.push("H3");
    }
    if (facts.customer_facing === true) {
      highRules.push("H4");
    }

    var mediumRules = [];
    if (hasAny(dtypes, MEDIUM_DATA_TYPES)) {
      mediumRules.push("M1");
    }
    if (facts.external_model === true) {
      mediumRules.push("M2");
    }
    if (facts.system_integration === true) {
      mediumRules.push("M3");
    }

    var rules = highRules.concat(mediumRules);

    var level;
    if (highRules.length > 0) {
      level = "high";
    } else {
      var anyRiskMissing = false;
      for (var i = 0; i < RISK_FIELDS.length; i += 1) {
        if (isNull(facts[RISK_FIELDS[i]])) {
          anyRiskMissing = true;
          break;
        }
      }
      if (anyRiskMissing) {
        level = "unknown";
      } else if (mediumRules.length > 0) {
        level = "medium";
      } else {
        level = "low";
      }
    }

    return [level, rules];
  }

  function required_departments(facts, level) {
    var dtypes = dataTypeSet(facts);
    var departments = ["業務", "資訊"];

    if (
      facts.external_model === true ||
      facts.system_integration === true ||
      hasAny(dtypes, INFOSEC_DATA_TYPES)
    ) {
      departments.push("資安");
    }

    if (hasAny(dtypes, COMPLIANCE_DATA_TYPES) || facts.customer_facing === true) {
      departments.push("法遵");
    }

    if (level === "high") {
      departments.push("風險管理");
    }

    return departments;
  }

  function blockers(facts) {
    var dtypes = dataTypeSet(facts);
    if (dtypes.has("credit_bureau") && facts.external_model === true) {
      return ["B1"];
    }
    return [];
  }

  function checklist(facts) {
    var dtypes = dataTypeSet(facts);
    var items = [];

    if (dtypes.has("personal")) {
      items.push("C1");
    }
    if (dtypes.has("credit_bureau")) {
      items.push("C2");
    }
    if (
      facts.ai_action === "draft" ||
      facts.ai_action === "execute" ||
      facts.customer_facing === true
    ) {
      items.push("C3");
    }
    items.push("C4");
    if (facts.external_model === true) {
      items.push("C5");
    }
    if (facts.system_integration === true || dtypes.has("personal")) {
      items.push("C6");
    }

    return items;
  }

  function benefit_hours(facts) {
    if (!isNull(facts.monthly_cases) && facts.monthly_cases < 0) {
      throw new Error("monthly_cases 不可為負數");
    }
    if (!isNull(facts.minutes_per_case) && facts.minutes_per_case < 0) {
      throw new Error("minutes_per_case 不可為負數");
    }
    if (
      !isNull(facts.expected_saving_ratio) &&
      !(facts.expected_saving_ratio >= 0.0 && facts.expected_saving_ratio <= 1.0)
    ) {
      throw new Error("expected_saving_ratio 必須介於 0 與 1 之間");
    }

    if (
      isNull(facts.monthly_cases) ||
      isNull(facts.minutes_per_case) ||
      isNull(facts.expected_saving_ratio)
    ) {
      return [null, null];
    }

    var monthly =
      (facts.monthly_cases * facts.minutes_per_case * facts.expected_saving_ratio) / 60.0;
    var annual = monthly * 12.0;
    return [monthly === 0 ? 0 : monthly, annual === 0 ? 0 : annual];
  }

  function quadrant(monthlyHours, level, blocked) {
    if (blocked) {
      return "需調整方案";
    }
    if (isNull(monthlyHours) || level === "unknown") {
      return "資訊不足";
    }
    if (monthlyHours >= 30.0) {
      return level === "high" ? "審慎規劃" : "優先試點";
    }
    return level === "low" ? "小型快贏" : "暫緩";
  }

  function evaluate(facts) {
    var riskResult = assess_risk(facts);
    var level = riskResult[0];
    var riskRules = riskResult[1];
    var departments = required_departments(facts, level);
    var pending = [];
    for (var i = 0; i < RISK_FIELDS.length; i += 1) {
      var field = RISK_FIELDS[i];
      if (isNull(facts[field])) {
        pending.push(field);
      }
    }
    var blk = blockers(facts);
    var chk = checklist(facts);
    var hours = benefit_hours(facts);
    var monthly = hours[0];
    var annual = hours[1];
    var quad = quadrant(monthly, level, blk.length > 0);
    return {
      risk_level: level,
      risk_rules: riskRules,
      departments: departments,
      pending: pending,
      blockers: blk,
      checklist: chk,
      monthly_hours: monthly,
      annual_hours: annual,
      quadrant: quad,
    };
  }

  return {
    REQUIRED_FIELDS: REQUIRED_FIELDS,
    RISK_FIELDS: RISK_FIELDS,
    missing_fields: missing_fields,
    assess_risk: assess_risk,
    required_departments: required_departments,
    blockers: blockers,
    checklist: checklist,
    benefit_hours: benefit_hours,
    quadrant: quadrant,
    evaluate: evaluate,
  };
});
