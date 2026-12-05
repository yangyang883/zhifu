"""The audit must reject duplicate cohort and index before opening any PDF."""
import json

import pytest

from scripts.audit_curriculum_sources import audit


def test_duplicate_source_index_is_rejected(tmp_path):
    row = dict(year=2024, index="01", title="Fixture", pdf="2024/01_fixture.pdf",
               text="text/2024/01_fixture.txt", pages=1, chars=1)
    (tmp_path / "index.json").write_text(json.dumps([row, row]), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate index entry"):
        audit(tmp_path)
