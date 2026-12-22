"""AI-09 的檢索快取驗收。"""

from pathlib import Path

from core import retrieval


def test_ai09_search_reuses_synonyms_and_index(monkeypatch):
    """相同語料的查詢應重用讀檔與索引，語料更新則應重新索引。"""
    sections = [retrieval.Section("AI09", "Alpha", "original")]
    read_text = Path.read_text
    doc_tokens = retrieval._doc_tokens
    reads = []
    indexed = []

    def track_read(path, *args, **kwargs):
        if path == retrieval._SYNONYMS_PATH:
            reads.append(path)
        return read_text(path, *args, **kwargs)

    def track_index(section):
        indexed.append(section)
        return doc_tokens(section)

    monkeypatch.setattr(Path, "read_text", track_read)
    monkeypatch.setattr(retrieval, "_doc_tokens", track_index)
    first = retrieval.search("original", sections)
    assert first
    assert retrieval.search("original", list(sections)) == first
    assert len(reads) <= 1
    assert indexed == sections

    sections[0] = retrieval.Section("AI09", "Alpha", "replacement")
    assert retrieval.search("original", sections) == []
    assert retrieval.search("replacement", sections)[0][0] is sections[0]
    assert indexed[-1] == sections[0]
    assert len(indexed) == 2


def test_ai09_search_refreshes_changed_synonyms(tmp_path, monkeypatch):
    """同義詞新增、更新或移除時，下次查詢即應採用目前內容。"""
    path = tmp_path / "synonyms.md"
    monkeypatch.setattr(retrieval, "_SYNONYMS_PATH", path)
    section = retrieval.Section("AI09", "Alpha", "shortreplacement")
    sections = [section]
    assert retrieval.search("uniquealias", sections) == []

    path.write_text("uniquealias=shortreplacement\n", encoding="utf-8")
    assert retrieval.search("uniquealias", sections)[0][0] is section
    path.write_text("uniquealias=none\n", encoding="utf-8")
    assert retrieval.search("uniquealias", sections) == []
    path.unlink()
    assert retrieval.search("uniquealias", sections) == []
