"""Summarize synthetic browser runs; no independent scoring or extrapolation."""
import json
import math
from pathlib import Path


def summarize(root):
    elapsed, first, cases = [], [], {}
    calls = tools = failures = missing = 0
    for label in "ABC":
        log = json.loads((root / (label+".json")).read_text(encoding="utf8"))
        rows = [t for t in log if "timing" in t]
        plans, recs, audits, changes = [], [], [], []
        saved = [t["saved"] for t in log if t.get("saved")]
        profile = next((t for t in log if "diagnosis" in t),{})
        recovery = False
        for t in rows:
            c = t.get("cards") or {}
            if "saved_pathway" in c and saved:
                r = c["saved_pathway"]
                recovery = r["goal"] == saved[0]["goal"] and r["stages"] == saved[0]["stages"]
            first.append(t["timing"][0])
            elapsed.append(t["timing"][1])
            calls += t.get("calls") or 0
            missing += int(t.get("calls") is None)
            tools += len(c.get("tools",[]))
            failures += int("error" in t)
            if c.get("recommend_courses"):
                recs.append([i["course"]["code"] for i in c["recommend_courses"]["recommendations"]])
            if c.get("credit_audit"):
                audits.append(c["credit_audit"]["personal_credits"])
            if t.get("planning"):
                plans.append([c.get("basis",{}).get("source"), c.get("basis",{}).get("bounds"),
                              [i["credits"] for i in t["planning"]],c.get("tools")])
            if c.get("memoryChanges"):
                changes.append([t["text"],c["memoryChanges"]])
        cases[label] = dict(turns=len(rows),qwen=sum(t.get("source")=="qwen" for t in rows),
            credits=profile.get("diagnosis"),audits=audits,recommendations=recs,plans=plans,
            restored=recovery,versions=len(saved),changes=changes,
            records_unchanged=log[-1].get("finalRecords")==profile.get("records",False),
            final_memory=log[-1].get("finalMemory"))
    def distribution(times):
        return [round(sorted(times)[math.ceil(q*len(times))-1],1) for q in (.5,.95)]
    return dict(turns=len(elapsed),first_chunk_ms=distribution(first),complete_ms=distribution(elapsed),
                model_attempts=calls,missing_counts=missing,card_tools=tools,errors=failures,cases=cases)


if __name__ == "__main__":
    root=Path(__file__).resolve().parents[1]/"artifacts/memory-v2/release"
    print(json.dumps(summarize(root),ensure_ascii=False,indent=2))
