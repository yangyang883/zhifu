"""Validate isolated Playwright transcripts, independent of HTTP status and prose."""
import json
import sys
from pathlib import Path


def verify(root, case):
    turns = json.loads((root / f"{case}.json").read_text(encoding="utf8"))
    profile, = [t for t in turns if "records" in t]
    recorded = {r["code"] for r in profile["records"]}
    assert len(recorded) == 2 and all(r["source_type"] == "USER_DECLARED" for r in profile["records"])
    cards = [t["cards"] for t in turns if t.get("cards")]
    audit, = [c["credit_audit"] for c in cards if c.get("credit_audit")]
    assert audit["personal_credits"] == profile["diagnosis"] and not audit["simulated"]
    first, second = [[r["course"]["code"] for r in c["recommend_courses"]["recommendations"]]
                     for c in cards if c.get("recommend_courses")]
    assert first and second and first != second and not recorded.intersection(first + second)
    old, new = [t["saved"] for t in turns if t.get("saved")]
    assert old["goal"] != new["goal"] and len(old["stages"]) >= 2 and len(new["stages"]) >= 2
    recalled, = [c["saved_pathway"] for c in cards if c.get("saved_pathway")]
    assert recalled["goal"] == old["goal"] and recalled["stages"] == old["stages"]
    pref, = [t["preference"] for t in turns if t.get("confirmed")]
    planned, = [t for t in turns if t.get("planning")]
    best = planned["planning"][0]
    assert "plan_semester: ok" in planned["cards"]["tools"]
    assert not any(recorded.intersection(p["codes"]) for p in planned["planning"])
    assert pref == best["credits"] and best["unknown"]
    overlap = set(best["codes"]).intersection(planned["cards"]["goal_courses"])
    assert overlap
    print(case, profile["diagnosis"], first, second, pref, sorted(overlap))


if __name__ == "__main__":
    for label in "ABC":
        verify(Path(sys.argv[1]), label)
