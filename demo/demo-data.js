/* 建置時自 knowledge/policies.md 與 agent.interview.sample() 產生（S1）。 */
(function () {
  "use strict";
  var data = {
  "sections": [
    {
      "id": "P01",
      "title": "業務與資訊會簽",
      "text": "任何 AI 需求提案，提案的業務單位與資訊單位一律會簽。業務單位負責確認痛點與效益假設，資訊單位負責確認技術可行性。"
    },
    {
      "id": "P02",
      "title": "資安會簽",
      "text": "資料要送到外部雲端模型、需要串接既有系統，或涉及個人資料、聯徵資料、營業秘密時，必須會簽資安單位。"
    },
    {
      "id": "P03",
      "title": "法遵會簽",
      "text": "涉及個人資料或聯徵資料，或 AI 產出會直接面向客戶時，必須會簽法令遵循單位，確認蒐集與利用目的是否允許。"
    },
    {
      "id": "P04",
      "title": "風險管理會簽",
      "text": "經評估為高風險的提案，須加簽風險管理單位。"
    },
    {
      "id": "P05",
      "title": "聯徵資料限制",
      "text": "聯徵資料不得送往外部雲端模型。提案若有此情形一律阻擋，需改用內部模型環境或移除聯徵資料後重新評估。"
    },
    {
      "id": "P06",
      "title": "個人資料去識別化",
      "text": "使用個人資料前須先去識別化，僅保留完成任務所需的最少欄位。"
    },
    {
      "id": "P07",
      "title": "人工覆核",
      "text": "AI 負責起草或執行動作，或產出會給客戶看時，必須由人員覆核後才能生效。"
    },
    {
      "id": "P08",
      "title": "稽核紀錄",
      "text": "所有 AI 應用都要留存稽核紀錄，包含使用者、時間、輸入摘要與產出。"
    },
    {
      "id": "P09",
      "title": "供應商資料保存",
      "text": "使用外部雲端模型前，須確認供應商的資料保存期限、是否用於訓練模型，以及刪除方式。"
    },
    {
      "id": "P10",
      "title": "權限控管",
      "text": "串接既有系統或處理個人資料時，須依職務限制可存取的資料範圍。"
    }
  ],
  "interview_sample": {
    "transcript": "# 虛構訪談紀錄（示範用，非真實人物或機構）\n\n受訪單位：法金授信作業科\n\n問：平常最花時間的是什麼？\n答：財報登打。客戶的財務報表要一欄一欄打進授信系統，每月大約 200 件，每件要 30 分鐘。公司把客戶財報當營業秘密管理。\n問：希望 AI 做到什麼程度？\n答：先幫忙把欄位填好草稿，人再檢查，大概能省 50% 時間。資料只能留在行內，不能送外部雲端。填好的資料要寫回授信系統，不會直接給客戶看。\n\n問：還有其他的嗎？\n答：寫初審意見也很累。要整理負責人的個人資料和聯徵查詢結果，每月 120 件，每件 45 分鐘。\n問：期待是什麼？\n答：想用外部雲端模型起草初審意見，人再修改，估計省 40% 時間。需要串接授信系統取資料，意見只給內部看，不給客戶。\n\n問：查規定方便嗎？\n答：不方便。查內部授信規章每次要翻 10 分鐘，次數很多但沒有統計過。\n答：希望有個助理提供相關條文建議，大概省 60% 時間。只用內部一般資料，在行內環境跑，不送外部雲端，不串接系統，也不面向客戶。\n\n問：最後一個？\n答：拜訪客戶前要看公開的產業新聞，每月 80 次，每次 15 分鐘。\n答：希望 AI 提供重點建議，可以省 50% 時間。只用公開資料，用行內的模型就好，不送外部雲端，不串接系統，內容只給我們自己看，不給客戶。\n",
    "result": {
      "source": "sample",
      "warnings": [],
      "candidates": [
        {
          "title": "財報登打",
          "pain": "客戶財報需逐欄登打授信系統",
          "scenario": "在行內草擬財報欄位，人工覆核後寫回授信系統",
          "quote": "客戶的財務報表要一欄一欄打進授信系統，每月大約 200 件，每件要 30 分鐘。",
          "facts": {
            "department": "法金授信作業科",
            "monthly_cases": 200,
            "minutes_per_case": 30.0,
            "expected_saving_ratio": 0.5,
            "data_types": [
              "trade_secret"
            ],
            "external_model": false,
            "ai_action": "draft",
            "customer_facing": false,
            "system_integration": true
          },
          "evidence": {
            "department": "受訪單位：法金授信作業科",
            "monthly_cases": "每月大約 200 件",
            "minutes_per_case": "每件要 30 分鐘",
            "expected_saving_ratio": "大概能省 50% 時間",
            "data_types": "公司把客戶財報當營業秘密管理",
            "external_model": "資料只能留在行內，不能送外部雲端",
            "ai_action": "先幫忙把欄位填好草稿，人再檢查",
            "customer_facing": "不會直接給客戶看",
            "system_integration": "填好的資料要寫回授信系統"
          },
          "evaluation": {
            "risk_level": "medium",
            "risk_rules": [
              "M1",
              "M3"
            ],
            "departments": [
              "業務",
              "資訊",
              "資安"
            ],
            "pending": [],
            "blockers": [],
            "checklist": [
              "C3",
              "C4",
              "C6"
            ],
            "monthly_hours": 50.0,
            "annual_hours": 600.0,
            "quadrant": "優先試點"
          },
          "followups": [],
          "rank": 1
        },
        {
          "title": "公開產業新聞整理",
          "pain": "拜訪前需閱讀產業新聞",
          "scenario": "用行內模型整理公開新聞重點，供內部參考",
          "quote": "拜訪客戶前要看公開的產業新聞，每月 80 次，每次 15 分鐘。",
          "facts": {
            "department": "法金授信作業科",
            "monthly_cases": 80,
            "minutes_per_case": 15.0,
            "expected_saving_ratio": 0.5,
            "data_types": [
              "public"
            ],
            "external_model": false,
            "ai_action": "suggest",
            "customer_facing": false,
            "system_integration": false
          },
          "evidence": {
            "department": "受訪單位：法金授信作業科",
            "monthly_cases": "每月 80 次",
            "minutes_per_case": "每次 15 分鐘",
            "expected_saving_ratio": "可以省 50% 時間",
            "data_types": "只用公開資料",
            "external_model": "用行內的模型就好，不送外部雲端",
            "ai_action": "希望 AI 提供重點建議",
            "customer_facing": "內容只給我們自己看，不給客戶",
            "system_integration": "不串接系統"
          },
          "evaluation": {
            "risk_level": "low",
            "risk_rules": [],
            "departments": [
              "業務",
              "資訊"
            ],
            "pending": [],
            "blockers": [],
            "checklist": [
              "C4"
            ],
            "monthly_hours": 10.0,
            "annual_hours": 120.0,
            "quadrant": "小型快贏"
          },
          "followups": [],
          "rank": 2
        },
        {
          "title": "初審意見起草",
          "pain": "整理個資及聯徵結果、撰寫初審意見耗時",
          "scenario": "外部模型起草初審意見，由人員修改，串接系統取資料",
          "quote": "要整理負責人的個人資料和聯徵查詢結果，每月 120 件，每件 45 分鐘。",
          "facts": {
            "department": "法金授信作業科",
            "monthly_cases": 120,
            "minutes_per_case": 45.0,
            "expected_saving_ratio": 0.4,
            "data_types": [
              "personal",
              "credit_bureau"
            ],
            "external_model": true,
            "ai_action": "draft",
            "customer_facing": false,
            "system_integration": true
          },
          "evidence": {
            "department": "受訪單位：法金授信作業科",
            "monthly_cases": "每月 120 件",
            "minutes_per_case": "每件 45 分鐘",
            "expected_saving_ratio": "估計省 40% 時間",
            "data_types": "要整理負責人的個人資料和聯徵查詢結果",
            "external_model": "想用外部雲端模型起草初審意見",
            "ai_action": "起草初審意見，人再修改",
            "customer_facing": "意見只給內部看，不給客戶",
            "system_integration": "需要串接授信系統取資料"
          },
          "evaluation": {
            "risk_level": "high",
            "risk_rules": [
              "H1",
              "H2",
              "M1",
              "M2",
              "M3"
            ],
            "departments": [
              "業務",
              "資訊",
              "資安",
              "法遵",
              "風險管理"
            ],
            "pending": [],
            "blockers": [
              "B1"
            ],
            "checklist": [
              "C1",
              "C2",
              "C3",
              "C4",
              "C5",
              "C6"
            ],
            "monthly_hours": 36.0,
            "annual_hours": 432.0,
            "quadrant": "需調整方案"
          },
          "followups": [],
          "rank": 3
        },
        {
          "title": "內部授信規章查詢",
          "pain": "翻找內部授信規章費時且未統計次數",
          "scenario": "行內助理提供授信條文建議，不串接系統",
          "quote": "查內部授信規章每次要翻 10 分鐘，次數很多但沒有統計過。",
          "facts": {
            "department": "法金授信作業科",
            "monthly_cases": null,
            "minutes_per_case": 10.0,
            "expected_saving_ratio": 0.6,
            "data_types": [
              "internal"
            ],
            "external_model": false,
            "ai_action": "suggest",
            "customer_facing": false,
            "system_integration": false
          },
          "evidence": {
            "department": "受訪單位：法金授信作業科",
            "minutes_per_case": "查內部授信規章每次要翻 10 分鐘",
            "expected_saving_ratio": "大概省 60% 時間",
            "data_types": "只用內部一般資料",
            "external_model": "在行內環境跑，不送外部雲端",
            "ai_action": "希望有個助理提供相關條文建議",
            "customer_facing": "也不面向客戶",
            "system_integration": "不串接系統"
          },
          "evaluation": {
            "risk_level": "medium",
            "risk_rules": [
              "M1"
            ],
            "departments": [
              "業務",
              "資訊"
            ],
            "pending": [],
            "blockers": [],
            "checklist": [
              "C4"
            ],
            "monthly_hours": null,
            "annual_hours": null,
            "quadrant": "資訊不足"
          },
          "followups": [
            {
              "field": "monthly_cases",
              "text": "請問這項作業目前每月大約處理多少件？（請填 0 或以上整數）"
            }
          ],
          "rank": 4
        }
      ]
    }
  }
};
  if (typeof module !== "undefined" && module.exports) {
    module.exports = data;
  }
  if (typeof window !== "undefined" && window) {
    window.DemoData = data;
  }
})();
