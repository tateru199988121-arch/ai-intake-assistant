"""虛構內規的關鍵字檢索（docs/需求.md K1–K3、K7）。"""

from collections import Counter
from dataclasses import dataclass
import math
from pathlib import Path
import re

_SECTION_RE = re.compile(
    r"^## (\S+)\s+([^\n]+)\n(.*?)(?=^## |\Z)",
    re.MULTILINE | re.DOTALL,
)
_SEGMENT_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]+")
_SYNONYMS_PATH = Path(__file__).resolve().parents[1] / "knowledge" / "synonyms.md"

_BM25_K1 = 1.5
_BM25_B = 0.75
_TITLE_BOOST = 2
_MIN_SCORE = 0.25


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    text: str


def load_sections(path: str | Path) -> list[Section]:
    content = Path(path).read_text(encoding="utf-8")
    sections: list[Section] = []
    for match in _SECTION_RE.finditer(content):
        sid = match.group(1).strip()
        title = match.group(2).strip()
        text = match.group(3).strip()
        sections.append(Section(id=sid, title=title, text=text))
    return sections


def _load_synonyms(path: Path = _SYNONYMS_PATH) -> list[tuple[str, str]]:
    if not path.is_file():
        return []
    pairs: list[tuple[str, str]] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        source, target = line.split("=", 1)
        source = source.strip()
        target = target.strip()
        if source and target:
            pairs.append((source, target))
    return pairs


def _expand_query(query: str, synonyms: list[tuple[str, str]]) -> str:
    extras = [target for source, target in synonyms if source in query]
    if not extras:
        return query
    return query + " " + " ".join(extras)


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for seg in _SEGMENT_RE.findall(text.lower()):
        if seg[0].isascii():
            tokens.append(seg)
        elif len(seg) >= 2:
            for i in range(len(seg) - 1):
                tokens.append(seg[i : i + 2])
    return tokens


def _doc_tokens(section: Section) -> list[str]:
    id_tokens = _tokenize(section.id)
    title_tokens = _tokenize(section.title)
    body_tokens = _tokenize(section.text)
    return id_tokens + title_tokens * _TITLE_BOOST + body_tokens


def search(
    query: str,
    sections: list[Section],
    k: int = 3,
) -> list[tuple[Section, float]]:
    if k <= 0 or not sections or not isinstance(query, str):
        return []

    expanded_query = _expand_query(query, _load_synonyms())
    query_tokens = _tokenize(expanded_query)
    if not query_tokens:
        return []

    doc_token_lists = [_doc_tokens(section) for section in sections]
    doc_freqs: Counter[str] = Counter()
    doc_term_counts: list[Counter[str]] = []
    for tokens in doc_token_lists:
        counts = Counter(tokens)
        doc_term_counts.append(counts)
        for term in counts:
            doc_freqs[term] += 1

    num_docs = len(sections)
    total_len = sum(len(tokens) for tokens in doc_token_lists)
    avgdl = total_len / num_docs if total_len > 0 else 1.0

    query_term_counts = Counter(query_tokens)
    scored: list[tuple[float, int, Section]] = []

    for idx, section in enumerate(sections):
        tf_map = doc_term_counts[idx]
        doc_len = len(doc_token_lists[idx])
        score = 0.0
        for term, qtf in query_term_counts.items():
            tf = tf_map.get(term, 0)
            if tf == 0:
                continue
            df = doc_freqs[term]
            idf = math.log(1.0 + (num_docs - df + 0.5) / (df + 0.5))
            denom = tf + _BM25_K1 * (1.0 - _BM25_B + _BM25_B * doc_len / avgdl)
            score += qtf * idf * (tf * (_BM25_K1 + 1.0)) / denom

        if score >= _MIN_SCORE:
            scored.append((score, idx, section))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [(section, float(score)) for score, _, section in scored[:k]]
