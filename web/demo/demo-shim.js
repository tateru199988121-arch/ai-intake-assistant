/* 展示版 API 攔截與橫幅（對應 docs/需求.md S3、S5）。 */
(function (factory) {
  "use strict";
  var isCommonJS = typeof module !== "undefined" && module.exports && typeof require === "function";
  var sessionMod = isCommonJS
    ? require("./session.js")
    : (typeof window !== "undefined" ? window.DemoSession : null);
  var retrievalMod = isCommonJS
    ? require("./retrieval.js")
    : (typeof window !== "undefined" ? window.DemoRetrieval : null);

  var api = factory(sessionMod, retrievalMod);

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (typeof window !== "undefined" && window) {
    window.DemoShim = api;
    if (!isCommonJS) {
      api.install({
        window: window,
        fetch: typeof window.fetch === "function" ? window.fetch.bind(window) : window.fetch,
        data: window.DemoData || {},
      });
    }
  }
})(function (sessionMod, retrievalMod) {
  "use strict";

  var BANNER = "展示版・在瀏覽器內以離線模式運算，沒有 AI 參與";
  var AI_ERROR = "網頁展示版不含 AI 功能，請依 README 在本機設定 AI 後使用";
  var MAX_BODY_BYTES = 100 * 1024;
  var MAX_TITLE_CHARS = 200;
  var MAX_PAIN_CHARS = 2000;

  function jsonResponse(status, payload) {
    var serialized = JSON.stringify(payload);
    return {
      status: status,
      ok: status >= 200 && status < 300,
      headers: {
        get: function (name) {
          if (String(name).toLowerCase() === "content-type") {
            return "application/json; charset=utf-8";
          }
          return null;
        },
      },
      json: async function () {
        return JSON.parse(serialized);
      },
      text: async function () {
        return serialized;
      },
    };
  }

  function resolveApiPath(input, win) {
    var rawUrl = null;
    if (typeof input === "string") {
      rawUrl = input;
    } else if (input && typeof input.url === "string") {
      rawUrl = input.url;
    }
    if (rawUrl === null) {
      return null;
    }

    if (rawUrl.indexOf("/api/") === 0) {
      var hashIdx = rawUrl.indexOf("#");
      var noHash = hashIdx === -1 ? rawUrl : rawUrl.slice(0, hashIdx);
      var queryIdx = noHash.indexOf("?");
      return queryIdx === -1 ? noHash : noHash.slice(0, queryIdx);
    }

    if (/^https?:\/\//i.test(rawUrl) && typeof URL === "function") {
      try {
        var parsed = new URL(rawUrl);
        if (
          win &&
          win.location &&
          parsed.origin === win.location.origin &&
          parsed.pathname.indexOf("/api/") === 0
        ) {
          return parsed.pathname;
        }
      } catch (_err) {
        return null;
      }
    }

    return null;
  }

  function parseJsonBody(init) {
    var raw = init && init.body !== undefined ? init.body : "";
    if (raw === null || raw === undefined) {
      raw = "";
    } else if (typeof raw !== "string") {
      raw = String(raw);
    }

    if (typeof TextEncoder === "function") {
      if (new TextEncoder().encode(raw).length > MAX_BODY_BYTES) {
        return { ok: false, status: 413, error: "請求內容超過上限（100KB）" };
      }
    } else if (raw.length > MAX_BODY_BYTES) {
      return { ok: false, status: 413, error: "請求內容超過上限（100KB）" };
    }

    var parsed;
    try {
      parsed = JSON.parse(raw);
    } catch (_err) {
      return { ok: false, status: 400, error: "請求內容必須為合法的 UTF-8 JSON" };
    }

    if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
      return { ok: false, status: 400, error: "請求內容必須為 JSON 物件" };
    }
    return { ok: true, body: parsed };
  }

  function qaAnswerOffline(question, sections, retrieval) {
    var hits = retrieval.search(question, sections, 3);
    if (!hits || hits.length === 0) {
      return {
        answer: "在現有虛構內規中查不到與此問題相關的條文。",
        citations: [],
        source: "none",
        warnings: [],
      };
    }

    var lines = [];
    var citations = [];
    for (var i = 0; i < hits.length; i += 1) {
      var section = hits[i][0];
      lines.push(section.id + " " + section.title + "：" + section.text);
      citations.push({
        id: section.id,
        title: section.title,
        text: section.text,
      });
    }

    return {
      answer: lines.join("\n"),
      citations: citations,
      source: "extract",
      warnings: [],
    };
  }

  function ensureBanner(doc) {
    if (!doc || typeof doc.getElementById !== "function" || typeof doc.createElement !== "function") {
      return;
    }

    function attach() {
      var existing = doc.getElementById("demo-banner");
      if (existing) {
        existing.textContent = BANNER;
        existing.hidden = false;
        return;
      }
      if (!doc.body) {
        return;
      }
      var banner = doc.createElement("div");
      banner.id = "demo-banner";
      banner.className = "demo-banner no-print";
      banner.hidden = false;
      banner.setAttribute("role", "status");
      banner.textContent = BANNER;

      if (banner.style) {
        banner.style.backgroundColor = "#14263c";
        banner.style.color = "#f8fafc";
        banner.style.borderBottom = "1px solid #0f172a";
        banner.style.padding = "8px 18px";
        banner.style.fontSize = "13px";
        banner.style.fontWeight = "600";
        banner.style.lineHeight = "1.45";
        banner.style.textAlign = "center";
        banner.style.letterSpacing = "0.02em";
        banner.style.position = "relative";
      }

      if (typeof doc.body.prepend === "function") {
        doc.body.prepend(banner);
      } else if (typeof doc.body.appendChild === "function") {
        doc.body.appendChild(banner);
      }
    }

    if (doc.body) {
      attach();
    } else if (typeof doc.addEventListener === "function") {
      doc.addEventListener("DOMContentLoaded", attach);
    }
  }

  function install(options) {
    var opts = options || {};
    var win = opts.window || (typeof window !== "undefined" ? window : null);
    if (!win) {
      throw new Error("install 需要提供 window 物件");
    }

    var originalFetch = opts.fetch !== undefined ? opts.fetch : win.fetch;
    var data = opts.data || win.DemoData || {};
    var sections = Array.isArray(data.sections) ? data.sections : [];
    var interviewSample = data.interview_sample || null;

    var activeSessionMod = sessionMod || win.DemoSession;
    var activeRetrievalMod = retrievalMod || win.DemoRetrieval;

    var sessions = new Map();
    var idCounter = 0;

    function nextSessionId() {
      idCounter += 1;
      return "demo-" + String(idCounter) + "-" + Math.random().toString(16).slice(2, 10);
    }

    async function handleApi(pathname, method, init) {
      var parts = pathname.split("/").filter(Boolean);

      if (method === "GET") {
        if (
          parts.length === 3 &&
          parts[0] === "api" &&
          parts[1] === "interview" &&
          parts[2] === "sample"
        ) {
          return jsonResponse(200, interviewSample);
        }

        if (
          parts.length === 4 &&
          parts[0] === "api" &&
          parts[1] === "sessions" &&
          parts[3] === "report"
        ) {
          var reportSessionId = decodeURIComponent(parts[2]);
          var reportSession = sessions.get(reportSessionId);
          if (!reportSession) {
            return jsonResponse(404, { error: "找不到評估工作階段" });
          }
          try {
            return jsonResponse(200, reportSession.report());
          } catch (err) {
            return jsonResponse(400, { error: err && err.message ? err.message : "產生報告時發生錯誤" });
          }
        }

        return jsonResponse(404, { error: "找不到 API 路徑" });
      }

      if (method === "POST") {
        if (parts.length === 2 && parts[0] === "api" && parts[1] === "interview") {
          return jsonResponse(400, { error: AI_ERROR });
        }

        if (
          parts.length === 4 &&
          parts[0] === "api" &&
          parts[1] === "sessions" &&
          parts[3] === "message"
        ) {
          var msgSessionId = decodeURIComponent(parts[2]);
          if (!sessions.has(msgSessionId)) {
            return jsonResponse(404, { error: "找不到評估工作階段" });
          }
          return jsonResponse(400, { error: AI_ERROR });
        }

        if (parts.length === 2 && parts[0] === "api" && parts[1] === "ask") {
          var askParsed = parseJsonBody(init);
          if (!askParsed.ok) {
            return jsonResponse(askParsed.status, { error: askParsed.error });
          }
          var question = askParsed.body.question;
          if (
            typeof question !== "string" ||
            question.length < 1 ||
            question.length > 500 ||
            !question.trim()
          ) {
            return jsonResponse(400, { error: "請提供 1 至 500 字的問題（question）" });
          }
          return jsonResponse(200, qaAnswerOffline(question, sections, activeRetrievalMod));
        }

        if (parts.length === 2 && parts[0] === "api" && parts[1] === "sessions") {
          var createParsed = parseJsonBody(init);
          if (!createParsed.ok) {
            return jsonResponse(createParsed.status, { error: createParsed.error });
          }
          var title = createParsed.body.title;
          var pain = createParsed.body.pain;
          if (
            typeof title !== "string" ||
            typeof pain !== "string" ||
            !title.trim() ||
            !pain.trim()
          ) {
            return jsonResponse(400, { error: "請提供非空的需求標題（title）與痛點說明（pain）" });
          }
          if (title.length > MAX_TITLE_CHARS) {
            return jsonResponse(400, {
              error: "需求標題（title）不可超過 " + MAX_TITLE_CHARS + " 字",
            });
          }
          if (pain.length > MAX_PAIN_CHARS) {
            return jsonResponse(400, {
              error: "痛點說明（pain）不可超過 " + MAX_PAIN_CHARS + " 字",
            });
          }
          try {
            var created = new activeSessionMod.Session(title.trim(), pain.trim());
            var createdState = created.state();
            var sid = nextSessionId();
            sessions.set(sid, created);
            return jsonResponse(200, Object.assign({ id: sid }, createdState));
          } catch (err) {
            return jsonResponse(400, { error: err && err.message ? err.message : "建立評估工作階段失敗" });
          }
        }

        if (
          parts.length === 4 &&
          parts[0] === "api" &&
          parts[1] === "sessions" &&
          parts[3] === "answer"
        ) {
          var ansSessionId = decodeURIComponent(parts[2]);
          var ansSession = sessions.get(ansSessionId);
          if (!ansSession) {
            return jsonResponse(404, { error: "找不到評估工作階段" });
          }
          var ansParsed = parseJsonBody(init);
          if (!ansParsed.ok) {
            return jsonResponse(ansParsed.status, { error: ansParsed.error });
          }
          var field = ansParsed.body.field;
          if (
            typeof field !== "string" ||
            !field.trim() ||
            !Object.prototype.hasOwnProperty.call(ansParsed.body, "value")
          ) {
            return jsonResponse(400, { error: "請提供欄位名稱（field）與數值（value）" });
          }
          try {
            ansSession.answer(field, ansParsed.body.value);
            return jsonResponse(200, ansSession.state());
          } catch (err) {
            return jsonResponse(400, { error: err && err.message ? err.message : "更新回答失敗" });
          }
        }

        return jsonResponse(404, { error: "找不到 API 路徑" });
      }

      return jsonResponse(404, { error: "找不到 API 路徑" });
    }

    function demoFetch(input, init) {
      var pathname = resolveApiPath(input, win);
      if (pathname === null) {
        if (typeof originalFetch === "function") {
          return originalFetch.apply(win, arguments);
        }
        return Promise.reject(new Error("原始 fetch 不可用"));
      }
      var method =
        init && init.method
          ? String(init.method)
          : input && input.method
          ? String(input.method)
          : "GET";
      return handleApi(pathname, method.toUpperCase(), init);
    }

    win.fetch = demoFetch;
    ensureBanner(win.document);
    return demoFetch;
  }

  return {
    BANNER: BANNER,
    AI_ERROR: AI_ERROR,
    install: install,
  };
});
