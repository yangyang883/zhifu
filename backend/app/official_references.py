"""Reviewed school policy references for consultation; never input to CreditAudit."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlparse

from .db.migration_runner import apply_migration
from .db.transactions import transaction

ROOT = Path(__file__).resolve().parents[2] / "data" / "official_round2"


@lru_cache(maxsize=2)
def pdf_sections(filename, expected_hash):
    import pymupdf

    path = ROOT / filename
    if sha256(path.read_bytes()).hexdigest() != expected_hash:
        raise ValueError("Round 2 original checksum mismatch")
    with pymupdf.open(path) as pdf:
        return [
            {"locator": f"第 {page.number + 1} 页", "excerpt": " ".join(page.get_text().split())}
            for page in pdf
        ]


def seed_official_references(db):
    apply_migration(db, 11, "official_consultation_references", """
        CREATE TABLE official_reference_sources (
            url TEXT PRIMARY KEY,
            source_id TEXT UNIQUE NOT NULL,
            metadata TEXT NOT NULL,
            sections TEXT NOT NULL
        );
    """)
    manifest = json.loads((ROOT / "source_manifest.json").read_bytes())
    reviewed = json.loads((ROOT / "reviewed_notes.json").read_bytes())
    rows = []
    for row in manifest:
        url = urlparse(row["source_url"])
        university = (url.hostname or "").endswith(".uibe.edu.cn")
        admissions_index = url.hostname == "yz.chsi.com.cn" and row["collection_status"] == "SEARCH_INDEX_ONLY"
        if url.scheme != "https" or not (university or admissions_index):
            raise ValueError("Round 2 source must use an approved institutional URL")
        if row["rule_activation"] != "NOT_APPROVED":
            raise ValueError("Only consultation references belong in this import")
        sections = reviewed.get(row["source_id"], [])
        if row["collection_status"] == "LOCAL_ORIGINAL":
            originals = pdf_sections(row["local_file"], row["sha256"])
            sections = [section | {"fulltext": originals[int(section["locator"].split()[1]) - 1]["excerpt"]}
                        for section in sections]
        rows.append((row["source_url"], row["source_id"], json.dumps(row, ensure_ascii=False),
                     json.dumps(sections, ensure_ascii=False)))
    with transaction(db, immediate=True):
        db.executemany("""
            INSERT INTO official_reference_sources(url, source_id, metadata, sections) VALUES (?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET source_id=excluded.source_id, metadata=excluded.metadata,
                                          sections=excluded.sections
            WHERE metadata != excluded.metadata OR sections != excluded.sections
        """, rows)


def policy_rows(db, cohort):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'official_reference_sources'").fetchone() is None:
        return []
    matches = []
    for metadata, sections in db.execute("SELECT metadata, sections FROM official_reference_sources ORDER BY source_id"):
        row = json.loads(metadata)
        sections = json.loads(sections)
        base = {
            "title": row["title"], "url": row["source_url"], "version": row["version"],
            "scope": row["applicable_scope"], "limitation": row["limitations"],
        }
        scope_location = next((item["locator"] for item in sections if item.get("scope_evidence")), None)
        if scope_location:
            base["scope_location"] = scope_location
        base["search_topics"] = {
            "A01": "学位 学位资格 现行性",
            "A02": "学籍 学分管理 注册 休学 复学 转专业",
            "A03": "学生规定 学生管理 学籍",
            "A04": "综测 综合素质评价 学院实施细则",
            "A05": "综测 综合素质评价",
            "A06": "考试 论文 毕业论文 考试管理",
            "A07": "保研 推免 推荐免试",
            "B03": "人工智能素养 AI通识",
        }.get(row["source_id"], "")
        if not sections:
            matches.append(base | {"status": "仅来源索引，正文未核验"})
        for section in sections:
            if section.get("cohort", cohort) != cohort or cohort < section.get("min_cohort", cohort):
                continue
            status = ("历史原件，现行性待核验" if row["collection_status"] == "LOCAL_ORIGINAL"
                      else "已核阅网页摘要，按所示版本和用途参考")
            matches.append(base | {"status": status, **section})
    return matches
