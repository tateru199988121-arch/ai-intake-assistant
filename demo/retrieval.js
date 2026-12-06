/* 虛構內規關鍵字檢索（移植自 core/retrieval.py，內建 knowledge/synonyms.md；對應 docs/需求.md K1–K3、K7、S2）。 */
(function (factory) {
  "use strict";
  var api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (typeof window !== "undefined" && window) {
    window.DemoRetrieval = api;
  }
})(function () {
  "use strict";

  var SEGMENT_RE = /[a-z0-9]+|[\u4e00-\u9fff]+/g;
  var BM25_K1 = 1.5;
  var BM25_B = 0.75;
  var TITLE_BOOST = 2;
  var MIN_SCORE = 0.25;

  /* 內建自 knowledge/synonyms.md，執行時不讀檔、不發出網路請求。 */
  var SYNONYMS = Object.freeze([
    Object.freeze(["個資", "個人資料"]),
    Object.freeze(["部門", "單位"]),
    Object.freeze(["徵信資料", "聯徵資料"]),
  ]);

  function expandQuery(query, synonyms) {
    var extras = [];
    for (var i = 0; i < synonyms.length; i += 1) {
      var source = synonyms[i][0];
      var target = synonyms[i][1];
      if (query.indexOf(source) !== -1) {
        extras.push(target);
      }
    }
    if (extras.length === 0) {
      return query;
    }
    return query + " " + extras.join(" ");
  }

  function tokenize(text) {
    var tokens = [];
    var lower = String(text).toLowerCase();
    var matches = lower.match(SEGMENT_RE);
    if (!matches) {
      return tokens;
    }
    for (var i = 0; i < matches.length; i += 1) {
      var seg = matches[i];
      if (seg.charCodeAt(0) < 128) {
        tokens.push(seg);
      } else if (seg.length >= 2) {
        for (var j = 0; j < seg.length - 1; j += 1) {
          tokens.push(seg.slice(j, j + 2));
        }
      }
    }
    return tokens;
  }

  function docTokens(section) {
    var idTokens = tokenize(section.id);
    var titleTokens = tokenize(section.title);
    var bodyTokens = tokenize(section.text);
    var all = idTokens.slice();
    for (var b = 0; b < TITLE_BOOST; b += 1) {
      for (var t = 0; t < titleTokens.length; t += 1) {
        all.push(titleTokens[t]);
      }
    }
    for (var k = 0; k < bodyTokens.length; k += 1) {
      all.push(bodyTokens[k]);
    }
    return all;
  }

  function countTerms(tokens) {
    var map = new Map();
    for (var i = 0; i < tokens.length; i += 1) {
      var term = tokens[i];
      map.set(term, (map.get(term) || 0) + 1);
    }
    return map;
  }

  function search(query, sections, k) {
    var limit = k === undefined ? 3 : k;
    if (
      limit <= 0 ||
      !Array.isArray(sections) ||
      sections.length === 0 ||
      typeof query !== "string"
    ) {
      return [];
    }

    var expandedQuery = expandQuery(query, SYNONYMS);
    var queryTokens = tokenize(expandedQuery);
    if (queryTokens.length === 0) {
      return [];
    }

    var docTokenLists = [];
    var docFreqs = new Map();
    var docTermCounts = [];
    var totalLen = 0;

    for (var i = 0; i < sections.length; i += 1) {
      var tokens = docTokens(sections[i]);
      docTokenLists.push(tokens);
      totalLen += tokens.length;
      var counts = countTerms(tokens);
      docTermCounts.push(counts);
      counts.forEach(function (_count, term) {
        docFreqs.set(term, (docFreqs.get(term) || 0) + 1);
      });
    }

    var numDocs = sections.length;
    var avgdl = totalLen > 0 ? totalLen / numDocs : 1.0;
    var queryTermCounts = countTerms(queryTokens);
    var scored = [];

    for (var idx = 0; idx < sections.length; idx += 1) {
      var tfMap = docTermCounts[idx];
      var docLen = docTokenLists[idx].length;
      var score = 0.0;

      queryTermCounts.forEach(function (qtf, term) {
        var tf = tfMap.get(term) || 0;
        if (tf === 0) {
          return;
        }
        var df = docFreqs.get(term);
        var idf = Math.log(1.0 + (numDocs - df + 0.5) / (df + 0.5));
        var denom = tf + BM25_K1 * (1.0 - BM25_B + (BM25_B * docLen) / avgdl);
        score += (qtf * idf * (tf * (BM25_K1 + 1.0))) / denom;
      });

      if (score >= MIN_SCORE) {
        scored.push([score, idx, sections[idx]]);
      }
    }

    scored.sort(function (a, b) {
      if (b[0] !== a[0]) {
        return b[0] - a[0];
      }
      return a[1] - b[1];
    });

    var top = scored.slice(0, limit);
    var results = [];
    for (var r = 0; r < top.length; r += 1) {
      var sec = top[r][2];
      results.push([
        { id: sec.id, title: sec.title, text: sec.text },
        top[r][0],
      ]);
    }
    return results;
  }

  return {
    SYNONYMS: SYNONYMS,
    search: search,
  };
});
