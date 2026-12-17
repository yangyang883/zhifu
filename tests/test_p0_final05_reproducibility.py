"""FINAL-05 风险五：干净克隆的可复现性。

断言数据库与正式培养方案可由已跟踪的初始化机制在临时目录重建，测试夹具不
引用开发者本机数据库，README 启动入口与依赖声明保持可用。
"""
import sqlite3
from pathlib import Path

from backend.app.business_http import app, initialize_dev

ROOT = Path(__file__).resolve().parents[1]


def test_database_and_15_curricula_rebuild_in_a_clean_tmp_dir(tmp_path):
    path = tmp_path / "fresh.sqlite"
    initialize_dev(path, phase2=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT curriculum_id,cohort FROM curricula").fetchall()
        assert len(rows) == 15
        assert {r["cohort"] for r in rows} == {2024, 2025}
        assert con.execute("SELECT 1 FROM sqlite_master WHERE name='hint_settings'").fetchone()
        assert con.execute("SELECT count(*) FROM official_catalog_bindings").fetchone()[0] > 0
    finally:
        con.close()


def test_test_sources_do_not_reference_untracked_local_databases():
    offenders = [p.name for p in (ROOT / "tests").glob("test_*.py")
                 if p.name != Path(__file__).name
                 and "demo-test.sqlite" in p.read_text(encoding="utf-8")]
    assert offenders == []


def test_readme_startup_entry_is_importable():
    assert any(getattr(route, "path", "") == "/health" for route in app.routes)
    assert callable(initialize_dev)
    assert (ROOT / "frontend" / "package-lock.json").is_file()


def test_lockfile_uses_official_registry_for_reproducible_npm_ci():
    import json
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    resolved = [item["resolved"] for item in lock["packages"].values() if item.get("resolved")]
    assert resolved
    assert all(url.startswith("https://registry.npmjs.org/") for url in resolved)


def test_declared_dependencies_cover_startup_imports():
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    for package in ("fastapi", "pydantic", "uvicorn", "httpx"):
        assert package in requirements
    assert ".env" in (ROOT / ".gitignore").read_text(encoding="utf-8")
