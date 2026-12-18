"""Export allowlisted evidence from decision-audit.cjs isolated synthetic sessions."""
import argparse
import json
import math
import re
from pathlib import Path
from statistics import median

from .replay_personalization import ROOT, EVIDENCE, TARGET_KEY, DATA

FLOWS = ("core","goals","profile","memory","policy","records","scenario","follow","advice")


def select(data, fields):
    return {k:data[k] for k in fields.split() if k in data}


def export(flow, log):
    sessions = {}
    rows = []
    for entry in log:
        row = select(entry, "text label status source ms simulated diff")
        state = entry["state"]
        row["state"] = select(state, "curriculum state_version records credits status memory")
        if "session" in entry:
            row["session"] = sessions.setdefault(entry["session"],len(sessions)+1)
        cards = entry.get("cards",{})
        trace = cards.get("recommendationTrace",{})
        row.update(select(cards,"answer tools sources metrics goal_courses"))
        if "answer" in row:
            row["answer"] = re.sub(r"\]\(https?://[^)]+\)", "]（官方链接略）",row["answer"])
        row["decision"] = select(trace, "build protocol deliverable task operation userCount requested candidates returned "
                                        "publication reason executed decisionError decisionBasis targetScope goalSource extraction")
        if trace.get("matching"):
            row["decision"]["matching"] = select(trace["matching"],
                "catalog searched eligible layers recalled scored goal objectives strategy unmatched excludedPassed excludedCurrent")
        if "recommend_courses" in cards:
            row["recommendations"] = []
            for item in cards["recommend_courses"]["recommendations"]:
                rec = select(item,"skill gap reason match_basis career_score score prerequisite_status")
                rec.update(select(item["course"],"code name credits category"))
                row["recommendations"].append(rec)
        if "basis" in cards:
            row["baseline"] = select(cards["basis"],"target source bounds baseline personal_gaps")
            rows_by_id = {d["id"]:d for d in cards["basis"]["candidates"]}
            credits = {item["code"]:item["credits"] for item in cards["planCourses"]}
            row["plans"] = []
            for plan in entry.get("planning",[]):
                info = rows_by_id.pop(plan["id"])
                assert sum(credits[c] for c in plan["codes"])==plan["credits"]
                assert plan["credits"]<=row["baseline"]["bounds"].get("max_credits",math.inf)
                assert plan["credits"]>=row["baseline"]["bounds"].get("min_credits",0)
                row["plans"].append(select(plan,"codes credits score unknown") | select(info,"goal_hits gap_hits distance"))
            assert not rows_by_id
        if "academic_risk" in cards:
            row["risk"] = select(cards["academic_risk"],"record_status coverage catalog_status summary limitations")
        if "academic_pathway" in cards:
            route = cards["academic_pathway"]
            row["route"] = dict(goal=route["goal"],stages=[select(i,"title objective skills practice semester")
                                                            for i in route["stages"]])
        if state.get("route"):
            row["saved_route"] = select(state["route"],"version goal")
            row["saved_route"]["completed"] = [s["completed"] for s in state["route"]["stages"]]
        if "message" in entry and "answer" not in row:
            row["error"] = entry.get("status")
        rows.append(row)
    return rows


def save(name, data):
    output = json.dumps(data,ensure_ascii=False,indent=2)+"\n"
    if re.search(r"(?:Bearer |sk-[\w-]{15,}|[0-9a-f]{32}(?![0-9a-f])|[a-z]:\\\\Users)", re.sub(
            r'"build": "[a-f0-9]{40}"',"",output),re.I):
        raise ValueError("Inspect an unredacted identifier before exporting")
    (EVIDENCE/name).write_text(output,encoding="utf8")


def main(prefix):
    if not re.fullmatch(r"[A-Za-z0-9_-]+",prefix):
        raise ValueError("Invalid isolated run prefix")
    EVIDENCE.mkdir(exist_ok=True,parents=True)
    flows = {}
    for n,name in enumerate(FLOWS,1):
        path = ROOT/".venv"/f"acceptance-{prefix}{n}"/f"{name}.json"
        flows[name] = export(name,json.loads(path.read_bytes()))
    turns = [r for rows in flows.values() for r in rows if r.get("text")]
    versions = {r["decision"].get("build") for r in turns if r.get("source")=="qwen"}
    assert len(versions)==1, "Do not mix builds"
    save("sessions.json",flows)
    ok = [r for r in turns if r["status"]=="ok" and r["source"]=="qwen"]
    times = sorted(r["ms"] for r in ok)
    measured = [r["metrics"] for r in ok if "metrics" in r]
    print("Turns",len(turns),"Qwen ok",len(ok),"ms median / p95",median(times),times[math.ceil(.95*len(times))-1])
    print("Usage", {k:sum(r[k] for r in measured) for k in ("tokens","model_ms","calls","with_tokens")})
    key = TARGET_KEY.model_dump(mode="json")
    program = next(r for r in json.loads((DATA/"curriculum_target.json").read_bytes())["curricula"] if r["key"]==key)
    codes = {r["code"] for r in program["courses"]}
    inputs = []
    for name in ("core","goals","follow"):
        for i,r in enumerate(flows[name],1):
            if r["decision"].get("operation") not in ("new","refresh") or r["decision"].get("task")!="recommend_courses":
                continue
            assert r["state"]["curriculum"]==key and not r["state"]["records"]
            signal = [c["code"] for c in r.get("recommendations",[]) if c["code"] in codes]
            if signal:
                inputs.append(dict(trial=f"{name}.{i}", codes=signal, key=key))
    save("stimuli.json",inputs)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix")
    main(parser.parse_args().prefix)
